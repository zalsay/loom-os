"""Read-only follow-up for the one previously recorded IDEA 508 boot."""

import argparse
import asyncio
from dataclasses import asdict
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import loom_idea_508_restart as capture_gate
from loom_idea_508_restart import common, proof, wire
from live_capture_split import SplitSession, review_gate

SCOPE = "read_only_followup_of_previously_recorded_508_boot"
PREVIOUS = "2026-12-11-ep04-idea-508-normal-restart"
PINS = {
    "FINAL": "7ab820dd12fe808253fa1b87ac75b1ac062b8cf36f50a3fc68b5f58bc0884c49",
    "AFTER.STATUS": "81d9da9a2770703ec4672b06b4296bb0826ac8c405014dd20057cf78fb6f0564",
    "LAUNCHER.READ": "b3c4b58287e3147c88b7e5dc23bcd26d66bebbbd30ad8175161d789de100ab5b",
    "RESULT": "15bb4f5fbe53e90d8aa72ba2bd8a477b4c6589427841eaf258801feab36348da",
    "RESTART.REPLY": "9b185703b7f909d9b67f389b6f600f1d0b7bd0c13892472d6890f2e7ac8dcaca",
}
SECONDS, BUDGET = 45, 26
need, read, write, digest = common.need, common.read, common.write, common.digest


def setup(root, screen, camera):
    prior = common.session_path(PREVIOUS)
    history = {}
    for key, fingerprint in PINS.items():
        filename = key + ".json"
        need(digest(prior / filename) == fingerprint, "historical evidence changed")
        history[key] = read(prior, filename)
    old = read(prior, "setup.json")
    cfg = {**old, "question": "IDEA 508 same-boot follow-up: read-only status and Launcher",
           "seconds": SECONDS, "window_id": screen, "camera_window_id": camera,
           "operation_scope": SCOPE, "task": [str(common.PYTHON), "-I", "-B",
               str(Path(__file__).resolve()), root.name, "_live"]}
    common.capture.validate_config(cfg)
    return dict(session=root.name, scope=SCOPE, history=history, source_pins=PINS, source_session=PREVIOUS,
                setup=cfg, tools={**common.tool_digests(), "followup": digest(Path(__file__)),
                "recorder_gate": digest(Path(capture_gate.__file__)), "proof": digest(Path(proof.__file__))})


def approval(root):
    return dict(session=root.name, scope=SCOPE, user_reply="继续下一步", restart_calls=0,
                plan_sha256=digest(root / "PLAN.json"), review_sha256=digest(root / "FORMAL.REVIEW.json"))


def identity(row):
    return proof.identity(row, mode="normal", elf=proof.ELF_508, version="0.1.0")


async def verify(history, *, status, launcher, installed, journal, checkpoint):
    prior = history["AFTER.STATUS"]
    device, boot, uptime = identity(prior)
    first = await status()
    journal("CURRENT.STATUS", first)
    first_device, first_boot, first_uptime = identity(first)
    need(first_device == device, "different device; stopped before UI or installation read")
    need(first_boot == boot, "Boot ID changed; historical boot cannot be verified")
    need(first_uptime > uptime, "current uptime did not progress since historical probe")
    first_ui = await launcher(boot)
    journal("LAUNCHER.READ", first_ui)
    need(proof.initial_launcher(first_ui, boot), "current Launcher is not untouched revision 1")
    await checkpoint()
    state = await installed()
    await asyncio.sleep(1)
    second_ui = await launcher(boot)
    journal("LAUNCHER.RECHECK", second_ui)
    final = await status()
    install = dict(state=state, confirmed=proof.has(state, proof.CONFIRMED_APP),
                   read_only=True, post_status=final)
    journal("INSTALLATION.READ", install)
    correlated = proof.correlate(history["FINAL"], prior, first_ui, install,
                                 same_image=True, launcher_again=second_ui)
    need(identity(final)[2] > first_uptime, "uptime did not progress during this follow-up")
    return dict(correlated, historical_run_changed=False, startup_wait_rerun=False,
                followup="same_boot_readback")


async def board(root, history, gate):
    from iris_gateway.discovery import resolve_usb_port, usb_endpoint
    from iris_gateway.hub import IrisHub

    device, _, _ = identity(history["AFTER.STATUS"])
    need(device.startswith("4553502d495249530100"), "unexpected USB identity")
    ports = {role: f"/dev/cu.usbmodem{device[-12:]}{suffix}"
             for role, suffix in (("control", 1), ("data", 3))}
    gate()
    rows = {role: resolve_usb_port(path) for role, path in ports.items()}
    for role, row in rows.items():
        need((row.get("path"), row.get("vid"), row.get("pid"), row.get("link_role"), row.get("product"))
             == (ports[role], 0x303A, 0x4002, role, "Loom IDEA compile candidate")
             and row.get("serial_number") and row.get("location"), "wrong USB descriptor")
    c, d = rows["control"], rows["data"]
    need(c["serial_number"] == d["serial_number"] and c["location"].split(":")[0] == d["location"].split(":")[0],
         "target USB ports are not a pair")
    endpoints = {role: usb_endpoint(row) for role, row in rows.items()}
    need(endpoints["control"] != endpoints["data"], "USB endpoints must be distinct")
    owners = subprocess.run(["/usr/sbin/lsof", "-nP", *ports.values()], capture_output=True, timeout=5)
    need(owners.returncode == 1 and not owners.stdout and not owners.stderr, "target USB ports not idle")
    hub = IrisHub(instance_id="loom-idea-508-same-boot-readback")

    def paired_boot():
        row = hub.device_snapshot(device) or {}
        c, d = row.get("control_link") or {}, row.get("data_link") or {}
        boot = proof.boot_id(c)
        if (row.get("device_id") == c.get("device_id") == d.get("device_id") == device and boot is not None
            and boot == proof.boot_id(d) == proof.boot_id(row)
            and (c.get("endpoint"), d.get("endpoint")) == (endpoints["control"], endpoints["data"])):
            return boot
        return None

    async def status():
        gate()
        boot = paired_boot()
        need(boot is not None, "USB pair unavailable for STATUS")
        raw = await asyncio.wait_for(hub.status(device), 4)
        need(raw.get("endpoint") == endpoints["control"] and boot == proof.boot_id(raw) == paired_boot(),
             "USB pair changed during STATUS")
        return {key: raw.get(key) for key in (*proof.BOARD, *common.STATUS, "app_version")}

    async def launcher(boot):
        gate()
        need(paired_boot() == boot, "USB pair changed before Launcher QUERY")
        raw = await hub.rpc(device, wire.SERVICE, wire.METHOD, wire.QUERY, deadline_ms=1500)
        need(paired_boot() == boot, "USB pair changed during Launcher QUERY")
        return asdict(wire.decode(raw, boot))

    async def installed():
        gate()
        return json.loads(await hub.rpc(device, 0x1200, 1, b"", deadline_ms=1800))

    async def checkpoint():
        gate()
        camera = read(root, "FORMAL.REVIEW.json")["formal_camera_window_id"]
        frame = root / "LAUNCHER.jpg"
        need(not frame.exists() and not frame.is_symlink(), "camera checkpoint already exists")
        subprocess.run(["/usr/sbin/screencapture", "-x", "-l", str(camera), "-t", "jpg", str(frame)],
                       check=True, timeout=5)
        need(frame.stat().st_size > 4096, "camera checkpoint too small")

    try:
        for path in ports.values():
            gate()
            await hub.add_usb(path)
        async with asyncio.timeout(8):
            while paired_boot() is None:
                gate()
                await asyncio.sleep(0.25)
        return await verify(history, status=status, launcher=launcher, installed=installed,
                            journal=lambda key, row: write(root, key + ".json", row), checkpoint=checkpoint)
    finally:
        await hub.close()


def execute(root, plan, cfg):
    auth = approval(root)
    gate = lambda reserve=7: capture_gate.active_recorders(root, cfg, auth, reserve)
    gate(BUDGET + 7)
    (root / "attempt.lock").open("x").close()
    result = dict(scope=SCOPE, board_passed=False, restart_requests=0, ota_requests=0, navigation_requests=0)
    try:
        result.update(asyncio.run(asyncio.wait_for(board(root, plan["history"], gate), BUDGET)))
        result["board_passed"] = True
        print("PASS: historical Boot ID still active; two untouched Launcher reads; main_app confirmed.", flush=True)
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        result["error_type"] = type(exc).__name__
        if type(exc) is ValueError or isinstance(exc, wire.VerificationError):
            result["reason"] = str(exc)
        print("STOP: " + result.get("reason", result["error_type"]), flush=True)
        return 1
    finally:
        write(root, "RESULT.json", result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session")
    sub = parser.add_subparsers(dest="stage", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--window", type=int, required=True)
    p.add_argument("--camera", type=int, required=True)
    sub.add_parser("short")
    r = sub.add_parser("review")
    r.add_argument("--fresh-camera", type=int, required=True)
    r.add_argument("--reviewed-and-quit", action="store_true", required=True)
    sub.add_parser("formal").add_argument("--confirm", required=True)
    sub.add_parser("_live")
    args = parser.parse_args()
    root = common.session_path(args.session)
    if args.stage == "prepare":
        plan = setup(root, args.window, args.camera)
        root.mkdir(mode=0o700)
        write(root, "setup.json", plan["setup"])
        write(root, "PLAN.json", plan)
        return 0
    cfg = read(root, "setup.json")
    plan = setup(root, cfg["window_id"], cfg["camera_window_id"])
    need(cfg == plan["setup"] and plan == read(root, "PLAN.json"), "follow-up plan changed")
    if args.stage == "_live":
        need(Path(sys.executable) == common.PYTHON and sys.prefix != sys.base_prefix and common.IRIS.is_dir(),
             "pinned Iris environment required")
        sys.path.insert(0, str(common.IRIS))
        return execute(root, plan, cfg)
    capture_gate.unclaimed(root)
    check = lambda: common.check_otty(cfg)
    if args.stage == "short":
        return SplitSession.short(root, cfg["task"], check)
    if args.stage == "review":
        common.record_review(root, cfg, args.fresh_camera)
        print(common.confirmation(approval(root)))
        return 0
    review_gate(root, (root / "session.json").read_bytes(), cfg)
    auth = approval(root)
    need(common.confirmation(auth) == args.confirm, "approval or review differs")
    check()
    write(root, "AUTHORIZATION.json", auth)
    return SplitSession.formal(root, cfg["task"], check)


if __name__ == "__main__":
    sys.exit(main())
