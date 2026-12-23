# IDEA display diagnostic output entry (isolated candidate)

Explicit owner-task entry for collecting one diagnostic and formatting only
the receipt from that invocation. The output buffer is sized and validated
before the one-shot diagnostic can be consumed. A fresh stack receipt with
the unobserved stage represents early returns that did not deliver a snapshot;
no previous result is cached or returned. The raw diagnostic result is
separate from the summary length.

This does not wire any default startup, RPC, periodic polling or external
device execution. The offline linked ELF retains the entry by a linker flag
for inspection; it is not an installed or deployable image.
