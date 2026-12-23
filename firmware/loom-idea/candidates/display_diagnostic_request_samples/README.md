# IDEA request-bound diagnostic samples

Isolated candidate, default off. Compile this file instead of the standalone
mailbox, stack or path translation units. `LOOM_IDEA_DIAG_PATH_PROFILE=1`
enables the one-shot mailbox, 399 path sites and 398-style before/after
samples together. The supported combined reader is
`loom_diag_request_samples_read`; the original 399 path reader is unchanged.
The combined build does not implement the standalone 398 reader.

A single completed mailbox request publishes both sample sets. A matching
read is passive, and reading a different request cannot return either set.
An accepted diagnostic can still fail; read status describes availability,
not diagnostic success. Consult the mailbox result by the same request ID.

No startup integration, network route, persistent log or deployment is
included. Do not export raw SP. A zero-hit site was not observed; zero
remaining stack bytes can be an observation. Neither boundary SP nor a
lifetime task watermark establishes the diagnostic's peak stack use.
