"""Focused installer tests with a fictional transaction and sealed 468 image."""
from dataclasses import replace
import struct

from install_identity import ApprovedImage
from install_verdict import VerdictAttempt
from iris_gateway.protocol import Channel, Frame, SystemUpdateType, decode_frame, encode_frame
from issuer import CAPACITY, LAYOUT, SLOT, InstallView, Readback


def check_cases(image, elf_sha256, release_digests, pinned_record, pinned_record_sha256):
    release = ApprovedImage(release_digests[:32], release_digests[32:64], release_digests[64:],
                            "loom_idea_baseline_boot", "0.1.0")
    binding = InstallView(bytes(range(16)), 27, b"\x47\x20" + bytes(13) + b"\x52",
                          0x1020304050607080, 59, LAYOUT, SLOT, CAPACITY)
    request_id = 84
    proof = Readback(binding, binding, image)
    commit = Frame(Channel.SYSTEM_UPDATE, SystemUpdateType.COMMIT_RESPONSE,
                   flags=0x11, session_id=binding.session, request_id=request_id, stream_id=binding.job,
                   payload=binding.operation + struct.pack("<Ii", binding.job, 0))
    decoded = decode_frame(encode_frame(commit)[:-1])
    calls = []

    def capture(returned):
        def from_fixture(view, size):
            calls.append((view, size))
            assert view == binding and size == len(image)
            return returned
        return from_fixture

    def attempt(**overrides):
        args = dict(binding=binding, commit_request_id=request_id, release=release,
                    release_image=image, actual_elf_sha256=elf_sha256)
        return VerdictAttempt(**(args | overrides))

    def rejects(call, message):
        try:
            call()
        except ValueError as exc:
            assert message in str(exc), str(exc)
            return
        raise AssertionError("invalid evidence was accepted")

    verdict = attempt().check(decoded, capture(proof))
    assert verdict.binding == binding and calls == [(binding, len(image))]
    assert verdict.record == pinned_record and verdict.record_sha256 == pinned_record_sha256
    print("PASS explicit correlated commit and installed bytes reproduce the sealed 472 record", flush=True)

    calls.clear()
    for bad in (None, {"completion_evidence": "commit_response"}, {"completion_evidence": "session_close"},
                replace(commit, type=SystemUpdateType.STATUS_RESPONSE),
                replace(commit, channel=Channel.CONTROL),
                replace(commit, session_id=binding.session + 1), replace(commit, request_id=request_id + 1),
                replace(commit, stream_id=binding.job + 1), replace(commit, flags=0x13),
                replace(commit, payload=b"x" + commit.payload[1:]),
                replace(commit, payload=binding.operation + struct.pack("<Ii", binding.job + 1, 0)),
                replace(commit, payload=binding.operation + struct.pack("<Ii", binding.job, -1))):
        item = attempt()
        rejects(lambda: item.check(bad, capture(proof)), "no explicit successful commit")
        rejects(lambda: item.check(decoded, capture(proof)), "consumed")
    assert not calls
    print("PASS missing, summary-only, status, cross-request and failed commits never reach readback", flush=True)

    for label, value in (("session", 58), ("device", b"x" * 16), ("recovery_boot", 2), ("slot", 0),
                         ("layout", bytes(32)), ("operation", b"y" * 16), ("job", 26)):
        for change_at in ("before", "after"):
            changed = replace(proof, **{change_at: replace(binding, **{label: value})})
            rejects(lambda: attempt().check(decoded, capture(changed)), "readback view differed")
    print("PASS readback must belong to the identical before and after install view", flush=True)

    changed = image[:-1] + bytes([image[-1] ^ 1])
    for wrong in (image[:-1], changed, image + b"\0"):
        item = attempt()
        rejects(lambda: item.check(decoded, capture(replace(proof, image=wrong))), "installed bytes")
        rejects(lambda: item.check(decoded, capture(proof)), "consumed")
    print("PASS incomplete, altered or overlong readback fails without retry", flush=True)

    rejects(lambda: attempt(release_image=changed), "release BIN differed")
    rejects(lambda: attempt(actual_elf_sha256=b"x" * 32), "release ELF differed")
    bad_release = replace(release, sdk_image_sha256=b"x" * 32)
    rejects(lambda: attempt(release=bad_release).check(decoded, capture(proof)), "footer")
    print("PASS whole BIN, SDK validation digest and ELF remain distinct pinned inputs", flush=True)
