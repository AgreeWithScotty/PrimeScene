"""Scope stock Kodi's cumulative remote skip settings to one Prime session."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
from secrets import token_hex
import sqlite3
from time import monotonic

import xbmc

from .prime_diagnostics import exception_details

REVISION = 'native-cumulative-15s-250ms-v1'
JOURNAL = 'native-seek-lease.json'
LOCK = 'native-seek-lock.db'
STEPS = 'videoplayer.seeksteps'
DELAY = 'videoplayer.seekdelay'
# Kodi selects the Nth entry for N quick presses. Equal increments avoid its
# default accelerating 10/30/60-second sequence. Pending presses are combined
# by Kodi before demuxing, instead of each reading the not-yet-updated clock.
MULTIPLES = 240
TEMPORARY = {STEPS: [15 * n for n in range(-MULTIPLES, MULTIPLES + 1) if n], DELAY: 250}


def _rpc(method, params):
    value = json.loads(xbmc.executeJSONRPC(json.dumps(
        {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params})))
    if 'error' in value:
        raise RuntimeError('Native seek setting RPC failed: %s' % value['error'].get('code'))
    return value.get('result')


def _get(name):
    result = _rpc('Settings.GetSettingValue', {'setting': name})
    if not isinstance(result, dict) or 'value' not in result:
        raise ValueError('Native seek setting response is incomplete')
    return result['value']


def _set(name, value):
    if _rpc('Settings.SetSettingValue', {'setting': name, 'value': value}) is not True or _get(name) != value:
        raise RuntimeError('Native seek setting was not accepted')


@contextmanager
def _locked(profile):
    connection = sqlite3.connect(str(Path(profile) / LOCK), timeout=.25)
    try:
        connection.execute('BEGIN EXCLUSIVE')
        yield
    finally:
        connection.close()


def _valid_previous(value):
    if not isinstance(value, dict) or set(value) != {STEPS, DELAY}:
        return False
    steps, delay = value[STEPS], value[DELAY]
    return (isinstance(steps, list) and 2 <= len(steps) <= 4096
            and all(type(step) is int and -86400 <= step <= 86400 for step in steps)
            and type(delay) is int and 0 <= delay <= 3000)


def _read(path):
    if path.stat().st_size > 65536:
        raise ValueError('Native seek journal exceeds its limit')
    value = json.loads(path.read_text(encoding='utf-8'))
    owner = value.get('owner') if isinstance(value, dict) else None
    if (not isinstance(value, dict) or value.get('schema') != 1
            or not isinstance(owner, str) or len(owner) != 16
            or any(c not in '0123456789abcdef' for c in owner)
            or value.get('temporary') != TEMPORARY
            or not _valid_previous(value.get('previous'))):
        raise ValueError('Invalid native seek journal')
    return value


def _save(path, value):
    temporary = path.with_suffix('.tmp')
    with temporary.open('w', encoding='utf-8') as output:
        json.dump(value, output)
        output.flush()
        os.fsync(output.fileno())
    os.replace(str(temporary), str(path))


def _restore(path, value, report, reason):
    if not path.exists() or _read(path)['owner'] != value['owner']:
        return False
    changed, retained = [], []
    # Never replace an explicit preference change the user made while playing.
    for name in (DELAY, STEPS):
        current = _get(name)
        if current == value['temporary'][name]:
            _set(name, value['previous'][name])
            changed.append(name)
        else:
            retained.append(name)
    path.unlink()
    report({'event': 'native_seek_policy_restored', 'stage': 'native_seek_cleanup',
            'revision': REVISION, 'owner': value['owner'], 'reason': reason,
            'restored_settings': changed, 'user_changes_preserved': retained,
            'result': 'success'})
    return True


def recover(profile, report):
    path = Path(profile) / JOURNAL
    if not path.exists():
        return False
    try:
        if xbmc.Player().isPlaying():
            return False
        with _locked(profile):
            if not path.exists() or xbmc.Player().isPlaying():
                return False
            return _restore(path, _read(path), report, 'interrupted_session_recovery')
    except Exception as error:
        report({'event': 'native_seek_policy_recovery_failed', 'stage': 'native_seek_cleanup',
                'revision': REVISION, 'exception': exception_details(error), 'result': 'failure'})
        return False


class NativeSeekPolicy:
    def __init__(self, profile, report):
        self.profile, self.report = Path(profile), report
        self.path = self.profile / JOURNAL
        self.owner, self.value, self.attempted = token_hex(8), None, False

    def activate(self):
        if self.attempted:
            return self.value is not None
        self.attempted = True
        began = monotonic()
        try:
            self.profile.mkdir(parents=True, exist_ok=True)
            with _locked(self.profile):
                previous = {name: _get(name) for name in (STEPS, DELAY)}
                if not _valid_previous(previous):
                    raise ValueError('Unsupported native seek settings')
                if self.path.exists():
                    old = _read(self.path)
                    # Transfer a previous Prime lease without saving our own
                    # temporary values as the user's original preferences.
                    for name in (STEPS, DELAY):
                        if previous[name] == old['temporary'][name]:
                            previous[name] = old['previous'][name]
                value = {'schema': 1, 'owner': self.owner, 'previous': previous, 'temporary': TEMPORARY}
                _save(self.path, value)
                self.value = value
                try:
                    for name in (STEPS, DELAY):
                        _set(name, TEMPORARY[name])
                except Exception:
                    _restore(self.path, value, self.report, 'partial_activation_rollback')
                    self.value = None
                    raise
            self.report({'event': 'native_seek_policy_activated', 'stage': 'native_remote_input',
                         'revision': REVISION, 'owner': self.owner,
                         'step_seconds': 15, 'grouping_ms': 250, 'four_press_target_seconds': 60,
                         'previous_steps': previous[STEPS], 'previous_delay_ms': previous[DELAY],
                         'readback_verified': True, 'elapsed_ms': round((monotonic() - began) * 1000),
                         'result': 'success'})
            return True
        except Exception as error:
            self.report({'event': 'native_seek_policy_activation_failed', 'stage': 'native_remote_input',
                         'revision': REVISION, 'owner': self.owner,
                         'elapsed_ms': round((monotonic() - began) * 1000),
                         'exception': exception_details(error), 'result': 'failure'})
            return False

    def close(self):
        if self.value is None:
            return
        try:
            with _locked(self.profile):
                _restore(self.path, self.value, self.report, 'playback_finished')
            self.value = None
        except Exception as error:
            self.report({'event': 'native_seek_policy_restore_failed', 'stage': 'native_seek_cleanup',
                         'revision': REVISION, 'owner': self.owner,
                         'exception': exception_details(error), 'result': 'failure'})
