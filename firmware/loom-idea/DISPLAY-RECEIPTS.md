# Display-service failure receipt overlay

Offline candidate only. `tools/display_receipts.py` pins the four 343 upstream
files and generates a fresh `.deps/display-receipts-347` overlay. It never edits
343 or wires this candidate to the application/profile. A previous destination
is rejected; failure is retained, not retried.

Failed acquisition retains the active slot and returns an opaque receipt-only
handle with the primary operation error. It never assumes a NULL output proves
cleanup or calls slot-free after an uncertain handoff. LVGL teardown stops on
the first failure, retains the failed resource handle and adapter flags, records
the failing step/error separately, and permanently quarantines the session.
Successful leaf returns clear only their respective owned handles. All-OK
teardown means return-code evidence, NOT physical release or Runtime proof.

Unquiesced handoff cleanup faults the lease without reactivating the previous
producer over live resources. Restore failure does not auto-recover. A
quarantined slot cannot be freed/reallocated or validated for rendering, and
abort-close cannot reopen it. No retry/reset/recovery entry is supplied.

Lifecycle, receipt query and callbacks require external single-owner
serialization; this is not a new thread-safe lifecycle implementation. The
receipt query is for the same owner after a synchronous call returns, never
from an ISR/reentrant callback. Backend calls may still block, and baseline
bring-up errors and RAW backend teardown are outside this LVGL-focused patch.
Cleanup callbacks remain void and cannot prove their own resource release.

Host tests execute exact generated upstream function definition bytes, the
real modified public/internal headers and real lease C, with explicit leaf
fakes. This is **not execution of whole display-service translation units** or
actual scheduler/concurrency/hardware validation. Both complete modified C
files are separately cross-compiled with real SDK headers; no shim and no
complete firmware link. Real LVGL adapter internals and physical release
semantics remain to be audited before exposing stronger cleanup capability.
