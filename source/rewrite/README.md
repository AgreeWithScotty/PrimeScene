# Smooth Prime 0.2.83

The user reported that a watched-title replay plays behind the catalog until exiting Smooth Prime. The existing fullscreen request ran once inside onAVStarted and had no acknowledgement. That callback was also discarded if Kodi had not yet updated getPlayingFile. These are concrete handoff gaps; the physical NUC failure was not reproduced.

AV readiness is now retained and exact media ownership verified in the playback loop. The bounded handoff waits for native modal closure, asynchronously requests fullscreen, verifies active video window 12005 and retries unacknowledged activation every 500ms for up to five seconds. It ends on acknowledgement, stop or leaving the source window. Once acknowledged it does not force fullscreen again when the user presses Back. No global dialog close, forced catalog exit, display mode change or new player is involved. The catalog remains visible until AV readiness. Network progress/metadata work yields during handoff; normal native media playback continues. Resume selection and the complete handoff outcome/timings are logged with existing request/release/environment context.

Eight deterministic checks cover only decision policy: AV readiness, late ownership, closing modal, lost activation/retry, acknowledgement/Back, another window, timeout and cancellation. They do not simulate or prove provider authorization, Kodi rendering or the reported NUC replay. No desktop playback was performed.

The native adapter/private helper/Google runtime, component terms, authentication and request bodies are unchanged from 0.2.82. Seeking, Recently Added, Watchlist and opening/profile fixes are preserved. Main/Test only, with the public application index unchanged.
