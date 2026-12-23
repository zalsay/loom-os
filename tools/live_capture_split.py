"""Explicit two-invocation QuickTime/Otty recording; no waiting for review."""
from hashlib import sha256
import json
import os
import signal
import subprocess
import time

import live_capture as capture


SHORT_COMPLETE = "preflight-complete"
MOVS = {"screen": "preflight/OTTY-screen.mov", "camera": "preflight/MAC-camera.mov"}
FRAMES = frozenset(f"{stem}-{i}.jpg" for stem in ("OTTY-screen", "MAC-camera") for i in range(3))


def need(check, message):
    if not check:
        raise ValueError(message)


def fingerprint(path):
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
        return {"sha256": digest.hexdigest(), "bytes": stream.tell()}


def baseline():
    def git(*args):
        return subprocess.run(["/usr/bin/git", *args], cwd=capture.REPO, check=True,
                              capture_output=True, timeout=15).stdout

    return dict(head=git("rev-parse", "HEAD").decode().strip(),
                branch=git("branch", "--show-current").decode().strip(),
                tracked_status=git("status", "--porcelain", "--untracked-files=no").decode(),
                tracked_diff=sha256(git("diff", "--no-ext-diff", "--no-textconv", "--binary", "HEAD")).hexdigest(),
                staged_diff=sha256(git("diff", "--cached", "--no-ext-diff", "--no-textconv", "--binary")).hexdigest())


def load_config(root, task_argv):
    config = json.loads((root / "setup.json").read_bytes())
    capture.validate_config(config)
    need(config["task"] == task_argv and config["camera_source"] == capture.QUICKTIME_WINDOW_SOURCE
         and config.get("audio") is False, "unexpected task or recording source")
    return config


def review_gate(root, raw, config):
    state = json.loads(raw)
    need(state["session_id"] == root.name and state["status"] == SHORT_COMPLETE
         and state["config"] == config and set(state["recordings"]) == {"preflight"},
         "not a completed short stage for this setup")
    short = state["recordings"]["preflight"]
    need(short["requested_seconds"] == 8 and short["recorder_exits"] == [0, 0]
         and short["files"] == MOVS and short["camera_device"]["window_id"] == config["camera_window_id"],
         "wrong short recording")
    receipt = json.loads((root / "FORMAL.REVIEW.json").read_bytes())
    need(receipt["session_id"] == root.name
         and receipt["preflight_session_sha256"] == sha256(raw).hexdigest()
         and receipt["preflight_quicktime_exited"] is True
         and receipt["preflight_camera_window_id"] == config["camera_window_id"],
         "review does not match the completed short stage")
    new_id = receipt["formal_camera_window_id"]
    need(type(new_id) is int and new_id > 0 and new_id not in
         (config["camera_window_id"], config["window_id"]), "formal preview must have a fresh window ID")
    need(set(receipt["preflight_frames"]) == FRAMES, "review must bind all six short frames")
    for name, digest in receipt["preflight_frames"].items():
        need(fingerprint(root / "preflight" / name)["sha256"] == digest, f"changed review frame: {name}")
    for role, name in MOVS.items():
        media = short[role]
        need(media["decode"] == "PASS" and media["audio"] is False
             and fingerprint(root / name) == {k: media[k] for k in ("bytes", "sha256")},
             f"changed short media: {role}")
    formal = {**config, "camera_window_id": new_id}
    capture.validate_config(formal)
    return state, receipt, formal


class SplitSession(capture.Session):
    def write_state(self):
        # Keep the split flow distinct from the historical polling workflow.
        capture.save(self.root / "session.json", self.state)

    @classmethod
    def short(cls, root, task_argv, check_ready):
        root = root.resolve()
        config = load_config(root, task_argv)
        check_ready()
        obj = cls(root)
        obj.c = config
        (root / "日志").mkdir()
        obj.state.update(capture.camera_recording_metadata(config))
        obj.state.update(config=config, baseline_before=baseline(), capture_mode="split-quicktime")
        return obj.capture_phase("preflight")

    @classmethod
    def formal(cls, root, task_argv, check_ready):
        root = root.resolve()
        need(capture.REPO in root.parents and "执行记录" in root.parts and (root / "session.lock").is_file(),
             "not an existing repository capture session")
        state_path = root / "session.json"
        raw = state_path.read_bytes()
        config = load_config(root, task_argv)
        state, review, formal = review_gate(root, raw, config)
        check_ready()
        need(baseline() == state["baseline_before"], "tracked workspace drift after short stage")
        (root / "formal.lock").open("x").close()
        need(state_path.read_bytes() == raw, "short state changed while claiming formal stage")

        obj = cls.__new__(cls)  # Resume the same archive; never run the new-session initializer here.
        obj.root, obj.c, obj.children, obj.state = root, formal, [], state
        obj.state.update(formal_config=formal, preflight_review=review, visual_review="preflight-reviewed")
        return obj.capture_phase("formal")

    def settle_children(self):
        end = time.monotonic() + self.c["seconds"] + 25
        for role, proc in reversed(self.children):
            if role == "task":
                capture.stop_owned(proc)
        for role, proc in self.children:
            if role in {"screen", "camera_window"} and proc.poll() is None:
                try:
                    proc.wait(timeout=max(0.1, end - time.monotonic()))
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    proc.wait(timeout=5)

    def capture_phase(self, phase):
        formal = phase == "formal"
        try:
            self.verify_capture_windows(self.c)
            self.state["status"] = "recording" if formal else "preflight"
            self.write_state()
            # Original pair() performs exact-window validation via the call above,
            # real-PID recorder readiness, bounded dispatch and media validation.
            self.pair(phase, self.c["seconds"] if formal else 8, None, task=formal)
            if formal:
                self.state["baseline_after"] = baseline()
                need(self.state["baseline_after"] == self.state["baseline_before"], "tracked workspace drift")
                status = "media-validated" if self.state["recordings"][phase]["task_exit"] == 0 else "task-failed"
            else:
                status = SHORT_COMPLETE
            self.state["status"] = status
        except (Exception, KeyboardInterrupt) as exc:
            self.state.update(status="failed", error=f"{type(exc).__name__}: {exc}")
            print(self.state["error"], flush=True)
        finally:
            self.settle_children()
            self.state[phase + "_finished_at"] = capture.now()
            if formal or self.state["status"] == "failed":
                self.state["finished_at"] = self.state[phase + "_finished_at"]
            self.write_state()
        print(f"SESSION {self.state['status']} | {self.root}", flush=True)
        if not formal and self.state["status"] == SHORT_COMPLETE:
            print("短测进程已结束。验帧、退出短测预览并核对新窗口后，单独启动 formal。", flush=True)
        if formal and capture.should_start_screen_compression(self.c, self.state):
            self.start_screen_compression()
        return 0 if self.state["status"] == ("media-validated" if formal else SHORT_COMPLETE) else 1
