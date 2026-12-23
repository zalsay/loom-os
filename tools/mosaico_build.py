#!/usr/bin/env python3
"""Resumable, device-free ESP-Mosaico factory firmware build driver.

Each invocation runs one stage only. All mutable build/tool state lives below
firmware/.build-cache; packaged artifacts are written once below
firmware/artifacts/<build-id>. This program never flashes or monitors hardware.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
FIRMWARE_ROOT = REPO_ROOT / "firmware"
SNAPSHOT_ROOT = FIRMWARE_ROOT / "esp-mosaico-claw"
CACHE_ROOT = FIRMWARE_ROOT / ".build-cache"
ARTIFACTS_ROOT = FIRMWARE_ROOT / "artifacts"
UPSTREAM_URL = "https://github.com/esp-mosaico/esp-mosaico-claw.git"
UPSTREAM_COMMIT = "2e1017e42d507cd9216d4da5b2c7d45cb2007971"
IDF_URL = "https://github.com/espressif/esp-idf.git"
IDF_TAG = "v6.2-dev-2221-g7b9cc1ac79f"  # Descriptive version label, not a Git ref.
IDF_COMMIT = "7b9cc1ac79f865983f59bb8ff3ff43eb74ff1dbe"
MCPWM_PATCH_METADATA = Path("tools/mosaico_patches/mcpwm_timer_get_resolution.json")
MCPWM_PATCH_FILE = Path("tools/mosaico_patches/mcpwm_timer_get_resolution.patch")
MCPWM_PATCH_SHA256 = "9b171442c4491696f64752a1074a4d1f2ac01a5a79a71b789045e10d98e8447e"
MCPWM_PATCH_UPSTREAM_COMMIT = "9a97f6c54ec638111ce55cd36581b3c192f15207"
MCPWM_PATCH_FILES = {
    "components/esp_driver_mcpwm/include/driver/mcpwm_timer.h": {
        "preimage_sha256": "173a5a6fbb38fe0e9400690068bf6d1860630747b34f64b4ad13b413e39c02a7",
        "postimage_sha256": "93dbd8a9825f5931270f5babd628f0daeba6ccdf09eab3336daff2236c50604f",
    },
    "components/esp_driver_mcpwm/src/mcpwm_timer.c": {
        "preimage_sha256": "ff4f612da7294eb13f1480082702e9c0d056cfb11cf1b4eb0f4785939448f708",
        "postimage_sha256": "84129f78eda4fd7eec186c2f04beeefdd69c1eb88c34314bfada79a5391f9cd3",
    },
}
TOUCH_SENSOR_FSM_PIN_METADATA = Path(
    "tools/mosaico_patches/touch_sensor_fsm_dependency_pin.json"
)
TOUCH_SENSOR_FSM_PIN_METADATA_SHA256 = (
    "e9f4c37a301c992dc3a11ee1afef4adc7f1b58719e607873585b5db8e6a8b330"
)
TOUCH_SENSOR_FSM_COMPONENT = "espressif/touch_sensor_fsm"
TOUCH_SENSOR_FSM_COMPONENT_DIR = "espressif__touch_sensor_fsm"
TOUCH_SENSOR_FSM_VERSION = "0.9.0"
TOUCH_SENSOR_FSM_COMPONENT_HASH = (
    "ca9b06a96b2c7f0f935513f914aee5a55359d3c340ad7267eab91dadc8f2edac"
)
TOUCH_SENSOR_FSM_REGISTRY = "https://components.espressif.com"
TOUCH_SENSOR_FSM_CACHE_RELATIVE = Path(
    "service_d92d8f1e/espressif__touch_sensor_fsm_0.9.0_ca9b06a9"
)
TOUCH_SENSOR_FSM_OVERRIDE_PATH = (
    "../vendor/touch_sensor_fsm"
)
TOUCH_SENSOR_FSM_CACHE_SOURCE_PATH = (
    "${IDF_COMPONENT_CACHE_PATH}/" + TOUCH_SENSOR_FSM_CACHE_RELATIVE.as_posix()
)
TOUCH_SENSOR_FSM_BASELINE_BUILD_ID = "2026-10-17-charging-idf62-09"
TOUCH_SENSOR_FSM_BASELINE_LOCK_SHA256 = (
    "c92e2868f2043948db73a4603ca6df3e54bfdfa0e0ff746a1915c6578be18e2a"
)
DEFAULT_BUILD_ID = "2026-10-17-charging-idf62-09"
DEFAULT_SESSION_ID = "2026-10-17-charging-idf62-09"
REPAIR_COMPONENT = "espressif/esp_lcd_touch"
REPAIR_COMPONENT_VERSION = "1.2.1"
REPAIR_COMPONENT_HASH = "3f85a7d95af876f1a6ecca8eb90a81614890d0f03a038390804e5a77e2caf862"
REPAIR_COMPONENT_REGISTRY = "https://components.espressif.com/"
REPAIR_COMPONENT_DIR = "espressif__esp_lcd_touch"
TARGET = "esp32s31"
IDF_REQUIREMENT_FILES = (
    "components/mosaic_ui/idf_component.yml",
    "components/mosaico_camera_service/idf_component.yml",
)
PATCH_FILES = (
    "components/mosaic_ui/mosaic_ui.c",
    "components/mosaic_ui/mosaic_charging_screen_policy.h",
    "main/main.c",
    "main/CMakeLists.txt",
    "main/loom_runtime_boot.c",
    "main/loom_runtime_boot.h",
    "main/loom_touch_tap.h",
    "components/http_server/http_server_utils.c",
    "components/http_server/http_server_files_api.c",
    "components/http_server/loom_control_path_policy.h",
    "components/http_server/loom_native_policy.h",
    "components/http_server/http_server_loom_native_api.c",
    "components/http_server/include/http_server.h",
    "components/http_server/http_server_priv.h",
    "components/http_server/http_server_core.c",
    "components/http_server/CMakeLists.txt",
    "components/display_service/include/display_service.h",
    "components/display_service/src/display_service.c",
)
LOCAL_UPSTREAM_CACHE = Path(
    "/var/folders/_4/n7v92nqx1t7d2hwb57v6g4w40000gn/T/"
    "loom-mosaico-source-dcz5vkts/upstream"
)


class BuildError(RuntimeError):
    pass


class StageTimeout(BuildError):
    pass


class StageInterrupted(BuildError):
    pass


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_build_id(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}", value):
        raise BuildError("build-id must be 1-96 safe ASCII letters, digits, dot, underscore or hyphen")
    return value


def patch_hashes() -> dict[str, str]:
    result = {}
    for relative in PATCH_FILES:
        path = SNAPSHOT_ROOT / relative
        if not path.is_file() or path.is_symlink():
            raise BuildError(f"required local patch file is missing or not a regular file: {path}")
        result[relative] = sha256_file(path)
    return result


def ensure_real_directory(path: Path, *, create: bool = False) -> None:
    """Create a cache directory if needed, refusing a pre-existing symlink."""
    if path.is_symlink():
        raise BuildError(f"refusing symlinked build path: {path}")
    if path.exists():
        if not path.is_dir():
            raise BuildError(f"expected directory, found another file: {path}")
        return
    if create:
        path.mkdir(parents=True, exist_ok=False)


def load_json(path: Path) -> dict[str, Any]:
    if path.is_symlink() or not path.is_file():
        raise BuildError(f"expected a regular JSON file: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BuildError(f"cannot read JSON state {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise BuildError(f"invalid JSON object in {path}")
    return data


def atomic_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as stream:
            temp_name = stream.name
            json.dump(data, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)


class BuildContext:
    def __init__(self, build_id: str, budget_seconds: int, session_id: str):
        self.build_id = validate_build_id(build_id)
        if not 1 <= budget_seconds <= 600:
            raise BuildError("budget-seconds must be between 1 and 600")
        self.budget_seconds = budget_seconds
        self.session_id = session_id
        ensure_real_directory(CACHE_ROOT, create=True)
        self.builds_root = CACHE_ROOT / "builds"
        ensure_real_directory(self.builds_root, create=True)
        self.root = self.builds_root / self.build_id
        existed = self.root.exists()
        ensure_real_directory(self.root, create=True)
        self.manifest_path = self.root / "manifest.json"
        if self.manifest_path.exists():
            manifest = load_json(self.manifest_path)
            if manifest.get("format") != 1 or manifest.get("build_id") != self.build_id:
                raise BuildError(f"build cache identity mismatch: {self.root}")
            if manifest.get("source_commit") != UPSTREAM_COMMIT or manifest.get("idf_commit") != IDF_COMMIT:
                raise BuildError("existing build manifest has different pinned source/toolchain commits")
            if manifest.get("patch_sha256") != patch_hashes():
                raise BuildError("local patch contents changed since this build cache was created")
            self.manifest = manifest
        else:
            # Never adopt an existing directory whose ownership is unknown.
            if existed and any(self.root.iterdir()):
                raise BuildError(f"refusing to adopt non-empty cache without this driver's manifest: {self.root}")
            self.manifest = {
                "format": 1,
                "build_id": self.build_id,
                "session_id": session_id,
                "created_at": utc_now(),
                "source_url": UPSTREAM_URL,
                "source_commit": UPSTREAM_COMMIT,
                "idf_url": IDF_URL,
                "idf_version_label": IDF_TAG,
                "idf_commit": IDF_COMMIT,
                "target": TARGET,
                "patch_sha256": patch_hashes(),
                "stages": {},
                "paths": {},
            }
            atomic_json(self.manifest_path, self.manifest)
        self.deadline = time.monotonic() + budget_seconds
        self.lock_stream = None

    def lock(self):
        lock_path = self.root / ".driver.lock"
        if lock_path.is_symlink():
            raise BuildError(f"refusing symlinked build lock: {lock_path}")
        stream = lock_path.open("a+", encoding="utf-8")
        try:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            stream.close()
            raise BuildError(f"another driver invocation owns {lock_path}") from exc
        stream.seek(0)
        stream.truncate()
        stream.write(f"pid={os.getpid()} started={utc_now()}\n")
        stream.flush()
        self.lock_stream = stream

    def unlock(self):
        if self.lock_stream:
            with contextlib.suppress(OSError):
                fcntl.flock(self.lock_stream.fileno(), fcntl.LOCK_UN)
            self.lock_stream.close()
            self.lock_stream = None

    def save(self) -> None:
        atomic_json(self.manifest_path, self.manifest)

    def remaining(self) -> float:
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise StageTimeout(f"stage budget exhausted after {self.budget_seconds}s; state is resumable")
        return left

    def run(self, argv: list[str], *, cwd: Path, env: dict[str, str] | None = None) -> None:
        remaining = self.remaining()
        print("+ " + " ".join(argv), flush=True)
        process = subprocess.Popen(argv, cwd=cwd, env=env, start_new_session=True)
        try:
            return_code = process.wait(timeout=remaining)
        except subprocess.TimeoutExpired as exc:
            try:
                self._terminate_process_group(process)
            except BuildError as cleanup_exc:
                raise StageTimeout(
                    f"command exceeded remaining stage budget and owned process cleanup failed: {cleanup_exc}"
                ) from cleanup_exc
            raise StageTimeout(
                f"command exceeded remaining stage budget; killed its process group; state is resumable: {argv[0]}"
            ) from exc
        except BaseException as exc:
            # Do not leave Ninja, pip, git, or another descendant running if
            # the recording is cancelled or the driver receives a signal.
            try:
                self._terminate_process_group(process)
            except BuildError as cleanup_exc:
                original = str(exc) or type(exc).__name__
                exc.args = (f"{original}; owned process cleanup failed: {cleanup_exc}",)
                raise exc from cleanup_exc
            raise
        if return_code:
            raise BuildError(f"command exited with status {return_code}: {argv[0]}")

    @staticmethod
    def _ps_process_group_has_live_members(pgid: int) -> bool:
        try:
            result = subprocess.run(
                ["/bin/ps", "-axo", "pgid=,stat="],
                check=False, capture_output=True, text=True, timeout=2,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise BuildError(f"cannot inspect process group {pgid}: {exc}") from exc
        if result.returncode:
            raise BuildError(f"cannot inspect process group {pgid}: ps exited {result.returncode}")
        for line in result.stdout.splitlines():
            fields = line.split()
            if len(fields) >= 2 and fields[0].isdigit() and int(fields[0]) == pgid:
                if not fields[1].startswith("Z"):
                    return True
        return False

    @classmethod
    def _process_group_exists(cls, pgid: int) -> bool:
        try:
            os.killpg(pgid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            # macOS may report EPERM for an empty group. Consult the process
            # table before escalating; if inspection itself fails, fail closed.
            return cls._ps_process_group_has_live_members(pgid)

    @classmethod
    def _send_group_signal(cls, pgid: int, sig: int) -> bool:
        try:
            os.killpg(pgid, sig)
            return True
        except ProcessLookupError:
            return False
        except PermissionError as exc:
            if not cls._process_group_exists(pgid):
                return False
            raise BuildError(f"permission denied while sending {signal.Signals(sig).name} to process group {pgid}") from exc

    @classmethod
    def _terminate_process_group(cls, process: subprocess.Popen) -> None:
        pgid = process.pid
        cls._send_group_signal(pgid, signal.SIGTERM)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if not cls._process_group_exists(pgid):
                break
            time.sleep(0.1)
        else:
            cls._send_group_signal(pgid, signal.SIGKILL)
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired as exc:
            if cls._process_group_exists(pgid):
                raise BuildError(f"owned process group {pgid} remained alive after SIGKILL") from exc
            raise BuildError(f"owned process {pgid} did not exit after termination") from exc
        if cls._ps_process_group_has_live_members(pgid):
            raise BuildError(f"owned process group {pgid} still has live members after termination")


def git(
    ctx: BuildContext,
    args: list[str],
    *,
    cwd: Path = REPO_ROOT,
    strip_output: bool = True,
) -> str:
    ctx.remaining()
    result = subprocess.run(
        ["git", *args], cwd=cwd, check=False, capture_output=True, text=True,
        timeout=max(1, ctx.remaining()),
    )
    if result.returncode:
        raise BuildError(f"git {' '.join(args)} failed ({result.returncode}): {result.stderr.strip()}")
    return result.stdout.strip() if strip_output else result.stdout.rstrip("\n")


def validate_upstream_local_cache(path: Path) -> bool:
    if path.is_symlink() or not path.is_dir() or not (path / ".git").exists():
        return False
    try:
        remote = subprocess.run(
            ["git", "-C", str(path), "remote", "get-url", "origin"],
            check=True, capture_output=True, text=True, timeout=10,
        ).stdout.strip()
        commit_ok = subprocess.run(
            ["git", "-C", str(path), "cat-file", "-e", f"{UPSTREAM_COMMIT}^{{commit}}"],
            check=False, capture_output=True, timeout=10,
        ).returncode == 0
        return remote.removesuffix("/") in {UPSTREAM_URL, UPSTREAM_URL.removesuffix(".git")} and commit_ok
    except (OSError, subprocess.SubprocessError):
        return False


def source_paths(ctx: BuildContext) -> tuple[Path, Path]:
    source = ctx.root / "source"
    partial = ctx.root / "source.partial"
    return source, partial


def _checkout_git_ok(path: Path) -> bool:
    return not path.is_symlink() and path.is_dir() and (path / ".git").exists()


def run_sources(ctx: BuildContext) -> None:
    snapshot = load_json(FIRMWARE_ROOT / "upstream.json")
    if snapshot.get("url") != UPSTREAM_URL or snapshot.get("commit") != UPSTREAM_COMMIT:
        raise BuildError("firmware/upstream.json does not match the driver's pinned upstream source")
    submodules = snapshot.get("submodules_not_populated")
    if not isinstance(submodules, dict):
        raise BuildError("firmware/upstream.json is missing its pinned submodule gitlinks")
    local_cache = Path(os.environ.get("MOSAICO_UPSTREAM_CACHE", str(LOCAL_UPSTREAM_CACHE)))
    clone_source = local_cache if validate_upstream_local_cache(local_cache) else UPSTREAM_URL
    source, partial = source_paths(ctx)
    if source.exists():
        if source.is_symlink() or not source.is_dir():
            raise BuildError(f"source output is not a regular directory: {source}")
        if not _checkout_git_ok(source):
            raise BuildError(f"incomplete source checkout preserved at {source}; refusing to replace it")
        checkout = source
    elif partial.exists():
        if not _checkout_git_ok(partial):
            raise BuildError(f"incomplete clone preserved at {partial}; refusing to replace it")
        checkout = partial
    else:
        checkout = partial
        ctx.manifest["paths"]["source_partial"] = str(partial)
        ctx.save()
        ctx.run(["git", "clone", "--no-hardlinks", "--no-checkout", str(clone_source), str(checkout)], cwd=REPO_ROOT)

    remote = git(ctx, ["remote", "get-url", "origin"], cwd=checkout)
    if Path(remote).exists():
        if Path(remote).resolve() != local_cache.resolve():
            raise BuildError(f"unexpected local clone origin preserved at {checkout}: {remote}")
    elif remote.removesuffix("/") not in {UPSTREAM_URL, UPSTREAM_URL.removesuffix(".git")}:
        raise BuildError(f"unexpected source origin preserved at {checkout}: {remote}")

    # Local clones must not retain their temporary local checkout as origin.
    if Path(remote).exists():
        git(ctx, ["remote", "set-url", "origin", UPSTREAM_URL], cwd=checkout)
    available = subprocess.run(
        ["git", "-C", str(checkout), "cat-file", "-e", f"{UPSTREAM_COMMIT}^{{commit}}"],
        check=False, capture_output=True, timeout=max(1, ctx.remaining()),
    ).returncode == 0
    if not available:
        ctx.run(["git", "fetch", "--no-tags", "origin", UPSTREAM_COMMIT], cwd=checkout)
    git(ctx, ["checkout", "--detach", UPSTREAM_COMMIT], cwd=checkout)
    actual_commit = git(ctx, ["rev-parse", "HEAD"], cwd=checkout)
    if actual_commit != UPSTREAM_COMMIT:
        raise BuildError(f"upstream checkout mismatch: expected {UPSTREAM_COMMIT}, got {actual_commit}")
    ctx.run(["git", "submodule", "update", "--init", "--recursive"], cwd=checkout)
    actual_submodules = git(
        ctx, ["submodule", "status", "--recursive"], cwd=checkout, strip_output=False
    )
    for relative, expected in submodules.items():
        found = None
        for line in actual_submodules.splitlines():
            fields = line.split()
            if len(fields) >= 2 and fields[1] == relative:
                found = line
                break
        fields = found.split() if found else []
        if found is None or found[:1] != " " or not fields or fields[0] != expected:
            raise BuildError(f"submodule is not checked out at its pinned gitlink: {relative} ({found!r})")

    # A failed prior invocation may have initialized only some submodules, or
    # applied one of our explicitly owned overlays. Permit resumable states while
    # rejecting every other tracked/untracked change before writing anything.
    status = git(ctx, ["status", "--porcelain=v1", "--untracked-files=all"], cwd=checkout, strip_output=False)
    allowed_paths = set(PATCH_FILES) | set(submodules)
    unexpected_status = []
    for line in status.splitlines():
        if not line:
            continue
        path = line[3:].split(" -> ")[-1]
        if path not in allowed_paths:
            unexpected_status.append(line)
            continue
        if path in submodules:
            # Only an uninitialized submodule is resumable. A checked-out,
            # modified or moved gitlink must be reviewed instead of replaced.
            if line[:2] != " ?":
                prefix = next((subline[:1] for subline in actual_submodules.splitlines()
                               if len(subline.split()) >= 2 and subline.split()[1] == path), "")
                if prefix != "-":
                    unexpected_status.append(line)
    if unexpected_status:
        raise BuildError(
            f"refusing to overwrite unrelated checkout changes at {checkout}:\n"
            + "\n".join(unexpected_status)
        )

    # Only the explicitly owned overlay paths may be dirty. If a prior
    # interrupted invocation applied either patch already, its exact hash is
    # accepted; any other content is preserved and rejected.
    for relative in PATCH_FILES:
        local_file = SNAPSHOT_ROOT / relative
        target_file = checkout / relative
        expected_hash = sha256_file(local_file)
        if target_file.is_file() and sha256_file(target_file) == expected_hash:
            continue
        tracked = subprocess.run(
            ["git", "-C", str(checkout), "ls-files", "--error-unmatch", relative],
            check=False, capture_output=True, timeout=max(1, ctx.remaining()),
        )
        if tracked.returncode == 0:
            original = subprocess.run(
                ["git", "-C", str(checkout), "show", f"{UPSTREAM_COMMIT}:{relative}"],
                check=True, capture_output=True, timeout=max(1, ctx.remaining()),
            ).stdout
            if hashlib.sha256(original).hexdigest() != sha256_file(target_file):
                raise BuildError(f"local checkout differs from both upstream and requested patch: {relative}")
        elif target_file.exists():
            raise BuildError(f"untracked target exists with different contents; preserving it: {target_file}")
        target_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(local_file, target_file)
        if sha256_file(target_file) != expected_hash:
            raise BuildError(f"patch overlay hash mismatch: {relative}")

    changed = set(git(
        ctx, ["status", "--porcelain=v1", "--untracked-files=all"], cwd=checkout,
        strip_output=False,
    ).splitlines())
    tracked_patches = set(git(ctx, ["ls-files", "--", *PATCH_FILES], cwd=checkout).splitlines())
    expected_changes = {
        (" M " if relative in tracked_patches else "?? ") + relative
        for relative in PATCH_FILES
    }
    if changed != expected_changes:
        raise BuildError(f"source checkout contains unexpected changes after overlay: {sorted(changed)}")
    validate_source_idf_constraints(checkout)
    if checkout == partial:
        if source.exists():
            raise BuildError(f"final source path appeared during setup; refusing to overwrite: {source}")
        os.replace(partial, source)
    ctx.manifest["paths"].pop("source_partial", None)
    ctx.manifest["paths"]["source"] = str(source)
    ctx.manifest["submodules"] = {
        relative: expected for relative, expected in sorted(submodules.items())
    }
    ctx.manifest["source_tree_status"] = sorted(changed)
    ctx.manifest["stages"]["sources"] = {"status": "succeeded", "completed_at": utc_now()}
    ctx.save()
    print(f"Prepared pinned, patched source checkout: {source}", flush=True)


def require_source(ctx: BuildContext) -> Path:
    source_text = ctx.manifest.get("paths", {}).get("source")
    if not source_text:
        raise BuildError("sources stage has not completed")
    source = Path(source_text)
    if source.resolve() != (ctx.root / "source").resolve() or not _checkout_git_ok(source):
        raise BuildError("recorded source checkout is missing or outside this build cache")
    if git(ctx, ["rev-parse", "HEAD"], cwd=source) != UPSTREAM_COMMIT:
        raise BuildError("source checkout no longer matches the pinned upstream commit")
    if patch_hashes() != ctx.manifest.get("patch_sha256"):
        raise BuildError("local patch files changed after source preparation")
    for relative, expected in ctx.manifest["patch_sha256"].items():
        if sha256_file(source / relative) != expected:
            raise BuildError(f"source patch overlay changed: {relative}")
    validate_source_idf_constraints(source)
    return source


def validate_source_idf_constraints(source: Path) -> None:
    """Fail closed if the pinned sources require a newer IDF than this pin."""
    label_version = re.match(r"^v(\d+)\.(\d+)(?:\.|-|$)", IDF_TAG)
    if not label_version or tuple(map(int, label_version.groups())) < (6, 2):
        raise BuildError(f"pinned ESP-IDF label is below the required v6.2 baseline: {IDF_TAG}")

    for relative in IDF_REQUIREMENT_FILES:
        path = source / relative
        if path.is_symlink() or not path.is_file():
            raise BuildError(f"required component IDF constraint is missing: {relative}")
        in_dependencies = False
        requirements = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if not line[0].isspace():
                in_dependencies = line.strip() == "dependencies:"
                continue
            if in_dependencies:
                match = re.fullmatch(r" {2}idf:\s*(?:\"([^\"]+)\"|'([^']+)')\s*(?:#.*)?", line)
                if match:
                    requirements.append(match.group(1) or match.group(2))
        if requirements != [">=6.2"]:
            raise BuildError(
                f"{relative} must declare exactly dependencies.idf >=6.2; found {requirements or 'no scalar requirement'}"
            )


def idf_path(ctx: BuildContext) -> Path:
    return ctx.root / "esp-idf"


def tools_env(ctx: BuildContext, *, install: bool = False) -> dict[str, str]:
    python_dir = str(Path(sys.executable).resolve().parent)
    env = os.environ.copy()
    env.update({
        "IDF_TOOLS_PATH": str(CACHE_ROOT / "idf-tools"),
        "IDF_COMPONENT_CACHE_PATH": str(CACHE_ROOT / "idf-component-cache"),
        "PIP_CACHE_DIR": str(CACHE_ROOT / "pip-cache"),
        "IDF_PATH": str(idf_path(ctx)),
        "IDF_TARGET": TARGET,
        "PATH": python_dir + os.pathsep + env.get("PATH", "/usr/bin:/bin"),
    })
    if install:
        env.pop("IDF_PYTHON_ENV_PATH", None)
    return env


def run_tools(ctx: BuildContext) -> None:
    source = require_source(ctx)
    # Fail before initializing a remote checkout or downloading tools if this
    # source snapshot's declared SDK floor is incompatible with the pin.
    validate_source_idf_constraints(source)
    idf = idf_path(ctx)
    ensure_real_directory(idf, create=True)
    if not _checkout_git_ok(idf):
        if any(idf.iterdir()):
            raise BuildError(f"incomplete ESP-IDF checkout preserved at {idf}; refusing to replace it")
        ctx.run(["git", "init"], cwd=idf)
    remotes = git(ctx, ["remote"], cwd=idf).splitlines()
    if "origin" in remotes:
        remote = git(ctx, ["remote", "get-url", "origin"], cwd=idf)
        if remote.rstrip("/") not in {IDF_URL, IDF_URL.removesuffix(".git")}:
            raise BuildError(f"unexpected ESP-IDF origin preserved at {idf}: {remote}")
    elif remotes:
        raise BuildError(f"ESP-IDF checkout has unexpected remotes; preserving it: {remotes}")
    else:
        # Resume the only safe empty-interrupted-init state.
        status = git(
            ctx, ["status", "--porcelain=v1", "--untracked-files=all", "--ignore-submodules=all"],
            cwd=idf,
        )
        head = subprocess.run(
            ["git", "-C", str(idf), "rev-parse", "--verify", "HEAD"],
            check=False, capture_output=True, text=True, timeout=max(1, ctx.remaining()),
        )
        if status or head.returncode == 0:
            raise BuildError(f"ESP-IDF checkout has no origin and is not an empty interrupted init: {idf}")
        ctx.run(["git", "remote", "add", "origin", IDF_URL], cwd=idf)
    status = git(
        ctx, ["status", "--porcelain=v1", "--untracked-files=all", "--ignore-submodules=all"],
        cwd=idf,
    )
    if status:
        raise BuildError(f"refusing to alter a dirty ESP-IDF checkout: {status}")
    available = subprocess.run(
        ["git", "-C", str(idf), "cat-file", "-e", f"{IDF_COMMIT}^{{commit}}"],
        check=False, capture_output=True, timeout=max(1, ctx.remaining()),
    ).returncode == 0
    if not available:
        ctx.run(["git", "fetch", "--depth=1", "--no-tags", "origin", IDF_COMMIT], cwd=idf)
    available = subprocess.run(
        ["git", "-C", str(idf), "cat-file", "-e", f"{IDF_COMMIT}^{{commit}}"],
        check=False, capture_output=True, timeout=max(1, ctx.remaining()),
    ).returncode == 0
    if not available:
        raise BuildError(f"exact ESP-IDF commit is still unavailable after fetch: {IDF_COMMIT}")
    git(ctx, ["checkout", "--detach", IDF_COMMIT], cwd=idf)
    status = git(
        ctx, ["status", "--porcelain=v1", "--untracked-files=all", "--ignore-submodules=all"],
        cwd=idf,
    )
    if status:
        raise BuildError(f"refusing to alter a dirty ESP-IDF checkout: {status}")
    if git(ctx, ["rev-parse", "HEAD"], cwd=idf) != IDF_COMMIT:
        raise BuildError("ESP-IDF checkout does not match the pinned v6.2 commit")
    submodule_status = git(
        ctx, ["submodule", "status", "--recursive"], cwd=idf, strip_output=False
    )
    for line in submodule_status.splitlines():
        if line and line[0] not in {" ", "-"}:
            raise BuildError(f"unexpected modified ESP-IDF submodule; preserving it: {line}")
    ctx.run([
        "git", "submodule", "update", "--init", "--recursive", "--depth=1", "--jobs=4",
    ], cwd=idf)
    submodule_status = git(
        ctx, ["submodule", "status", "--recursive"], cwd=idf, strip_output=False
    )
    if any(line and line[0] != " " for line in submodule_status.splitlines()):
        raise BuildError("one or more ESP-IDF submodules are not at their pinned gitlinks")
    env = tools_env(ctx)
    tools_path = Path(env["IDF_TOOLS_PATH"])
    for cache_name in ("IDF_TOOLS_PATH", "IDF_COMPONENT_CACHE_PATH", "PIP_CACHE_DIR"):
        ensure_real_directory(Path(env[cache_name]), create=True)
    install_env = tools_env(ctx, install=True)
    # Official S31-targeted installer: records the target in idf-env.json,
    # runs ESP-IDF's compatibility checks, and avoids the all-target install.
    ctx.run(["/bin/bash", str(idf / "install.sh"), TARGET], cwd=idf, env=install_env)
    # cmake and ninja are on_request in tools.json, so install them explicitly
    # into the same private IDF_TOOLS_PATH.
    ctx.run([
        sys.executable, str(idf / "tools/idf_tools.py"), "install", "cmake", "ninja",
    ], cwd=idf, env=install_env)
    # All project Python dependencies remain in ESP-IDF's isolated venv.
    shell_script = 'source "$IDF_PATH/export.sh" && python -m pip install -r requirements.txt'
    ctx.run(["/bin/bash", "--noprofile", "--norc", "-c", shell_script], cwd=source, env=tools_env(ctx))
    shell_check = 'source "$IDF_PATH/export.sh" && idf.py --version && python --version'
    ctx.run(["/bin/bash", "--noprofile", "--norc", "-c", shell_check], cwd=source, env=tools_env(ctx))
    ctx.manifest["paths"]["idf"] = str(idf)
    ctx.manifest["paths"]["idf_tools"] = str(tools_path)
    ctx.manifest["paths"]["idf_component_cache"] = str(CACHE_ROOT / "idf-component-cache")
    ctx.manifest["paths"]["pip_cache"] = str(CACHE_ROOT / "pip-cache")
    ctx.manifest["python_bootstrap"] = sys.executable
    ctx.manifest["stages"]["tools"] = {"status": "succeeded", "completed_at": utc_now()}
    ctx.save()
    print(f"Installed isolated ESP-IDF {IDF_TAG} tools for {TARGET}", flush=True)


def idf_shell_command(ctx: BuildContext, args: list[str], source: Path) -> tuple[list[str], dict[str, str]]:
    command = "source \"$IDF_PATH/export.sh\" && exec idf.py " + " ".join(
        subprocess.list2cmdline([arg]) if os.name == "nt" else __import__("shlex").quote(arg)
        for arg in args
    )
    return ["/bin/bash", "--noprofile", "--norc", "-c", command], tools_env(ctx)


def _load_touch_sensor_fsm_pin_metadata() -> tuple[dict[str, Any], str]:
    metadata_path = REPO_ROOT / TOUCH_SENSOR_FSM_PIN_METADATA
    if metadata_path.is_symlink() or not metadata_path.is_file():
        raise BuildError(f"touch_sensor_fsm pin provenance is missing or unsafe: {metadata_path}")
    digest = sha256_file(metadata_path)
    if digest != TOUCH_SENSOR_FSM_PIN_METADATA_SHA256:
        raise BuildError("touch_sensor_fsm pin provenance SHA-256 does not match its driver pin")
    metadata = load_json(metadata_path)
    expected = {
        "format_version": 1,
        "dependency": TOUCH_SENSOR_FSM_COMPONENT,
        "version": TOUCH_SENSOR_FSM_VERSION,
        "exact_requirement": f"=={TOUCH_SENSOR_FSM_VERSION}",
        "registry_url": TOUCH_SENSOR_FSM_REGISTRY,
        "component_hash": TOUCH_SENSOR_FSM_COMPONENT_HASH,
        "resolution_source": "local",
        "local_source_path": TOUCH_SENSOR_FSM_OVERRIDE_PATH,
        "cache_source_path": TOUCH_SENSOR_FSM_CACHE_SOURCE_PATH,
        "cache_source_access": "shared_read_only",
    }
    if any(metadata.get(key) != value for key, value in expected.items()):
        raise BuildError("touch_sensor_fsm pin provenance differs from the driver's dependency identity")
    evidence = metadata.get("compatibility_evidence")
    expected_lock_evidence = {
        "build_id": TOUCH_SENSOR_FSM_BASELINE_BUILD_ID,
        "relative_path": "source/dependencies.lock",
        "sha256": TOUCH_SENSOR_FSM_BASELINE_LOCK_SHA256,
    }
    if metadata.get("lock_evidence") != expected_lock_evidence:
        raise BuildError("touch_sensor_fsm provenance does not match the known-good dependency lock")
    expected_compatibility_evidence = {
        "idf_commit": IDF_COMMIT,
        "target": TARGET,
        "prior_build_id": TOUCH_SENSOR_FSM_BASELINE_BUILD_ID,
        "prior_build_status": "succeeded",
    }
    if evidence != expected_compatibility_evidence:
        raise BuildError("touch_sensor_fsm pin provenance does not match the pinned SDK and target")
    return metadata, digest


def _idf_python_for_manager(ctx: BuildContext) -> Path:
    tools_root = Path(ctx.manifest.get("paths", {}).get("idf_tools", ""))
    expected_tools_root = CACHE_ROOT / "idf-tools"
    if not tools_root or tools_root != expected_tools_root:
        raise BuildError("recorded IDF tools path is outside this driver's private cache")
    python_env_root = tools_root / "python_env"
    if python_env_root.is_symlink() or not python_env_root.is_dir():
        raise BuildError(f"recorded IDF Python environment directory is missing or unsafe: {python_env_root}")
    interpreters = sorted(python_env_root.glob("*/bin/python"))
    if len(interpreters) != 1:
        raise BuildError(f"expected one installed IDF Python environment under {python_env_root}")
    interpreter = interpreters[0]
    environment_root = interpreter.parent.parent
    pyvenv = environment_root / "pyvenv.cfg"
    try:
        resolved_interpreter = interpreter.resolve(strict=True)
        if (environment_root.is_symlink() or interpreter.parent.is_symlink()
                or pyvenv.is_symlink() or not pyvenv.is_file()
                or not resolved_interpreter.is_file() or not os.access(resolved_interpreter, os.X_OK)):
            raise BuildError(f"recorded IDF Python environment is incomplete or unsafe: {environment_root}")
        result = subprocess.run(
            [str(interpreter), "-c", "import json,sys; print(json.dumps({"
             "'prefix':sys.prefix,'base_prefix':sys.base_prefix,'executable':sys.executable}))"],
            check=False, capture_output=True, text=True, timeout=max(1, min(5, ctx.remaining())),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise BuildError(f"cannot validate the recorded IDF Python environment: {exc}") from exc
    if result.returncode:
        raise BuildError(f"recorded IDF Python environment did not start: {result.stderr.strip()}")
    try:
        identity = json.loads(result.stdout)
        prefix = Path(identity["prefix"]).resolve(strict=True)
        base_prefix = Path(identity["base_prefix"]).resolve(strict=True)
        reported_executable = Path(identity["executable"]).resolve(strict=True)
    except (KeyError, OSError, TypeError, json.JSONDecodeError) as exc:
        raise BuildError("recorded IDF Python returned invalid environment identity") from exc
    if (prefix != environment_root.resolve(strict=True) or prefix == base_prefix
            or reported_executable != resolved_interpreter):
        raise BuildError("recorded Python is not the expected isolated IDF virtual environment")
    return interpreter


def _read_touch_sensor_fsm_state(
    python: Path, source: Path, manifest_path: Path, lockfile: Path,
    component_manifest_path: Path, ctx: BuildContext,
) -> dict[str, Any]:
    script = """\
import json, sys, yaml
from pathlib import Path
manifest_path, lock_path, component_manifest_path, dependency = sys.argv[1:]
manifest = yaml.safe_load(Path(manifest_path).read_text(encoding='utf-8')) or {}
lock = yaml.safe_load(Path(lock_path).read_text(encoding='utf-8')) if Path(lock_path).is_file() else {}
component = yaml.safe_load(Path(component_manifest_path).read_text(encoding='utf-8')) if Path(component_manifest_path).is_file() else {}
print(json.dumps({
    'requirement': manifest.get('dependencies', {}).get(dependency),
    'lock_entry': (lock or {}).get('dependencies', {}).get(dependency),
    'component_manifest': component or {},
}))
"""
    try:
        result = subprocess.run(
            [str(python), "-c", script, str(manifest_path), str(lockfile),
             str(component_manifest_path), TOUCH_SENSOR_FSM_COMPONENT],
            cwd=source, check=False, capture_output=True, text=True,
            timeout=max(1, ctx.remaining()),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise BuildError(f"cannot inspect main component manifest: {exc}") from exc
    if result.returncode:
        raise BuildError(f"cannot inspect touch_sensor_fsm inputs with IDF Python: {result.stderr.strip()}")
    try:
        state = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise BuildError("IDF Python returned invalid touch_sensor_fsm input data") from exc
    if not isinstance(state, dict):
        raise BuildError("IDF Python returned invalid touch_sensor_fsm input structure")
    return state


def _touch_sensor_fsm_lock_input(lockfile: Path) -> dict[str, Any]:
    """Return the lock's input state while rejecting links and non-regular files."""
    try:
        mode = lockfile.lstat().st_mode
    except FileNotFoundError:
        return {"state": "not_present", "sha256": None}
    except OSError as exc:
        raise BuildError(f"cannot inspect dependency lockfile safely: {lockfile}: {exc}") from exc
    if not stat.S_ISREG(mode):
        raise BuildError(f"dependency lockfile is unsafe (expected a regular file): {lockfile}")
    return {"state": "present", "sha256": sha256_file(lockfile)}


def _recorded_touch_sensor_fsm_lock_input(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or value.get("state") not in {"present", "not_present"}:
        raise BuildError("build manifest has an invalid touch_sensor_fsm dependency lock input state")
    digest = value.get("sha256")
    if value["state"] == "not_present":
        if digest is not None:
            raise BuildError("missing touch_sensor_fsm dependency lock input must have a null SHA-256")
    elif (not isinstance(digest, str) or len(digest) != 64
          or any(character not in "0123456789abcdef" for character in digest)):
        raise BuildError("present touch_sensor_fsm dependency lock input has an invalid SHA-256")
    return {"state": value["state"], "sha256": digest}


def _require_exact_touch_sensor_fsm_requirement(requirement: Any) -> bool:
    if isinstance(requirement, dict):
        return requirement == {
            "version": f"=={TOUCH_SENSOR_FSM_VERSION}",
            "override_path": TOUCH_SENSOR_FSM_OVERRIDE_PATH,
        }
    return False


def _touch_sensor_fsm_cached_component(ctx: BuildContext) -> Path:
    cache_root = Path(ctx.manifest.get("paths", {}).get(
        "idf_component_cache", CACHE_ROOT / "idf-component-cache",
    ))
    expected_root = CACHE_ROOT / "idf-component-cache"
    if cache_root != expected_root:
        raise BuildError("recorded IDF component cache is outside this driver's private cache")
    if cache_root.is_symlink() or not cache_root.is_dir():
        raise BuildError(f"expected a regular IDF component cache directory: {cache_root}")
    component = cache_root / TOUCH_SENSOR_FSM_CACHE_RELATIVE
    current = component
    while current != cache_root:
        if current.is_symlink() or not current.is_dir():
            raise BuildError(f"local dependency cache path is missing or unsafe: {current}")
        current = current.parent
    if _component_tree_has_symlink_or_special_file(component):
        raise BuildError(f"local dependency contains a symlink or special file: {component}")
    return component


def _touch_sensor_fsm_vendor_component(
    ctx: BuildContext, source: Path, cached_component: Path | None = None,
) -> tuple[Path, Path]:
    cached_component = cached_component or _touch_sensor_fsm_cached_component(ctx)
    vendor_root = source / "vendor"
    vendor_component = vendor_root / "touch_sensor_fsm"
    if vendor_root.is_symlink() or vendor_component.is_symlink():
        raise BuildError(f"local dependency vendor path is unsafe: {vendor_component}")
    if vendor_root.exists() and not vendor_root.is_dir():
        raise BuildError(f"local dependency vendor path is not a directory: {vendor_root}")
    if vendor_component.exists():
        if _component_tree_has_symlink_or_special_file(vendor_component):
            raise BuildError(f"local dependency vendor copy is unsafe: {vendor_component}")
    else:
        vendor_root.mkdir(parents=True, exist_ok=True)
        shutil.copytree(cached_component, vendor_component, symlinks=True)
        if _component_tree_has_symlink_or_special_file(vendor_component):
            raise BuildError(f"copied local dependency is unsafe: {vendor_component}")
    return cached_component, vendor_component


def _touch_sensor_fsm_hash_command(python: Path, component_dir: Path) -> list[str]:
    script = """\
import sys
from idf_component_tools.hash_tools.validate import validate_hash_eq_hashdir
validate_hash_eq_hashdir(sys.argv[1], sys.argv[2])
print('local touch_sensor_fsm native component hash verified')
"""
    return [str(python), "-c", script, str(component_dir), TOUCH_SENSOR_FSM_COMPONENT_HASH]


def _touch_sensor_fsm_manifest_command(python: Path, manifest_path: Path) -> list[str]:
    script = """\
import os, sys, tempfile
from pathlib import Path
from ruamel.yaml import YAML
manifest_path, dependency, version, override_path = sys.argv[1:]
path = Path(manifest_path)
yaml = YAML()
with path.open(encoding='utf-8') as stream:
    data = yaml.load(stream) or {}
dependencies = data.get('dependencies')
if not isinstance(dependencies, dict):
    raise SystemExit('main component manifest has no dependency mapping')
current = dependencies.get(dependency)
expected = {'version': f'=={version}', 'override_path': override_path}
if current is not None and current != expected and current != f'=={version}':
    raise SystemExit('main manifest already declares touch_sensor_fsm from a different source')
dependencies[dependency] = expected
fd, temp_name = tempfile.mkstemp(prefix=f'.{path.name}.', suffix='.tmp', dir=path.parent)
try:
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        yaml.dump(data, stream)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp_name, path)
except BaseException:
    try:
        os.unlink(temp_name)
    except FileNotFoundError:
        pass
    raise
"""
    return [
        str(python), "-c", script, str(manifest_path), TOUCH_SENSOR_FSM_COMPONENT,
        TOUCH_SENSOR_FSM_VERSION, TOUCH_SENSOR_FSM_OVERRIDE_PATH,
    ]


def ensure_touch_sensor_fsm_dependency_pin(ctx: BuildContext, source: Path) -> dict[str, Any]:
    metadata, metadata_sha256 = _load_touch_sensor_fsm_pin_metadata()
    build_stage = ctx.manifest.get("stages", {}).get("build", {})
    if build_stage.get("status") == "succeeded":
        raise BuildError("refusing to change dependency inputs after this build ID succeeded")
    recorded_policy = ctx.manifest.get("component_dependency_pin_policy")
    if build_stage.get("status") in {"failed", "timed_out", "interrupted"} and recorded_policy is None:
        raise BuildError(
            "this failed build cache predates the touch_sensor_fsm pin; use a new build ID "
            "to preserve its original dependency lock and failure record"
        )
    policy = {
        "component": TOUCH_SENSOR_FSM_COMPONENT,
        "version": TOUCH_SENSOR_FSM_VERSION,
        "component_hash": TOUCH_SENSOR_FSM_COMPONENT_HASH,
        "resolution_source": "local",
        "local_source_path": TOUCH_SENSOR_FSM_OVERRIDE_PATH,
        "cache_source_path": TOUCH_SENSOR_FSM_CACHE_SOURCE_PATH,
        "cache_source_access": "shared_read_only",
        "metadata_file": TOUCH_SENSOR_FSM_PIN_METADATA.as_posix(),
        "metadata_sha256": metadata_sha256,
        "idf_commit": IDF_COMMIT,
        "target": TARGET,
    }
    if recorded_policy is not None and recorded_policy != policy:
        raise BuildError("build manifest has a different touch_sensor_fsm dependency policy")
    if recorded_policy is None:
        ctx.manifest["component_dependency_pin_policy"] = policy
        ctx.save()

    manifest_path = source / "main/idf_component.yml"
    lockfile = source / "dependencies.lock"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise BuildError(f"main component manifest is missing or unsafe: {manifest_path}")
    current_lock_input = _touch_sensor_fsm_lock_input(lockfile)
    old_pin_record = ctx.manifest.get("component_dependency_pins", {}).get(TOUCH_SENSOR_FSM_COMPONENT)
    recorded_inputs = ctx.manifest.get("component_dependency_pin_inputs", {})
    if not isinstance(recorded_inputs, dict):
        raise BuildError("build manifest has invalid component dependency pin inputs")
    if TOUCH_SENSOR_FSM_COMPONENT in recorded_inputs:
        lock_input = _recorded_touch_sensor_fsm_lock_input(
            recorded_inputs[TOUCH_SENSOR_FSM_COMPONENT]
        )
    elif isinstance(old_pin_record, dict) and "previous_dependency_lock_state" in old_pin_record:
        lock_input = _recorded_touch_sensor_fsm_lock_input({
            "state": old_pin_record.get("previous_dependency_lock_state"),
            "sha256": old_pin_record.get("previous_dependency_lock_sha256"),
        })
    elif isinstance(old_pin_record, dict) and old_pin_record.get("previous_dependency_lock_sha256"):
        # Migrate manifests written before the explicit lock-state field.
        lock_input = _recorded_touch_sensor_fsm_lock_input({
            "state": "present",
            "sha256": old_pin_record["previous_dependency_lock_sha256"],
        })
    else:
        lock_input = current_lock_input
    ctx.manifest.setdefault("component_dependency_pin_inputs", {})[
        TOUCH_SENSOR_FSM_COMPONENT
    ] = lock_input
    ctx.save()

    python = _idf_python_for_manager(ctx)
    cached_component = _touch_sensor_fsm_cached_component(ctx)
    ctx.run(_touch_sensor_fsm_hash_command(python, cached_component), cwd=source)
    cached_component, component_dir = _touch_sensor_fsm_vendor_component(
        ctx, source, cached_component,
    )
    ctx.run(_touch_sensor_fsm_hash_command(python, component_dir), cwd=source)
    state = _read_touch_sensor_fsm_state(
        python, source, manifest_path, lockfile, component_dir / "idf_component.yml", ctx,
    )
    requirement = state.get("requirement")
    previous_entry = state.get("lock_entry") or {}
    if requirement is not None and requirement not in (
        f"=={TOUCH_SENSOR_FSM_VERSION}",
        {
            "version": f"=={TOUCH_SENSOR_FSM_VERSION}",
            "override_path": TOUCH_SENSOR_FSM_OVERRIDE_PATH,
        },
    ):
        raise BuildError("main manifest already declares touch_sensor_fsm from a different source")
    ctx.run(
        _touch_sensor_fsm_manifest_command(python, manifest_path), cwd=source, env=tools_env(ctx),
    )
    state = _read_touch_sensor_fsm_state(
        python, source, manifest_path, lockfile, component_dir / "idf_component.yml", ctx,
    )
    if not _require_exact_touch_sensor_fsm_requirement(state.get("requirement")):
        raise BuildError("IDF Python did not persist the exact local touch_sensor_fsm pin")
    pin = {
        **policy,
        "exact_requirement": metadata["exact_requirement"],
        "registry_url": TOUCH_SENSOR_FSM_REGISTRY,
        "resolution_source": "local",
        "local_source_path": TOUCH_SENSOR_FSM_OVERRIDE_PATH,
        "cache_source_path": TOUCH_SENSOR_FSM_CACHE_SOURCE_PATH,
        "cache_source_access": "shared_read_only",
        "registry_reference": metadata["registry_reference"],
        "status": "resolving",
        "previous_dependency_lock_state": lock_input["state"],
        "previous_dependency_lock_sha256": lock_input["sha256"],
        "previous_locked_version": (
            old_pin_record.get("previous_locked_version")
            if isinstance(old_pin_record, dict) and "previous_locked_version" in old_pin_record
            else previous_entry.get("version")
        ),
        "previous_locked_component_hash": (
            old_pin_record.get("previous_locked_component_hash")
            if isinstance(old_pin_record, dict) and "previous_locked_component_hash" in old_pin_record
            else previous_entry.get("component_hash")
        ),
        "input_dependency_lock_state": lock_input["state"],
        "input_dependency_lock_sha256": lock_input["sha256"],
    }
    ctx.manifest.setdefault("component_dependency_pins", {})[TOUCH_SENSOR_FSM_COMPONENT] = pin
    ctx.save()
    return pin


def _record_touch_sensor_fsm_lock_observation(
    ctx: BuildContext, source: Path, pin: dict[str, Any],
) -> dict[str, Any]:
    """Persist the observed lock state even if configure or validation fails."""
    lockfile = source / "dependencies.lock"
    observed_input = _touch_sensor_fsm_lock_input(lockfile)
    observed = {
        **pin,
        "status": "resolving",
        "resolved_dependency_lock_state": observed_input["state"],
        "resolved_dependency_lock_sha256": observed_input["sha256"],
        "lock_observed_at": utc_now(),
    }
    ctx.manifest.setdefault("component_dependency_pins", {})[TOUCH_SENSOR_FSM_COMPONENT] = observed
    ctx.save()
    return observed


def _touch_sensor_fsm_validator_command(
    python: Path, manifest_path: Path, lockfile: Path, component_dir: Path,
) -> list[str]:
    script = """\
import os, stat, sys, yaml
from pathlib import Path
from idf_component_tools.hash_tools.validate import validate_hash_eq_hashdir
manifest_path, lock_path, component_path, name, version, digest, override_path, cached_path = sys.argv[1:]
manifest = yaml.safe_load(Path(manifest_path).read_text(encoding='utf-8')) or {}
requirement = manifest.get('dependencies', {}).get(name)
if requirement != {'version': f'=={version}', 'override_path': override_path}:
    raise SystemExit('main manifest does not contain the exact local dependency override')
lock = yaml.safe_load(Path(lock_path).read_text(encoding='utf-8')) or {}
record = lock.get('dependencies', {}).get(name) or {}
source = record.get('source') or {}
if source.get('type') != 'local' or not source.get('path'):
    raise SystemExit('locked dependency source is not local')
locked_path = Path(source['path'])
if not locked_path.is_absolute():
    locked_path = Path(lock_path).parent / locked_path
expected_path = Path(component_path)
if locked_path.resolve(strict=True) != expected_path.resolve(strict=True):
    raise SystemExit('locked local dependency path differs from the pinned component cache path')
if str(record.get('version')) != version:
    raise SystemExit('locked local dependency version does not match the pin')
targets = record.get('targets')
if not isinstance(targets, list) or 'esp32s31' not in targets:
    raise SystemExit('locked local dependency does not declare the required esp32s31 target')
component = expected_path
for current, directories, files in os.walk(component, followlinks=False):
    for entry in directories + files:
        candidate = Path(current) / entry
        mode = candidate.lstat().st_mode
        if stat.S_ISLNK(mode) or not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
            raise SystemExit('local dependency contains a symlink or special file')
component_manifest = yaml.safe_load((component / 'idf_component.yml').read_text(encoding='utf-8')) or {}
if str(component_manifest.get('version')) != version:
    raise SystemExit('local component manifest version does not match the pin')
if 'esp32s31' not in component_manifest.get('targets', []):
    raise SystemExit('local component manifest does not declare the required target')
validate_hash_eq_hashdir(str(component), digest)
validate_hash_eq_hashdir(cached_path, digest)
print('exact local dependency source, version, target, path, and native hashes verified')
"""
    return [
        str(python), "-c", script, str(manifest_path), str(lockfile), str(component_dir),
        TOUCH_SENSOR_FSM_COMPONENT, TOUCH_SENSOR_FSM_VERSION,
        TOUCH_SENSOR_FSM_COMPONENT_HASH, TOUCH_SENSOR_FSM_OVERRIDE_PATH,
        str(CACHE_ROOT / "idf-component-cache" / TOUCH_SENSOR_FSM_CACHE_RELATIVE),
    ]


def verify_touch_sensor_fsm_dependency(
    ctx: BuildContext, source: Path, pin: dict[str, Any] | None = None,
) -> dict[str, Any]:
    metadata, metadata_sha256 = _load_touch_sensor_fsm_pin_metadata()
    policy = ctx.manifest.get("component_dependency_pin_policy")
    expected_policy = {
        "component": TOUCH_SENSOR_FSM_COMPONENT,
        "version": TOUCH_SENSOR_FSM_VERSION,
        "component_hash": TOUCH_SENSOR_FSM_COMPONENT_HASH,
        "resolution_source": "local",
        "local_source_path": TOUCH_SENSOR_FSM_OVERRIDE_PATH,
        "cache_source_path": TOUCH_SENSOR_FSM_CACHE_SOURCE_PATH,
        "cache_source_access": "shared_read_only",
        "metadata_file": TOUCH_SENSOR_FSM_PIN_METADATA.as_posix(),
        "metadata_sha256": metadata_sha256,
        "idf_commit": IDF_COMMIT,
        "target": TARGET,
    }
    if policy != expected_policy:
        raise BuildError("build manifest does not record the pinned touch_sensor_fsm input policy")
    manifest_path = source / "main/idf_component.yml"
    lockfile = source / "dependencies.lock"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise BuildError(f"required dependency input is missing or unsafe: {manifest_path}")
    lock_input = _touch_sensor_fsm_lock_input(lockfile)
    if lock_input["state"] != "present":
        raise BuildError(f"required dependency input is missing or unsafe: {lockfile}")
    cached_component, component_dir = _touch_sensor_fsm_vendor_component(ctx, source)
    python = _idf_python_for_manager(ctx)
    ctx.run(
        _touch_sensor_fsm_validator_command(python, manifest_path, lockfile, component_dir),
        cwd=source, env=tools_env(ctx),
    )
    record = {
        **(pin or policy),
        "status": "verified",
        "version": TOUCH_SENSOR_FSM_VERSION,
        "component_hash": TOUCH_SENSOR_FSM_COMPONENT_HASH,
        "resolution_source": "local",
        "local_source_path": TOUCH_SENSOR_FSM_OVERRIDE_PATH,
        "cache_source_path": TOUCH_SENSOR_FSM_CACHE_SOURCE_PATH,
        "cache_source_access": "shared_read_only",
        "exact_requirement": metadata["exact_requirement"],
        "registry_url": TOUCH_SENSOR_FSM_REGISTRY,
        "registry_reference": metadata["registry_reference"],
        "dependency_lock": "dependencies.lock",
        "dependency_lock_sha256": sha256_file(lockfile),
        "resolved_dependency_lock_sha256": sha256_file(lockfile),
        "main_manifest": "main/idf_component.yml",
        "main_manifest_sha256": sha256_file(manifest_path),
        "component_manifest_sha256": sha256_file(component_dir / "idf_component.yml"),
        "integrity": "shared cache and build vendor trees verified with native component hash before and after resolution",
        "verified_at": utc_now(),
    }
    return record


def run_configure(ctx: BuildContext) -> None:
    source = require_source(ctx)
    if ctx.manifest.get("stages", {}).get("tools", {}).get("status") != "succeeded":
        raise BuildError("tools stage has not completed")
    pin = ensure_touch_sensor_fsm_dependency_pin(ctx, source)
    command, env = idf_shell_command(ctx, ["bmgr", "-c", "./boards", "-b", "esp_mosaico"], source)
    try:
        ctx.run(command, cwd=source, env=env)
        reconfigure_command, reconfigure_env = idf_shell_command(ctx, ["reconfigure"], source)
        ctx.run(reconfigure_command, cwd=source, env=reconfigure_env)
    finally:
        pin = _record_touch_sensor_fsm_lock_observation(ctx, source, pin)
    pin = verify_touch_sensor_fsm_dependency(ctx, source, pin)
    ctx.manifest.setdefault("component_dependency_pins", {})[TOUCH_SENSOR_FSM_COMPONENT] = pin
    ctx.manifest["stages"]["configure"] = {"status": "succeeded", "completed_at": utc_now()}
    ctx.manifest["paths"]["build"] = str(source / "build")
    ctx.save()
    print("Board configuration completed with verified touch_sensor_fsm pin", flush=True)


def _load_mcpwm_sdk_patch_inputs() -> tuple[Path, Path, dict[str, Any], dict[str, Any]]:
    metadata_path = REPO_ROOT / MCPWM_PATCH_METADATA
    patch_path = REPO_ROOT / MCPWM_PATCH_FILE
    if metadata_path.is_symlink() or not metadata_path.is_file():
        raise BuildError(f"MCPWM SDK patch provenance is missing or unsafe: {metadata_path}")
    if patch_path.is_symlink() or not patch_path.is_file():
        raise BuildError(f"MCPWM SDK patch is missing or unsafe: {patch_path}")

    metadata = load_json(metadata_path)
    patch_digest = sha256_file(patch_path)
    if patch_digest != MCPWM_PATCH_SHA256 or metadata.get("patch_sha256") != patch_digest:
        raise BuildError("MCPWM SDK patch SHA-256 does not match its pinned provenance")
    if metadata.get("patch_file") != MCPWM_PATCH_FILE.as_posix():
        raise BuildError("MCPWM SDK patch provenance names a different patch file")

    target = metadata.get("target")
    if not isinstance(target, dict):
        raise BuildError("MCPWM SDK patch provenance is missing its target identity")
    if (target.get("repository") != IDF_URL
            or target.get("required_commit") != IDF_COMMIT):
        raise BuildError("MCPWM SDK patch provenance does not match the pinned ESP-IDF checkout")
    recorded_files = target.get("files")
    if not isinstance(recorded_files, list):
        raise BuildError("MCPWM SDK patch provenance is missing its target file hashes")
    file_hashes: dict[str, dict[str, str]] = {}
    for record in recorded_files:
        if not isinstance(record, dict):
            raise BuildError("MCPWM SDK patch provenance contains an invalid file record")
        relative = record.get("path")
        if not isinstance(relative, str) or relative in file_hashes:
            raise BuildError("MCPWM SDK patch provenance contains a duplicate or invalid file path")
        file_hashes[relative] = {
            "preimage_sha256": record.get("preimage_sha256"),
            "postimage_sha256": record.get("postimage_sha256"),
        }
    if file_hashes != MCPWM_PATCH_FILES:
        raise BuildError("MCPWM SDK patch provenance file hashes differ from the driver's pin")

    upstream = metadata.get("upstream_reference")
    if not isinstance(upstream, dict) or upstream.get("commit") != MCPWM_PATCH_UPSTREAM_COMMIT:
        raise BuildError("MCPWM SDK patch provenance does not name the reviewed upstream commit")
    return metadata_path, patch_path, metadata, upstream


def apply_mcpwm_sdk_backport(ctx: BuildContext) -> dict[str, Any]:
    """Apply the recorded MCPWM accessor backport only to the exact pinned SDK."""
    idf = idf_path(ctx)
    if idf.is_symlink() or not idf.is_dir():
        raise BuildError(f"ESP-IDF checkout is missing or unsafe: {idf}")
    metadata_path, patch_path, metadata, upstream = _load_mcpwm_sdk_patch_inputs()

    actual_commit = git(ctx, ["rev-parse", "HEAD"], cwd=idf)
    if actual_commit != IDF_COMMIT:
        raise BuildError(
            f"refusing MCPWM SDK backport on a different ESP-IDF commit: "
            f"expected {IDF_COMMIT}, got {actual_commit}"
        )

    actual_hashes: dict[str, str] = {}
    for relative in MCPWM_PATCH_FILES:
        target_path = idf / relative
        if target_path.is_symlink() or not target_path.is_file():
            raise BuildError(f"MCPWM SDK patch target is missing or unsafe: {target_path}")
        for parent in target_path.parents:
            if parent == idf:
                break
            if parent.is_symlink():
                raise BuildError(f"MCPWM SDK patch target traverses a symlink: {target_path}")
        actual_hashes[relative] = sha256_file(target_path)

    preimage_hashes = {
        path: spec["preimage_sha256"] for path, spec in MCPWM_PATCH_FILES.items()
    }
    postimage_hashes = {
        path: spec["postimage_sha256"] for path, spec in MCPWM_PATCH_FILES.items()
    }
    if actual_hashes == postimage_hashes:
        status = "already_present"
    elif actual_hashes == preimage_hashes:
        status = "applying"
    else:
        details = ", ".join(
            f"{path}={actual_hashes[path]}" for path in sorted(actual_hashes)
        )
        raise BuildError(
            "MCPWM SDK patch targets are mixed or differ from both recorded states; "
            f"preserving checkout ({details})"
        )

    record = {
        "session_id": ctx.session_id,
        "status": status,
        "verified_at": utc_now(),
        "patch_file": MCPWM_PATCH_FILE.as_posix(),
        "patch_sha256": sha256_file(patch_path),
        "provenance_file": MCPWM_PATCH_METADATA.as_posix(),
        "provenance_sha256": sha256_file(metadata_path),
        "idf_repository": IDF_URL,
        "idf_commit": IDF_COMMIT,
        "upstream_reference": upstream,
        "files": MCPWM_PATCH_FILES,
    }
    ctx.manifest["mcpwm_sdk_backport"] = record
    ctx.save()

    if status == "applying":
        ctx.run(["git", "apply", "--check", str(patch_path)], cwd=idf)
        ctx.run(["git", "apply", str(patch_path)], cwd=idf)
        for relative, expected in postimage_hashes.items():
            actual = sha256_file(idf / relative)
            if actual != expected:
                raise BuildError(
                    f"MCPWM SDK backport produced an unexpected file hash: {relative}"
                )
        record["status"] = "applied"
        record["verified_at"] = utc_now()
        ctx.manifest["mcpwm_sdk_backport"] = record
        ctx.save()
    return record


def run_build(ctx: BuildContext) -> None:
    source = require_source(ctx)
    if ctx.manifest.get("stages", {}).get("configure", {}).get("status") != "succeeded":
        raise BuildError("configure stage has not completed")
    pin = ensure_touch_sensor_fsm_dependency_pin(ctx, source)
    command, env = idf_shell_command(ctx, ["reconfigure"], source)
    try:
        ctx.run(command, cwd=source, env=env)
    finally:
        pin = _record_touch_sensor_fsm_lock_observation(ctx, source, pin)
    pin = verify_touch_sensor_fsm_dependency(ctx, source, pin)
    ctx.manifest.setdefault("component_dependency_pins", {})[TOUCH_SENSOR_FSM_COMPONENT] = pin
    ctx.manifest["stages"]["configure"] = {
        "status": "succeeded", "completed_at": utc_now(),
        "reason": "dependency pin verified by reconfigure before build",
    }
    ctx.save()
    apply_mcpwm_sdk_backport(ctx)
    command, env = idf_shell_command(ctx, ["-j", "4", "build"], source)
    ctx.run(command, cwd=source, env=env)
    ctx.manifest["stages"]["build"] = {"status": "succeeded", "completed_at": utc_now()}
    ctx.save()
    print("Firmware build completed without flash/monitor commands", flush=True)


def _component_tree_has_symlink_or_special_file(root: Path) -> bool:
    """Reject links and non-regular entries before hashing or moving a component."""
    if root.is_symlink() or not root.is_dir():
        return True
    for current, directories, files in os.walk(root, topdown=True, followlinks=False):
        for name in directories + files:
            path = Path(current) / name
            if path.is_symlink():
                return True
            if path.is_dir():
                continue
            if not path.is_file():
                return True
    return False


def _component_hash_validator_command(
    python: Path, lockfile: Path, managed_component: Path, cached_component: Path,
) -> list[str]:
    """Build a read-only verifier using the pinned IDF venv's YAML and hash APIs."""
    script = """\
import sys
from pathlib import Path
import yaml
from idf_component_tools.hash_tools.validate import validate_hash_eq_hashdir

lock_path, managed_path, cached_path, component, registry, version, expected_hash = sys.argv[1:]
lock_data = yaml.safe_load(Path(lock_path).read_text(encoding='utf-8'))
locked = lock_data['dependencies'][component]
source = locked['source']
if source.get('type') != 'service' or source.get('registry_url', '').rstrip('/') != registry.rstrip('/'):
    raise SystemExit('locked component source is not the expected Espressif registry service')
if str(locked.get('version')) != version or locked.get('component_hash') != expected_hash:
    raise SystemExit('locked component version or hash does not match the repair identity')
manifest = yaml.safe_load((Path(managed_path) / 'idf_component.yml').read_text(encoding='utf-8'))
if str(manifest.get('version')) != version:
    raise SystemExit('managed component manifest version does not match the repair identity')
cached_manifest = yaml.safe_load((Path(cached_path) / 'idf_component.yml').read_text(encoding='utf-8'))
if str(cached_manifest.get('version')) != version:
    raise SystemExit('cached component manifest version does not match the repair identity')
validate_hash_eq_hashdir(managed_path, expected_hash)
validate_hash_eq_hashdir(cached_path, expected_hash)
print('locked source, version, and component hashes verified')
"""
    return [
        str(python), "-c", script, str(lockfile), str(managed_component),
        str(cached_component), REPAIR_COMPONENT, REPAIR_COMPONENT_REGISTRY,
        REPAIR_COMPONENT_VERSION, REPAIR_COMPONENT_HASH,
    ]


def _repair_component_paths(ctx: BuildContext, source: Path) -> tuple[Path, Path, Path]:
    lockfile = source / "dependencies.lock"
    managed_root = source / "managed_components"
    managed_component = managed_root / REPAIR_COMPONENT_DIR
    if lockfile.is_symlink() or not lockfile.is_file():
        raise BuildError(f"expected a regular dependencies.lock: {lockfile}")
    if managed_root.is_symlink() or not managed_root.is_dir():
        raise BuildError(f"expected a regular managed_components directory: {managed_root}")
    if _component_tree_has_symlink_or_special_file(managed_component):
        raise BuildError(f"component path contains a symlink or non-regular entry: {managed_component}")

    missing_metadata = [name for name in (".component_hash", "CHECKSUMS.json")
                        if not (managed_component / name).exists()]
    if len(missing_metadata) != 2:
        raise BuildError(
            f"repair requires both component integrity metadata files to be missing: {managed_component}"
        )

    cache_root = Path(ctx.manifest.get("paths", {}).get("idf_component_cache", ""))
    expected_cache_root = CACHE_ROOT / "idf-component-cache"
    if not cache_root or cache_root.resolve() != expected_cache_root.resolve():
        raise BuildError("recorded IDF component cache is outside this driver's private cache")
    if cache_root.is_symlink() or not cache_root.is_dir():
        raise BuildError(f"expected a regular IDF component cache directory: {cache_root}")
    cached_name = f"{REPAIR_COMPONENT_DIR}_{REPAIR_COMPONENT_VERSION}_{REPAIR_COMPONENT_HASH[:8]}"
    cached_matches = []
    for service_root in cache_root.iterdir():
        if not service_root.name.startswith("service_"):
            continue
        if service_root.is_symlink():
            raise BuildError(f"refusing symlinked IDF component cache path: {service_root}")
        candidate = service_root / cached_name
        if candidate.exists() or candidate.is_symlink():
            cached_matches.append(candidate)
    if len(cached_matches) != 1 or _component_tree_has_symlink_or_special_file(cached_matches[0]):
        raise BuildError("expected exactly one regular cached copy of the locked component")
    return lockfile, managed_component, cached_matches[0]


def _idf_python_for_repair(ctx: BuildContext) -> Path:
    tools_root = Path(ctx.manifest.get("paths", {}).get("idf_tools", ""))
    expected_tools_root = CACHE_ROOT / "idf-tools"
    if not tools_root or tools_root.resolve() != expected_tools_root.resolve():
        raise BuildError("recorded IDF tools path is outside this driver's private cache")
    python_env_root = tools_root / "python_env"
    interpreters = sorted(python_env_root.glob("*/bin/python"))
    if len(interpreters) != 1 or not interpreters[0].is_file():
        raise BuildError(f"expected one installed IDF Python environment under {python_env_root}")
    return interpreters[0]


def run_repair_component(ctx: BuildContext, component: str) -> None:
    if component != REPAIR_COMPONENT:
        raise BuildError(f"repair-component only supports {REPAIR_COMPONENT}")
    if ctx.manifest.get("stages", {}).get("tools", {}).get("status") != "succeeded":
        raise BuildError("tools stage has not completed")
    if ctx.manifest.get("stages", {}).get("configure", {}).get("status") != "succeeded":
        raise BuildError("configure stage has not completed")
    source = require_source(ctx)
    lockfile, managed_component, cached_component = _repair_component_paths(ctx, source)
    python = _idf_python_for_repair(ctx)
    ctx.run(
        _component_hash_validator_command(python, lockfile, managed_component, cached_component),
        cwd=source,
    )

    ensure_real_directory(CACHE_ROOT, create=False)
    quarantine_root = CACHE_ROOT / "component-quarantine"
    ensure_real_directory(quarantine_root, create=True)
    build_quarantine_root = quarantine_root / ctx.build_id
    ensure_real_directory(build_quarantine_root, create=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    quarantine_dir = build_quarantine_root / f"{REPAIR_COMPONENT_DIR}-{stamp}-{uuid.uuid4().hex[:12]}"
    quarantine_dir.mkdir(mode=0o700)
    destination = quarantine_dir / REPAIR_COMPONENT_DIR
    record = {
        "format": 1,
        "status": "prepared",
        "created_at": utc_now(),
        "session_id": ctx.session_id,
        "build_id": ctx.build_id,
        "component": REPAIR_COMPONENT,
        "version": REPAIR_COMPONENT_VERSION,
        "component_hash": REPAIR_COMPONENT_HASH,
        "source": str(managed_component),
        "destination": str(destination),
        "missing_metadata": [".component_hash", "CHECKSUMS.json"],
        "integrity": "verified by ESP-IDF's validate_hash_eq_hashdir before move",
    }
    atomic_json(quarantine_dir / "manifest.json", record)
    if destination.exists() or destination.is_symlink():
        raise BuildError(f"refusing to overwrite quarantine destination: {destination}")
    os.replace(managed_component, destination)
    record["status"] = "quarantined"
    record["quarantined_at"] = utc_now()
    atomic_json(quarantine_dir / "manifest.json", record)
    if managed_component.exists() or not destination.is_dir() or destination.is_symlink():
        raise BuildError("component quarantine move did not preserve the expected source and destination state")
    ctx.manifest["paths"]["component_quarantine"] = str(quarantine_dir)
    ctx.manifest["stages"]["repair-component"] = {
        "status": "succeeded",
        "completed_at": record["quarantined_at"],
        "component": REPAIR_COMPONENT,
        "version": REPAIR_COMPONENT_VERSION,
        "component_hash": REPAIR_COMPONENT_HASH,
        "quarantine": str(quarantine_dir),
    }
    ctx.save()
    print(f"Quarantined incomplete managed component without deleting it: {destination}", flush=True)


def safe_build_file(build_dir: Path, relative: str) -> Path:
    candidate = Path(relative)
    if (candidate.is_absolute() or ".." in candidate.parts
            or PureWindowsPath(relative).drive or "\\" in relative):
        raise BuildError(f"unsafe path in generated build manifest: {relative}")
    path = (build_dir / candidate).resolve()
    if build_dir.resolve() not in path.parents or path.is_symlink() or not path.is_file():
        raise BuildError(f"invalid generated build file path: {relative}")
    return path


def collect_flash_outputs(build_dir: Path) -> dict[str, Any]:
    flasher_path = build_dir / "flasher_args.json"
    flash_args_path = build_dir / "flash_args"
    if not flasher_path.is_file() or not flash_args_path.is_file():
        raise BuildError("build is missing flasher_args.json or flash_args; refusing to claim package completeness")
    flasher_data = load_json(flasher_path)
    flash_files = flasher_data.get("flash_files")
    if not isinstance(flash_files, dict) or not flash_files:
        raise BuildError("generated flasher_args.json has no flash_files")
    for relative in flash_files.values():
        if not isinstance(relative, str):
            raise BuildError("generated flash_files entry is not a path")
        safe_build_file(build_dir, relative)
    partition_table = flasher_data.get("partition-table", {}).get("file")
    if not isinstance(partition_table, str):
        raise BuildError("generated flasher_args.json has no partition table")
    safe_build_file(build_dir, partition_table)
    recovery_manifest = build_dir / "recovery/bundle/manifest.json"
    if recovery_manifest.is_symlink() or not recovery_manifest.is_file():
        raise BuildError("retained recovery build output is missing; package stage will not alter project behavior")
    load_json(recovery_manifest)
    return {
        "flasher_args": flasher_data,
        "flash_args": flash_args_path.read_text(encoding="utf-8"),
        "partition_table_binary": partition_table,
    }


def stage_official_package_inputs(
    build_dir: Path, flash_manifest: dict[str, Any], staging_dir: Path,
) -> dict[str, Any]:
    """Create a package-only build view with the recovery manifest at the pinned packager path."""
    if staging_dir.exists() or staging_dir.is_symlink():
        raise BuildError(f"refusing to reuse package staging directory: {staging_dir}")
    staging_dir.mkdir(parents=True)

    flasher_data = flash_manifest.get("flasher_args")
    flash_files = flasher_data.get("flash_files") if isinstance(flasher_data, dict) else None
    if not isinstance(flash_files, dict) or not flash_files:
        raise BuildError("cannot stage official package inputs without generated flash_files")

    relative_paths = {"flasher_args.json", "flash_args", "config/sdkconfig.json",
                      flash_manifest.get("partition_table_binary")}
    for relative in flash_files.values():
        if not isinstance(relative, str):
            raise BuildError("generated flash_files entry is not a path")
        relative_paths.add(relative)
    if not all(isinstance(relative, str) and relative for relative in relative_paths):
        raise BuildError("official package input path is missing or invalid")

    for relative in sorted(relative_paths):
        source = safe_build_file(build_dir, relative)
        destination = staging_dir / Path(relative)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        source_hash = sha256_file(source)
        if destination.stat().st_size != source.stat().st_size or sha256_file(destination) != source_hash:
            raise BuildError(f"staged official package input differs from its validated source: {relative}")

    bundle_manifest_relative = "recovery/bundle/manifest.json"
    bundle_manifest_path = safe_build_file(build_dir, bundle_manifest_relative)
    recovery_manifest = load_json(bundle_manifest_path)
    version = recovery_manifest.get("version")
    compatibility = recovery_manifest.get("compatibility")
    images = recovery_manifest.get("images")
    recovery_image = images.get("recovery") if isinstance(images, dict) else None
    if (not isinstance(version, str) or not version
            or not isinstance(compatibility, dict) or not compatibility
            or not isinstance(recovery_image, dict)):
        raise BuildError("validated recovery manifest lacks package metadata fields")
    recovery_file = recovery_image.get("file")
    recovery_sha256 = recovery_image.get("sha256")
    recovery_size = recovery_image.get("size")
    recovery_relative = PurePosixPath(recovery_file) if isinstance(recovery_file, str) else None
    if (recovery_relative is None or recovery_relative.is_absolute()
            or not recovery_relative.parts or ".." in recovery_relative.parts
            or "\\" in recovery_file or PureWindowsPath(recovery_file).drive
            or not isinstance(recovery_sha256, str)
            or not re.fullmatch(r"[0-9a-f]{64}", recovery_sha256)
            or not isinstance(recovery_size, int) or isinstance(recovery_size, bool)
            or recovery_size <= 0):
        raise BuildError("validated recovery manifest has an unsafe or invalid recovery image record")
    recovery_path = safe_build_file(
        build_dir, (PurePosixPath("recovery/bundle") / recovery_relative).as_posix(),
    )
    if recovery_path.stat().st_size != recovery_size or sha256_file(recovery_path) != recovery_sha256:
        raise BuildError("staged recovery image no longer matches its validated manifest")

    # The pinned packager expects build/recovery/manifest.json; CMake's retained-
    # recovery target stages the same validated manifest under recovery/bundle.
    # Copy bytes unchanged into an isolated package view instead of altering either source.
    packager_manifest = staging_dir / "recovery/manifest.json"
    packager_manifest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(bundle_manifest_path, packager_manifest)
    manifest_sha256 = sha256_file(bundle_manifest_path)
    if sha256_file(packager_manifest) != manifest_sha256:
        raise BuildError("staged recovery manifest is not byte-identical to its validated source")
    return {
        "source_path": bundle_manifest_relative,
        "packager_path": "recovery/manifest.json",
        "manifest_sha256": manifest_sha256,
        "recovery_sha256": recovery_sha256,
        "schema_version": recovery_manifest.get("schema_version"),
        "adaptation": "byte-identical manifest in isolated package build view",
    }


def collect_firmware_binary_outputs(build_dir: Path) -> list[Path]:
    """Return regular in-tree ELF/BIN outputs; unrelated tool symlinks are not artifacts."""
    if build_dir.is_symlink() or not build_dir.is_dir():
        raise BuildError(f"firmware build output is not a regular directory: {build_dir}")
    build_root = build_dir.resolve()
    selected = []
    for path in sorted(build_dir.rglob("*")):
        if path.suffix.lower() not in {".bin", ".elf"}:
            continue
        if path.is_symlink():
            raise BuildError(f"firmware image output is a symlink; refusing to archive: {path}")
        if not path.is_file():
            continue
        resolved = path.resolve()
        if build_root not in resolved.parents:
            raise BuildError(f"firmware image output escapes build tree: {path}")
        selected.append(path)
    return selected


def run_package(ctx: BuildContext) -> None:
    source = require_source(ctx)
    if ctx.manifest.get("stages", {}).get("build", {}).get("status") != "succeeded":
        raise BuildError("build stage has not completed")
    pin_record = verify_touch_sensor_fsm_dependency(ctx, source)
    ctx.manifest.setdefault("component_dependency_pins", {})[TOUCH_SENSOR_FSM_COMPONENT] = pin_record
    ctx.save()
    backport_record = ctx.manifest.get("mcpwm_sdk_backport")
    if (not isinstance(backport_record, dict)
            or backport_record.get("status") not in {"applied", "already_present"}
            or backport_record.get("idf_commit") != IDF_COMMIT
            or backport_record.get("patch_sha256") != MCPWM_PATCH_SHA256):
        raise BuildError("verified MCPWM SDK backport provenance is missing from the build manifest")
    build_dir = source / "build"
    flash_manifest = collect_flash_outputs(build_dir)
    artifacts_dir = ARTIFACTS_ROOT / ctx.build_id
    ensure_real_directory(ARTIFACTS_ROOT, create=True)
    if artifacts_dir.exists() or artifacts_dir.is_symlink():
        raise BuildError(f"refusing to overwrite existing firmware artifact directory: {artifacts_dir}")
    temp_dir = Path(tempfile.mkdtemp(prefix=f".{ctx.build_id}.package-", dir=ARTIFACTS_ROOT))
    try:
        package_view_dir = temp_dir / ".package-inputs"
        package_input_adaptation = stage_official_package_inputs(
            build_dir, flash_manifest, package_view_dir,
        )
        package_input_adaptation["build_view"] = ".package-inputs"
        package_input_adaptation["retained_in_artifact"] = False
        official_output = temp_dir / ".official-output"
        env = tools_env(ctx)
        env.update({"FIRMWARE_BUILD_DIR": str(package_view_dir), "FIRMWARE_OUTPUT_DIR": str(official_output)})
        package_script = source / "tools/package_firmware.py"
        shell = 'source "$IDF_PATH/export.sh" && exec python "$PACKAGE_SCRIPT"'
        env["PACKAGE_SCRIPT"] = str(package_script)
        ctx.run(["/bin/bash", "--noprofile", "--norc", "-c", shell], cwd=source, env=env)

        files: list[dict[str, Any]] = []
        # Preserve all real ELF/BIN outputs plus the official archive/metadata.
        selected = collect_firmware_binary_outputs(build_dir)
        selected.extend(path for path in official_output.glob("*.tar.gz") if path.is_file())
        selected.extend(path for path in official_output.glob("*.json") if path.is_file())
        if not selected:
            raise BuildError("no verified firmware image outputs were produced")
        raw_root = temp_dir / "raw"
        for path in selected:
            if official_output in path.parents:
                relative = Path("official-package") / path.name
                destination = temp_dir / relative
            else:
                relative = Path("build") / path.relative_to(build_dir)
                destination = temp_dir / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination)
            files.append({
                "path": relative.as_posix(),
                "size": destination.stat().st_size,
                "sha256": sha256_file(destination),
            })
        shutil.copy2(build_dir / "flasher_args.json", temp_dir / "flasher_args.json")
        shutil.copy2(build_dir / "flash_args", temp_dir / "flash_args")
        shutil.copy2(build_dir / flash_manifest["partition_table_binary"], temp_dir / "partition-table.bin")
        files.extend([
            {
                "path": name,
                "size": (temp_dir / name).stat().st_size,
                "sha256": sha256_file(temp_dir / name),
            }
            for name in ("flasher_args.json", "flash_args", "partition-table.bin")
        ])
        manifest = {
            "format": 1,
            "build_id": ctx.build_id,
            "session_id": ctx.session_id,
            "created_at": utc_now(),
            "source": {"url": UPSTREAM_URL, "commit": UPSTREAM_COMMIT},
            "submodules": ctx.manifest.get("submodules", {}),
            "esp_idf": {"version_label": IDF_TAG, "commit": IDF_COMMIT, "target": TARGET},
            "patch_sha256": ctx.manifest["patch_sha256"],
            "component_dependency_pins": ctx.manifest.get("component_dependency_pins", {}),
            "mcpwm_sdk_backport": backport_record,
            "package_input_adaptation": package_input_adaptation,
            "files": files,
            "flash_args": flash_manifest["flash_args"],
            "flasher_args": flash_manifest["flasher_args"],
            "partition_table_binary": {
                "path": "partition-table.bin",
                "size": (temp_dir / "partition-table.bin").stat().st_size,
                "sha256": sha256_file(temp_dir / "partition-table.bin"),
            },
            "merged_bin": "not produced or claimed",
            "device_operations": "none; no flash, monitor, erase, reset, or upload command is invoked",
        }
        atomic_json(temp_dir / "manifest.json", manifest)
        shutil.rmtree(package_view_dir)
        if artifacts_dir.exists():
            raise BuildError(f"artifact directory appeared while packaging; preserving both: {artifacts_dir}")
        os.replace(temp_dir, artifacts_dir)
    except BaseException:
        # Keep partial evidence in cache; never delete or overwrite it.
        raise
    ctx.manifest["paths"]["artifacts"] = str(artifacts_dir)
    ctx.manifest["stages"]["package"] = {"status": "succeeded", "completed_at": utc_now()}
    ctx.save()
    print(f"Immutable firmware archive written to {artifacts_dir}", flush=True)


def verify_artifact_manifest(artifacts_dir: Path) -> dict[str, Any]:
    manifest = load_json(artifacts_dir / "manifest.json")
    for record in manifest.get("files", []):
        path = safe_build_file(artifacts_dir, record["path"])
        if path.stat().st_size != record["size"] or sha256_file(path) != record["sha256"]:
            raise BuildError(f"artifact hash verification failed: {path}")
    table = manifest.get("partition_table_binary", {})
    table_path = safe_build_file(artifacts_dir, table.get("path", ""))
    if table_path.stat().st_size != table.get("size") or sha256_file(table_path) != table.get("sha256"):
        raise BuildError("partition table artifact hash verification failed")
    for name in ("flash_args", "flasher_args.json"):
        if not (artifacts_dir / name).is_file():
            raise BuildError(f"artifact archive is incomplete: missing {name}")
    return manifest


def run_inspect(ctx: BuildContext) -> None:
    artifact_path = ctx.manifest.get("paths", {}).get("artifacts")
    if not artifact_path:
        raise BuildError("package stage has not completed")
    artifacts_dir = Path(artifact_path)
    if artifacts_dir.resolve() != (ARTIFACTS_ROOT / ctx.build_id).resolve():
        raise BuildError("recorded artifact path is not the expected immutable output directory")
    manifest = verify_artifact_manifest(artifacts_dir)
    ctx.manifest["stages"]["inspect"] = {"status": "succeeded", "completed_at": utc_now()}
    ctx.save()
    print(json.dumps({
        "build_id": ctx.build_id,
        "artifact_directory": str(artifacts_dir),
        "source_commit": manifest["source"]["commit"],
        "idf_commit": manifest["esp_idf"]["commit"],
        "file_count": len(manifest["files"]),
        "partition_table_sha256": manifest["partition_table_binary"]["sha256"],
        "merged_bin": manifest["merged_bin"],
    }, ensure_ascii=False, indent=2), flush=True)


def run_continue(ctx: BuildContext) -> None:
    """Continue remaining stages under this invocation's single deadline."""
    for name in ("sources", "tools", "configure", "build", "package", "inspect"):
        if ctx.manifest.get("stages", {}).get(name, {}).get("status") == "succeeded":
            print(f"continue: skipping completed stage {name}", flush=True)
            continue
        ctx.remaining()
        ctx.manifest["stages"][name] = {"status": "running", "started_at": utc_now()}
        ctx.save()
        try:
            STAGES[name](ctx)
        except StageTimeout as exc:
            ctx.manifest["stages"][name] = {
                "status": "timed_out", "updated_at": utc_now(), "message": str(exc),
            }
            ctx.save()
            raise
        except StageInterrupted as exc:
            ctx.manifest["stages"][name] = {
                "status": "interrupted", "updated_at": utc_now(), "message": str(exc),
            }
            ctx.save()
            raise
        except BaseException as exc:
            ctx.manifest["stages"][name] = {
                "status": "failed", "updated_at": utc_now(), "message": str(exc),
            }
            ctx.save()
            raise
    ctx.manifest["stages"]["continue"] = {"status": "succeeded", "completed_at": utc_now()}
    ctx.save()


STAGES = {
    "sources": run_sources,
    "tools": run_tools,
    "configure": run_configure,
    "build": run_build,
    "package": run_package,
    "inspect": run_inspect,
    "repair-component": run_repair_component,
    "continue": run_continue,
}


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("stage", choices=STAGES)
    result.add_argument("--budget-seconds", type=int, default=540, help="hard wall-clock budget for this stage (1-600)")
    result.add_argument("--build-id", default=DEFAULT_BUILD_ID, help="immutable cache/artifact identifier shared by stages")
    result.add_argument("--session-id", default=DEFAULT_SESSION_ID, help="live-capture session associated with this build")
    result.add_argument("--component", choices=(REPAIR_COMPONENT,), help="component identity for repair-component")
    return result


def main(argv: list[str] | None = None) -> int:
    argument_parser = parser()
    args = argument_parser.parse_args(argv)
    if args.stage == "repair-component" and args.component is None:
        argument_parser.error("repair-component requires --component")
    if args.stage != "repair-component" and args.component is not None:
        argument_parser.error("--component is only valid with repair-component")
    try:
        ctx = BuildContext(args.build_id, args.budget_seconds, args.session_id)
        ctx.lock()
        def handle_interrupt(signum, _frame):
            raise StageInterrupted(f"received {signal.Signals(signum).name}; owned process group stopped")

        signal.signal(signal.SIGINT, handle_interrupt)
        signal.signal(signal.SIGTERM, handle_interrupt)
        stage_state = ctx.manifest.get("stages", {}).get(args.stage, {})
        if stage_state.get("status") == "succeeded":
            print(f"Stage {args.stage} already succeeded; leaving cached outputs unchanged", flush=True)
            return 0
        ctx.manifest["stages"][args.stage] = {"status": "running", "started_at": utc_now()}
        ctx.save()
        try:
            if args.stage == "repair-component":
                STAGES[args.stage](ctx, args.component)
            else:
                STAGES[args.stage](ctx)
        except StageTimeout as exc:
            ctx.manifest["stages"][args.stage] = {
                "status": "timed_out", "updated_at": utc_now(), "message": str(exc),
            }
            ctx.save()
            print(f"Stage timed out; rerun the same stage to resume: {exc}", file=sys.stderr, flush=True)
            return 124
        except StageInterrupted as exc:
            ctx.manifest["stages"][args.stage] = {
                "status": "interrupted", "updated_at": utc_now(), "message": str(exc),
            }
            ctx.save()
            print(f"Stage interrupted; rerun to continue: {exc}", file=sys.stderr, flush=True)
            return 130
        except BaseException as exc:
            ctx.manifest["stages"][args.stage] = {
                "status": "failed", "updated_at": utc_now(), "message": str(exc),
            }
            ctx.save()
            raise
        return 0
    except BuildError as exc:
        print(f"mosaico-build: {exc}", file=sys.stderr, flush=True)
        return 2
    finally:
        if "ctx" in locals():
            ctx.unlock()


if __name__ == "__main__":
    raise SystemExit(main())
