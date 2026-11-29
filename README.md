# Smooth Prime for Kodi

Current developer installer: **0.2.77**

[Download the 0.2.77 installer](https://raw.githubusercontent.com/AgreeWithScotty/PrimeScene/main/packages/plugin.video.primeinterface/plugin.video.primeinterface-0.2.77.zip)

Licenses apply per component; see [the license scope index](LICENSE).
The original HD helper has separate terms in
[HELPER-LICENSE.txt](source/native-chrome-cdm/HELPER-LICENSE.txt).
Application and adapter GPL notices remain in their own source directories.

Maintained by AgreeWithScotty. Prime Video account, catalog and playback with the
Aurora interface adapted from Scott's SmoothFlix. Playback uses normal Kodi.

This update adds a separate license and selective setup-code obfuscation for the
original Windows helper, the missing NSPR/MPL notice and exact covered source,
and the open adapter's preferred source and additional permission. The pinned
Google runtime remains in persistent add-on data and is reused across updates.

Complete Python/XML source is included in the installer. Open adapter source,
public headers and build information are also under source/native-chrome-cdm.
The original helper has its own scoped terms in HELPER-LICENSE.txt and
HELPER-SCOPE.json. Third-party material retains its own license rights.

The exact protected helper passed a real Amazon1920x800 HD-frame check through
the unchanged standard CDM adapter, with normal child exit and47ms adapter
shutdown. This establishes actual decoder/ABI interoperability; it is not a new
on-screen Kodi/NUC rendering test. Obfuscation does not prevent copying an entire
binary. All accumulated fixes are retained.

This installer is on main and testing only. No public/stable release promotion.
