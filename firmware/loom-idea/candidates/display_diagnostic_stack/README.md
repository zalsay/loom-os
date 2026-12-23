# IDEA diagnosis stack boundary sampler (test only)

Compile this translation unit **instead of** the original diagnostic mailbox
object in an isolated linked test candidate. No production build path includes
it. Default is disabled; only `LOOM_IDEA_DIAG_STACK_PROFILE=1` enables sampling.
The original mailbox supplies the bind, request, dispatch and passive result
semantics. The new local `loom_diag_stack_read` is passive and copies the pair
only after the same release/acquire publication and only for the matching ID.

The bound task records its raw stack pointer and ESP-IDF lifetime minimum free
bytes around the actual diagnostic call. These are boundary samples in the
sampler frame; neither their difference nor the change in the watermark is a
diagnostic peak. There is no recovery/branch coverage assertion, new RPC, boot
call, background job, serial transport, log, or persistence. A fresh candidate
with in-path markers and separate authorization is required for device work.

Host oracle functions are compile-time fixtures, not an alternate target path.
