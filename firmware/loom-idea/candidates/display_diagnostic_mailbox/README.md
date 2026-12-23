# IDEA diagnostic mailbox (isolated test profile)

The default compile is disabled. Only a standalone test build defines
`LOOM_IDEA_DIAG_TEST_PROFILE=1`. The resident owner explicitly binds after
its verified first-frame receipt, a test caller submits one request ID, and
only that owner can dispatch the pending diagnostic. A matching-ID read
copies the same completed record every time and never calls the owner or
display service. Acceptance of the request, dispatch completion and the
diagnosis result are distinct. There is no reset, retry, background worker,
RPC, transport, or change to default startup.

The caller is trusted to pass the owner's genuine receipt; neither a request
ID nor this mailbox is an authorization mechanism. All output storage passed
to read must be caller-owned; simultaneous calls must use separate output
objects. The immutable record is process-lifetime test state, not a durable log.
`LOOM_OK` from read means a result was copied, not verified Runtime.
