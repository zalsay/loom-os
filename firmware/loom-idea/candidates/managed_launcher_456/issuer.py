"""Installer-side issuance. No device transport, write, reset or retry."""
from dataclasses import dataclass
from hashlib import sha256
import os
import secrets
import stat
import struct
from threading import Lock
from typing import Callable

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils

DOMAIN = b"LOOMIR\x01\x00"
SLOT = 0x210000
CAPACITY = 0x1F0000
LAYOUT = bytes.fromhex("4374c13acac9472e1a6a9c5ff2ab2bf9ed4a48c4791e68f788a757b90eb6ef27")
SIDECAR = "loom-install-receipt.v1"
RECORD_SIZE = 144


def need(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def fixed(data: bytes, size: int) -> bool:
    return type(data) is bytes and len(data) == size and any(data)


def approved_identity(image: bytes, expected_bin: bytes, expected_elf: bytes) -> bytes:
    """Accept just the reviewed, compact, SHA-appended ESP32-S31 format."""
    need(fixed(expected_bin, 32) and fixed(expected_elf, 32) and type(image) is bytes
         and 24 + 8 + 256 + 32 <= len(image) <= CAPACITY and sha256(image).digest() == expected_bin,
         "image differs from approved BIN")
    need(image[0] == 0xE9 and 0 < image[1] <= 16 and image[12:14] == b"\x20\x00" and image[23] == 1,
         "unsupported S31 image format")
    stop = len(image) - 32
    pos, checksum = 24, 0xef
    for i in range(image[1]):
        need(pos + 8 <= stop, "truncated segment header")
        _, length = struct.unpack_from("<II", image, pos)
        pos += 8
        need(length <= stop - pos, "truncated segment")
        if not i:
            need(length >= 256 and image[pos:pos+4] == b"\x32\x54\xcd\xab"
                 and image[pos+144:pos+176] == expected_elf, "image differs from approved ELF identity")
        for byte in memoryview(image)[pos:pos+length]:
            checksum ^= byte
        pos += length
    padding = (15 - pos) % 16
    need(pos + padding + 1 == stop and image[pos:pos+padding] == b"\x00" * padding
         and image[stop-1] == checksum, "unsupported image trailer")
    # ESP-IDF returns the validated appended hash, not the full BIN hash.
    digest = sha256(memoryview(image)[:stop]).digest()
    need(digest == image[stop:], "image hash trailer mismatch")
    return digest


@dataclass(frozen=True)
class InstallView:
    # Derived by the trusted adapter from current Recovery/installer state.
    operation: bytes
    job: int
    device: bytes
    recovery_boot: int
    session: int
    layout: bytes
    slot: int
    capacity: int

    def check(self) -> None:
        need(fixed(self.operation, 16) and type(self.job) is int and 0 < self.job <= 0xffffffff
             and fixed(self.device, 16)
             and type(self.recovery_boot) is int and 0 < self.recovery_boot <= 0xffffffffffffffff
             and type(self.session) is int and 0 < self.session <= 0xffffffff
             and self.layout == LAYOUT and type(self.slot) is int and self.slot == SLOT
             and type(self.capacity) is int and self.capacity == CAPACITY,
             "unbound or unsupported installation")


@dataclass(frozen=True)
class CommitReply:
    view: InstallView
    # Payload of the explicitly authenticated COMMIT_RESPONSE only.
    payload: bytes


@dataclass(frozen=True)
class Readback:
    before: InstallView
    after: InstallView
    # Complete installed application bytes, not the transferred source.
    image: bytes


class IssuerAttempt:
    """Single-use seal step, called only by an authorized in-process adapter.

    The adapter owns durable transaction uniqueness and has to authenticate
    the commit response and both readback views. This is not a JSON/log API.
    """

    def __init__(self, binding: InstallView, approved_bin: bytes, approved_elf: bytes,
                 image: bytes):
        binding.check()
        image_digest = approved_identity(image, approved_bin, approved_elf)
        self._binding = binding
        self._payload = struct.pack("<8sII", DOMAIN, SLOT, CAPACITY) + image_digest + approved_elf
        self._approved = image
        self._lock = Lock()
        self._spent = False

    def issue(self, commit_response: CommitReply, readback: Callable[[InstallView, int], Readback],
              sign: Callable[[bytes], bytes], trusted_public: ec.EllipticCurvePublicKey) -> bytes:
        with self._lock:
            need(not self._spent, "attempt already consumed")
            self._spent = True
        target = self._binding
        need(type(commit_response) is CommitReply and commit_response.view == target
             and type(commit_response.payload) is bytes and
             commit_response.payload == target.operation + struct.pack("<Ii", target.job, 0),
             "no successful, bound COMMIT_RESPONSE")
        need(isinstance(trusted_public.curve, ec.SECP256R1), "wrong trust key curve")
        proof = readback(target, len(self._approved))
        need(type(proof) is Readback and proof.before == target and proof.after == target,
             "readback session, commit, slot or layout changed")
        need(type(proof.image) is bytes and proof.image == self._approved, "installed bytes differ")
        signature = sign(self._payload)
        # Verify against the independently provisioned key before publishing.
        trusted_public.verify(signature, self._payload, ec.ECDSA(hashes.SHA256()))
        r, s = utils.decode_dss_signature(signature)
        return self._payload + r.to_bytes(32, "big") + s.to_bytes(32, "big")


def publish_at(directory_fd: int, record: bytes) -> None:
    """Publish complete bytes exactly once in an already-open, trusted directory."""
    need(type(record) is bytes and len(record) == RECORD_SIZE and record.startswith(DOMAIN),
         "invalid receipt record")
    tmp = ".loom-receipt-" + secrets.token_hex(12)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600,
                 dir_fd=directory_fd)
    try:
        with os.fdopen(fd, "wb") as sink:
            sink.write(record)
            sink.flush()
            os.fsync(sink.fileno())
        os.link(tmp, SIDECAR, src_dir_fd=directory_fd, dst_dir_fd=directory_fd, follow_symlinks=False)
    finally:
        os.unlink(tmp, dir_fd=directory_fd)
    # If directory sync fails, the outcome is ambiguous; caller must not retry.
    os.fsync(directory_fd)


def read_at(directory_fd: int) -> bytes:
    """Read a detached sidecar only; authentication remains the consumer's job."""
    fd = os.open(SIDECAR, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
    with os.fdopen(fd, "rb") as source:
        info = os.fstat(source.fileno())
        need(stat.S_ISREG(info.st_mode) and info.st_size == RECORD_SIZE, "unexpected sidecar shape")
        data = source.read(RECORD_SIZE + 1)
    need(len(data) == RECORD_SIZE and data.startswith(DOMAIN), "incomplete or invalid sidecar")
    return data
