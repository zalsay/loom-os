# Independent publication primitive (349, not integrated)

This module is not in CMake, main or an upstream display callback. The existing
348 callback/lease/quarantine race is NOT fixed by adding these files.

Initialize once, check the returned lock-free support result, then share its
stable storage. Do not copy, memset, reinitialize, directly mutate storage or
destroy it until all users have stopped. Inputs and outputs are caller-owned
and must not be concurrently changed. Producer is an opaque nonzero identity,
not a pointer this module dereferences. Generation zero is invalid for ACTIVE
and HANDOFF; EMPTY and FAULT must have zero identity and generation.

Every shared payload member is atomic. All operations use seq_cst ordering.
One try-only atomic flag serializes publishers; BUSY means no payload written.
A publisher marks version odd, stores the entire payload, then marks it even.
A reader makes exactly one bounded attempt; odd or changed version returns
BUSY without changing output. The total seq_cst order and non-wrapping version
exclude mixed accepted payloads, without ordinary-field C data races. This is
not a claim of wait-freedom or an ISR suitability/timing proof on real RTOS.

The final even version is UINT32_MAX-1. A further publish permanently closes
the channel and reports EXHAUSTED; there is no wrap/reopen/ABA. Unexpected odd
writer entry also fails closed. close is an independent sticky atomic latch:
an in-flight publish may finish its payload but can never clear terminal.
Overlapping publish/close may report OK if it linearized before close; later
validation rejects. FAULT payload alone is not a sticky close: owners must
close for terminal quarantine. close does not publish a failure receipt.

read returns coherent payload plus the latch sampled during that read. It can
return OK with terminal=true (useful for diagnostics), but validate permits
only ACTIVE with exact tuple and terminal=false. A successful validation is a
point-in-time observation, NOT a resource pin or in-flight reference. close
does not wait for readers, stop rendering, quiesce hardware or permit free.
The owner must still serialize real lifecycle actions, publish HANDOFF before
quiescing, honor BUSY/failure without proceeding, and prove quiescence before
reclaiming or reusing resources. Do not hold a lifecycle mutex in this reader.

Operation/cleanup/restore errors, cleanup step and flags belong to one payload.
The owner must explicitly publish receipts; no atomic close-plus-receipt
transaction is promised. Actual integration, failure ordering, resource
lifetime, target RTOS stress, full link and device acceptance remain future
gates. Host sanitizers and one real SDK object cannot establish those results.
