"""Check Prime Scene's release and let Kodi handle repository installs."""
import re
import time
from urllib.request import Request, urlopen
from secrets import token_hex
import xml.etree.ElementTree as ET

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs
from resources.lib.prime_diagnostics import DiagnosticLog,exception_details,route


ADDON_ID = 'plugin.video.primeinterface'
REPO_ID = 'repository.primescene'
INDEX = 'https://raw.githubusercontent.com/AgreeWithScotty/PrimeScene/release/addons.xml'
HEADING = 'Smooth Prime updates'


def version_key(version):
    if not version or not re.fullmatch(r'[0-9]{1,6}(?:\.[0-9]{1,6}){2}', version):
        raise ValueError('Invalid Prime Scene version')
    return tuple(map(int, version.split('.')))


def published_version(report=None):
    emit=report or (lambda event:None);request_id=token_hex(8);started=time.monotonic();status=None
    request = Request(INDEX, headers={'Cache-Control': 'no-cache'})
    emit({'event':'update_index_started','stage':'release_index','request_id':request_id,
        'address':route(INDEX),'channel':'release','result':'started'})
    try:
        with urlopen(request, timeout=8) as response:
            status=response.getcode();final=response.geturl();data=response.read(128*1024+1)
        if len(data)>128*1024:raise ValueError('Prime Scene repository index is too large')
        index=ET.fromstring(data)
        versions=[node.get('version') for node in index.findall('addon') if node.get('id')==ADDON_ID]
        if index.tag!='addons' or len(versions)!=1:raise ValueError('Prime Scene is missing from the repository index')
        version_key(versions[0])
        emit({'event':'update_index_finished','stage':'release_index','request_id':request_id,
            'status':status,'response_address':route(final),'redirected':final!=INDEX,
            'root_tag':index.tag,'application_entries':len(versions),'published_version':versions[0],
            'bytes':len(data),'elapsed_ms':round((time.monotonic()-started)*1000),'result':'success'})
        return versions[0]
    except Exception as error:
        emit({'event':'update_index_failed','stage':'release_index','request_id':request_id,
            'status':getattr(error,'code',status),'exception':exception_details(error),
            'elapsed_ms':round((time.monotonic()-started)*1000),'result':'failure'})
        raise


def installed_version():
    return xbmcaddon.Addon(ADDON_ID).getAddonInfo('version')


def main():
    dialog = xbmcgui.Dialog()
    addon=xbmcaddon.Addon(ADDON_ID)
    report=DiagnosticLog(xbmcvfs.translatePath(addon.getAddonInfo('profile')),
        addon.getAddonInfo('version'),operation='update_check')
    report({'event':'update_check_started','stage':'release_channel','channel':'release','result':'started'})
    try:
        xbmcaddon.Addon(REPO_ID)
    except RuntimeError:
        report({'event':'update_check_finished','stage':'repository_guard','reason':'repository_unavailable','result':'unavailable'})
        dialog.ok(HEADING, 'Install or enable the Prime Scene Repository in Kodi to receive updates.')
        return

    progress = xbmcgui.DialogProgress()
    progress.create(HEADING, 'Checking for a newer version…')
    result = None;outcome='cancelled'
    try:
        installed = installed_version()
        latest = published_version(report)
        target = version_key(latest)
        if version_key(installed) >= target:
            result = 'Smooth Prime {} is up to date.'.format(installed)
            outcome='success'
        elif not progress.iscanceled():
            progress.update(0, 'Version {} is available. Waiting for Kodi…'.format(latest))
            xbmc.executebuiltin('UpdateAddonRepos', True)
            monitor = xbmc.Monitor()
            deadline = time.monotonic() + 25
            while not progress.iscanceled() and not monitor.abortRequested():
                try:
                    current = installed_version()
                except RuntimeError:
                    current = None  # Kodi can temporarily unload the add-on during installation.
                if current and version_key(current) >= target:
                    result = 'Smooth Prime updated to {}. Reopen Smooth Prime to use the new version.'.format(current)
                    outcome='success'
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    # Kodi may still be downloading. Do not label this a failed install.
                    result = ('Version {} is available. Kodi has not confirmed installation yet. '
                              'If automatic updates are off, install it from Kodi’s Available updates.').format(latest)
                    outcome='pending'
                    break
                if monitor.waitForAbort(min(0.5, remaining)):
                    break
    except (OSError, ValueError, ET.ParseError, RuntimeError) as error:
        report({'event':'update_check_failed','stage':'release_update','exception':exception_details(error),'result':'failure'})
        outcome='failure'
        xbmc.log('Prime Scene update check: {}'.format(type(error).__name__), xbmc.LOGWARNING)
        result = 'Could not verify the Smooth Prime update. Check your connection and try again.'
    finally:
        progress.close()
        report({'event':'update_check_finished','stage':'release_update','channel':'release','result':outcome})
    if result:
        dialog.ok(HEADING, result)


if __name__=='__main__':
    main()
