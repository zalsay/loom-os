# IDEA diagnostic path stack samples (isolated test profile)

Compile this object instead of the diagnostic mailbox, along with the
generated service overlays. No production CMake or startup wiring includes
this profile. It is off unless `LOOM_IDEA_DIAG_PATH_PROFILE=1` is explicitly set.

The original mailbox owns the dispatch and publication. Each selected site
passes its caller's raw SP to a sink; only the bound task while RUNNING may
update a slot. One bounded slot per site keeps a saturating hit count and the
lowest observed SP on the descending S31 stack. PASS on read means immutable
data for the matching request, not successful recovery, drain, or cleanup.
Do not export raw SP over a network or add it to the diagnostic summary.

Recovery is marked after the retained/terminal guards and before presenter
quiesce. Touch is marked immediately before the original wait. Cleanup is
marked only inside the non-null raw or LVGL callback branch, before invocation.
The IDEA diagnostic does not install a cleanup callback; host callback fixtures
exercise the site separately. A missing mark is not a measured zero stack depth.

Samples are from selected instrumented sites, not a peak or complete task
budget. ISR stack, asynchronous tasks and code inside the invoked operations
are outside this evidence. This profile does not replace the 398 boundary
watermark candidate.
