# Open adapter source for Smooth Prime 0.2.82

This archive contains the preferred adapter/shared-interface source, GPLv3 text,
the author's additional permission and public Chromium CDM headers (BSD terms).
It does not contain the separately licensed helper's private implementation.

The shipped DLL includes ordered sample/reset dispatch, video reset generations
and the audio stream-type correction. The corresponding adapter and shared
header sources are included. Exact-build inputs are recorded in adapter-build.ninja: Chromium158 ABI source fixture, clang revision
llvmorg-24-init-14453-ge063be79-1, x64 Windows SDK and static C++ runtime.
These are reproducibility fixtures, not a claim of newest tool releases.

For the existing Chromium source/build fixture, place the adapter/shared .cc/.h
files in client/, use the included root BUILD.gn (adapter/probe targets only),
retain its configured Windows toolchain, regenerate GN and build
`ninja -C out/client widevinecdm.dll proxy_abi_probe.exe`.
adapter-build.ninja records the original compiler/link flags and Windows libs.
Upstream compiler-rt/runtime dependencies keep their own terms and source.

Alternatively the adapter is standalone C++ against Windows SDK/WRL, the supplied
CDM headers and C++ standard library. Build an x64 DLL with CDM_IMPLEMENTATION,
UNICODE, _UNICODE, WIN32_LEAN_AND_MEAN, NOMINMAX, C++20 or later, /MT, /O2,
/guard:cf, /DYNAMICBASE, /NXCOMPAT; link crypt32, version, runtimeobject, user32
and ole32. Preserve the six exported CDM/preflight functions. Different toolchains
need their own compatibility validation and do not reproduce the shipped bytes.

The genuine Google runtime, helper binary and matching public bridge manifest
are supplied separately by the add-on's documented persistent runtime mechanism.
No private signing keys, symbols, source generator or account data are required
to modify the open adapter. No Kodi or InputStream Adaptive patch is involved.

The actual Amazon/Google CDM ABI check b7b62029d6ed4db6 decoded four HD
frames from the same real encrypted keyframe, with three decoder resets between
them. It did not exercise forward/backward media positions or Kodi rendering.
The probe source includes this reset sequence; it requires an authorized provider
session and the matching genuine Google runtime. It is not a mocked DRM test.
