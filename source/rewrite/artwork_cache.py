"""Bounded read-ahead for exact public artwork URLs, inside the account profile."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from threading import Event, Lock
from time import monotonic,time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.error import HTTPError
import os

from .account_state import current_account, persist_if_current
from .prime_diagnostics import DiagnosticLog, exception_details, route
from .public_catalog import IMAGE_HOSTS, safe_url
from .image_quality import pixel_dimensions,file_dimensions,source_image,source_facts,POLICY_REVISION as ARTWORK_POLICY
from secrets import token_hex
from .device_resources import resource_budget

MAX_IMAGE_BYTES=32*1024*1024


def _claim_download(path,request_id):
    """Share one original download across service and interface invokers."""
    lease=path.with_suffix(path.suffix+'.lease')
    path.parent.mkdir(parents=True,exist_ok=True)
    try:
        if lease.exists() and time()-lease.stat().st_mtime>120:lease.unlink()
        descriptor=os.open(str(lease),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    except FileExistsError:return None
    with os.fdopen(descriptor,'w',encoding='ascii') as output:output.write(request_id)
    return lease


class _ImageRedirect(HTTPRedirectHandler):
    def __init__(self,report,request_id):
        self.report,self.request_id,self.hops=report,request_id,0
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.hops+=1;allowed=bool(safe_url(newurl, IMAGE_HOSTS)) and self.hops<=6
        self.report({'event':'artwork_redirect','request_id':self.request_id,'stage':'image_download',
            'status':code,'method':req.get_method(),'source':route(req.full_url),'destination':route(newurl),
            'hop':self.hops,'allowed':allowed,'result':'allowed' if allowed else 'blocked'})
        if not allowed:
            raise ValueError('Artwork redirected outside the image service')
        redirected=super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None:
            redirected._prime_request_id=self.request_id;redirected._prime_stage='image_download'
        return redirected


class ImageCache:
    def __init__(self, g, epoch, *, genre=False):
        self.g, self.epoch = g, epoch
        self.folder = Path(g.DATA_PATH) / ('genre-artwork-ahead' if genre else 'artwork-ahead')
        self.metadata={}
        self.stop, self.lock = Event(), Lock()
        self.pending, self.failed = set(), {}
        self.failure_details={}
        self.futures={};self.priority_signature=None
        self.native_only=set();self.invalid_cached={};self.shared=set()
        budget=resource_budget();workers=budget.workers(2)
        self.pending_limit=6 if budget.constrained else 18
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix='PrimeArtwork')
        self.report = DiagnosticLog(g.DATA_PATH, g.addon.getAddonInfo('version'),
                                    active=lambda: not self.stop.is_set() and current_account(g.DATA_PATH, epoch),
                                    operation='genre_artwork' if genre else 'artwork')
        self.report(dict(budget.describe(),event='artwork_resource_budget',stage='artwork_queue',
            workers=workers,pending_limit=self.pending_limit,result='observed'))
        from .catalog_connections import CatalogConnections
        self.connections=CatalogConnections(lambda:not self.stop.is_set() and current_account(g.DATA_PATH,epoch))

    def _connection_event(self,event):
        self.report(dict(event,event='artwork_connection'))

    def path(self, url):
        url=source_image(url)
        if not safe_url(url, IMAGE_HOSTS):
            return None
        extension = Path(urlsplit(url).path).suffix.lower()
        if extension not in ('.jpg', '.jpeg', '.png', '.webp'):
            return None
        return self.folder / (sha256(url.encode()).hexdigest() + extension)

    def local(self, url):
        url=source_image(url)
        path = self.path(url)
        if path is None or not path.is_file():return url
        dimensions=self.dimensions(url)
        if dimensions and all(isinstance(n,int) and 0<n<=65536 for n in dimensions):return str(path)
        now=monotonic()
        if now-self.invalid_cached.get(url,float('-inf'))>=30:
            self.invalid_cached[url]=now
            try:
                path.unlink()
                with self.lock:self.metadata.pop(url,None)
                self.report({'event':'artwork_cached_header_invalidated','stage':'image_cache_validation',
                    'address':route(url),'reason':'missing_or_invalid_image_dimensions','result':'success'})
            except OSError as error:
                self.report({'event':'artwork_cached_header_invalidation_failed','stage':'image_cache_validation',
                    'address':route(url),'exception':exception_details(error),'result':'failure'})
        return url

    def dimensions(self,url):
        url=source_image(url)
        with self.lock:
            if url in self.metadata:return self.metadata[url]
        path=self.path(url)
        if path is None or not path.is_file():return None
        try:
            started=monotonic()
            with path.open('rb') as source:
                dimensions=file_dimensions(source,MAX_IMAGE_BYTES);header_end=source.tell()
            with self.lock:self.metadata[url]=dimensions
            self.report({'event':'artwork_cached_header_verified','stage':'image_cache_metadata',
                'address':route(url),'pixel_dimensions':dimensions,'header_end_offset':header_end,
                'header_policy':'bounded_segment_seek','file_size_limit_bytes':MAX_IMAGE_BYTES,
                'elapsed_ms':round((monotonic()-started)*1000),'result':'success' if dimensions else 'failure'})
            return dimensions
        except Exception as error:
            self.report({'event':'artwork_cached_header_failed','stage':'image_cache_metadata','address':route(url),
                'exception':exception_details(error),'result':'failure'})
            return None

    def state(self,url):
        url=source_image(url)
        facts=source_facts(url)
        if self.local(url)!=url:return dict(facts,
            state='ready_original' if facts['resolution_policy']=='provider_original_master' else 'ready_provider_source',
            pixel_dimensions=self.dimensions(url))
        with self.lock:
            state='image_download_pending' if url in self.pending else 'image_download_failed' if url in self.failed else 'image_not_queued'
            return dict(self.failure_details.get(url) or {},state=state)

    def failure_status(self,url):
        with self.lock:return (self.failure_details.get(source_image(url)) or {}).get('status')

    def warm(self, urls,priority=False):
        urls=list(dict.fromkeys(source_image(url) for url in urls if url))
        signature=tuple(urls)
        if priority and signature!=self.priority_signature:
            cancelled=0
            with self.lock:
                self.priority_signature=signature
                for address,future in list(self.futures.items()):
                    if address not in signature and future.cancel():
                        self.pending.discard(address);self.futures.pop(address,None);cancelled+=1
            self.report({'event':'visible_artwork_prioritized','stage':'artwork_queue',
                'visible_requests':len(urls),'obsolete_queued_requests_cancelled':cancelled,'result':'success'})
        for url in urls:
            path = self.path(url)
            if path is None and safe_url(url,IMAGE_HOSTS) and url not in self.native_only:
                self.native_only.add(url)
                self.report(dict(source_facts(url),event='artwork_native_loader_required',stage='artwork_queue',
                    address=route(url),download_observed=False,pixel_dimensions=None,result='delegated'))
            if path is not None and path.exists():self.local(url)
            if path is None or path.exists():
                continue
            lease=path.with_suffix(path.suffix+'.lease')
            try:shared=lease.exists() and time()-lease.stat().st_mtime<=120
            except OSError:shared=False
            if shared:
                if url not in self.shared:
                    self.shared.add(url)
                    self.report({'event':'artwork_preload_reused','stage':'artwork_queue','address':route(url),
                        'reason':'another_invoker_preparing_original','result':'delegated'})
                continue
            self.shared.discard(url)
            with self.lock:
                if (self.stop.is_set() or url in self.pending or monotonic()-self.failed.get(url,float('-inf'))<30
                        or len(self.pending) >= self.pending_limit):
                    continue
                self.pending.add(url)
                self.futures[url]=self.pool.submit(self._download, url, path,monotonic())

    def _download(self, url, path,queued=None):
        url=source_image(url);path=self.path(url)
        started, status = monotonic(), None
        response_type=None;server_request_id=None
        request_id=token_hex(8);final=url;lease=None;temporary=None
        with self.lock:visible=url in (self.priority_signature or ())
        self.report(dict(source_facts(url),event='artwork_ahead_started',request_id=request_id,stage='image_download',
            address=route(url),method='GET',queue_wait_ms=round((started-queued)*1000) if queued is not None else 0,
            request_lane='visible' if visible else 'background',result='started'))
        try:
            if path is None:raise ValueError('Artwork requires the native image loader')
            if self.stop.is_set() or not current_account(self.g.DATA_PATH, self.epoch):
                self.report({'event':'artwork_ahead_cancelled','request_id':request_id,'stage':'image_download',
                    'elapsed_ms':round((monotonic()-started)*1000),'result':'cancelled'})
                return
            lease=_claim_download(path,request_id)
            if lease is None:
                self.report({'event':'artwork_download_shared','request_id':request_id,'stage':'image_download',
                    'address':route(url),'reason':'another_invoker_preparing_original','result':'delegated'})
                return
            # The other owner may have completed between queueing and claiming.
            if self.local(url)!=url:return
            from .catalog_connections import KeepAliveHTTPSHandler
            request=Request(url,headers={'Accept':'image/*','Accept-Encoding':'identity'})
            request._prime_request_id=request_id;request._prime_stage='image_download'
            with build_opener(_ImageRedirect(self.report,request_id),
                    KeepAliveHTTPSHandler(self.connections,self._connection_event)).open(request,timeout=8) as response:
                status = response.getcode()
                final=response.geturl()
                response_type=response.headers.get_content_type()
                server_request_id=response.headers.get('x-amzn-requestid') or response.headers.get('x-amz-rid')
                if source_image(final)!=final:raise ValueError('Amazon redirected original artwork to a delivery variant')
                if response_type not in ('image/jpeg', 'image/png', 'image/webp'):
                    raise ValueError('Artwork response was not an image')
                content = response.read(MAX_IMAGE_BYTES + 1)
            if len(content) > MAX_IMAGE_BYTES:
                raise ValueError('Artwork exceeded its size limit')
            if not (content.startswith((b'\xff\xd8', b'\x89PNG\r\n\x1a\n'))
                    or content[:4] == b'RIFF' and content[8:12] == b'WEBP'):
                raise ValueError('Artwork image data was invalid')
            dimensions=pixel_dimensions(content)
            if not dimensions or any(not isinstance(n,int) or not 0<n<=65536 for n in dimensions):
                raise ValueError('Artwork omitted valid image dimensions')
            if self.stop.is_set():
                self.report({'event':'artwork_ahead_cancelled','request_id':request_id,'stage':'image_download',
                    'elapsed_ms':round((monotonic()-started)*1000),'result':'cancelled'})
                return

            def write():
                nonlocal temporary
                path.parent.mkdir(parents=True, exist_ok=True)
                temporary = path.with_suffix(path.suffix+'.'+request_id+'.new')
                temporary.write_bytes(content)
                temporary.replace(path)
            stored = persist_if_current(self.g.DATA_PATH, self.epoch, write)
            if stored:
                with self.lock:
                    self.metadata[url]=dimensions
                    self.failed.pop(url,None);self.failure_details.pop(url,None)
            self.report({'event': 'artwork_ahead_completed', 'request_id':request_id,'status': status, 'bytes': len(content),
                         'artwork_policy':ARTWORK_POLICY,'resolution_policy':source_facts(final)['resolution_policy'],
                         'artificial_width_cap':False,'recompressed':False,
                         'content_type':response_type,'server_request_id':server_request_id,
                         'pixel_dimensions':pixel_dimensions(content),'response_address':route(final),'size_limit_bytes':MAX_IMAGE_BYTES,
                         'stage': 'image_download', 'address': route(url),
                         'elapsed_ms': round((monotonic() - started) * 1000),
                         'result': 'success' if stored else 'cancelled'})
        except Exception as error:
            if isinstance(error,HTTPError):
                final=error.geturl()
                if error.headers:
                    response_type=error.headers.get_content_type()
                    server_request_id=error.headers.get('x-amzn-requestid') or error.headers.get('x-amz-rid')
            with self.lock:
                self.failed[url]=monotonic()
                self.failure_details[url]={'request_id':request_id,'status':status or getattr(error,'code',None),
                    'exception':exception_details(error),'stage':'image_download'}
            self.report({'event': 'artwork_ahead_failed', 'request_id':request_id,'status': status or getattr(error,'code',None),
                         'artwork_policy':ARTWORK_POLICY,'lower_quality_retry':False,
                         'content_type':response_type,'server_request_id':server_request_id,
                         'response_address':route(final),'size_limit_bytes':MAX_IMAGE_BYTES,
                         'retry_after_seconds':30,
                         'stage': 'image_download', 'address': route(url),
                         'elapsed_ms': round((monotonic() - started) * 1000),
                         'exception': exception_details(error), 'result': 'failure'})
        finally:
            try:
                if temporary is not None and temporary.exists():temporary.unlink()
                if lease is not None and lease.exists() and lease.read_text(encoding='ascii')==request_id:lease.unlink()
            except OSError as error:
                self.report({'event':'artwork_download_cleanup_failed','request_id':request_id,'stage':'image_download_cleanup',
                    'exception':exception_details(error),'result':'failure'})
            with self.lock:
                self.pending.discard(url)
                self.futures.pop(url,None)

    def close(self,*,finish_inflight=False):
        if not finish_inflight:self.stop.set()
        with self.lock:
            for future in self.futures.values():future.cancel()
        self.pool.shutdown(wait=True)
        self.stop.set()
        self.connections.close()
        with self.lock:
            self.pending.clear()
            self.failed.clear()
            self.failure_details.clear()
            self.futures.clear();self.priority_signature=None
            self.metadata.clear()
            self.native_only.clear()
