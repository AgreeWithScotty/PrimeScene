"""Observe Stop transitions and recover preference leases from older installers."""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from time import time

import xbmc
import xbmcgui
from .prime_diagnostics import exception_details
from .windows_display import DisplayTrace

SETTING='videoplayer.adjustrefreshrate'
JOURNAL='display-continuity-lease.json'

def _rpc(method,params):
    response=json.loads(xbmc.executeJSONRPC(json.dumps({'jsonrpc':'2.0','id':1,'method':method,'params':params})))
    if 'error' in response:raise RuntimeError('Display setting operation failed: %s'%response['error'].get('code'))
    return response.get('result')

def _get():return (_rpc('Settings.GetSettingValue',{'setting':SETTING}) or {}).get('value')

def _set(value):
    if _rpc('Settings.SetSettingValue',{'setting':SETTING,'value':value}) is not True or _get()!=value:
        raise RuntimeError('Display setting did not persist')

@contextmanager
def _lock(profile):
    import ctypes as C
    kernel=C.WinDLL('kernel32',use_last_error=True)
    kernel.CreateMutexW.argtypes=[C.c_void_p,C.c_int,C.c_wchar_p];kernel.CreateMutexW.restype=C.c_void_p
    kernel.WaitForSingleObject.argtypes=[C.c_void_p,C.c_uint32]
    kernel.ReleaseMutex.argtypes=[C.c_void_p];kernel.CloseHandle.argtypes=[C.c_void_p]
    name='Local\\SmoothPrimeDisplayPolicy_'+sha256(str(Path(profile).resolve()).casefold().encode()).hexdigest()[:24]
    handle=kernel.CreateMutexW(None,False,name)
    if not handle:raise C.WinError(C.get_last_error())
    owned=False
    try:
        status=kernel.WaitForSingleObject(handle,250)
        if status not in (0,0x80):raise RuntimeError('Display policy lease is busy')
        owned=True;yield
    finally:
        if owned:kernel.ReleaseMutex(handle)
        kernel.CloseHandle(handle)

def _read(path):
    if path.stat().st_size>4096:raise ValueError('Display lease journal exceeds its limit')
    value=json.loads(path.read_text(encoding='utf-8'))
    policy_valid=(value.get('schema')==1 and value.get('previous')==2 and value.get('temporary')==3
        or value.get('schema')==2 and value.get('previous') in (1,2,3) and value.get('temporary')==0)
    if not policy_valid or not re.fullmatch('[a-f0-9]{16}',str(value.get('owner') or '')):
        raise ValueError('Invalid display lease journal')
    return value

def _restore(path,value,report,reason):
    if not path.exists() or _read(path)['owner']!=value['owner']:return False
    current=_get();restored=False
    if current==value['temporary']:_set(value['previous']);restored=True
    path.unlink()
    report({'event':'display_continuity_restored','stage':'display_mode_cleanup','reason':reason,
        'previous_policy':value['previous'],'observed_policy':current,'restored':restored,
        'user_change_preserved':current!=value['temporary'],'result':'success'})
    return True

def recover(profile,report):
    """Restore after interrupted cleanup, once native video/fullscreen has ended."""
    if sys.platform!='win32':return False
    path=Path(profile)/JOURNAL
    if not path.exists():return False
    try:
        if xbmc.Player().isPlayingVideo() or xbmcgui.getCurrentWindowId()==12005:return False
        with _lock(profile):
            if not path.exists():return False
            value=_read(path)
            # An idle observer must not race a live playback thread's cleanup.
            if (value.get('process')==os.getpid() and not value.get('recoverable')
                    and 0<=time()-value.get('heartbeat',value.get('created',0))<5):return False
            return _restore(path,value,report,'interrupted_session_recovery')
    except Exception as error:
        report({'event':'display_continuity_recovery_failed','stage':'display_mode_cleanup',
            'exception':exception_details(error),'result':'failure'})
        return False

class DisplayContinuity:
    """Observe both Kodi window modes and recover an old preference lease."""
    def __init__(self,g,report):
        self.trace=DisplayTrace(report,g.DATA_PATH);self.playing_reported=False
        if sys.platform!='win32':return
        recover(g.DATA_PATH,report)
        report({'event':'display_continuity_observation_selected','stage':'before_player_open',
            'refresh_policy_override':False,'native_cadence_preserved':True,
            'reason':'real_74_Stop_flash_persisted_with_fixed_output_timing','result':'success'})

    def update(self,playing=False):
        if playing and not self.playing_reported:
            self.playing_reported=True;self.trace.mark('steady_playback')

    def terminal(self,reason):self.trace.terminal(reason)

    def close(self):self.trace.close()
