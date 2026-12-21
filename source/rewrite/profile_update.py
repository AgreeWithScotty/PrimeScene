"""Reset derived profile state once per release, preserving login and Chrome."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
from secrets import token_hex
import sqlite3
from threading import Thread
from time import monotonic
import xml.etree.ElementTree as ET

from .prime_diagnostics import DiagnosticLog,exception_details

ADDON_ID='plugin.video.primeinterface'
MARKER='profile-update.json'
LOCK='profile-update-lock.db'
TRASH='.profile-reset-trash-'
LOGIN_SETTINGS=('login_acc','data_source')
LOGIN_FILES={'config/accounts.lst','config/UserAgent','prime-video-session.cookies',
    'prime-video-session.headers.json','settings.xml'}
STATE_FILES={'account-state.db','account-state.db-journal','account-state.db-wal','account-state.db-shm',
    'signin-lock.db','signin-lock.db-journal','signin-lock.db-wal','signin-lock.db-shm',
    LOCK,LOCK+'-journal',LOCK+'-wal',LOCK+'-shm',MARKER}
STATE_FILES.update(('native-seek-lease.json','native-seek-lease.tmp',
    'native-seek-lock.db','native-seek-lock.db-journal'))


def profile_root(profile):
    root=Path(profile).resolve()
    if root.name!=ADDON_ID or root==root.parent:raise ValueError('Invalid Smooth Prime update profile')
    return root


def _link(path):
    return path.is_symlink() or bool(getattr(path.lstat(),'st_file_attributes',0) & 1024)


def _kept(relative):
    text=relative.as_posix().casefold()
    if text in {p.casefold() for p in LOGIN_FILES|STATE_FILES}:return True
    return bool(re.fullmatch(r'native/chrome-cdm/\d+(?:\.\d+){3}/runtime(?:/.*)?',text)
        or re.fullmatch(r'native/chrome-cdm/\d+(?:\.\d+){3}/runtime-verification\.json',text))


def _ancestor(relative):
    text=relative.as_posix().casefold()
    return text=='config' or text in ('native','native/chrome-cdm') or bool(
        re.fullmatch(r'native/chrome-cdm/\d+(?:\.\d+){3}',text))


def _remove_tree(path,root):
    # Inspect reparse points before resolving or recursing, including on Windows.
    if _link(path):
        if path.is_dir() and not path.is_symlink():os.rmdir(str(path))
        else:path.unlink()
        return
    resolved=path.resolve()
    if root not in resolved.parents:raise ValueError('Profile cleanup escaped its root')
    if path.is_dir():
        for child in path.iterdir():_remove_tree(child,root)
        path.rmdir()
    else:path.unlink()


def prune_profile(profile,report):
    """Detach unwanted trees with shallow renames; never copy credentials/runtime."""
    root=profile_root(profile);retired=root/(TRASH+token_hex(8));retired.mkdir()
    counts={'detached_entries':0,'retained_login_entries':0,'retained_runtime_trees':0,'failures':0}

    def visit(path):
        relative=path.relative_to(root)
        if path==retired:return
        if _kept(relative):
            if relative.name.casefold()=='runtime' and tuple(p.casefold() for p in relative.parts[:2])==('native','chrome-cdm'):
                counts['retained_runtime_trees']+=1
            elif relative.as_posix().casefold() in {p.casefold() for p in LOGIN_FILES}:counts['retained_login_entries']+=1
            return
        if _ancestor(relative) and path.is_dir():
            if _link(path):raise ValueError('Protected profile ancestor is a reparse point')
            for child in list(path.iterdir()):visit(child)
            return
        # Both absolute targets are checked before every directory move. A link
        # is renamed as a link; the retired-tree remover never follows it.
        if root not in path.absolute().parents:raise ValueError('Invalid profile detach source')
        if not _link(path) and root not in path.resolve().parents:raise ValueError('Unsafe profile detach source')
        target=retired/str(counts['detached_entries'])
        if target.resolve().parent!=retired.resolve():raise ValueError('Invalid profile detach destination')
        try:
            path.rename(target);counts['detached_entries']+=1
        except OSError as error:
            counts['failures']+=1
            report({'event':'profile_update_entry_failed','stage':'detach_derived_state',
                'entry_scope':'native_cache' if relative.parts[0]=='native' else 'configuration_cache' if relative.parts[0]=='config' else 'derived_profile_state',
                'exception':exception_details(error),'result':'failure'})

    for path in list(root.iterdir()):visit(path)
    return retired,counts


def finish_retired(profile,retired,report):
    root=profile_root(profile);started=monotonic()
    try:
        path=Path(retired)
        if path.parent.resolve()!=root or not re.fullmatch(re.escape(TRASH)+r'[a-f0-9]{16}',path.name):
            raise ValueError('Invalid retired profile directory')
        with _locked(root/LOCK,0):
            if path.exists() or path.is_symlink():_remove_tree(path,root)
        report({'event':'profile_update_retired_state_removed','stage':'background_cleanup',
            'elapsed_ms':round((monotonic()-started)*1000),'result':'success'})
    except sqlite3.OperationalError:
        report({'event':'profile_update_retired_cleanup_deferred','stage':'background_cleanup',
            'reason':'another_profile_cleanup_is_running','result':'deferred'})
    except Exception as error:
        report({'event':'profile_update_retired_cleanup_failed','stage':'background_cleanup',
            'elapsed_ms':round((monotonic()-started)*1000),'exception':exception_details(error),'result':'failure'})


def _schedule_retired(root,report):
    paths=[p for p in root.iterdir() if re.fullmatch(re.escape(TRASH)+r'[a-f0-9]{16}',p.name)]
    if not paths:return
    def run():
        for path in paths:finish_retired(root,path,report)
    Thread(target=run,name='SmoothPrimeProfileCleanup',daemon=True).start()


@contextmanager
def _locked(path,timeout):
    connection=sqlite3.connect(str(path),timeout=timeout)
    try:
        connection.execute('BEGIN EXCLUSIVE');yield
    finally:connection.close()


def _active_interface():
    import xbmcgui
    try:
        note=json.loads(xbmcgui.Window(10000).getProperty('smoothprime.interface') or '{}')
        identity=note.get('window_id');session=note.get('session')
        return bool(isinstance(identity,int) and 13000<=identity<14000 and session
            and xbmcgui.Window(identity).getProperty('InterfaceSession')==session)
    except (ValueError,RuntimeError,TypeError):return False


def _version(root,report=None):
    path=root/MARKER
    if not path.is_file():return None
    try:
        if path.stat().st_size>2048:raise ValueError('Profile update marker exceeds its limit')
        value=json.loads(path.read_text(encoding='utf-8'))
        version=value.get('version') if isinstance(value,dict) and value.get('schema')==1 else None
        if not isinstance(version,str) or not re.fullmatch(r'\d+\.\d+\.\d+',version):
            raise ValueError('Invalid saved profile release')
        return version
    except (OSError,ValueError) as error:
        if report:report({'event':'profile_update_marker_invalid','stage':'read_update_state',
            'exception':exception_details(error),'result':'ignored'})
        return None


def reset_settings(g,root,report):
    """Reset Kodi's live settings cache, retaining selected login/protocol only."""
    kept={key:g.addon.getSetting(key) for key in LOGIN_SETTINGS}
    defaults={}
    schema=Path(g.PLUGIN_PATH)/'resources/settings.xml'
    for setting in ET.parse(schema).getroot().iter('setting'):
        key=setting.get('id')
        if key and setting.get('type')!='action':defaults[key]=setting.findtext('default') or ''
    path=root/'settings.xml';existing=set()
    if path.is_file():
        try:
            if path.stat().st_size>1024*1024:raise ValueError('Settings file exceeds its limit')
            existing={s.get('id') for s in ET.parse(path).getroot().iter('setting') if s.get('id')}
        except (ET.ParseError,ValueError) as error:
            report({'event':'profile_update_settings_structure_invalid','stage':'reset_preferences',
                'exception':exception_details(error),'result':'observed'})
    changed=0
    for key in sorted((existing|set(defaults))-set(LOGIN_SETTINGS)):
        g.addon.setSetting(key,defaults.get(key,''));changed+=1
    for key,value in kept.items():
        if g.addon.getSetting(key)!=value:g.addon.setSetting(key,value)
        if g.addon.getSetting(key)!=value:raise RuntimeError('Saved login selection did not persist')
    report({'event':'profile_update_preferences_reset','stage':'reset_preferences',
        'settings_reset':changed,'login_selection_preserved':True,'result':'success'})


def reset_on_update(g):
    import xbmc
    root=profile_root(g.DATA_PATH);root.mkdir(parents=True,exist_ok=True)
    version=g.addon.getAddonInfo('version')
    if not re.fullmatch(r'\d+\.\d+\.\d+',version):raise ValueError('Invalid installed profile release')
    report=DiagnosticLog(root,version,operation='profile_update')
    started=monotonic();retired=None
    try:
        if _version(root,report)==version:
            _schedule_retired(root,report)
            return {'result':'current','version':version}
        if xbmc.Player().isPlaying() or _active_interface():
            report({'event':'profile_update_deferred','stage':'update_guard','reason':'active_player_or_interface','result':'deferred'})
            return {'result':'deferred','version':version}
        with _locked(root/LOCK,2),_locked(root/'signin-lock.db',0):
            if _version(root)==version:return {'result':'current','version':version}
            # Never discard a journal while it still owns a global Kodi setting.
            from .display_continuity import recover as recover_display,JOURNAL as display_journal
            from .stop_capture import recover as recover_logging,JOURNAL as logging_journal,_read as read_capture
            from .chrome_cdm_bridge import recover as recover_cdm,JOURNAL as cdm_journal
            recover_display(root,report);recover_logging(root,report);recover_cdm(g,report)
            journals=(display_journal,cdm_journal)
            capture_path=root/logging_journal
            capture_active=capture_path.exists() and read_capture(capture_path)['state']=='active'
            if capture_active or any((root/name).exists() for name in journals):
                report({'event':'profile_update_deferred','stage':'update_guard','reason':'preference_recovery_pending','result':'deferred'})
                return {'result':'deferred','version':version}
            previous=_version(root)
            retired,counts=prune_profile(root,report)
            report({'event':'profile_update_started','stage':'reset_derived_state',
                'previous_version':previous,'target_version':version,'keep_chrome':True,
                'keep_login':True,'result':'started'})
            reset_settings(g,root,report)
            if counts['failures']:raise RuntimeError('Some derived profile entries could not be detached')
            marker=root/MARKER;temporary=root/(MARKER+'.new')
            temporary.write_text(json.dumps({'schema':1,'version':version}),encoding='utf-8')
            os.replace(str(temporary),str(marker))
            report(dict(counts,event='profile_update_finished',stage='reset_derived_state',
                login_files_not_rewritten=True,chrome_runtime_not_rewritten=True,
                elapsed_ms=round((monotonic()-started)*1000),result='success'))
        _schedule_retired(root,report)
        return {'result':'reset','version':version}
    except sqlite3.OperationalError as error:
        report({'event':'profile_update_deferred','stage':'update_lock','exception':exception_details(error),'result':'deferred'})
        return {'result':'deferred','version':version}
    except Exception as error:
        report({'event':'profile_update_failed','stage':'reset_derived_state',
            'exception':exception_details(error),'elapsed_ms':round((monotonic()-started)*1000),'result':'failure'})
        _schedule_retired(root,report)
        return {'result':'failure','version':version}
