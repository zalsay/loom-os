# IDEA 587: no separate model storage self-test

The Settings editor performs only its normal background read on open. A missing
record does not exercise crypto. Reading an existing record checks the factory
key and authenticates/decrypts that record; explicit Save checks the key and
commits only a valid encrypted record. There is no synthetic runtime operation,
readiness badge or substitute self-test, and no plaintext persistence.

The same single background job and UI deadline are retained. Back still works
while a storage operation is pending, and a stale read cannot refill the form
after timeout/exit. No provisioning, remote access, networking or change to the
board partition map is part of this candidate.

Use the existing pinned ESP-IDF Python, the existing 571 sizing map and the
verified 575 ELF for unchanged compressed resources. Run link_587.py followed
by verify_587.py for a fresh review-only BIN. test_native_587.py renders the
actual editor using host LVGL and synthetic storage/worker responses;
test_storage_587.py validates the actual file implementation with only
synthetic test keys.
