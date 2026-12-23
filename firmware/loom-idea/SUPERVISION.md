# Recording-owned build supervision

Session 321's outer `subprocess.run(timeout=...)` killed the Python supervisor
while an independently grouped IDF child kept running. Its final exit receipt
was lost. That failure and the old `native_build.py` remain unchanged.

`tools/supervise.py` is a POSIX main-thread library. The recording owner calls
`run()` directly with its absolute monotonic recording deadline. There is no
outer hard timeout around another Python supervisor. A CLI is provided for
cooperative TERM/INT cancellation testing, not as an excuse to kill its parent.

Before launch it reserves exclusive 0600 log/receipt paths and checks the remaining
recording budget covers task timeout, TERM grace, KILL grace and a final receipt
tail. Insufficient budget gets a rejected/not-spawned receipt, never a build.
Signals set a cancellation flag. Only the owned `start_new_session=True` group is
signalled; TERM escalates to KILL and group disappearance is checked even if its
leader already exited. Descendants after exit are a failure, not a successful build.
The final receipt contains actual direct-child exit, cleanup stages/completeness,
signal/timeout classification, elapsed time and log SHA-256. A leftover group or
recording overrun cannot PASS. A bin file never substitutes for a process receipt.

Session 323 retained the failed 322 sources and both diagnostic failures. It
corrected test-only deadline and /var path fixtures. Real receipts then localized
intermittent EPERM to killpg(group, 0), not proof that a TERM/KILL was denied.
On Darwin, exact-group observation now uses libproc PROC_PGRP_ONLY, checked
against the installed SDK declarations. Denied, truncated or malformed queries
fail closed; EPERM is never converted to absence. Other POSIX platforms retain
killpg(group, 0). Signal delivery still targets only the owned group. Receipt
diagnostics add operation/errno without exception messages or environment data;
the direct-child exit is retained even if cleanup observation fails. The deeper
OS cause of the original EPERM is not established by these tests.

`tools/native_build_v2.py` fixes commands to IDF app/partition-table or full build,
uses a new `.deps/build-v2/<run-id>` and a new evidence directory, and imports the
supervisor in-process. It cannot flash, recover, install or monitor. It does not
claim that IDF was built in this milestone; session 322 runs fake processes only.
The existing SDK is reused as-is (previously reported dirty), not repinned here.

The trusted task must keep descendants in its owned process group. Daemonizing,
calling setsid, SIGKILL of the owner, host crashes, malicious children, kernel I/O
stalls and filesystem/fsync failure are outside the bounded guarantee. Signal
handler restoration and process-group lifecycle are not a security sandbox.
The supplied recording deadline is a scheduling bound, not proof of actual video
readiness; the recording owner must still check both real recorders before dispatch.

Tests: `python3 -B -m unittest discover -s firmware/loom-idea/tests -p test_supervise.py -v`.
They use ordinary disposable processes and fake output files, never SDK/device I/O.
Full firmware build, the retained bootloader size failure, Lua/LVGL integration,
remote debugging, hardware tests, autostart and deployment remain separate gates.
