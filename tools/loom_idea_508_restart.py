"""One recorded normal restart of the already-installed, identified IDEA 508."""

import argparse
import asyncio
from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import loom_idea_smoke as common
import loom_idea_508_boot_report as proof
from live_capture_split import SplitSession, review_gate

SCOPE = "one_normal_restart_of_installed_508_launcher_only"
REFERENCE = "2026-12-10-ep04-idea-508-dev-smoke"
REFERENCE_SHA = "3e5dfe1207dc877df88b76419dbf2d2fa40cbe79e8fffb44453e075326b21233"
SECONDS, BUDGET, DELAY = 75, 54, 250
RESTART_REPLY_SECONDS = 4
POST_RESTART_SECONDS = 24  # Includes USB reconnect, UI readiness and final evidence.
LAUNCHER_READY_SECONDS = 10
LAUNCHER_POLL_SECONDS = 0.25
LAUNCHER_STABLE_SECONDS = 1
RECORDER_TAIL_SECONDS = 9
APPROVAL = {"user_reply": "可以", "scope": SCOPE, "max_restart_calls": 1,
            "flash": False, "ota": False, "vibe_transition": False, "navigate": False}
need, read, write, digest = common.need, common.read, common.write, common.digest
wire = common.wire


def plan(root, window, camera):
    prior = common.session_path(REFERENCE)
    need(digest(prior / "FINAL.json") == REFERENCE_SHA and common.media_verified(prior),
         "archived Home identity changed or is unverified")
    before = common.report(prior)
    old = read(prior, "setup.json")
    cfg = {**old, "question": "IDEA 508: one software restart; observe automatic Launcher",
           "seconds": SECONDS, "window_id": window, "camera_window_id": camera,
           "operation_scope": SCOPE, "task": [str(common.PYTHON), "-I", "-B",
               str(Path(__file__).resolve()), root.name, "_live"]}
    common.capture.validate_config(cfg)
    return {"session": root.name, "scope": SCOPE, "prior": REFERENCE, "prior_final_sha256": REFERENCE_SHA,
            "reference": before, "approval": APPROVAL, "delay_ms": DELAY, "setup": cfg,
            "tools": {**common.tool_digests(), Path(__file__).name: digest(Path(__file__)),
                      "boot_report": digest(Path(proof.__file__)), "ffmpeg": digest(Path(cfg["ffmpeg"]))}}


def unclaimed(root):
    for name in ("formal.lock", "AUTHORIZATION.json", "attempt.lock", "RESTART.INTENT.json", "RESULT.json"):
        path = root / name
        need(not path.exists() and not path.is_symlink(), "attempt already claimed")


def approval(root):
    return {**APPROVAL, "session": root.name, "plan_sha256": digest(root / "PLAN.json"),
            "review_sha256": digest(root / "FORMAL.REVIEW.json")}


def active_recorders(root, cfg, approved, reserve):
    seconds = cfg["seconds"]
    review = read(root, "FORMAL.REVIEW.json")
    state = read(root, "session.json")
    info = state["recordings"]["formal"]
    pids = [info["screen_pid"], info["camera_pid"]]
    files = {"screen": "原始素材/OTTY-screen.mov", "camera": "原始素材/MAC-camera.mov"}
    need((root / "formal.lock").is_file() and read(root, "AUTHORIZATION.json") == approved
         and state.get("session_id") == root.name and state.get("status") == "recording"
         and state.get("config") == cfg and state.get("preflight_review") == review
         and state.get("formal_config") == {**cfg, "camera_window_id": review["formal_camera_window_id"]}
         and all(type(pid) is int and pid > 1 for pid in pids) and pids[0] != pids[1]
         and info.get("ready_screencapture_pids") == sorted(pids)
         and info["both_ready_at"] <= info["task_started_at"] and not info.get("task_finished_at")
         and info.get("requested_seconds") == seconds and info.get("files") == files,
         "formal recording gate is not satisfied")
    elapsed = (datetime.now(timezone.utc) - datetime.fromisoformat(info["started_at"])).total_seconds()
    need(0 <= elapsed < seconds - reserve, "insufficient recording time")
    for pid, role, window in zip(pids, files, (cfg["window_id"], review["formal_camera_window_id"])):
        common.require_process_argv(pid, common.capture.window_argv(window, seconds, root / files[role]))


async def wait_launcher(boot, *, gate, query, journal):
    # In the 508 control ABI, a new boot starts at OFF before the display owner
    # publishes the first Launcher. Only the exact untouched OFF can wait.
    off = dict(view=0, outcome=0, action=0, boot=boot, revision=0, ticket=0)
    attempt = 0
    deadline = asyncio.timeout(LAUNCHER_READY_SECONDS)
    try:
        async with deadline:
            while True:
                gate()
                attempt += 1
                row = await query(boot)
                if proof.initial_launcher(row, boot):
                    journal("LAUNCHER.READ", row)
                    return row
                journal(f"LAUNCHER.PROBE-{attempt:03d}", row)
                need(proof.has(row, off) and row.keys() == off.keys(),
                     "unexpected Launcher startup receipt; not untouched OFF or Launcher")
                await asyncio.sleep(LAUNCHER_POLL_SECONDS)
    except TimeoutError as exc:
        if deadline.expired():
            raise ValueError("Launcher did not become ready within the read-only startup window") from exc
        raise  # A transport error is not permission to keep polling or to resend.


async def acceptance(reference, *, gate, wait_pair, status, query, installed, restart, journal, checkpoint):
    expected_home = reference["receipt"]
    old = expected_home["boot"]

    async def checked_status(boot):
        gate()
        row = await status()
        result = proof.identity(row, mode="normal", elf=proof.ELF_508, version="0.1.0")
        need(result[:2] == (reference["status"]["device_id"], boot), "live 508 boot/identity differs")
        return row

    await wait_pair(old, after=False)
    initial = await checked_status(old)
    need(initial["uptime_us"] >= reference["status"]["uptime_us"], "pre-restart uptime regressed")
    pre_install = await installed()
    need(proof.has(pre_install, proof.CONFIRMED_APP), "pre-restart main_app not confirmed")
    journal("BEFORE.INSTALLATION", pre_install)
    home = await query(old)
    need(home == expected_home, "pre-restart IDEA Home receipt differs from approved reference")
    await checkpoint("HOME", home)
    fresh = await checked_status(old)
    need(fresh["uptime_us"] >= initial["uptime_us"] and await query(old) == home,
         "pre-restart Home changed during observation")
    before = dict(status=fresh, receipt=home)
    journal("FINAL", before)
    gate(RESTART_REPLY_SECONDS + POST_RESTART_SECONDS + RECORDER_TAIL_SECONDS + 1)
    journal("RESTART.INTENT", dict(at=common.capture.now(), max_calls=1, delay_ms=DELAY,
                                   status=fresh, receipt=home))
    print("Verified IDEA Home and 508 main_app. Sending one normal software restart.", flush=True)
    try:
        accepted = await asyncio.wait_for(restart(), RESTART_REPLY_SECONDS)
    except Exception as exc:
        ack = {"acknowledged": False, "error_type": type(exc).__name__}
    else:
        ack = {"acknowledged": type(accepted) is int and accepted == DELAY, "delay_ms": accepted}
    journal("RESTART.REPLY", {**ack, "at": common.capture.now()})
    print("Restart reply: " + ("acknowledged" if ack["acknowledged"] else "uncertain; no resend"), flush=True)

    async with asyncio.timeout(POST_RESTART_SECONDS):
        new = await wait_pair(old, after=True)
        need(type(new) is int and new > 0 and new != old, "expected a new Boot ID")
        await checkpoint("POST-BOOT", None)
        first = await checked_status(new)
        journal("AFTER.STATUS", first)
        launched = await wait_launcher(new, gate=gate, query=query, journal=journal)
        await checkpoint("LAUNCHER", launched)
        state = await installed()
        await asyncio.sleep(LAUNCHER_STABLE_SECONDS)
        stable = await query(new)
        journal("LAUNCHER.RECHECK", stable)
        install = {"state": state, "confirmed": proof.has(state, proof.CONFIRMED_APP),
                   "read_only": True, "post_status": await checked_status(new)}
        journal("INSTALLATION.READ", install)
        result = proof.correlate(before, first, launched, install, same_image=True, launcher_again=stable)
    return dict(result, restart_acknowledged=ack["acknowledged"])


async def board(root, p, gate):
    from iris_gateway.discovery import resolve_usb_port, usb_endpoint
    from iris_gateway.hub import IrisHub

    ref = p["reference"]
    device = ref["status"]["device_id"]
    need(common.hex_identity(device, 32) and device.startswith("4553502d495249530100"), "bad target identity")
    serial = device[-12:]
    ports = {role: f"/dev/cu.usbmodem{serial}{suffix}" for role, suffix in (("control", 1), ("data", 3))}

    def endpoints():
        rows = {role: resolve_usb_port(path) for role, path in ports.items()}
        for role, row in rows.items():
            need((row.get("path"), row.get("vid"), row.get("pid"), row.get("link_role"), row.get("product"))
                 == (ports[role], 0x303A, 0x4002, role, "Loom IDEA compile candidate")
                 and row.get("location") and row.get("serial_number"), "target USB descriptor mismatch")
        c, d = rows["control"], rows["data"]
        result = {role: usb_endpoint(row) for role, row in rows.items()}
        need(c["serial_number"] == d["serial_number"] and c["location"].split(":")[0] == d["location"].split(":")[0]
             and result["control"] != result["data"], "expected a single paired USB target")
        return result

    gate()
    expected = endpoints()
    use = subprocess.run(["/usr/sbin/lsof", "-nP", *ports.values()], capture_output=True, timeout=5)
    need(use.returncode == 1 and not use.stdout and not use.stderr, "target USB pair not idle")
    hub = IrisHub(instance_id="loom-idea-508-restart")

    def paired_boot():
        row = hub.device_snapshot(device) or {}
        c, d = row.get("control_link") or {}, row.get("data_link") or {}
        boot = proof.boot_id(c)
        if (row.get("device_id") == c.get("device_id") == d.get("device_id") == device
            and boot is not None and boot == proof.boot_id(d) == proof.boot_id(row)
            and (c.get("endpoint"), d.get("endpoint")) == (expected["control"], expected["data"])):
            return boot
        return None

    async def wait_pair(old, *, after):
        async with asyncio.timeout(POST_RESTART_SECONDS if after else 10):
            while True:
                gate()
                boot = paired_boot()
                if boot is not None and (boot != old if after else boot == old):
                    need(endpoints() == expected, "USB pair changed")
                    return boot
                await asyncio.sleep(0.25)

    async def status():
        raw = await asyncio.wait_for(hub.status(device), 4)
        need(raw.get("endpoint") == expected["control"], "STATUS not from pinned control endpoint")
        keys = (*proof.BOARD, *common.STATUS, "app_version")
        return {key: raw.get(key) for key in keys}

    async def query(boot):
        gate()
        need(paired_boot() == boot, "USB pair or Boot ID changed before Launcher QUERY")
        raw = await hub.rpc(device, wire.SERVICE, wire.METHOD, wire.QUERY, deadline_ms=1500)
        need(paired_boot() == boot, "USB pair or Boot ID changed during Launcher QUERY")
        return asdict(wire.decode(raw, boot))

    async def installed():
        gate()
        return json.loads(await hub.rpc(device, 0x1200, 1, b"", deadline_ms=1800))

    async def checkpoint(label, receipt):
        gate()
        camera = read(root, "FORMAL.REVIEW.json")["formal_camera_window_id"]
        frame = root / f"{label}.jpg"
        need(not frame.exists() and not frame.is_symlink(), "checkpoint already exists")
        subprocess.run(["/usr/sbin/screencapture", "-x", "-l", str(camera), "-t", "jpg", str(frame)],
                       check=True, timeout=5)
        need(frame.stat().st_size > 4096, "camera checkpoint too small")
        write(root, f"{label}.FRAME.json", dict(at=common.capture.now(), window_id=camera,
                                               sha256=digest(frame), receipt=receipt, visually_reviewed=False))

    def journal(key, value):
        write(root, key + ".json", value)
        if key.endswith(".INTENT"):
            directory = os.open(root, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)

    try:
        for path in ports.values():
            gate()
            await hub.add_usb(path)
        return await acceptance(ref, gate=gate, wait_pair=wait_pair, status=status, query=query,
                                installed=installed, restart=lambda: hub.restart(device, delay_ms=DELAY),
                                journal=journal, checkpoint=checkpoint)
    finally:
        await hub.close()


def execute(root, p, cfg):
    authorized = approval(root)

    def gate(reserve=RECORDER_TAIL_SECONDS):
        active_recorders(root, cfg, authorized, reserve)

    gate(BUDGET + 3)
    need(not any((root / name).exists() for name in ("RESULT.json", "RESTART.INTENT.json")), "attempt consumed")
    (root / "attempt.lock").open("x").close()
    result = {"scope": SCOPE, "board_passed": False, "ota_requests": 0, "navigation_requests": 0}
    try:
        result.update(asyncio.run(asyncio.wait_for(board(root, p, gate), BUDGET)))
        result["board_passed"] = result["restart_acknowledged"]
        print("Same 508 image; new boot; Launcher revision 1, ticket 0. Review camera separately.", flush=True)
        return 0 if result["board_passed"] else 1
    except (Exception, KeyboardInterrupt) as exc:
        result["error_type"] = type(exc).__name__
        if type(exc) is ValueError or isinstance(exc, wire.VerificationError):
            result["reason"] = str(exc)
        print(f"STOP: {result['error_type']}; no resend. See archived receipts.", flush=True)
        return 1
    finally:
        result["restart_intents"] = int((root / "RESTART.INTENT.json").is_file())
        write(root, "RESULT.json", result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session")
    sub = parser.add_subparsers(dest="stage", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("--window", type=int, required=True)
    prep.add_argument("--camera", type=int, required=True)
    sub.add_parser("short")
    review = sub.add_parser("review")
    review.add_argument("--fresh-camera", type=int, required=True)
    review.add_argument("--reviewed-and-quit", action="store_true", required=True)
    sub.add_parser("formal").add_argument("--confirm", required=True)
    sub.add_parser("_live")
    args = parser.parse_args()
    root = common.session_path(args.session)
    if args.stage == "prepare":
        p = plan(root, args.window, args.camera)
        root.mkdir(mode=0o700)
        write(root, "setup.json", p["setup"])
        write(root, "PLAN.json", p)
        return 0
    cfg = read(root, "setup.json")
    p = plan(root, cfg["window_id"], cfg["camera_window_id"])
    need(cfg == p["setup"] and p == read(root, "PLAN.json"), "setup, tools or approved plan changed")
    if args.stage == "_live":
        need(Path(sys.executable) == common.PYTHON and sys.prefix != sys.base_prefix and common.IRIS.is_dir(),
             "use the pinned Iris runtime")
        sys.path.insert(0, str(common.IRIS))
        return execute(root, p, cfg)
    unclaimed(root)
    check = lambda: common.check_otty(cfg)
    if args.stage == "short":
        return SplitSession.short(root, cfg["task"], check)
    if args.stage == "review":
        common.record_review(root, cfg, args.fresh_camera)
        print(common.confirmation(approval(root)))
        return 0
    review_gate(root, (root / "session.json").read_bytes(), cfg)
    need(common.PYTHON.is_file() and common.IRIS.is_dir(), "pinned Iris runtime unavailable")
    auth = approval(root)
    need(common.confirmation(auth) == args.confirm, "review/approval digest mismatch")
    check()
    write(root, "AUTHORIZATION.json", auth)
    return SplitSession.formal(root, cfg["task"], check)


if __name__ == "__main__":
    sys.exit(main())
