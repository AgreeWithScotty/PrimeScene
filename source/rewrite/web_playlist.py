"""Select the provider's feature from a bounded web playback playlist."""
from .http_transport import TransportFailure


def main_feature(playback, observer):
    playlist=playback.get('intraTitlePlaylist') if isinstance(playback,dict) else None
    valid=isinstance(playlist,list) and 0<len(playlist)<=32 and all(isinstance(item,dict) for item in playlist)
    entries=playlist if valid else []
    mains=[(index,item) for index,item in enumerate(entries) if item.get('type')=='Main']
    # Amazon includes non-feature startup Cards for some titles. They do not
    # replace the selected episode. Unknown segments or multiple Main entries
    # remain explicit errors rather than choosing another title or source.
    supported=valid and all(item.get('type') in ('Card','Main') for item in entries) and len(mains)==1
    observer({'event':'web_playback_playlist_selected','stage':'resource_selection',
        'playlist_entries':len(entries),'main_entries':len(mains),
        'sequence':[item.get('type') if item.get('type') in ('Card','Main') else 'unrecognized' for item in entries],
        'startup_cards':sum(item.get('type')=='Card' for item in entries),
        'selected_index':mains[0][0] if supported else None,
        'selected_type':'Main' if supported else None,
        'feature_url_count':len(mains[0][1].get('urls') or []) if supported else 0,
        'source':'provider_selected_title_playlist','result':'success' if supported else 'failure'})
    if not supported:
        raise TransportFailure('Amazon returned an unsupported or ambiguous web playback playlist. See Diagnostics.')
    return mains[0][1]
