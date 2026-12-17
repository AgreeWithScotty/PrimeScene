"""Capture structural Kodi video/audio lifecycle evidence, never raw log text."""
from collections import Counter
from pathlib import Path
import re

from .prime_diagnostics import exception_details

_COMPONENTS=tuple(sorted(('CWinSystemWin32','CGraphicContext','DeviceResources','CRenderSystemDX',
    'CRendererBase','CWinRenderer','CActiveAESink','CActiveAE','ActiveAE::','CAESinkWASAPI','AESinkWASAPI',
    'CAESinkDirectSound','CAESinkXAudio','CVideoPlayer','CDVDVideoCodec','CVideoPlayerVideo','CVideoPlayerAudio'),
    key=len,reverse=True))
_RULES=(
    ('display_lost',r'notify display lost|OnDisplayLost|OnLostDisplay'),
    ('display_reset',r'notify display reset|OnDisplayReset|OnResetDisplay|ResolutionChanged'),
    ('display_mode_request',r'SetFullScreen|SetVideoResolution|SetDisplayConfig|ChangeDisplaySettings'),
    ('hdr_transition',r'ToggleHDR|Restoring (?:HDR|SDR)|Switching to (?:HDR|SDR)|Storing Windows HDR'),
    ('swapchain_transition',r'swap.?chain|ResizeBuffers|CreateBackBuffer|ReleaseBackBuffer'),
    ('graphics_device_failure',r'device (?:removed|reset|lost)|DXGI_ERROR|D3DERR'),
    ('audio_device_close',r'Deinitialize|Dispose|Suspend|CloseSink|CloseDevice'),
    ('audio_device_open',r'Initialize|OpenSink|OpenDevice|Resume'),
    ('audio_format',r'Sample (?:Rate|Format)|Channel Count|Bits Per Sample|Valid Bits/Samp|Frame Size'),
    ('audio_reconfigure',r'Configure|Reconfigure|silence|sample.?rate|format change|Discontinuity'),
    ('player_teardown',r'CloseFile|OnExit|Process.*exit|Destroy|Flush|StopThread'),
)


def structural_event(line):
    component=next((name for name in _COMPONENTS if name in line),None)
    if component is None:return None
    transition=next((name for name,pattern in _RULES if re.search(pattern,line,re.I)),None)
    if transition is None:return None
    if transition.startswith('audio_') and not component.startswith(('CActiveAE','ActiveAE::','CAESink','AESink')):return None
    event={'component':component,'transition':transition}
    stamp=re.match(r'(\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d(?:\.\d+)?)',line)
    if stamp:event['core_time']=stamp.group(1)
    level=re.search(r'\b(DEBUG|INFO|WARNING|ERROR|FATAL)\b',line)
    if level:event['core_level']=level.group(1)
    dimensions=re.findall(r'\b(\d{2,5})\s*x\s*(\d{2,5})\b',line)
    if dimensions:event['dimensions']=[[int(x),int(y)] for x,y in dimensions[:3]]
    rates=re.findall(r'\b(?:sample.?rate|m_sampleRate)\s*(?:[:=]|is)?\s*(\d{4,6})\b',line,re.I)
    if rates:event['sample_rates']=[int(value) for value in rates[:3]]
    codes=re.findall(r'\b0x([a-fA-F0-9]{8})\b',line)
    if codes:event['numeric_codes']=['0x'+value.upper() for value in codes[:3]]
    # Only fixed labels/strict numbers above leave this parser. Device friendly
    # names/GUIDs, filenames, URLs, session IDs and arbitrary log text never do.
    return event


class CoreEventParser:
    """Bind strict multiline format fields to the same Kodi audio-log thread."""
    def __init__(self):
        self.context={};self.index=0

    def parse(self,line):
        self.index+=1
        thread=re.search(r'\bT:(\d+)\b',line)
        key=thread.group(1) if thread else ''
        event=structural_event(line)
        if event is not None:
            if event['transition'].startswith('audio_'):
                self.context[key]=(event['component'],self.index,event.get('core_time'),event.get('core_level'))
            return event
        context=self.context.get(key)
        if not context or self.index-context[1]>16:return None
        # Ignore device names/layouts and arbitrary continuations. These are the
        # numeric/enum lines emitted by stock ActiveAESink and AESinkWASAPI.
        match=re.search(r'(Sample Rate|Sample Format|Bits Per Sample|Valid Bits/Samp|Channel Count|Frames|Frame Size)\s*:\s*(.*?)\s*$',line,re.I)
        if match is None:return None
        label,value=match.groups();label=label.lower()
        names={'sample rate':'sample_rate','sample format':'sample_format','bits per sample':'bits_per_sample',
            'valid bits/samp':'valid_bits','channel count':'channels','frames':'frames','frame size':'frame_size'}
        if label=='sample format':
            if not re.fullmatch(r'AE_FMT_[A-Z0-9_]{1,40}',value):return None
        else:
            if not re.fullmatch(r'\d{1,7}',value):return None
            value=int(value)
        event={'component':context[0],'transition':'audio_format','field':names[label],'value':value,
            'core_time':context[2],'core_level':context[3],'multiline_format':True}
        stamp=re.match(r'(\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d(?:\.\d+)?)',line)
        if stamp:event['core_time']=stamp.group(1)
        return event


class CoreLogTrace:
    def __init__(self,report):
        self.report=report;self.path=None;self.offset=0;self.pending=b''
        self.bytes=0;self.lines=0;self.counts=Counter();self.emitted=0;self.suppressed=0;self.failed=False
        self.parser=CoreEventParser();self.format_fields=Counter();self.phase_emitted=Counter()
        try:
            import xbmcvfs
            self.path=Path(xbmcvfs.translatePath('special://logpath/'))/'kodi.log'
            self.offset=self.path.stat().st_size
            report({'event':'kodi_core_trace_started','stage':'before_player_open',
                'source':'kodi.log','existing_log_bytes_skipped':self.offset,
                'raw_log_exported':False,'result':'success'})
        except Exception as error:
            self.path=None
            report({'event':'kodi_core_trace_failed','stage':'core_trace_start',
                'exception':exception_details(error),'result':'unavailable'})

    def poll(self,phase):
        if self.path is None or self.failed:return
        try:
            size=self.path.stat().st_size
            if size<self.offset:
                self.offset=0;self.pending=b''
                self.report({'event':'kodi_core_log_rotated','stage':phase,'result':'observed'})
            with self.path.open('rb') as source:
                source.seek(self.offset);data=source.read(262144);self.offset=source.tell()
            self.bytes+=len(data)
            if not data:return
            parts=(self.pending+data).split(b'\n');self.pending=parts.pop()
            if len(self.pending)>16384:
                self.pending=b'';self.suppressed+=1
            for raw in parts:
                self.lines+=1
                event=self.parser.parse(raw.decode('utf-8',errors='replace'))
                if event is None:continue
                self.counts[event['transition']]+=1
                if event.get('field'):self.format_fields[event['field']]+=1
                limit=384 if phase.startswith(('native_terminal','after_cleanup')) else 192
                if self.phase_emitted[phase]>=limit:self.suppressed+=1;continue
                self.phase_emitted[phase]+=1
                self.emitted+=1
                self.report(dict(event,event='kodi_core_transition',stage=phase,result='observed'))
        except Exception as error:
            self.failed=True
            self.report({'event':'kodi_core_trace_failed','stage':phase,
                'exception':exception_details(error),'result':'failure'})

    def close(self,phase):
        if self.path is None:return
        self.poll(phase)
        self.report({'event':'kodi_core_trace_finished','stage':'core_trace_terminal',
            'bytes_read':self.bytes,'lines_checked':self.lines,'transitions':dict(self.counts),
            'suppressed_records':self.suppressed,'unread_bytes':max(0,self.path.stat().st_size-self.offset),
            'audio_format_fields':dict(self.format_fields),
            'records_by_phase':dict(self.phase_emitted),
            'actual_audio_format_observed':all(self.format_fields[key] for key in ('sample_rate','sample_format','channels')),
            'result':'failure' if self.failed else 'success'})
