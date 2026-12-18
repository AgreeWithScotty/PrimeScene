"""Bound background work on positively identified Raspberry Pi 3 devices."""
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import platform
import re
import sys


@dataclass(frozen=True)
class ResourceBudget:
    model: str = ''
    architecture: str = ''
    memory_mib: int = None
    constrained: bool = False
    detection: str = 'not_linux'

    def workers(self,normal):return 1 if self.constrained else normal
    def describe(self):
        return {'device_family':'raspberry_pi_3' if self.constrained else 'default',
            'device_model':self.model or None,'architecture':self.architecture,
            'physical_memory_mib':self.memory_mib,'background_work_bounded':self.constrained,
            'detection':self.detection,'quality_cap_applied':False}


def classify(model,architecture='',memory_mib=None,detection='fixture'):
    model=str(model or '').replace('\x00','').strip()[:160]
    limited=bool(re.match(r'^Raspberry Pi 3(?:\s|$)',model,re.I))
    return ResourceBudget(model,architecture,memory_mib,limited,detection)


@lru_cache(maxsize=1)
def resource_budget():
    architecture=platform.machine()
    if not sys.platform.startswith('linux'):return ResourceBudget(architecture=architecture)
    model='';detection='linux_model_unavailable';memory=None
    for name in ('/proc/device-tree/model','/sys/firmware/devicetree/base/model'):
        try:
            with Path(name).open('rb') as source:model=source.read(512).decode('utf-8',errors='replace')
            if model:detection='native_device_tree';break
        except OSError:continue
    try:
        with Path('/proc/meminfo').open(encoding='ascii',errors='replace') as source:info=source.read(16384)
        match=re.search(r'^MemTotal:\s+(\d+)\s+kB\s*$',info,re.M)
        if match:memory=int(match.group(1))//1024
    except OSError:pass
    return classify(model,architecture,memory,detection)
