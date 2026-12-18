"""Prepare public genre originals during service startup, ahead of the UI."""
from pathlib import Path
from threading import Event,Thread
from time import monotonic
import json

from .account_state import account_epoch,current_account
from .artwork_cache import ImageCache
from .image_quality import source_image
from .public_catalog import IMAGE_HOSTS,safe_url
from .prime_diagnostics import DiagnosticLog,exception_details


class EarlyGenrePreload:
    def __init__(self,g,monitor):
        self.g,self.monitor=g,monitor;self.epoch=account_epoch(g.DATA_PATH)
        self.stop=Event();self.thread=Thread(target=self.run,name='PrimeEarlyGenreArt',daemon=True)
        self.thread.start()

    def current(self):
        return (not self.stop.is_set() and not self.monitor.abortRequested()
            and current_account(self.g.DATA_PATH,self.epoch))

    def interface_active(self):
        registry=getattr(self.monitor,'_genre_registry',None)
        return registry is not None and bool(registry.getProperty('smoothprime.interface'))

    def run(self):
        started=monotonic();cache=None;previous=-1
        report=DiagnosticLog(self.g.DATA_PATH,self.g.addon.getAddonInfo('version'),
            operation='early_genre_artwork')
        try:
            if not self.current() or self.interface_active():
                report({'event':'early_genre_artwork_finished','stage':'before_interface',
                    'reason':'interface_owns_preparation' if self.interface_active() else 'account_or_service_changed',
                    'result':'delegated' if self.interface_active() else 'cancelled'})
                return
            path=Path(__file__).with_name('genre_artwork.json')
            if path.stat().st_size>128*1024:raise ValueError('Genre artwork metadata exceeds limit')
            value=json.loads(path.read_text(encoding='utf-8'))
            if value.get('schema')!=1:raise ValueError('Unsupported genre artwork bootstrap')
            images=value['images']
            # Movies first, then TV; all originals can prepare while the user
            # is installing, signing in, or using Kodi's other screens.
            urls=list(dict.fromkeys(source_image(sections[section]) for section in ('movies','tv')
                for sections in images.values() if sections.get(section) and safe_url(sections[section],IMAGE_HOSTS)))
            if not urls:raise ValueError('No verified direct artwork sources')
            cache=ImageCache(self.g,self.epoch,genre=True)
            while self.current() and not self.interface_active() and monotonic()-started<30:
                cache.warm(urls)
                ready=sum(cache.local(url)!=url for url in urls)
                if ready!=previous:
                    report({'event':'early_genre_artwork_progress','stage':'before_interface',
                        'originals':len(urls),'ready':ready,'catalog_requests':0,
                        'elapsed_ms':round((monotonic()-started)*1000),
                        'result':'success' if ready==len(urls) else 'preparing'})
                    previous=ready
                if ready==len(urls):return
                self.stop.wait(.1)
            report({'event':'early_genre_artwork_finished','stage':'before_interface',
                'originals':len(urls),'ready':previous,'navigation_blocked':False,
                'elapsed_ms':round((monotonic()-started)*1000),
                'result':'cancelled' if not self.current() else 'delegated' if self.interface_active() else 'incomplete'})
        except Exception as error:
            report({'event':'early_genre_artwork_failed','stage':'before_interface',
                'exception':exception_details(error),'elapsed_ms':round((monotonic()-started)*1000),'result':'failure'})
        finally:
            if cache is not None:cache.close(finish_inflight=self.current() and self.interface_active())


def start(g,monitor):
    previous=getattr(monitor,'_genre_preload',None)
    if previous is not None:
        if previous.epoch==account_epoch(g.DATA_PATH) and previous.thread.is_alive():return previous
        previous.stop.set()
    job=EarlyGenrePreload(g,monitor);monitor._genre_preload=job
    return job
