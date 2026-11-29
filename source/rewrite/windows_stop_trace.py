"""Read-only Windows compositor timing and display/device broadcast evidence."""
import ctypes as C
from ctypes import wintypes as W
from secrets import token_hex


class _Ratio(C.Structure):
    _pack_=1
    _fields_=[('numerator',C.c_uint32),('denominator',C.c_uint32)]


class _Timing(C.Structure):
    # dwmapi.h includes pshpack1.h, including on Windows x64.
    _pack_=1
    _fields_=[('cbSize',C.c_uint32),('rateRefresh',_Ratio),('qpcRefreshPeriod',C.c_uint64),
        ('rateCompose',_Ratio),('qpcVBlank',C.c_uint64),('cRefresh',C.c_uint64),
        ('cDXRefresh',C.c_uint32),('qpcCompose',C.c_uint64),('cFrame',C.c_uint64),
        ('cDXPresent',C.c_uint32),('cRefreshFrame',C.c_uint64),('cFrameSubmitted',C.c_uint64),
        ('cDXPresentSubmitted',C.c_uint32),('cFrameConfirmed',C.c_uint64),
        ('cDXPresentConfirmed',C.c_uint32),('cRefreshConfirmed',C.c_uint64),
        ('cDXRefreshConfirmed',C.c_uint32),('cFramesLate',C.c_uint64),('cFramesOutstanding',C.c_uint32)] + [(name,C.c_uint64) for name in (
        'cFrameDisplayed','qpcFrameDisplayed','cRefreshFrameDisplayed','cFrameComplete','qpcFrameComplete',
        'cFramePending','qpcFramePending','cFramesDisplayed','cFramesComplete','cFramesPending',
        'cFramesAvailable','cFramesDropped','cFramesMissed','cRefreshNextDisplayed',
        'cRefreshNextPresented','cRefreshesDisplayed','cRefreshesPresented','cRefreshStarted',
        'cPixelsReceived','cPixelsDrawn','cBuffersEmpty')]


class CompositionTiming:
    def __init__(self):
        self.api=C.WinDLL('dwmapi');self.kernel=C.WinDLL('kernel32')
        self.api.DwmGetCompositionTimingInfo.argtypes=[C.c_void_p,C.POINTER(_Timing)]
        self.api.DwmGetCompositionTimingInfo.restype=C.c_int32
        self.kernel.QueryPerformanceFrequency.argtypes=[C.POINTER(C.c_int64)]
        self.kernel.QueryPerformanceCounter.argtypes=[C.POINTER(C.c_int64)]
        frequency=C.c_int64()
        if not self.kernel.QueryPerformanceFrequency(C.byref(frequency)):raise C.WinError()
        self.frequency=frequency.value;self.last=None

    def sample(self):
        value=_Timing();value.cbSize=C.sizeof(value)
        status=self.api.DwmGetCompositionTimingInfo(None,C.byref(value))
        result={'hresult':'0x%08X'%(status & 0xffffffff)}
        if status:return result
        now=C.c_int64()
        if not self.kernel.QueryPerformanceCounter(C.byref(now)):raise C.WinError()
        result.update(refresh_hz=round(value.rateRefresh.numerator/max(1,value.rateRefresh.denominator),4),
            composition_hz=round(value.rateCompose.numerator/max(1,value.rateCompose.denominator),4),
            vblank_age_ms=round((now.value-value.qpcVBlank)*1000/self.frequency,2),
            compose_age_ms=round((now.value-value.qpcCompose)*1000/self.frequency,2))
        # Only desktop-wide counters are valid with the required NULL HWND.
        current=(now.value,value.cRefresh,value.cFrame,value.cFramesLate)
        result['outstanding_frames']=value.cFramesOutstanding
        if self.last is not None:
            result.update(interval_ms=round((current[0]-self.last[0])*1000/self.frequency,2),
                refresh_delta=current[1]-self.last[1],frame_delta=current[2]-self.last[2],
                late_frame_delta=current[3]-self.last[3],
                counter_reset=any(current[i]<self.last[i] for i in range(1,4)))
        self.last=current
        return result


_WNDPROC=C.WINFUNCTYPE(C.c_ssize_t,W.HWND,W.UINT,W.WPARAM,W.LPARAM)


class _WindowClass(C.Structure):
    _fields_=[('style',W.UINT),('procedure',_WNDPROC),('class_extra',C.c_int),('window_extra',C.c_int),
        ('instance',W.HINSTANCE),('icon',W.HICON),('cursor',W.HANDLE),('background',W.HBRUSH),
        ('menu',W.LPCWSTR),('name',W.LPCWSTR)]


class DisplayMessages:
    """An invisible top-level listener; message-only windows miss broadcasts."""
    def __init__(self,report,clock):
        self.report=report;self.clock=clock;self.phase='before_player_open'
        self.messages=0;self.suppressed=0;self.message_tick=0
        self.api=C.WinDLL('user32',use_last_error=True);self.kernel=C.WinDLL('kernel32',use_last_error=True)
        self.api.DefWindowProcW.argtypes=[W.HWND,W.UINT,W.WPARAM,W.LPARAM]
        self.api.DefWindowProcW.restype=C.c_ssize_t
        self.api.RegisterClassW.argtypes=[C.POINTER(_WindowClass)];self.api.RegisterClassW.restype=W.ATOM
        self.api.CreateWindowExW.argtypes=[W.DWORD,W.LPCWSTR,W.LPCWSTR,W.DWORD,C.c_int,C.c_int,
            C.c_int,C.c_int,W.HWND,W.HMENU,W.HINSTANCE,C.c_void_p]
        self.api.CreateWindowExW.restype=W.HWND
        self.api.DestroyWindow.argtypes=[W.HWND]
        self.api.UnregisterClassW.argtypes=[W.LPCWSTR,W.HINSTANCE]
        self.api.PeekMessageW.argtypes=[C.POINTER(W.MSG),W.HWND,W.UINT,W.UINT,W.UINT]
        self.api.TranslateMessage.argtypes=[C.POINTER(W.MSG)]
        self.api.DispatchMessageW.argtypes=[C.POINTER(W.MSG)];self.api.DispatchMessageW.restype=C.c_ssize_t
        self.kernel.GetModuleHandleW.argtypes=[W.LPCWSTR];self.kernel.GetModuleHandleW.restype=W.HMODULE
        self.instance=self.kernel.GetModuleHandleW(None);self.name='SmoothPrimeTrace_'+token_hex(8)
        self.callback=_WNDPROC(self._procedure)
        window_class=_WindowClass();window_class.procedure=self.callback
        window_class.instance=self.instance;window_class.name=self.name
        if not self.api.RegisterClassW(C.byref(window_class)):raise C.WinError(C.get_last_error())
        self.window=self.api.CreateWindowExW(0,self.name,'',0,0,0,0,0,None,None,self.instance,None)
        if not self.window:
            code=C.get_last_error();self.api.UnregisterClassW(self.name,self.instance);raise C.WinError(code)

    def _procedure(self,window,message,wparam,lparam):
        labels={0x7e:'display_change',0x219:'device_change',0x31e:'composition_change',0x218:'power_change'}
        if message in labels:
            self.messages+=1
            if self.messages<=128:
                event={'event':'windows_output_message','stage':self.phase,'message':labels[message],
                    'message_tick32_ms':self.message_tick,'windows_tick_ms':self.clock(),'result':'observed'}
                if message==0x7e:event.update(bits_per_pixel=int(wparam),width=lparam & 0xffff,height=(lparam>>16) & 0xffff)
                elif message in (0x219,0x218):event['numeric_event']=int(wparam)
                self.report(event)
            else:self.suppressed+=1
        return self.api.DefWindowProcW(window,message,wparam,lparam)

    def poll(self,phase):
        self.phase=phase;message=W.MSG()
        while self.api.PeekMessageW(C.byref(message),None,0,0,1):
            self.message_tick=message.time
            self.api.TranslateMessage(C.byref(message));self.api.DispatchMessageW(C.byref(message))

    def close(self):
        self.api.DestroyWindow(self.window);self.api.UnregisterClassW(self.name,self.instance)
        self.report({'event':'windows_output_messages_finished','stage':'display_trace_terminal',
            'messages':self.messages,'suppressed_records':self.suppressed,'read_only':True,'result':'success'})
