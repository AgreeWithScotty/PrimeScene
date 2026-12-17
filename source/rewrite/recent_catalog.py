"""Recently added Prime shelves from Amazon's declared New and Upcoming page."""
from time import monotonic
from .public_catalog import (CatalogPage, PublicCatalogError, PublicSigninRequired,
    STOREFRONT_HOSTS, safe_url, _json_content, _read_page, _text)
from .provider_documents import objects, page_contexts, read_documents
from .regional_hosts import storefront_path
from .catalog_access import prime_included
from . import collection_paging
from .prime_diagnostics import route

# Published provider collection, verified on the official website. Regional
# redirects and every subsequent page/collection token remain provider-owned.
ENTRY='https://www.primevideo.com/collection/newandupcoming?jic=8%7CEgNhbGw%3D'


def page(data,content_type,address,observe):
    docs,extraction,_=read_documents(data,content_type)
    if extraction.get('sign_in_form_present') or extraction.get('verification_form_present'):
        raise PublicSigninRequired('Amazon returned sign-in instead of Recently Added. Sign in again.')
    owners={id(node['containers']):node for node,_ in objects(docs) if isinstance(node.get('containers'),list)}
    shelves=[];next_links=set()
    for containers,parameters,capability,path in page_contexts(docs):
        if parameters.get('pageId')!='newandupcoming':continue
        owner=owners.get(id(containers)) or {}
        pagination=owner.get('pagination') or {}
        target=safe_url(pagination.get('url'),STOREFRONT_HOSTS,address) if isinstance(pagination,dict) else None
        if target and storefront_path(target).rstrip('/')=='/collection/newandupcoming':next_links.add(target)
        for shelf in containers:
            if not isinstance(shelf,dict) or shelf.get('containerType') not in ('StandardCarousel','Grid'):continue
            cue=shelf.get('entitlementCues') or {}
            if not isinstance(cue,dict) or cue.get('offerType') not in ('SVOD','Prime','PRIME'):continue
            cards,_,_=_json_content({'entities':shelf.get('entities') or []},address,page_continuation=False)
            cards=list(cards.values())
            movie=cards and all(card.mediatype=='movie' for card in cards)
            tv=cards and all(card.mediatype in ('tvshow','season','episode') for card in cards)
            if not movie and not tv:continue
            label=_text(shelf.get('title')).casefold()
            explicit='recent' in label and 'prime' in label and 'free' not in label
            prime_cards=sum(prime_included(card.access_evidence) for card in cards)
            # Amazon can promote a few channel-only titles inside its own
            # Prime shelf. Retain the selected shelf and filter those records
            # individually; one promotion must not erase the whole TV row.
            if not prime_cards or (not explicit and prime_cards<=len(cards)//2):continue
            # For localized labels the page scope, Prime offer enum and media
            # types establish candidates. Only a unique completed-page match
            # may be used; labels are never treated as release-year dates.
            shelves.append({'section':'movies' if movie else 'tv','explicit':explicit,
                'cards':cards,'container':shelf,'parameters':parameters,'capability':capability,
                'path':path,'address':address})
    if len(next_links)>1:raise PublicCatalogError('Amazon returned ambiguous Recently Added page links. Open Diagnostics.')
    observe({'event':'recent_page_parsed','stage':'recent_discovery','page_contexts':len(owners),
        'eligible_prime_shelves':len(shelves),'explicit_recent_shelves':sum(s['explicit'] for s in shelves),
        'media_sections':sorted({s['section'] for s in shelves}),'has_next_page':bool(next_links),
        'extraction':extraction,'result':'success'})
    return {'shelves':shelves,'next':next(iter(next_links)) if next_links else None,'address':address}


def _result(selected,observe):
    node=selected['container'];request=None
    if node.get('paginationServiceToken') and node.get('hasMoreItems') is not False:
        # The shelf is explicitly selected above. This does not promote every
        # carousel's continuation into an unrelated page-wide Grid.
        request=collection_paging._declared_request(node,selected['parameters'],selected['capability'],
            selected['address'],None,selected['path'],observe)
    observe({'event':'recent_shelf_selected','stage':'recent_selection','section':selected['section'],
        'selection_source':'provider_recent_label_and_prime_scope' if selected['explicit'] else 'unique_prime_shelf_in_provider_new_collection',
        'cards':len(selected['cards']),'estimated_total':node.get('estimatedTotal'),
        'has_continuation':bool(request),'provider_order_preserved':True,'release_year_filter':False,'result':'success'})
    return CatalogPage(selected['cards'],next_request=request,entry_url=selected['address'])


def read(client,section,observe,cache,active=lambda:True,continuation=None):
    if section not in ('movies','tv'):raise ValueError('Invalid Recently Added section')
    if continuation is not None:
        target,data,headers=collection_paging.request_arguments(continuation)
        reply=client.request(target,data=data,headers=headers,stage='recent_collection_next')
        text=reply.data.decode(reply.headers.get_content_charset() or 'utf-8',errors='replace')
        result,structure=_read_page(text,reply.headers.get_content_type(),continuation['source'])
        observe(dict(structure,event='recent_continuation_parsed',stage='recent_collection_next',result='success'))
        if structure.get('sign_in_form_present') or structure.get('verification_form_present'):
            raise PublicSigninRequired('Sign in again to refresh Recently Added.')
        if structure.get('provider_error'):raise PublicCatalogError('Amazon refused the Recently Added continuation. Open Diagnostics.')
        following=collection_paging.advance(continuation,text,reply.headers.get_content_type(),observe)
        return CatalogPage(result.cards,next_request=following,entry_url=continuation['source'])
    if monotonic()-cache.get('saved',float('-inf'))>=300:cache.clear()
    pages=cache.setdefault('pages',[])
    if pages:observe({'event':'recent_discovery_reused','stage':'recent_discovery','pages':len(pages),'result':'success'})
    candidates=[];seen=set()
    for index in range(6):
        if not active():return None
        if index<len(pages):current=pages[index]
        else:
            address=ENTRY if not pages else pages[-1]['next']
            if not address:break
            if address in seen:raise PublicCatalogError('Amazon repeated a Recently Added page. Open Diagnostics.')
            observe({'event':'recent_page_requested','stage':'recent_discovery','page':index+1,
                'address':route(address),'result':'started'})
            reply=client.request(address,headers={'Accept':'text/html,application/json','Accept-Encoding':'gzip'},stage='recent_page_fetch')
            current=page(reply.data.decode(reply.headers.get_content_charset() or 'utf-8',errors='replace'),
                         reply.headers.get_content_type(),reply.address,observe)
            pages.append(current);cache['saved']=monotonic()
        seen.add(current['address'])
        candidates.extend(s for s in current['shelves'] if s['section']==section)
        explicit=[s for s in candidates if s['explicit']]
        if len(explicit)==1:return _result(explicit[0],observe)
        if len(explicit)>1:raise PublicCatalogError('Amazon returned multiple Recently Added collections for this media type. Open Diagnostics.')
        if not current['next']:
            if len(candidates)==1:return _result(candidates[0],observe)
            break
    observe({'event':'recent_shelf_unavailable','stage':'recent_selection','section':section,
        'candidate_shelves':len(candidates),'pages_read':len(pages),'confirmed_empty':False,'result':'unavailable'})
    raise PublicCatalogError('Amazon did not expose a unique Recently Added Prime collection for this section and region. Open Diagnostics.')
