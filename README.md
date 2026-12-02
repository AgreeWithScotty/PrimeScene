# Smooth Prime for Kodi

Current developer installer: **0.2.78**

[Download the 0.2.78 installer](https://raw.githubusercontent.com/AgreeWithScotty/PrimeScene/main/packages/plugin.video.primeinterface/plugin.video.primeinterface-0.2.78.zip)

Licenses apply per component; see [the license scope index](LICENSE).
The original HD helper has separate terms in
[HELPER-LICENSE.txt](source/native-chrome-cdm/HELPER-LICENSE.txt).
Application and adapter GPL notices remain in their own source directories.

Maintained by AgreeWithScotty. Prime Video account, catalog and playback with the
Aurora interface adapted from Scott's SmoothFlix. Playback uses normal Kodi.

This update fixes missing watched/remaining times using the provider's actual progress schemas and declared episode identities. The installer now includes a component license index, with full GPL and separately scoped helper terms preserved. A one-shot Stop capture adds actual audio format and Windows transition evidence; the physical NUC blackout remains under investigation. The pinned Google runtime is reused in persistent add-on data.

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


Public updates use the release branch. The root addons.xml on main is a legacy
stable compatibility feed for older public repository installations; it must
never advertise development builds. The development candidate index is
development/addons.xml. The testing branch exposes that candidate through its
own root addons.xml. Main and testing therefore retain channel-specific indexes.
