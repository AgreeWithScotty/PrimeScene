"""Open the complete Prime Scene report from Kodi's own settings."""
from pathlib import Path
from datetime import datetime,timezone
import xbmcaddon
import xbmcgui
import xbmcvfs

addon = xbmcaddon.Addon('plugin.video.primeinterface')
report = Path(xbmcvfs.translatePath(addon.getAddonInfo('profile'))) / 'prime-scene-diagnostics.jsonl'
choice=xbmcgui.Dialog().select('Smooth Prime diagnostics',['View complete report','Export complete report'])
if choice==1:
    from resources.lib.prime_diagnostics import DiagnosticLog,exception_details
    observe=DiagnosticLog(report.parent,addon.getAddonInfo('version'),operation='diagnostic_export')
    folder=xbmcgui.Dialog().browse(0,'Choose the export folder','files')
    if folder:
        try:
            filename='prime-scene-diagnostics-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')+'.jsonl'
            destination=folder.rstrip('/\\')+'/'+filename
            observe({'event':'diagnostic_export_started','stage':'copy_complete_report','result':'started'})
            if not xbmcvfs.copy(str(report),destination):raise OSError('Report copy failed')
            observe({'event':'diagnostic_export_finished','stage':'copy_complete_report','result':'success'})
            xbmcgui.Dialog().ok('Smooth Prime','Saved '+filename+' to the selected folder.')
        except Exception as error:
            observe({'event':'diagnostic_export_failed','stage':'copy_complete_report',
                'exception':exception_details(error),'result':'failure'})
            xbmcgui.Dialog().ok('Smooth Prime','The report could not be exported. Choose a writable folder and try again.')
    else:observe({'event':'diagnostic_export_cancelled','stage':'copy_complete_report','result':'cancelled'})
elif choice==0:
    try:
        content = report.read_text(encoding='utf-8')
    except OSError:
        content = 'No diagnostic report exists yet. Open Smooth Prime and repeat the operation once.'
    xbmcgui.Dialog().textviewer('Smooth Prime diagnostics', content)
