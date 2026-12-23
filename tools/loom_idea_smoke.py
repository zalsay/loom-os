"""Developer entry point for one recorded IDEA 508 USB Runtime self-test."""

import argparse
import asyncio
from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import re
import subprocess
import sys

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
sys.path.insert(0, str(TOOLS))  # The recording subprocess runs Python in isolated mode.
import live_capture as capture
from live_capture_split import FRAMES, SplitSession, fingerprint, review_gate
from loom_idea_startup_evidence import boot_id, hex_identity, load_json, positive_counter
from mosaico_process_identity import require_process_argv

ARCHIVE = REPO / "copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录"
REFERENCE = "2026-12-10-ep04-idea-508-usb-smoke"
RELEASE = "f58f4f9e5363f908b17a8e1ea8fdf4dd77561ef1"
CACHE = REPO / f"firmware/loom-idea/.deps/iris-gateway-{RELEASE}"
PYTHON = CACHE / "runtime-py312/bin/python"
IRIS = CACHE / f"esp-mosaico-utils-{RELEASE}/ESP-Iris/components/esp_iris/tools"
OTTY = "/Applications/Otty.app/Contents/MacOS/otty-cli"
SCOPE = "one_fixed_508_usb_runtime_smoke_same_boot_no_update_or_reset"
SECONDS, BUDGET = 85, 65
CORE = REPO / "firmware/loom-idea/candidates/runtime_workload_508/usb_smoke.py"
CORE_SHA = "1f42e5cb542b1b399c4fbd38106dcfb8f05793548e6232fae36a332158117b07"


def need(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return fingerprint(path)["sha256"]


def load_core():
    need(digest(CORE) == CORE_SHA, "verified 508 smoke runner changed")
    spec = spec_from_file_location("loom_idea_508_core", CORE)
    core = module_from_spec(spec)
    spec.loader.exec_module(core)
    return core


core = load_core()
wire = core.wire
ACTIONS = [step[0] for step in core.STEPS]
STATUS = ("device_id", "boot_id", "firmware_mode", "firmware_sha256", "uptime_us", "crash_count")


def session_path(name):
    need(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,95}", name) is not None, "invalid session name")
    root = ARCHIVE / name
    need(root.resolve() == root and (not root.exists() or root.is_dir()), "unsafe session path")
    return root


def read(root, name):
    path = root / name
    need(path.is_file() and not path.is_symlink(), "missing or unsafe " + name)
    value = load_json(path)
    need(isinstance(value, dict), "invalid " + name)
    return value


def write(root, name, value):
    with (root / name).open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        if name.endswith(".INTENT.json"):
            stream.flush()
            os.fsync(stream.fileno())


def same_boot(status, device, boot, floor):
    return (status.get("device_id") == device and boot_id(status) == boot
            and status.get("firmware_mode") == "normal" and status.get("firmware_sha256") == core.ELF
            and type(status.get("crash_count")) is int and status["crash_count"] == 0
            and positive_counter(status.get("uptime_us")) and status["uptime_us"] >= floor)


def receipt(row):
    fields = ("view", "outcome", "action", "boot", "revision", "ticket")
    need(isinstance(row, dict) and set(row) == set(fields)
         and all(type(row[key]) is int for key in fields), "invalid UI receipt")
    return wire.Receipt(**row)


def report(root):
    """Read archived evidence; never treat RESULT.json alone as a board pass."""
    result = read(root, "RESULT.json")
    need(result.get("scope") == SCOPE and result.get("board_passed") is True
         and result.get("runtime_self_test") == "passed" and result.get("final_view") == "IDEA Home"
         and result.get("intents") == result.get("board_confirmed") == ACTIONS
         and all(type(result.get(k)) is int and result[k] == 0
                 for k in ("ota_requests", "restart_requests")), "no successful one-shot 508 result")
    before, after = (read(root, name) for name in ("BASELINE.json", "FINAL.json"))
    device = before["status"].get("device_id")
    current = receipt(before["receipt"])
    boot = current.boot
    need(hex_identity(device, 32) and positive_counter(boot)
         and (current.view, current.outcome, current.action) == (wire.HOME, wire.APPLIED, wire.EXIT)
         and 0 < current.revision <= wire.MAX_COUNTER - 10 and 0 < current.ticket <= wire.MAX_COUNTER - 4
         and same_boot(before["status"], device, boot, 1), "invalid 508 Home baseline")
    initial = floor = before["status"]["uptime_us"]
    for key, action, source, _, target, delta in core.STEPS:
        row = read(root, f"{key}.INTENT.json")
        need(receipt(row.get("receipt")) == current and type(row.get("max_calls")) is int
             and row["max_calls"] == 1, "submission intent mismatch: " + key)
        ack = wire.Receipt(source, wire.QUEUED, action, boot, current.revision + 1, current.ticket + 1)
        current = wire.Receipt(target, wire.APPLIED, action, boot, current.revision + delta, current.ticket + 1)
        need(receipt(read(root, f"{key}.ACK.json")) == ack
             and receipt(read(root, f"{key}.APPLIED.json")) == current, "UI receipt mismatch: " + key)
        status = read(root, f"{key}.BOARD.json")
        need(same_boot(status, device, boot, floor), "board status mismatch: " + key)
        floor = status["uptime_us"]
    need(receipt(after["receipt"]) == current and same_boot(after["status"], device, boot, floor)
         and after["status"]["uptime_us"] > initial, "final Home readback mismatch")
    return after


def media_verified(root):
    state = read(root, "session.json")
    formal = state.get("recordings", {}).get("formal", {})
    return (state.get("session_id") == root.name and state.get("status") == "media-validated"
            and type(formal.get("task_exit")) is int and formal["task_exit"] == 0
            and formal.get("recorder_exits") == [0, 0]
            and all(formal.get(role, {}).get("decode") == "PASS"
                    and formal[role].get("audio") is False for role in ("screen", "camera")))


def command(root):
    return [str(PYTHON), "-I", "-B", str(Path(__file__).resolve()), root.name, "_live"]


def tool_digests():
    return {path.name: digest(path) for path in (Path(__file__).resolve(), CORE,
        TOOLS / "live_capture.py", TOOLS / "live_capture_split.py",
        TOOLS / "loom_idea_startup_evidence.py", TOOLS / "mosaico_process_identity.py")}


def prepare(root, prior, window, short_camera, ffmpeg):
    after = report(prior)
    need(media_verified(prior), "prior run must have validated recording receipts")
    old = read(prior, "setup.json")
    # Reuse the project Otty session, but require a currently inspected CG window.
    config = dict(episode_id="EP04", question="IDEA 508: fixed USB Runtime smoke and return Home",
                  seconds=SECONDS, task=command(root), window_id=window,
                  window_title=old["window_title"], otty_window=old["otty_window"], otty_pane=old["otty_pane"],
                  camera_source=capture.QUICKTIME_WINDOW_SOURCE, camera_window_id=short_camera,
                  camera_window_title="录影", camera_window_owner="QuickTime Player",
                  camera_name="FaceTime高清相机", audio=False, recorder_ready_source="log_stream",
                  preserve_screen_source=False, operation_scope=SCOPE, firmware="existing IDEA 508")
    need(ffmpeg.is_absolute() and ffmpeg.is_file(), "use an existing absolute ffmpeg path")
    config["ffmpeg"] = str(ffmpeg)
    capture.validate_config(config)
    plan = dict(version=1, session=root.name, predecessor=prior.name, scope=SCOPE, actions=ACTIONS,
                baseline=after, tools=tool_digests(), setup=config)
    root.mkdir(mode=0o700)  # New session only; never overwrite or renew old attempts.
    write(root, "setup.json", config)
    write(root, "PLAN.json", plan)


def plan_for(root):
    plan = read(root, "PLAN.json")
    cfg = read(root, "setup.json")
    need(plan.get("version") == 1 and plan.get("session") == root.name and plan.get("scope") == SCOPE
         and plan.get("actions") == ACTIONS and plan.get("setup") == cfg and plan.get("tools") == tool_digests()
         and cfg.get("task") == command(root) and cfg.get("seconds") == SECONDS
         and cfg.get("audio") is False and cfg.get("camera_source") == capture.QUICKTIME_WINDOW_SOURCE,
         "plan, setup or reviewed tools changed")
    prior = session_path(plan["predecessor"])
    need(prior != root and report(prior) == plan.get("baseline") and media_verified(prior),
         "approved Home baseline no longer matches the preceding run")
    return plan, cfg


def unconsumed(root):
    names = ["formal.lock", "AUTHORIZATION.json", "attempt.lock", "RESULT.json",
             *(f"{key}.INTENT.json" for key in ACTIONS)]
    need(not any((root / n).exists() or (root / n).is_symlink() for n in names), "attempt already consumed")


def check_otty(cfg):
    for kind, key in (("window", "otty_window"), ("pane", "otty_pane")):
        rows = subprocess.check_output([OTTY, kind, "list"], text=True, timeout=5).splitlines()
        need(sum(row.split()[:1] == [cfg[key]] for row in rows) == 1, "original Otty window/pane unavailable")


def record_review(root, cfg, fresh_camera):
    unconsumed(root)
    state_path = root / "session.json"
    state = read(root, state_path.name)
    need(state.get("status") == "preflight-complete" and state.get("config") == cfg
         and state.get("session_id") == root.name, "short recording not complete")
    need(type(fresh_camera) is int and fresh_camera > 0
         and fresh_camera not in (cfg["camera_window_id"], cfg["window_id"]),
         "need a fresh QuickTime preview window")
    write(root, "FORMAL.REVIEW.json",
          dict(session_id=root.name, preflight_session_sha256=digest(state_path),
               preflight_quicktime_exited=True, preflight_camera_window_id=cfg["camera_window_id"],
               formal_camera_window_id=fresh_camera,
               preflight_frames={name: digest(root / "preflight" / name) for name in sorted(FRAMES)}))
    return approval(root)


def approval(root):
    return dict(session=root.name, scope=SCOPE, plan_sha256=digest(root / "PLAN.json"),
                review_sha256=digest(root / "FORMAL.REVIEW.json"))


def confirmation(approved):
    return sha256(json.dumps(approved, sort_keys=True).encode()).hexdigest()


def formal(root, cfg, confirmed):
    unconsumed(root)
    raw = (root / "session.json").read_bytes()
    review_gate(root, raw, cfg)  # Check reviewed frames and both original short recordings.
    approved = approval(root)
    need(confirmed == confirmation(approved), "explicit confirmation for this plan and review is required")
    need(PYTHON.is_file() and IRIS.is_dir(), "pinned Iris environment unavailable")
    check_otty(cfg)
    write(root, "AUTHORIZATION.json", approved)
    # Existing capture code starts the exact '_live' argv only after both recorders are ready.
    return SplitSession.formal(root, cfg["task"], lambda: check_otty(cfg))


def recording_gate(root, cfg, reserve):
    state = read(root, "session.json")
    formal_cfg = state["formal_config"]
    info = state["recordings"]["formal"]
    review = read(root, "FORMAL.REVIEW.json")
    pids = [info["screen_pid"], info["camera_pid"]]
    files = {"screen": "原始素材/OTTY-screen.mov", "camera": "原始素材/MAC-camera.mov"}
    need(read(root, "AUTHORIZATION.json") == approval(root) and (root / "formal.lock").is_file()
         and state.get("session_id") == root.name and state.get("status") == "recording"
         and state.get("config") == cfg and formal_cfg == {**cfg, "camera_window_id": review["formal_camera_window_id"]}
         and state.get("preflight_review") == review
         and all(type(pid) is int and pid > 1 for pid in pids) and pids[0] != pids[1]
         and info.get("ready_screencapture_pids") == sorted(pids)
         and info["both_ready_at"] <= info["task_started_at"] and not info.get("task_finished_at")
         and info.get("requested_seconds") == SECONDS and info.get("files") == files,
         "authorized dual recording is not active")
    elapsed = (datetime.now(timezone.utc) - datetime.fromisoformat(info["started_at"])).total_seconds()
    need(0 <= elapsed < SECONDS - reserve, "insufficient recording time")
    for role, key in (("screen", "window_id"), ("camera", "camera_window_id")):
        require_process_argv(info[role + "_pid"], capture.window_argv(formal_cfg[key], SECONDS, root / files[role]))


def confirmed_installation(state):
    fields = dict(project="loom_idea_display_compile", version="0.1.0", mode="normal",
                  ota_writer=False, ota_execution="recovery", running="main_app", next="main_app",
                  image_state=2, last_good=0x210000, target=0, crash_recovery_pending=0)
    return isinstance(state, dict) and all(type(state.get(k)) is type(v) and state[k] == v for k, v in fields.items())


async def run_board(plan, gate, journal, checkpoint):
    from iris_gateway.discovery import resolve_usb_port, usb_endpoint
    from iris_gateway.hub import IrisHub

    before = plan["baseline"]
    device = before["status"]["device_id"]
    baseline = receipt(before["receipt"])
    need(hex_identity(device, 32) and device.startswith("4553502d495249530100")
         and same_boot(before["status"], device, baseline.boot, 1), "invalid approved USB baseline")
    serial = device[-12:]
    ports = {role: f"/dev/cu.usbmodem{serial}{suffix}" for role, suffix in (("control", 1), ("data", 3))}

    def endpoints():
        rows = {role: resolve_usb_port(path) for role, path in ports.items()}
        for role, row in rows.items():
            need((row.get("path"), row.get("vid"), row.get("pid"), row.get("link_role"), row.get("product"))
                 == (ports[role], 0x303A, 0x4002, role, "Loom IDEA compile candidate")
                 and row.get("location") and row.get("serial_number"), "USB descriptor mismatch")
        c, d = rows["control"], rows["data"]
        result = {role: usb_endpoint(row) for role, row in rows.items()}
        need(c["serial_number"] == d["serial_number"] and c["location"].split(":")[0] == d["location"].split(":")[0]
             and result["control"] != result["data"], "expected a single paired USB device")
        return result

    gate()
    expected = endpoints()
    use = subprocess.run(["/usr/sbin/lsof", "-nP", *ports.values()], capture_output=True, timeout=5)
    need(use.returncode == 1 and not use.stdout and not use.stderr, "target USB pair is not idle")
    hub = IrisHub(instance_id="loom-idea-508-smoke")
    try:
        for path in ports.values():
            gate()
            await hub.add_usb(path)
        async with asyncio.timeout(12):
            while True:
                gate()
                for row in hub.list_devices():
                    c, d = row.get("control_link") or {}, row.get("data_link") or {}
                    if (row.get("device_id") == c.get("device_id") == d.get("device_id") == device
                        and boot_id(c) == boot_id(d) == baseline.boot
                        and (c.get("endpoint"), d.get("endpoint")) == (expected["control"], expected["data"])):
                        break
                else:
                    await asyncio.sleep(0.25)
                    continue
                break
        need(endpoints() == expected, "USB pair changed after connect")

        async def status():
            row = await hub.status(device)
            return {key: row[key] for key in STATUS}

        async def installed():
            body = await hub.rpc(device, 0x1200, 1, b"", deadline_ms=1800)
            return confirmed_installation(json.loads(body))

        async def rpc(service, method, body):
            return await hub.rpc(device, service, method, body, deadline_ms=1500)

        await core.cycle(baseline=baseline, device_id=device, uptime_floor=before["status"]["uptime_us"],
                         status=status, installed=installed, rpc=rpc, gate=gate, journal=journal, checkpoint=checkpoint)
    finally:
        await hub.close()


def execute(root, plan, cfg, board=run_board):
    recording_gate(root, cfg, BUDGET + 3)
    need(not any((root / name).exists() or (root / name).is_symlink()
                 for name in ("RESULT.json", *(f"{key}.INTENT.json" for key in ACTIONS))),
         "attempt already has a result or submission intent")
    with (root / "attempt.lock").open("x"):
        pass
    result = dict(scope=SCOPE, intents=[], board_confirmed=[], frames_saved=[], runtime_self_test="not_verified",
                  board_passed=False, ota_requests=0, restart_requests=0)

    def gate():
        recording_gate(root, cfg, 12)

    def journal(key, value):
        write(root, key + ".json", value)
        action, _, kind = key.partition(".")
        if kind == "INTENT":
            result["intents"].append(action)
        elif kind == "BOARD":
            result["board_confirmed"].append(action)
            if action == "OPEN_DEMO":
                result["runtime_self_test"] = "passed"
        elif key == "OPEN_DEMO.FAILED":
            result["runtime_self_test"] = "failed"

    def checkpoint(key, row):
        gate()
        window = read(root, "FORMAL.REVIEW.json")["formal_camera_window_id"]
        frame = root / f"{key}.jpg"
        need(not frame.exists() and not frame.is_symlink(), "camera checkpoint already exists")
        subprocess.run(["/usr/sbin/screencapture", "-x", "-l", str(window), "-t", "jpg", str(frame)],
                       check=True, timeout=5)
        with frame.open("rb") as stream:
            need(stream.read(2) == b"\xff\xd8" and frame.stat().st_size > 4096, "invalid camera checkpoint")
        write(root, f"{key}.FRAME.json", dict(receipt=asdict(row), window_id=window, image=fingerprint(frame),
                                            visually_reviewed=False))
        result["frames_saved"].append(key)
        print(f"{key}: view {row.view}, ticket {row.ticket}, revision {row.revision}", flush=True)

    try:
        asyncio.run(asyncio.wait_for(board(plan, gate, journal, checkpoint), BUDGET))
        need(result["intents"] == result["board_confirmed"] == ACTIONS
             and result["frames_saved"] == ["INITIAL", *ACTIONS] and (root / "FINAL.json").is_file(),
             "incomplete self-test evidence")
        result.update(board_passed=True, final_view="IDEA Home")
        print("PASS: 508 Runtime self-test returned to IDEA Home.", flush=True)
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        result["error_type"] = type(exc).__name__
        # Keep raw SDK/device details out of the recorded terminal.
        if isinstance(exc, wire.VerificationError):
            result["reason"] = str(exc)
        print(f"STOP: {result['error_type']}; no resend. See per-step receipts.", flush=True)
        return 1
    finally:
        write(root, "RESULT.json", result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", help="EP04 session directory name")
    sub = parser.add_subparsers(dest="action", required=True)
    prep = sub.add_parser("prepare", help="create the plan locally; no USB or recording")
    prep.add_argument("--from-session", default=REFERENCE)
    prep.add_argument("--window", type=int, required=True)
    prep.add_argument("--camera", type=int, required=True)
    prep.add_argument("--ffmpeg", type=Path, required=True)
    sub.add_parser("short", help="capture Otty and QuickTime preview for 8 seconds; no USB")
    review = sub.add_parser("review", help="record manual review and print the confirmation digest")
    review.add_argument("--fresh-camera", type=int, required=True)
    review.add_argument("--reviewed-and-quit", action="store_true", required=True)
    run = sub.add_parser("formal", help="after explicit approval: record and dispatch the fixed test once")
    run.add_argument("--confirm", required=True)
    sub.add_parser("report", help="correlate archived board receipts; no USB or recording")
    sub.add_parser("_live", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        root = session_path(args.session)
        if args.action == "report":
            final = report(root)
            print(json.dumps(dict(runtime_self_test="passed", final_view="IDEA Home",
                                  ticket=final["receipt"]["ticket"], revision=final["receipt"]["revision"],
                                  recording_validated=media_verified(root))))
            return 0
        if args.action == "prepare":
            prepare(root, session_path(args.from_session), args.window, args.camera, args.ffmpeg)
            print("IDEA 508 plan prepared; no device or recording was opened.")
            return 0
        plan, cfg = plan_for(root)
        if args.action == "review":
            print(confirmation(record_review(root, cfg, args.fresh_camera)))
            return 0
        if args.action == "short":
            unconsumed(root)
            return SplitSession.short(root, cfg["task"], lambda: check_otty(cfg))
        if args.action == "formal":
            return formal(root, cfg, args.confirm)
        need(Path(sys.executable) == PYTHON and sys.prefix != sys.base_prefix and IRIS.is_dir(),
             "use the isolated, pinned Iris runtime")
        sys.path.insert(0, str(IRIS))
        return execute(root, plan, cfg)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        detail = str(exc) if type(exc) is ValueError else type(exc).__name__
        parser.exit(1, f"IDEA 508 smoke stopped: {detail}\n")


if __name__ == "__main__":
    sys.exit(main())
