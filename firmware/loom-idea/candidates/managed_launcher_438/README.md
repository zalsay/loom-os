# Managed launcher 438 — guarded display proof

Generate three replacement translation units from the frozen 434 inputs with
`overlay.py`. These overlays have not been selected by the S31 build.

The touch entry validates LVGL ownership with the LVGL lock held. The service
keeps the display handoff mutex until commit. The presenter holds its lifecycle
and frame-tracker locks while the owner serializer checks its current job and
issues the ticket. The existing TE ISR marks the fault under that very tracker
lock, never calls owner logic, and does not wait on tasks. This orders a fault
before or after a ticket; it does not retroactively deny one issued before the
fault.

The task-dispatched timer samples every 10 ms while the exact managed lease is
armed. It attempts the handoff mutex without waiting and checks again on
later pulses if busy. It revokes under the owner lock on fault, lease loss or
deadline, even with no frame completion or input. Its handle is retained for
the boot, but it stops after terminal state. A failed timer create/start leaves
the proof unarmed. The 10 ms period is not a hardware latency guarantee.

No real health confirmation is enabled. Host evidence covers ticket issuance
and the task monitor; the separate callback completion path and real scheduling,
lock behavior, and ABI on S31 need follow-up validation.
