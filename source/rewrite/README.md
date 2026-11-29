# Smooth Prime 0.2.78

- Replace the installer LICENSE with a component index; preserve full GPL text and separate helper/upstream terms.
- Recover fractional percentage values and deeply nested episode watch states from Amazon responses.
- Fill missing played/remaining times from the exact declared playback subject in background detail reads; keep watch state fresh.
- Add a one-shot detailed Stop capture with temporary auto-restored Kodi logging, actual audio formats and Windows display/compositor evidence.
- Export one complete diagnostic report from Settings. The physical Stop blackout remains under investigation.

The installed LICENSE is a component index (mirrored as PACKAGE-LICENSE.txt). Application GPL text remains in LICENSE and licenses/GPL-3.0-only.txt. Native helper/adapter terms, binaries, runtime pin and obfuscation are unchanged. All Python/XML source is in the installer.

Capture: Settings > Diagnostics > Capture next playback Stop (Windows); play and stop within two minutes, wait ten seconds, then export the complete report. This new capture is needed because INFO-level logs do not contain actual WASAPI sink formats. No new physical NUC playback or blackout fix is claimed.
