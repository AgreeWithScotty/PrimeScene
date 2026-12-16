# Open CDM adapter and separately supplied helper

The original helper in0.2.77 is separately licensed by AgreeWithScotty under HELPER-LICENSE.txt and HELPER-SCOPE.json. Its current private implementation and release symbols are not included here. The open adapter/shared preferred sources remain under compatible open terms; ADAPTER-EXCEPTION.txt states the author's additional permission.

ADAPTER-SOURCE.zip in the installer contains the open source, public CDM headers, license and build instructions. BUILDING.md here provides the same instructions. The helper is a separate supplied executable using the existing standard CDM adapter; no Kodi or ISA patch is involved. Third-party code, Google runtime and required MPL source keep their own rights. Earlier archived releases retain their original grants.


0.2.82 updates the open adapter and ABI probe for decoder reset generations,
ordered sample/reset dispatch and the correct audio stream type. The separately
licensed helper binary is unchanged. The actual Amazon/Google CDM check decoded
four HD frames across three resets; this does not establish native Kodi seek
responsiveness. See BUILDING.md and the preferred sources for exact scope.
