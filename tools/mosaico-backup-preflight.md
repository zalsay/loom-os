# Backup startup preflight (offline candidate)

This independent probe diagnoses the checks preceding the old exporter's STARTED transition. It does not repair or retry the deployed `06078511e788` entry. It never invokes an exporter, validator, Runtime, loader, or arbitrary Lua, and never opens source bytes. No deployment/HTTP client is provided here.

For a **new** 12-hex nonce, a later separately reviewed deployment must preallocate:

- `/nand/inbox/backup-preflight-<nonce>.report`: exact schema=1/version=1/nonce/role=preflight/state=PENDING, newline terminated;
- a new private `/nand/inbox/owned-backup-<nonce>.binding.json` using the existing schema-1 binding contract;
- the two fresh owned-backup output/report PENDING slots of that same new nonce.

Do not reuse or reset old slots, copy an old report, or run this against an old nonce. `render(nonce)` only returns public entry/launcher/report-marker bytes in memory; the private source pointer is not embedded. The Lua module is SHA-pinned. This version has no authorized deployment or real-device execution.

The probe positively verifies the diagnostic report as a regular file with exact nonce/role/PENDING bytes, rechecks it, consumes an in-memory one-shot guard, writes/flushed/closes/readbacks its own STARTED marker, **then** checks clock, bounded binding stat/read/close/JSON/schema/path, backup-slot ownership, and source stat/size (at most 128 KiB). It rechecks both backup slots before declaring prerequisites ready. It writes only its own diagnostic report; binding, backup slots and source are never written. Source is stat-only. Successful preflight neither claims source bytes nor proves that a backup can complete.

Completed reports have canonical fields `schema,version,nonce,role=preflight,state=COMPLETED,outcome,stage,code`. The stage/code pair is a fixed allowlist, with no source path, binding bytes, raw exception, device identifier or file content. A rejected binding/clock/slot/source check therefore produces a persistent short reason instead of leaving only a real-time print. The host classifier rejects reordered, extra, duplicate, foreign-nonce, unknown-code, oversized or otherwise noncanonical bytes. Even ready returns `backup_verified=false` and `do_not_click_again=true`.

Unavoidable bootstrap boundary: compilation/framework failure or unavailable storage/IO cannot establish STARTED. Diagnostic ownership or write/readback failure may leave PENDING, partial or STARTED; only a sanitized stdout marker is available then. It is not proof that the entry did not run and never authorizes retry. This probe does not reproduce exporter load/parse failure or test actual source IO/copy/flush/hash/30-second execution.

The inspected local build04 opens standard IO, provides storage stat/type/size, JSON decode and system.millis, and limits scripts to 64 KiB; the old 20,761-byte script is below that local limit. No definite local API mismatch was established. Local snapshots do not identify the flashed firmware. Session126 PENDING remains insufficient to identify a field root cause.

Checks are bounded in count/size. After the clock is obtained, checkpoints reject nonfinite/backward values and elapsed >=10 seconds; this is cooperative, not a hard timeout on blocking C/IO and not a budget for compilation or initial report writes. A final diagnostic report attempt may occur after the budget rejection. Compare/read-then-wb is not atomic CAS; aliases/concurrent writers and same-size rewrites are not eliminated. Single operator, one click, no concurrent work. In-memory guard does not survive a fresh Lua state/reboot.

Host validation must use the original Otty with a fresh dual-recording gate, mocked IO/storage/JSON/clock and blocked real networking. Device upload, one execution, and readback require a separately reviewed session and explicit authorization; do not automatically run from a generic continuation.
