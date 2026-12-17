"""One requested playback capture; restore Kodi logging after Stop or timeout."""
import json
import os
from pathlib import Path
from secrets import token_hex
import sys
from time import time

from .prime_diagnostics import exception_details

JOURNAL='stop-capture-lease.json'
SETTING='debug.showloginfo'
LIMIT=120


def _rpc(method,params):
    import xbmc
    response=json.loads(xbmc.executeJSONRPC(json.dumps(
        {'jsonrpc':'2.0','id':1,'method':method,'params':params})))
    if 'error' in response:
        raise RuntimeError('Capture logging operation failed: %s'%response['error'].get('code'))
    return response.get('result')


def _get():
    value=(_rpc('Settings.GetSettingValue',{'setting':SETTING}) or {}).get('value')
    if not isinstance(value,bool):raise ValueError('Kodi logging state is unavailable')
    return value


def _set(value):
    if _rpc('Settings.SetSettingValue',{'setting':SETTING,'value':value}) is not True or _get()!=value:
        raise RuntimeError('Kodi logging state did not persist')


def _read(path):
    if path.stat().st_size>2048:raise ValueError('Capture journal exceeds its limit')
    value=json.loads(path.read_text(encoding='utf-8'))
    if value.get('schema')!=1 or value.get('state') not in ('armed','active'):
        raise ValueError('Invalid capture journal')
    if not isinstance(value.get('expires'),(int,float)):raise ValueError('Invalid capture expiry')
    if value['state']=='active' and not isinstance(value.get('previous'),bool):
        raise ValueError('Invalid capture logging state')
    return value


def _write(path,value):
    temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value),encoding='utf-8');os.replace(str(temporary),str(path))


def arm(profile,report):
    if sys.platform!='win32':raise RuntimeError('Stop capture is available on Windows')
    path=Path(profile)/JOURNAL
    if path.exists() and _read(path)['state']=='active':
        raise RuntimeError('A Stop capture is already running')
    value={'schema':1,'state':'armed','capture_id':token_hex(8),'expires':time()+86400}
    _write(path,value)
    report({'event':'stop_capture_armed','stage':'capture_setup','capture_id':value['capture_id'],
        'maximum_debug_seconds':LIMIT,'raw_core_log_exported':False,'result':'success'})


def _restore(path,value,report,reason):
    if not path.exists() or _read(path).get('capture_id')!=value.get('capture_id'):return
    current=_get();changed=False
    if current is True and value['previous'] is False:_set(False);changed=True
    path.unlink()
    report({'event':'stop_capture_logging_restored','stage':'capture_cleanup',
        'capture_id':value['capture_id'],'reason':reason,'restored':changed,
        'original_debug_enabled':value['previous'],'observed_debug_enabled':current,'result':'success'})


def recover(profile,report):
    path=Path(profile)/JOURNAL
    if not path.exists():return
    try:
        value=_read(path)
        if value['state']=='armed':
            if time()>value['expires']:path.unlink()
        elif time()>value['expires'] or value.get('process')!=os.getpid():
            _restore(path,value,report,'expired_or_interrupted_capture')
    except Exception as error:
        report({'event':'stop_capture_recovery_failed','stage':'capture_cleanup',
            'exception':exception_details(error),'result':'failure'})


class StopCapture:
    def __init__(self,profile,report):
        self.path=Path(profile)/JOURNAL;self.report=report;self.value=None;self.active=False
        recover(profile,report)
        if not self.path.exists():return
        try:
            value=_read(self.path)
            if value['state']!='armed':return
            value.update(state='active',previous=_get(),process=os.getpid(),expires=time()+LIMIT)
            # Persist the original preference before touching it, for crash recovery.
            _write(self.path,value);self.value=value
            if not value['previous']:_set(True)
            self.active=True
            report({'event':'stop_capture_started','stage':'before_player_open',
                'capture_id':value['capture_id'],'debug_enabled':True,
                'original_debug_enabled':value['previous'],'maximum_debug_seconds':LIMIT,
                'raw_core_log_exported':False,'result':'success'})
        except Exception as error:
            report({'event':'stop_capture_start_failed','stage':'before_player_open',
                'exception':exception_details(error),'result':'failure'})
            self.close('capture_start_failure')

    def update(self):
        if self.active and time()>self.value['expires']:self.close('capture_deadline')

    def close(self,reason='capture_complete'):
        if self.value is None:return
        try:
            _restore(self.path,self.value,self.report,reason);self.value=None;self.active=False
        except Exception as error:
            self.report({'event':'stop_capture_restore_failed','stage':'capture_cleanup',
                'capture_id':self.value['capture_id'],'exception':exception_details(error),'result':'failure'})
