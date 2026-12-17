"""Read actual Windows output timing/color without requesting a display change."""
import ctypes as C
import struct
import sys
from collections import deque
from threading import Event, Lock, Thread
from time import monotonic

from .prime_diagnostics import exception_details
from .kodi_core_trace import CoreLogTrace


class _Luid(C.Structure):
    _fields_=[('low',C.c_uint32),('high',C.c_int32)]


class _Source(C.Structure):
    _fields_=[('adapter',_Luid),('id',C.c_uint32),('mode',C.c_uint32),('flags',C.c_uint32)]


class _Target(C.Structure):
    _fields_=[('adapter',_Luid),('id',C.c_uint32),('mode',C.c_uint32),
        ('technology',C.c_uint32),('rotation',C.c_uint32),('scaling',C.c_uint32),
        ('numerator',C.c_uint32),('denominator',C.c_uint32),('scan',C.c_uint32),
        ('available',C.c_int32),('flags',C.c_uint32)]


class _Path(C.Structure):
    _fields_=[('source',_Source),('target',_Target),('flags',C.c_uint32)]


class _Color(C.Structure):
    _fields_=[('type',C.c_uint32),('size',C.c_uint32),('adapter',_Luid),
        ('id',C.c_uint32),('flags',C.c_uint32),('encoding',C.c_uint32),('bits',C.c_uint32)]


class WindowsDisplay:
    def __init__(self):
        self.api=C.WinDLL('user32',use_last_error=True)
        self.clock=C.WinDLL('kernel32',use_last_error=True).GetTickCount64
        self.clock.restype=C.c_uint64
        self.api.GetDisplayConfigBufferSizes.argtypes=[C.c_uint32,C.POINTER(C.c_uint32),C.POINTER(C.c_uint32)]
        self.api.GetDisplayConfigBufferSizes.restype=C.c_int32
        self.api.QueryDisplayConfig.argtypes=[C.c_uint32,C.POINTER(C.c_uint32),C.c_void_p,
            C.POINTER(C.c_uint32),C.c_void_p,C.c_void_p]
        self.api.QueryDisplayConfig.restype=C.c_int32
        self.api.DisplayConfigGetDeviceInfo.argtypes=[C.c_void_p]
        self.api.DisplayConfigGetDeviceInfo.restype=C.c_int32

    def snapshot(self):
        for _ in range(2):
            paths,modes=C.c_uint32(),C.c_uint32()
            status=self.api.GetDisplayConfigBufferSizes(2,C.byref(paths),C.byref(modes))
            if status:return {'win32_status':status,'stage':'buffer_sizes'}
            if not 0<paths.value<=64 or modes.value>256:
                return {'win32_status':13,'stage':'display_count'}
            path_data=(_Path*paths.value)();mode_data=C.create_string_buffer(max(1,modes.value)*64)
            status=self.api.QueryDisplayConfig(2,C.byref(paths),path_data,C.byref(modes),mode_data,None)
            if status==122:continue  # topology changed between size/read
            if status:return {'win32_status':status,'stage':'query_paths'}
            outputs=[]
            for path in path_data[:paths.value]:
                target=path.target
                item={'output_ordinal':len(outputs),'technology':target.technology,
                    'refresh_numerator':target.numerator,'refresh_denominator':target.denominator,
                    'scan_order':target.scan,'rotation':target.rotation,'scaling':target.scaling,
                    'available':bool(target.available)}
                for index,kind in ((path.source.mode,1),(target.mode,2)):
                    if index>=modes.value:continue
                    data=mode_data.raw[index*64:(index+1)*64]
                    if struct.unpack_from('<I',data)[0]!=kind:continue
                    if kind==1:
                        item['desktop_width'],item['desktop_height']=struct.unpack_from('<II',data,16)
                    else:
                        item['pixel_clock_hz']=struct.unpack_from('<Q',data,16)[0]
                        item['signal_width'],item['signal_height']=struct.unpack_from('<II',data,40)
                        item['signal_refresh_numerator'],item['signal_refresh_denominator']=struct.unpack_from('<II',data,32)
                color=_Color(9,C.sizeof(_Color),target.adapter,target.id,0,0,0)
                rc=self.api.DisplayConfigGetDeviceInfo(C.byref(color))
                item['color_query_status']=rc
                if not rc:item.update(advanced_color_supported=bool(color.flags&1),
                    advanced_color_enabled=bool(color.flags&2),color_encoding=color.encoding,
                    bits_per_channel=color.bits)
                outputs.append(item)
            # Never include adapter IDs, device names, serials or monitor paths.
            return {'win32_status':0,'outputs':outputs}
        return {'win32_status':122,'stage':'topology_changed_during_read'}


class DisplayTrace:
    """Bounded background sampling continues across native Stop and cleanup."""
    def __init__(self,report,profile=None):
        self.report=report;self.started=monotonic();self.lock=Lock();self.ready=Event()
        self.phase='before_player_open';self.deadline=None;self.last=None;self.samples=0;self.changes=0
        self.thread=None;self.profile=profile
        if sys.platform=='win32':
            try:
                self.thread=Thread(target=self._run,name='SmoothPrimeDisplayTrace',daemon=True)
                self.thread.start()
                # Bound preparation cost even if a driver stalls a read-only query.
                self.ready.wait(.15)
            except Exception as error:
                self.thread=None
                report({'event':'windows_display_trace_failed','stage':'display_trace_start',
                    'exception':exception_details(error),'result':'failure'})

    def mark(self,phase):
        with self.lock:self.phase=phase

    def terminal(self,reason):
        with self.lock:
            self.phase='native_terminal_'+reason
            self.deadline=monotonic()+8

    def close(self):
        if self.thread is None:return
        with self.lock:
            self.phase='after_cleanup'
            if self.deadline is None:self.deadline=monotonic()+8

    def _run(self):
        previous_phase=None
        core=None;capture=None;messages=None;composition=None;history=deque(maxlen=16)
        composition_events=0;composition_status=None;last_composition_emit=0;tail_started=False
        try:
            core=CoreLogTrace(self.report)
            api=WindowsDisplay()
            if self.profile is not None:
                from .stop_capture import StopCapture
                capture=StopCapture(self.profile,self.report)
            try:
                from .windows_stop_trace import DisplayMessages
                messages=DisplayMessages(self.report,api.clock)
                self.report({'event':'windows_output_messages_started','stage':'before_player_open',
                    'read_only':True,'result':'success'})
            except Exception as error:
                self.report({'event':'windows_output_messages_failed','stage':'before_player_open',
                    'exception':exception_details(error),'result':'unavailable'})
            try:
                from .windows_stop_trace import CompositionTiming
                composition=CompositionTiming()
            except Exception as error:
                self.report({'event':'windows_composition_trace_failed','stage':'before_player_open',
                    'exception':exception_details(error),'result':'unavailable'})
            while True:
                with self.lock:phase,deadline=self.phase,self.deadline
                read_started=monotonic();state=api.snapshot();self.samples+=1
                core.poll(phase)
                if capture is not None:capture.update()
                if messages is not None:messages.poll(phase)
                if composition is not None:
                    try:
                        timing=composition.sample();tick=api.clock()
                        observation={'event':'windows_composition_snapshot','stage':phase,'state':timing,
                            'windows_tick_ms':tick,'elapsed_ms':round((monotonic()-self.started)*1000),
                            'read_only':True,'result':'observed' if timing['hresult']=='0x00000000' else 'unavailable'}
                        if deadline is not None and not tail_started:
                            tail_started=True
                            for prior in history:self.report(dict(prior,pre_stop_history=True))
                            history.clear()
                        abnormal=timing.get('counter_reset') or timing.get('vblank_age_ms',0)>250
                        emit=(phase!=previous_phase or timing['hresult']!=composition_status
                            or deadline is not None and tick-last_composition_emit>=100
                            or abnormal and composition_events<96 and tick-last_composition_emit>=1000)
                        if emit:
                            self.report(observation);last_composition_emit=tick;composition_events+=1
                        elif deadline is None:history.append(observation)
                        composition_status=timing['hresult']
                    except Exception as error:
                        composition=None
                        self.report({'event':'windows_composition_trace_failed','stage':phase,
                            'exception':exception_details(error),'result':'failure'})
                changed=self.last is not None and self.last!=state
                if changed:self.changes+=1
                if self.last is None or changed or phase!=previous_phase:
                    self.report({'event':'windows_display_snapshot','stage':phase,
                        'sample':self.samples,'changed':changed,'state':state,
                        'elapsed_ms':round((monotonic()-self.started)*1000),
                        'query_elapsed_ms':round((monotonic()-read_started)*1000),
                        'windows_tick_ms':api.clock(),
                        'read_only':True,'result':'observed' if state.get('win32_status')==0 else 'unavailable'})
                self.last=state;previous_phase=phase;self.ready.set()
                if deadline is not None and monotonic()>=deadline:break
                # Stop and startup need short samples; steady playback needs less.
                Event().wait(.05 if deadline is not None or self.samples<20 else .25)
            self.report({'event':'windows_display_trace_finished','stage':'display_trace_terminal',
                'samples':self.samples,'state_changes':self.changes,
                'elapsed_ms':round((monotonic()-self.started)*1000),'result':'success'})
        except Exception as error:
            self.ready.set()
            self.report({'event':'windows_display_trace_failed','stage':'display_trace',
                'exception':exception_details(error),'result':'failure'})
        finally:
            if core is not None:
                try:core.close('after_cleanup')
                except Exception as error:
                    self.report({'event':'kodi_core_trace_failed','stage':'core_trace_terminal',
                        'exception':exception_details(error),'result':'failure'})
            if messages is not None:
                try:messages.close()
                except Exception as error:
                    self.report({'event':'windows_output_messages_failed','stage':'display_trace_terminal',
                        'exception':exception_details(error),'result':'failure'})
            if capture is not None:capture.close()
