# Smooth Prime 0.2.79

- Open the interface without waiting for genre artwork; continue original-quality artwork loading in the background.
- Remove the long launch-cover closing animation and close the exact owned dialog; clear startup overlays on reactivation.
- On each version change, clear derived add-on data and reset non-login preferences while preserving saved sign-in and downloaded Chrome.
- Preserve Chrome verification metadata, rebuild adapter/cache data, and defer cleanup during active playback, interface or sign-in.
- Discard unusable cached artwork headers and record redacted startup, update-cleanup and retry outcomes.

Actual local-profile file checks verified credential/runtime byte preservation, Windows file-lock failure/retry, corrupt-marker handling and unusable image-cache removal. The reported third-party startup failure was not reproduced. No Kodi/provider playback or native/DRM change. Installed source/license scopes are retained.

- Use the release channel for update checks and keep public repository feeds separate from development installers.
