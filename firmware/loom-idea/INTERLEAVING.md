# Controlled publication interleavings (350, host test only)

Production loom_display_publication.c, its header and the existing 349 tests
remain byte-identical. verify_interleavings.py pins those files, creates a
test-only source copy beside the output report, adds five hook calls at unique
anchors, and verifies removing exactly those additions reconstructs the original
source byte-for-byte. It never replaces atomic operations or alters publication
storage directly. The generated source and mapping/hashes are retained.

The hooks pause an actual publishing or reading pthread at a selected point.
The main thread waits for that exact gate, performs the competing operation,
then releases and joins the worker. Condition waits have a five-second deadline;
each executable has a separate supervisor timeout. No timing sleeps or scheduler
luck are used to establish the selected interleaving. Gates, return statuses and
unchanged output are asserted, then emitted in a COVER receipt.

Seven schedules run once under ASan/UBSan and once under TSan:

- Writer odd: concurrent read must return BUSY without changing output.
- Writer payload written, before even commit: close stays sticky; writer reports
  CLOSED after release, and a later publish cannot reopen it.
- Writer even committed, before terminal recheck: close likewise rejects later
  validation and returns CLOSED from the still-in-flight publisher.
- Reader sampled first version, before payload: concurrent publish changes the
  version and forces BUSY, preserving the entire caller-owned output.
- Reader sampled payload/latch, before final version: an update also forces BUSY.
- Writer holds the try gate: an actual competing publish returns BUSY and cannot
  change the first publisher's state.
- Reader sampled terminal=false, then close occurs before return: that in-flight
  read may legitimately return the earlier view, while the next validation must
  reject. This explicitly demonstrates why a snapshot is NOT a resource pin.

The original, uninstrumented production C also executes the 349 ten functional
ASan/UBSan and two TSan pthread stress scenarios in this run. Total: 26 scenario
executions (19 distinct names, seven repeated across two sanitizers). Do not add
349's previous execution count or SDK object to this run's counts.

Hook mutexes add happens-before edges and perturb scheduling: these tests prove
only their stated schedules, not all executions, real RTOS latency, hardware
quiescence or resource reclamation. The uninstrumented stress run is separate.
No hooks enter production CMake or target code. No new SDK compile/link or device
operation occurs. Existing callback/lease/quarantine integration remains unfixed.
Before wiring, define the owner lifecycle, in-flight callback/drain protocol,
terminal receipt ordering, and rejection handling; close alone cannot free a
renderer, and pre-close successful validation cannot authorize post-close use.
