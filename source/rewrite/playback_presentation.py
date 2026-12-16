"""Bounded acknowledgement for the catalog-to-native-video window handoff."""


class FullscreenHandoff:
    def __init__(self,source_window,report):
        self.source_window=source_window;self.report=report
        self.started=None;self.next_attempt=0;self.attempts=0;self.done=False
        self.waiting_dialog=None;self.last_window=None;self.last_dialog=None

    def _record(self,event,now,result,**details):
        if self.report:self.report(dict(event=event,stage='fullscreen_handoff',
            revision='verified-av-window-handoff-v3',source_window_id=self.source_window,
            current_window_id=self.last_window,active_dialog_id=self.last_dialog,
            activation_attempts=self.attempts,
            elapsed_ms=round((now-self.started)*1000) if self.started is not None else 0,
            result=result,**details))

    def update(self,now,owned,av_ready,window,dialog):
        """Return True only while this ready video still needs activation."""
        if self.done or not av_ready or not owned:return False
        if self.started is None:self.started=now
        self.last_window=window;self.last_dialog=dialog
        if window==12005:
            self.done=True
            self._record('playback_fullscreen_acknowledged',now,'success',
                acknowledgement='native_video_window_active')
            return False
        if window!=self.source_window:
            self.cancel(now,'user_or_window_changed')
            return False
        if now-self.started>=5:
            self.done=True
            self._record('playback_fullscreen_failed',now,'failure',reason='activation_not_acknowledged')
            return False
        # Kodi's context/replay dialog can still be closing when AV starts.
        # Leave native dialogs intact and retry after the modal has closed.
        if dialog not in (0,9999):
            if self.waiting_dialog!=dialog:
                self.waiting_dialog=dialog
                self._record('playback_fullscreen_waiting',now,'pending',reason='native_modal_dialog')
            return False
        self.waiting_dialog=None
        if now<self.next_attempt:return False
        self.attempts+=1;self.next_attempt=now+.5
        self._record('playback_fullscreen_requested',now,'started',
            trigger='owned_video_AV_ready',retry=self.attempts>1)
        return True

    def dispatch_failed(self,now,exception):
        self._record('playback_fullscreen_dispatch_failed',now,'failure',exception=exception)

    def cancel(self,now,reason):
        if self.done:return
        self.done=True
        self._record('playback_fullscreen_cancelled',now,'cancelled',reason=reason)
