# Smooth Prime 0.2.89 — cumulative native remote skips

The directly connected NUC remote uses stock Kodi skip actions. Four rapid native Back actions under zero-delay/default steps reproduced a lost cumulative jump. The new native_seek_policy module scopes uniform 15-second steps and 250 ms pending-seek grouping to actual Smooth Prime playback. Settings restore before provider STOP/cleanup; durable journal, owner transfer and idle/startup recovery handle interruptions while preserving explicit user changes. Safety state survives profile cleanup until restoration.

Native action and clock targets for one/four presses were measured on the real NUC at 1080p. These do not establish physical TV presentation latency; the user will test that using the NUC remote. Redacted evidence is in change-0.2.89.json. No provider login/playback claim comes from local lifecycle checks.

The six changed Python files and release metadata form this update. Existing image handoff/browsing fixes, original-quality artwork, Watchlist, regional account/data behavior and native HD playback are retained. No Kodi/ISA/CDM/Chrome/helper binary, protection/quality request, native player/OSD/keymap, dependency version or workflow was changed. Original source and separate helper/third-party license scopes and notices remain unchanged. This rewrite remains governed by its existing GPL component license; the helper scope is separate.

Test-only delivery. The user runs the ScottyWins workflow; no public promotion or workflow dispatch.

Stock references for the installed compatibility target:
- https://github.com/xbmc/xbmc/blob/21.3-Omega/xbmc/SeekHandler.cpp
- https://github.com/xbmc/xbmc/blob/21.3-Omega/xbmc/cores/VideoPlayer/VideoPlayer.cpp
- https://kodi.wiki/view/Skip_steps
