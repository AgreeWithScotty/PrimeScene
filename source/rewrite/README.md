# Smooth Prime 0.2.88 — artwork handoff and browsing polish

The user recording shows an already visible content thumbnail becoming black while other cards remain. In the inspected source frames, Inside Secret Societies is visible at47.033s, absent at47.066/47.100/47.133s, and visible again at47.333s. Its label remains. The preceding overview and44-48s detail window were inspected as frames; audio was not requested. Source: sediment://file_00000000aed082a78b7c02642bfe0827,57.6666s,2540x1336/30fps. This is a real pre-change failure recording, not post-change proof.

The supported stock behavior was checked against Kodi's newest published maintainer release21.3-Omega (2025-10-31) and the official Image Control documentation. GUITexture::SetFileName frees resources whenever its filename changes. GUIImage::SetFileName preserves the old texture through its nonzero crossfade path; Process keeps that texture while the new one is not ready. Default/zero fadetime bypasses retention. The earlier local native-playready workbench GUIImage.cpp is modified and must not be used as proof of stock behavior. The authoritative analysis used fresh official21.3sources instead.

The add-on was needlessly creating filename changes in multiple paths: its visual worker changed an Amazon URL into an equivalent local filename, detail painting could replace that with the URL again, and catalog refreshes rebound all artwork despite the original being unchanged. Existing disk download readiness did not mean a GPU texture for the new filename was ready. Retaining ListItems alone did not preserve that texture.

Changes: each content ListItem records the canonical original per artwork role. Detail enrichment, catalog/Watchlist/progress reconciliation and the visual worker share one binding function. An unchanged original keeps its current native address, whether remote or local; a cache file completing does not trigger a rebind. Genuine source changes remain supported: existing artwork stays while a downloadable replacement is pending/failed, then commits its ready original. Native-only sources use Kodi's readiness handoff. The visual worker reads the latest row under the interface lock, preventing a pre-detail snapshot from repainting an older original.

Eleven active artwork controls now use1ms fadetime to opt into stock Kodi's retain-until-ready path with an effectively immediate swap. This includes content cards in both normal/focused layouts, service thumbnails and relevant backdrops/genre originals. The existing150ms Extras backdrop transition is retained. This is a readiness/retention mechanism, not an added network delay or all-images gate. The two competing catalog backdrop controls are consolidated into the existing hero control102: it already selects a provider hero when available and the cover preview otherwise. New fanart metadata no longer hides one control before the other's texture is ready. Geometry, original artwork selection, browsing data and playback are unchanged.

Actionable diagnostics record binding attempt IDs, reason/stage, changed/retained/pending roles, redacted source routes, original-quality facts, cache use, timings and failures. No credentials, account identifiers or raw private catalog records are included. Existing artwork downloader diagnostics own HTTP/redirect/error details.

This change uses only aurora.py and PrimeSceneHome.xml, plus release metadata. Native/Kodi/CDM/Chrome code and all provider/region/data retrieval behavior are unchanged. No provider request, playback test, simulated Kodi test or installed Kodi modification was performed. The local installer syntax/XML/assets/source checks establish packaging facts; they do not prove the user device's post-change rendering. User testing is still needed for that.

Prepared locally as0.2.88. No channel push or workflow run/change is authorized by this fix request; leave the prepared build local until the user names Test or live. The existing87public archive remains immutable. Current publishing preference remains: push only the named target, no extra push-time tests or workflow changes, user runs ScottyWins.

Primary references:
- https://kodi.wiki/view/Image_Control (fadetime and loading semantics)
- https://github.com/xbmc/xbmc/blob/21.3-Omega/xbmc/guilib/GUIImage.cpp
- https://github.com/xbmc/xbmc/blob/21.3-Omega/xbmc/guilib/GUITexture.cpp


Official experience comparison: reviewed the supplied signed-out Prime Video web recording and Amazon documentation, rather than the native app or provider internals. Description read-ahead now prioritizes the focused/visible titles, then nearest backward neighbors before distant forward work during reverse navigation. The maximum candidate set, worker count, foreground and season priority are retained. Reconciliation sends a native selection command only if the selected title needs repositioning. Diagnostics record navigation priority and actual reselection. This is browsing polish with no measured post-change latency or rendering proof. See official-app-review-20261218/REVIEW.md.

References:
- https://www.aboutamazon.com/news/entertainment/prime-video-updated-steaming-experience
- https://developer.amazon.com/docs/vega/2.0/webview-app-performance-best-practices
