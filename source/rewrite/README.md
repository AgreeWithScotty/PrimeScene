# Smooth Prime 0.2.80

Fix the opening transition that exposed Kodi's file directory after 0.2.79 closed the launch cover before activating the main window. The owned dialog starts a short opaque closing animation so it stops blocking native window activation while remaining over the directory. When application controls are ready, Python hides that dialog's own image control immediately. The 750-millisecond animation is an expiry cap, not a mandatory delay or an artwork gate.

Diagnostics report the window activation, elapsed closing time, owned control visibility, unavailable/expired controls and cleanup outcomes. Source/manifest/archive checks do not establish a physical screen result; no Kodi UI/provider playback run was performed for this change. Login/runtime preservation, native playback files, component license scopes and public-channel routing are unchanged.
