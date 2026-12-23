# IDEA display diagnostic summary (isolated candidate)

Formats an already-observed `loom_baseline_diagnose` result and receipt.
`historical_return` identifies an earlier direct transfer and displays the
generation pair; `close_ack_only` says the backend accepted close, not that
display ownership returned. A valid historical receipt never overrides failure
or timeout. Neither outcome verifies current ownership, touch drain, app
cleanup, full resources or Runtime. Contradictory snapshots are reported as
`report_inconsistent` with no generation pair.

This candidate does not run the diagnostic, change the boot path, expose RPC,
or read a device. The 394 offline IDEA diagnostic runner uses the formatter on
real diagnostic-code outputs with hardware shims.
