"""Explicit Watchlist changes using fresh, selected-title provider controls."""
import json
from time import monotonic
from urllib.parse import urlencode, urlsplit

from .prime_diagnostics import exception_details, route
from .provider_documents import read_documents
from .public_catalog import PublicCatalogError, PublicSigninRequired, STOREFRONT_HOSTS, safe_url, _protocol_shape
from .http_transport import server_errors
from .regional_hosts import storefront_path


class WatchlistUnconfirmed(PublicCatalogError):
    pass


def membership(action):
    """A provider Add/Remove command describes the current membership."""
    if not isinstance(action, dict):
        return None
    action = action.get('watchlistAction', action)
    if not isinstance(action, dict):
        return None
    return {'Add': False, 'Remove': True}.get(action.get('tag'))


def control(data, content_type, address, observer):
    from .detail_catalog import state_records
    documents, extraction, _ = read_documents(data, content_type)
    if extraction.get('sign_in_form_present') or extraction.get('verification_form_present'):
        raise PublicSigninRequired('Sign in again to change your Amazon Watchlist.')
    states = state_records(documents)
    selected = next((s.get('pageTitleId') for s in states if s.get('detail') or s.get('self')), None)
    actions = []
    for state in states:
        if not selected or state.get('pageTitleId') != selected:
            continue
        direct = (state.get('watchlist') or {}).get(selected)
        if membership(direct) is not None:
            actions.append(direct)
        detail = state.get('detail') or {}
        for mapping in (state.get('self') or {}, detail.get('detail', detail), detail.get('headerDetail') or {}):
            entry = mapping.get(selected) if isinstance(mapping, dict) else None
            action = entry.get('watchlistAction') if isinstance(entry, dict) else None
            if membership(action) is not None:
                actions.append(action)
    usable = [a for a in actions if a.get('ajaxEnabled') is not False]
    choices = usable or actions
    observer({'event': 'watchlist_control_parsed', 'stage': 'watchlist_control',
              'selected_title_declared': bool(selected), 'selected_controls': len(actions),
              'ajax_controls': len(usable), 'extraction': extraction,
              'protocol_structure': [_protocol_shape(d) for d in documents[:2]],
              'result': 'success' if choices else 'unavailable'})
    if not choices:
        raise PublicCatalogError('Amazon did not return a Watchlist control for this title. Open Diagnostics.')
    if len({membership(a) for a in choices}) != 1:
        raise PublicCatalogError('Amazon returned conflicting Watchlist states. Refresh the title and try again.')
    action = choices[0]
    endpoint = action.get('endpoint') or {}
    target = safe_url(endpoint.get('partialURL'), STOREFRONT_HOSTS, address)
    if action.get('ajaxEnabled') is False or target and storefront_path(target) == '/auth-redirect':
        raise PublicSigninRequired('Sign in again to change your Amazon Watchlist.')
    if (not target or urlsplit(target).netloc != urlsplit(address).netloc
            or storefront_path(target) not in ('/api/watchlistToggle', '/gp/video/api/watchlistToggle')):
        raise PublicCatalogError('Amazon returned an unsupported Watchlist control. Open Diagnostics.')
    fields = endpoint.get('query')
    if (not isinstance(fields, dict) or not fields.get('token') or not fields.get('titleID')
            or fields.get('tag') != action.get('tag')
            or any(not isinstance(k, str) or not isinstance(v, (str, int, bool)) for k, v in fields.items())):
        raise PublicCatalogError('Amazon returned an incomplete Watchlist control. Open Diagnostics.')
    for key, value in fields.items():
        if key not in ('tag', 'titleType', 'ref_'):
            observer.secret(value)
    return {'watchlisted': membership(action), 'address': target, 'fields': dict(fields),
            'selected_id': selected}


def change(client, address, wanted, active, observer):
    """Never retry an uncertain POST or choose a recommendation's command."""
    started = monotonic()
    stage = 'watchlist_control_fetch'
    submitted = False
    observer({'event': 'watchlist_change_started', 'stage': stage,
              'desired_membership': wanted, 'address': route(address), 'result': 'started'})
    try:
        if type(wanted) is not bool:
            raise ValueError('Watchlist membership must be explicit')
        if not active():
            raise InterruptedError('The account or interface changed')
        reply = client.request(address, headers={'Accept': 'text/html,application/json',
            'Cache-Control': 'no-cache'}, stage=stage)
        current = control(reply.data.decode(reply.headers.get_content_charset() or 'utf-8', errors='replace'),
                          reply.headers.get_content_type(), reply.address, observer)
        if current['watchlisted'] == wanted:
            result = {'watchlisted': wanted, 'changed': False, 'selected_id': current['selected_id']}
        else:
            if not active():
                raise InterruptedError('The account or interface changed')
            stage = 'watchlist_update'
            submitted = True
            updated = client.request(current['address'], data=urlencode(current['fields']).encode('utf-8'),
                headers={'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
                         'Accept': 'application/json', 'Origin': 'https://' + urlsplit(reply.address).netloc,
                         'Referer': reply.address, 'X-Requested-With': 'XMLHttpRequest'},
                method='POST', stage=stage)
            # A 200 status alone is not proof that Amazon changed membership.
            try:
                value = json.loads(updated.data)
            except (ValueError, UnicodeError):
                value = None
            observer({'event': 'watchlist_update_response', 'stage': stage, 'status': updated.status,
                'protocol_structure': _protocol_shape(value) if value is not None else [],
                'server_error_codes': server_errors(value), 'result': 'received'})
            if isinstance(value, dict) and (value.get('error') or value.get('errors')
                    or value.get('success') is False):
                raise PublicCatalogError('Amazon refused the Watchlist change. Open Diagnostics for the report.')
            stage = 'watchlist_membership_verify'
            verified = client.request(reply.address, headers={'Accept': 'text/html,application/json',
                'Cache-Control': 'no-cache'}, stage=stage)
            after = control(verified.data.decode(verified.headers.get_content_charset() or 'utf-8', errors='replace'),
                            verified.headers.get_content_type(), verified.address, observer)
            if after['watchlisted'] != wanted or after['selected_id'] != current['selected_id']:
                raise WatchlistUnconfirmed('Amazon received the request but did not confirm the change. Refresh Watchlist before trying again.')
            result = {'watchlisted': wanted, 'changed': True, 'selected_id': after['selected_id']}
        observer({'event': 'watchlist_change_finished', 'stage': stage,
                  'desired_membership': wanted, 'changed': result['changed'],
                  'fresh_membership_verified': True,
                  'elapsed_ms': round((monotonic() - started) * 1000), 'result': 'success'})
        return result
    except Exception as error:
        observer({'event': 'watchlist_change_finished', 'stage': stage, 'request_submitted': submitted,
                  'desired_membership': wanted, 'automatic_post_retry': False,
                  'elapsed_ms': round((monotonic() - started) * 1000),
                  'exception': exception_details(error),
                  'result': 'cancelled' if isinstance(error, InterruptedError) or not active() else
                            'unconfirmed' if submitted and isinstance(error, WatchlistUnconfirmed) else 'failure'})
        raise
