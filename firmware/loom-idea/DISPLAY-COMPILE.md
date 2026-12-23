# Frozen display receipt compilation context

`tools/display_receipts_compile.py` is a new one-shot offline verifier. It uses
the pinned 347 overlay generator without editing it or its existing output.
The fresh `.deps/display-receipts-348` four-file overlay must be byte-identical
to 347. No lifecycle or concurrency correction is introduced here.

Real SDK compilation will be attempted with overlay public headers first,
overlay private headers second, then fixed 343 private neighbors. The original
SDK include paths remain after them. The neighbor headers, lease C, compile
database and compiler response file are hash-bound. Only the input C and output
object arguments are relocated; shim, dependency/diagnostic side outputs and
unknown response files are rejected. Existing output/stage is never reused.

The command attempts 28 extracted-function/real-lease host scenarios and then
two complete modified C translation units with real SDK headers, in order.
Only two actual exit-zero object receipts establish cross-compile success.
Any failure stops this attempt, without recompiling or continuing to the next
translation unit. Partial results retain the count of passed host scenarios.
The separate 12-test argv suite performs no SDK compilation or device access.

Even successful objects are not a complete firmware link, actual display
execution, scheduler/concurrency validation, or proof of physical cleanup.
347's ordinary cross-task failure fields, lower adapter/touch teardown semantics,
baseline bring-up, RAW backend and void callbacks remain unresolved. This
overlay is not wired to main/profile and is not deployable Runtime capability.
No IDF prepare/build/package, installation, reset, flashing, or device command.
