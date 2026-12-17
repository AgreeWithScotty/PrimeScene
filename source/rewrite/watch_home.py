"""Decode explicit provider watch-state fields; no local In Progress store."""
from math import isfinite


def _number(value):
    if isinstance(value,bool):return None
    try:
        value=float(value)
        return value if isfinite(value) and value>=0 else None
    except (TypeError,ValueError):return None

PROGRESS_FIELDS=('watch_state','playcount','percentplayed','resume_seconds','remaining_seconds',
                 'progress_estimated','progress_schema')


def declared_aliases(node,identity=None):
    """Only provider-declared identities; no guessed ASIN/GTI conversion."""
    result=[identity] if isinstance(identity,str) and identity else []
    if isinstance(node,dict):
        for key in ('gti','compactGTI','asin','titleID','titleId','playbackID'):
            value=node.get(key)
            if isinstance(value,str) and value and value not in result:result.append(value)
        for value in node.get('asins') or []:
            if isinstance(value,str) and value and value not in result:result.append(value)
    return result[:16]


def identity_progress(states,identity,record=None):
    """Read only the selected title's declared action entries."""
    aliases=declared_aliases(record,identity)
    for state in states:
        for name in ('action','actions'):
            actions=state.get(name) or {}
            if not isinstance(actions,dict):continue
            for table in (actions.get('atf'),actions,actions.get('btf')):
                if not isinstance(table,dict):continue
                for alias in aliases:
                    found=progress_info(table.get(alias))
                    if found:return found
    return {}


def progress_info(node,depth=0,_budget=None):
    if _budget is None:_budget=[1024]
    _budget[0]-=1
    if not isinstance(node,dict) or depth>16 or _budget[0]<0:return {}
    if node.get('isTrailer') is True or node.get('videoMaterialType') not in (None,'Feature','FEATURE','feature'):return {}
    result = {}
    status=node.get('playbackStatus')
    state={'FeatureFinished':'watched','FeatureNotStarted':'unwatched','FeatureInProgress':'in_progress'}.get(status) if isinstance(status,str) else None
    if state:
        result.update(watch_state=state,playcount=1 if state=='watched' else 0)
        if state in ('watched','unwatched'):result['percentplayed']=100 if state=='watched' else 0
    from .card_presentation import duration_seconds
    runtime=duration_seconds(node)
    for key,scale in (('runTime',1),('runtimeSeconds',1),('durationSeconds',1),
                      ('runtimeMillis',.001),('durationMillis',.001)):
        value=_number(node.get(key))
        if value is not None and value>0:runtime=value*scale;break
    if runtime>0:result['duration']=runtime
    for key in ('isWatched', 'watched', 'completed', 'isCompleted'):
        if node.get(key) is True:
            result.update(playcount=1,watch_state='watched')
    if not state and not result.get('playcount') and any(node.get(key) is False for key in ('isWatched','watched','completed','isCompleted')):
        result.update(playcount=0,watch_state='unwatched')
    for key in ('percentplayed', 'percentWatched', 'percentageWatched', 'progressPercentage'):
        value = node.get(key)
        value=_number(value)
        if value is not None and value<=100:
            result['percentplayed'] = value
    # Actual DVWeb responses use percentage values such as 10.098 and 2.327.
    # Explicit fraction units and fractions corroborated by position/runtime
    # remain supported; never multiply every small percentage by 100.
    progress=node.get('progress')
    for key,scale in (('resumeTime',1),('resumePositionSeconds',1),('playbackPositionSeconds',1),
                      ('positionSeconds',1),('positionMillis',.001),('resumePositionMillis',.001)):
        value=_number(node.get(key))
        if value is not None:
            result['resume_seconds']=value*scale
            break
    # Follow declared playback wrappers only, never arbitrary related-title maps.
    for key,scale in (('remainingSeconds',1),('secondsRemaining',1),('remainingTimeSeconds',1),
                      ('remainingTimeMillis',.001),('minutesRemaining',60)):
        value=_number(node.get(key))
        if value is not None:
            result['remaining_seconds']=value*scale
            break
    for key in ('watchProgress','playbackProgress','viewingProgress','progress','playbackAction','playbackActions',
                'primaryActions','payload','playback','main','children','modal','sections','actions'):
        value=node.get(key)
        for child in value if isinstance(value,list) else (value,):
            if isinstance(child,dict):
                found=progress_info(child,depth+1,_budget)
                if found:
                    result.update(found)
                    # A primary action list can also contain alternate actions.
                    # Use its first declared feature, not an arbitrary later one.
                    if isinstance(value,list):break
    if isinstance(progress,dict) and not progress.get('isLive'):
        value=_number(progress.get('percentage'))
        if value is not None and value<=100:
            factor=1;schema='provider_percentage_0_100'
            unit=str(progress.get('unit') or progress.get('scale') or '').lower()
            if unit in ('fraction','ratio') or progress.get('maximum')==1:
                factor=100;schema='declared_fraction_0_1'
            elif 0<value<=1:
                total=result.get('duration');position=result.get('resume_seconds')
                if total and position is not None:
                    actual=100*position/total
                    if abs(actual-value*100)<abs(actual-value):factor=100;schema='fraction_corroborated_by_seconds'
                else:schema='small_percentage_requires_duration'
            result['percentplayed']=min(100,value*factor);result['progress_schema']=schema
    total=result.get('duration');remaining=result.get('remaining_seconds')
    if 'resume_seconds' not in result and total and remaining is not None and remaining<=total:
        result['resume_seconds']=total-remaining
        if 'minutesRemaining' in node:result['progress_estimated']=True
    if node.get('isContinueWatching') is True and not result.get('watch_state'):
        result['watch_state']='in_progress'
    if result.get('watch_state')=='unwatched' and (result.get('resume_seconds',0)>0 or result.get('percentplayed',0)>0):
        result['watch_state']='in_progress'
    if not result.get('watch_state') and (result.get('resume_seconds',0)>0 or 0<result.get('percentplayed',0)<100):
        result['watch_state']='in_progress'
    return result

def complete(info):
    from .card_presentation import progress,position_seconds,duration_seconds
    percentage=progress(info);position=position_seconds(info);duration=duration_seconds(info)
    if 0<percentage<100 or position is not None and duration and 0<position<duration:return False
    try:
        return float(info.get('playcount') or 0)>0 or percentage>=100
    except (TypeError,ValueError):
        return False
