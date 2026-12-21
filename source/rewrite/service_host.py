"""Native playback observer and account invalidation boundary."""
from secrets import token_hex
import xbmc
import xbmcgui
from .app_runtime import AppRuntime
from .account_state import account_epoch,clear_runtime,refresh_service_session
from .prime_diagnostics import DiagnosticLog,exception_details

class AccountMonitor(xbmc.Monitor):
    def __init__(self,g):
        super().__init__();self.g=g;self._prime_scene_epoch=account_epoch(g.DATA_PATH)
    def onNotification(self,sender,method,data):
        if sender==self.g.addon.getAddonInfo('id') and method.rsplit('.',1)[-1] in ('account_invalidated','account_verified'):
            refresh_service_session(self.g,self)
            from .genre_preload import start
            start(self.g,self)

def run():
    from .profile_bootstrap import prepare_profile
    prepare_profile()
    g=AppRuntime();monitor=AccountMonitor(g);registry=xbmcgui.Window(10000)
    monitor._genre_registry=registry
    token=token_hex(8);property_name='smoothprime.observer_service'
    if registry.getProperty(property_name):return
    registry.setProperty(property_name,token)
    report=DiagnosticLog(g.DATA_PATH,g.addon.getAddonInfo('version'),operation='service')
    try:
        from .genre_preload import start
        start(g,monitor)
        from .display_continuity import recover as recover_display_policy
        recover_display_policy(g.DATA_PATH,report)
        from .stop_capture import recover as recover_stop_capture
        recover_stop_capture(g.DATA_PATH,report)
        from .native_seek_policy import recover as recover_native_seek_policy
        recover_native_seek_policy(g.DATA_PATH,report)
        from .chrome_cdm_bridge import recover as recover_cdm_path
        try:recover_cdm_path(g,report)
        except Exception as error:
            report({'event':'native_cdm_recovery_incomplete','stage':'startup',
                'exception':exception_details(error),'result':'failure'})
        refresh_service_session(g,monitor)
        report({'event':'service_started','stage':'observer','result':'success'})
        from .aurora import watch_playback
        watch_playback(g.DATA_PATH)
    except Exception as error:
        report({'event':'service_failed','stage':'observer','exception':exception_details(error),'result':'failure'})
    finally:
        preload=getattr(monitor,'_genre_preload',None)
        if preload is not None:preload.stop.set()
        if registry.getProperty(property_name)==token:registry.clearProperty(property_name)
        clear_runtime(g)
        report({'event':'service_stopped','stage':'observer','result':'success'})
