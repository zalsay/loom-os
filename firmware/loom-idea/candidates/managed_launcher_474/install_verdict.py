"""Installer-side evidence check. No transport, switch, reset or grant issuance."""

from dataclasses import dataclass
from hashlib import sha256
from hmac import compare_digest
import struct
from threading import Lock
from typing import Callable

from iris_gateway.protocol import Channel, Frame, SystemUpdateType
from install_identity import ApprovedImage, MIN_IMAGE, SLOT_CAP, freeze
from issuer import InstallView, Readback, fixed, need

# ESP_IRIS_FLAG_RESPONSE | ESP_IRIS_FLAG_STREAM_END, with no ERROR flag.
COMMIT_OK_FLAGS = 0x11


@dataclass(frozen=True)
class VerifiedInstall:
    """In-process result only. Deserializing these fields does not establish trust."""

    binding: InstallView
    record: bytes
    record_sha256: bytes


class VerdictAttempt:
    """One check of an already authorized install, inside its trusted controller.

    The controller pins binding and the original COMMIT request ID from its
    own transaction; it must receive the reply on that authenticated session
    and authenticate the readback source and both views independently. This
    class correlates evidence; it is not peer authentication or a STATUS/JSON
    adapter. Transaction uniqueness across process lifetimes is external.
    """

    def __init__(self, binding: InstallView, commit_request_id: int,
                 release: ApprovedImage, release_image: bytes, actual_elf_sha256: bytes):
        need(type(binding) is InstallView and type(release) is ApprovedImage, "missing pinned install or release")
        binding.check()
        need(type(commit_request_id) is int and 0 < commit_request_id < 2**32, "missing commit request ID")
        need(type(release_image) is bytes and MIN_IMAGE <= len(release_image) <= SLOT_CAP
             and fixed(release.bin_sha256, 32)
             and compare_digest(sha256(release_image).digest(), release.bin_sha256),
             "release BIN differed from the audited hash")
        need(fixed(actual_elf_sha256, 32) and actual_elf_sha256 == release.elf_sha256,
             "release ELF differed from the audited hash")
        self._binding = binding
        self._request = commit_request_id
        self._release = release
        self._image = release_image
        self._elf_sha256 = actual_elf_sha256
        self._lock = Lock()
        self._spent = False

    def check(self, reply: Frame | None, readback: Callable[[InstallView, int], Readback]) -> VerifiedInstall:
        with self._lock:
            need(not self._spent, "attempt already consumed")
            self._spent = True
        view = self._binding
        need(type(reply) is Frame and reply.channel == Channel.SYSTEM_UPDATE
             and reply.type == SystemUpdateType.COMMIT_RESPONSE and reply.flags == COMMIT_OK_FLAGS
             and reply.session_id == view.session and reply.request_id == self._request
             and reply.stream_id == view.job and type(reply.payload) is bytes
             and reply.payload == view.operation + struct.pack("<Ii", view.job, 0),
             "no explicit successful commit response for the pinned request")

        proof = readback(view, len(self._image))
        need(type(proof) is Readback and type(proof.before) is InstallView and type(proof.after) is InstallView
             and proof.before == view and proof.after == view
             and type(proof.image) is bytes and proof.image == self._image,
             "installed bytes or the bound readback view differed")
        record = freeze(proof.image, self._elf_sha256, self._release, view.device, view.recovery_boot)
        return VerifiedInstall(view, record, sha256(record).digest())
