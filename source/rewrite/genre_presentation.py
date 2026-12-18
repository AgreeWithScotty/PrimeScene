"""Keep usable genre rows while replacement originals prepare offscreen."""
from copy import deepcopy
from threading import RLock
from time import monotonic

from .image_quality import source_image
from .prime_diagnostics import route


class GenrePresentation:
    def __init__(self, report):
        self.report=report;self.lock=RLock();self.views={}
        self.observations={};self.sources={};self.started=monotonic()

    def clear(self):
        with self.lock:
            self.views.clear();self.observations.clear();self.sources.clear()

    def rows(self,section):
        with self.lock:return deepcopy(self.views.get(section,[]))

    def prepare(self,section,rows,gallery,cache):
        with self.lock:previous={r['title']:r for r in self.views.get(section,[])}
        originals=[source_image(gallery.image(section,row.get('address') or row['path'])) for row in rows]
        sources=tuple((row['path'],url) for row,url in zip(rows,originals))
        with self.lock:
            if section in self.views and self.sources.get(section)==sources:return True
        prepared=[];missing=[]
        for row,original in zip(rows,originals):
            address=row.get('address') or row['path']
            local=cache.local(original) if original else ''
            if not original or not local or local==original:
                state=cache.state(original) if original else gallery.state(section,address)
                missing.append({'title':row['title'],'address':route(address),
                    'image_address':route(original) if original else None,**state})
                old=previous.get(row['title'])
                if old:
                    # Retain the currently shown image; update the provider's
                    # route/caption without clearing or disabling its card.
                    prepared.append(dict(row,artwork=old['artwork'],
                        artwork_source='provider_title_backdrop',local_artwork=old['local_artwork']))
                    continue
                if not original:continue
                # An uncached cold start is still immediately navigable. The
                # exact direct original also lets Kodi reuse its texture cache.
                local=original
            prepared.append(dict(row,artwork=original,artwork_source='provider_title_backdrop',
                local_artwork=local))
        signature=(tuple((r['path'],r['artwork']) for r in prepared),
            tuple((r['title'],r.get('state')) for r in missing))
        with self.lock:
            if signature!=self.observations.get(section):
                self.observations[section]=signature
                self.report({'event':'genre_view_prepared','stage':'genre_first_draw',
                    'section':section,'tiles':len(rows),
                    'ready_originals':sum(not r['local_artwork'].startswith('https://') for r in prepared),
                    'missing':missing,'current_images_retained':bool(previous),
                    'navigation_waits_for_images':False,
                    'elapsed_ms':round((monotonic()-self.started)*1000),
                    'result':'ready' if rows and not missing else 'preparing'})
            if not rows:return False
            self.views[section]=prepared
            # A pending replacement must be checked again when its download
            # completes; do not freeze a view at its old/default artwork.
            if missing:self.sources.pop(section,None)
            else:self.sources[section]=sources
            return True
