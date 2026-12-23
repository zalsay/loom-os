# 473: internal read-only install activation task

`loom473_task_run` is a synchronous native task body, not a public command
or boot hook. An in-process installer adapter supplies an already verified
verdict (operation, board, writer boot, 472 record digest). A boot-control
adapter independently supplies a grant for exactly one new Iris boot and
the same operation, board and writer boot. The task does not authenticate
these typed inputs itself and must not be exposed to STATUS, Lua, RPC, or
arbitrary record bytes as a grant source.

The native owner schedules the body once after the live frame/touch witness.
The task checks both bindings and the record's board and writer boot, then
passes the independently pinned digest and granted boot into 472. 472
checks the full record and local Iris identity, and 471 maintains its own
one-attempt and live-witness checks before and after storage reads. A failed
task is consumed too; no fallback to a different boot or second sample.

This candidate does not wire a shipping trust adapter or schedule itself.
Host tests use a fictional installer verdict and grant, with the real
472/471 path and simulated platform reads. There are no write, reset,
confirmation, or health-publication paths. A linked ELF is offline test
evidence only and is not an installable Runtime release.
