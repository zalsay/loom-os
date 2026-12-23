"""Bounded Otty + explicit local Mac video or legacy TP RTSP recording. No audio."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[1]
CAMERA = "http://10.0.0.13:2020/onvif/service"
TP_RTSP_SOURCE = "tp_rtsp"
AVFOUNDATION_SOURCE = "avfoundation"
QUICKTIME_WINDOW_SOURCE = "quicktime_window"


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def wait_flag(root, name, timeout=300):
    print(f"等待 {name}，最多 {timeout}s；Ctrl-C 可取消", flush=True)
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        flag = root / name
        if flag.is_file() and flag.read_text().strip() == "START":
            return
        time.sleep(0.2)
    raise TimeoutError(name)


def validate_config(c):
    if not isinstance(c["seconds"], int) or not 15 <= c["seconds"] <= 600:
        raise ValueError("seconds must be 15..600; no indefinite recording")
    if type(c["window_id"]) is not int or c["window_id"] <= 0:
        raise ValueError("invalid CGWindowID")
    if not c["window_title"].startswith("Loom ") or not c["question"].strip():
        raise ValueError("task-specific title and question required")
    if not Path(c["ffmpeg"]).is_file():
        raise ValueError("verify the actual ffmpeg path first")
    if not isinstance(c["task"], list) or not c["task"] or not all(isinstance(s, str) for s in c["task"]):
        raise ValueError("task must be an argv list, not shell text")
    if "preserve_screen_source" in c and not isinstance(c["preserve_screen_source"], bool):
        raise ValueError("preserve_screen_source must be a boolean")
    if c.get("recorder_ready_source", "log_show") not in ("log_show", "log_stream"):
        raise ValueError("unsupported recorder_ready_source")
    source = c.get("camera_source", TP_RTSP_SOURCE)
    if source not in (TP_RTSP_SOURCE, AVFOUNDATION_SOURCE, QUICKTIME_WINDOW_SOURCE):
        raise ValueError("unsupported camera_source")
    if source == AVFOUNDATION_SOURCE:
        validate_avfoundation_config(c)
    if source == QUICKTIME_WINDOW_SOURCE:
        validate_quicktime_window_config(c)


def validate_avfoundation_config(c):
    index = c.get("camera_index")
    name = c.get("camera_name")
    size = c.get("video_size")
    framerate = c.get("framerate")
    if type(index) is not int or not 0 <= index <= 999:
        raise ValueError("camera_index must be an explicitly enumerated video index")
    if not isinstance(name, str) or not name.strip() or len(name) > 256 or not name.isprintable():
        raise ValueError("camera_name must be the explicitly enumerated printable device name")
    if "screen" in name.casefold():
        raise ValueError("camera_name identifies a screen capture input, not a camera")
    dimensions = re.fullmatch(r"([1-9]\d{0,3})x([1-9]\d{0,3})", size) if isinstance(size, str) else None
    if not dimensions or any(int(dimension) > 8192 for dimension in dimensions.groups()):
        raise ValueError("video_size must be a bounded WIDTHxHEIGHT value")
    if (isinstance(framerate, bool) or not isinstance(framerate, (int, float)) or
            not 1 <= framerate <= 120 or not math.isfinite(framerate)):
        raise ValueError("framerate must be a numeric value from 1 through 120")


def validate_quicktime_window_config(c):
    camera_id = c.get("camera_window_id")
    if type(camera_id) is not int or camera_id <= 0 or camera_id == c["window_id"]:
        raise ValueError("camera_window_id must be a positive ID distinct from the Otty window")
    if c.get("camera_window_title") != "录影":
        raise ValueError("camera_window_title must be the verified QuickTime preview title 录影")
    if c.get("camera_window_owner") != "QuickTime Player":
        raise ValueError("camera_window_owner must be QuickTime Player")
    name = c.get("camera_name")
    if not isinstance(name, str) or not name.isprintable() or name != "FaceTime高清相机":
        raise ValueError("camera_name must identify the enumerated FaceTime高清相机")


def camera_source(config):
    return config.get("camera_source", TP_RTSP_SOURCE)


def camera_recording_metadata(config):
    source = camera_source(config)
    if source == AVFOUNDATION_SOURCE:
        return {
            "camera_mode": "local AVFoundation recording; no ONVIF/RTSP/network access",
            "camera_source": AVFOUNDATION_SOURCE,
            "camera_device": {
                "video_index": config["camera_index"],
                "name": config["camera_name"],
                "video_size": config["video_size"],
                "framerate": config["framerate"],
                "audio_index": "none",
            },
        }
    if source == QUICKTIME_WINDOW_SOURCE:
        return {
            "camera_mode": "QuickTime preview window image, no audio; not native camera stream",
            "camera_source": QUICKTIME_WINDOW_SOURCE,
            "camera_device": {
                "name": config["camera_name"],
                "window_id": config["camera_window_id"],
                "window_title": config["camera_window_title"],
                "window_owner": config["camera_window_owner"],
                "audio": False,
            },
        }
    if source != TP_RTSP_SOURCE:
        raise ValueError("unsupported camera_source")
    return {
        "camera_mode": "local RTSP recording, not SD recording",
        "camera_source": TP_RTSP_SOURCE,
        "camera_device": None,
    }


def camera_recording_paths(source, folder):
    if source not in (AVFOUNDATION_SOURCE, TP_RTSP_SOURCE, QUICKTIME_WINDOW_SOURCE):
        raise ValueError("unsupported camera_source")
    if source == QUICKTIME_WINDOW_SOURCE:
        return folder / "MAC-camera.mov", None
    prefix = "MAC" if source == AVFOUNDATION_SOURCE else "TP"
    return folder / f"{prefix}-camera.mp4", folder / f"{prefix}-progress.txt"


def should_start_screen_compression(config, state):
    if config.get("preserve_screen_source", False):
        return False
    formal = state.get("recordings", {}).get("formal", {})
    return (state.get("status") in ("media-validated", "task-failed") and
            formal.get("screen", {}).get("decode") == "PASS")


def camera_argv(ffmpeg, uri, seconds, output, progress, *, source=TP_RTSP_SOURCE,
                camera_index=None, camera_name=None, video_size=None, framerate=None):
    if source == AVFOUNDATION_SOURCE:
        validate_avfoundation_config({"camera_index": camera_index, "camera_name": camera_name,
                                      "video_size": video_size, "framerate": framerate})
        return [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "warning",
                "-f", "avfoundation", "-framerate", str(framerate),
                "-video_size", video_size, "-i", f"{camera_index}:none",
                "-map", "0:v:0", "-an", "-c:v", "libx264", "-threads", "2",
                "-pix_fmt", "yuv420p", "-t", str(seconds), "-movflags", "+faststart",
                "-progress", str(progress), "-nostats", "-n", str(output)]
    if source != TP_RTSP_SOURCE:
        raise ValueError("unsupported camera_source")
    if uri != "rtsp://10.0.0.13:554/stream1":
        raise ValueError("camera URI changed; review scope rather than guessing")
    return [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "warning",
            "-rtsp_transport", "tcp", "-timeout", "5000000",
            "-allowed_media_types", "video", "-i", uri, "-map", "0:v:0",
            "-an", "-c:v", "copy", "-t", str(seconds), "-movflags", "+faststart",
            "-progress", str(progress), "-nostats", "-n", str(output)]


def recorder_ready_from_log(pid, log_lines):
    return any(f"[{pid}:" in line and "recordingOutputTimerDidUpdate" in line
               for line in log_lines)


@contextmanager
def recorder_marker_stream(enabled):
    if not enabled:
        yield None
        return
    # Start before either recorder. Only current live screencapture timer
    # events are eligible; an empty, dropped or unavailable stream fails shut.
    argv = ["/usr/bin/log", "stream", "--timeout", "15", "--style", "compact",
            "--color", "none", "--level", "default", "--predicate",
            'process == "screencapture" AND eventMessage CONTAINS "recordingOutputTimerDidUpdate"']
    with subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, start_new_session=True) as proc:
        try:
            os.set_blocking(proc.stdout.fileno(), False)
            yield proc
        finally:
            stop_owned(proc)


def read_marker_stream(proc, tail, pids, seen):
    if proc.poll() is not None:
        raise RuntimeError(f"recorder marker stream exited (status={proc.returncode})")
    try:
        data = os.read(proc.stdout.fileno(), 16384)
    except BlockingIOError:
        return tail
    if not data:
        raise RuntimeError("recorder marker stream closed")
    lines = (tail + data).split(b"\n")
    for line in lines[:-1]:
        for pid in pids:
            if (f"screencapture[{pid}:".encode() in line and
                    b"recordingOutputTimerDidUpdate" in line):
                seen.add(pid)
    if len(lines[-1]) >= 16384:
        raise RuntimeError("overlong recorder log record")
    return lines[-1]


def window_argv(window_id, seconds, output):
    return ["/usr/sbin/screencapture", "-x", "-l", str(window_id),
            "-v", "-V", str(seconds), str(output)]


def metadata(text):
    duration = re.search(r"Duration: (\d+):(\d+):([\d.]+)", text)
    video = re.search(r"Video: ([^\n]+)", text)
    if not duration or not video:
        raise ValueError("missing duration/video metadata")
    dimensions = re.search(r"\b(\d{2,5})x(\d{2,5})\b", video[1])
    fps = re.search(r"([\d.]+) fps", video[1])
    if not dimensions or not fps:
        raise ValueError("missing resolution/frame rate")
    return {"duration": int(duration[1]) * 3600 + int(duration[2]) * 60 + float(duration[3]),
            "width": int(dimensions[1]), "height": int(dimensions[2]),
            "fps": float(fps[1]), "audio": bool(re.search(r"Stream #.*Audio:", text)),
            "video": video[1].strip()}


def stop_owned(proc, sig=signal.SIGTERM):
    """Only stop the process group created by this invocation."""
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, sig)
        except ProcessLookupError:
            return
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()


def await_task(command, recorders, timeout):
    end = time.monotonic() + timeout
    while command.poll() is None:
        if any(p.poll() is not None for p in recorders):
            stop_owned(command)
            return "RECORDER_ENDED"
        if time.monotonic() >= end:
            stop_owned(command)
            return "TIMEOUT"
        time.sleep(0.1)
    return command.returncode


class Session:
    def __init__(self, root):
        self.root = root.resolve()
        if REPO not in self.root.parents or "执行记录" not in self.root.parts:
            raise ValueError("session must be inside the project's 执行记录 directory")
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "session.lock").open("x").close()  # never reuse or overwrite a take
        self.state = {"session_id": root.name, "created_at": now(), "status": "preparing",
                      "release": "pending", "recordings": {}, "visual_review": "pending",
                      "audio": False, "camera_mode": "pending"}
        self.children = []
        self.write_state()

    def write_state(self):
        save(self.root / "session.json", self.state)
        c = self.state.get("config", {})
        if c.get("preserve_screen_source", False):
            compression_note = (
                "本次配置 `preserve_screen_source=true`：保留原始素材中的 "
                "窗口 MOV（含短测和 QuickTime 相机预览）；不启动自动转码或删除。\n\n")
        else:
            compression_note = (
                "默认自动转码本次正式及短测窗口录像：生成 `压缩素材/OTTY-screen.mp4`、"
                "QuickTime 来源的 `压缩素材/MAC-camera.mp4`，短测对应文件在 `压缩素材/preflight/`。"
                "H.264、30 fps、保留分辨率；逐项完整解码、时长、尺寸、帧率及体积校验通过，"
                "并复核输出和原片指纹后，自动删除对应 MOV，不长期保留原片。"
                "转码失败保留对应 MOV；进度、删除结果和输出指纹见各 `*-compression.json`，"
                "`session.json` 仍保留录制时的原片校验记录。\n\n")
        camera_info = camera_recording_metadata(c) if c else None
        if camera_info and camera_info["camera_source"] == AVFOUNDATION_SOURCE:
            camera_note = ("使用本次明确枚举并配置的 Mac 摄像头，通过 AVFoundation 直接在电脑本地保存视频；"
                           "输入只选择 video index，audio index 为 none，不请求 ONVIF/RTSP 或网络，不切换设备。")
        elif camera_info and camera_info["camera_source"] == QUICKTIME_WINDOW_SOURCE:
            camera_note = ("使用已核对的 QuickTime Player 预览窗口图像作为相机画面，通过无音频的窗口录制保存；"
                           "这是预览窗口图像，不是原生相机流，保留 MAC-camera.mov，不转码或自动删除。")
        elif camera_info:
            camera_note = ("TP 摄像头通过 ONVIF 查询当前视频 URI，RTSP over TCP 在电脑本地保存 MP4；"
                           "不修改摄像头 SD 卡录像、录像计划、云台或设备配置。")
        else:
            camera_note = "相机来源待 setup.json 明确配置；尚未开始相机访问。"
        (self.root / "操作说明.md").write_text(
            f"# 本次执行说明\n\nsession_id: {self.root.name}\n\n"
            f"问题：{c.get('question', '待设置')}\n\n"
            f"状态：{self.state['status']}；发布：pending。\n\n"
            f"{camera_note} Otty 只录核对过的任务窗口。"
            "两路均无音频，仅本次有限时长，不持续监控。\n\n"
            "目录中的 `preflight/` 为短测，`原始素材/` 为正式双路原片，`日志/` 为完整命令及输出，"
            "`session.json` 为时间、进程结果和媒体校验。原片不覆盖；重试建立新 session。\n\n"
            f"{compression_note}"
            f"执行命令（argv）：`{json.dumps(c.get('task', []), ensure_ascii=False)}`\n\n"
            "开始顺序：窗口核对 → 双路短测 → 人工抽看首/中/末帧 → PREFLIGHT.OK → 正式双路启动"
            " → 两路录制计时确认 → 任务开始 → 两路自然停止 → 媒体校验。\n\n"
            "两路开始不是帧级硬同步；session.json 记录主机 UTC 毫秒时间和启动差，"
            "相机缓冲与设备 OSD 时钟仍可能存在偏差。后期按实际画面校准。\n\n"
            "检查通过只代表录像文件可解码，不代表 Mosaico 正常启动或 Lua/Runtime 验收通过。"
            "画面可能含人员、电脑屏幕及私人信息，公开前必须脱敏并人工复核，禁止自动上传发布。\n\n"
            f"详细结果：见 [session.json](session.json)。错误：{self.state.get('error', '无记录')}。\n")

    def run(self, name, argv, timeout=15, check=True):
        result = subprocess.run(argv, cwd=REPO, capture_output=True, text=True, timeout=timeout)
        path = self.root / "日志" / (name + ".json")
        suffix = 2
        while path.exists():
            path = self.root / "日志" / (name + f"-{suffix}.json")
            suffix += 1
        save(path,
             {"argv": argv, "exit": result.returncode, "output": result.stdout + result.stderr})
        if check and result.returncode:
            raise RuntimeError(f"{name}: exit={result.returncode}; see 日志")
        return result.stdout + result.stderr

    def verify_window(self, window_id, expected_owner, expected_title, label):
        swift = '''import CoreGraphics; import Foundation
let ws = CGWindowListCopyWindowInfo([.optionAll,.excludeDesktopElements], kCGNullWindowID) as! [[String:Any]]
let hit = ws.filter { ($0[kCGWindowNumber as String] as? Int) == Int(CommandLine.arguments[1]) }
let result: [String:Any] = ["allowed": CGPreflightScreenCaptureAccess(), "windows": hit]
print(String(data: try! JSONSerialization.data(withJSONObject: result), encoding: .utf8)!)'''
        data = json.loads(self.run(label + "-window-check", ["/usr/bin/swift", "-e", swift, str(window_id)], 25))
        if not data["allowed"] or len(data["windows"]) != 1:
            raise RuntimeError(f"{label} window/Screen Recording permission unavailable; no fallback")
        w = data["windows"][0]
        if (w.get("kCGWindowOwnerName") != expected_owner or
                w.get("kCGWindowName") != expected_title or w.get("kCGWindowLayer") != 0):
            raise RuntimeError(f"{label} title/owner/layer mismatch; refusing capture")
        return w

    def verify_capture_windows(self, c):
        self.state["verified_window"] = self.verify_window(
            c["window_id"], "Otty", c["window_title"], "otty")
        if camera_source(c) == QUICKTIME_WINDOW_SOURCE:
            self.state["verified_camera_window"] = self.verify_window(
                c["camera_window_id"], c["camera_window_owner"],
                c["camera_window_title"], "camera")

    def camera_uri(self):
        def soap(name, body):
            xml = '<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"><s:Body>' + body + '</s:Body></s:Envelope>'
            output = self.run(name, ["/usr/bin/curl", "--noproxy", "*", "--connect-timeout", "3", "--max-time", "5", "-fsS",
                "-H", f'Content-Type: application/soap+xml; charset=utf-8; action="http://www.onvif.org/ver10/media/wsdl/{name}"',
                "--data-binary", xml, CAMERA], 8)
            return ET.fromstring(output)
        profiles = soap("GetProfiles", '<trt:GetProfiles xmlns:trt="http://www.onvif.org/ver10/media/wsdl"/>')
        if not any(e.attrib.get("token") == "profile_1" for e in profiles.iter()):
            raise RuntimeError("profile_1 not present; stop")
        response = soap("GetStreamUri", '<trt:GetStreamUri xmlns:trt="http://www.onvif.org/ver10/media/wsdl"><trt:StreamSetup><tt:Stream xmlns:tt="http://www.onvif.org/ver10/schema">RTP-Unicast</tt:Stream><tt:Transport xmlns:tt="http://www.onvif.org/ver10/schema"><tt:Protocol>RTSP</tt:Protocol></tt:Transport></trt:StreamSetup><trt:ProfileToken>profile_1</trt:ProfileToken></trt:GetStreamUri>')
        uri = next((e.text for e in response.iter() if e.tag.endswith("}Uri")), None)
        if uri != "rtsp://10.0.0.13:554/stream1":
            raise RuntimeError("unexpected camera URI or SOAP fault; stop, no credential guessing")
        return uri

    def check_media(self, label, path, expected):
        if not path.is_file() or path.stat().st_size == 0:
            raise RuntimeError(f"missing/nonzero media: {path.name}")
        text = self.run(label + "-decode", [self.c["ffmpeg"], "-hide_banner", "-loglevel", "info", "-xerror",
            "-i", str(path), "-map", "0:v:0", "-an", "-f", "null", "-"], expected * 2 + 20)
        m = metadata(text)
        if m["audio"] or m["duration"] < expected - 1 or m["duration"] > expected + 3:
            raise RuntimeError("audio or unexpected recording duration")
        digest = hashlib.sha256()
        with path.open("rb") as original:
            for chunk in iter(lambda: original.read(1024 * 1024), b""):
                digest.update(chunk)
        m.update(bytes=path.stat().st_size, sha256=digest.hexdigest(), decode="PASS")
        for index, stamp in enumerate((0, m["duration"] / 2, m["duration"] - 0.5)):
            self.run(label + f"-frame-{index}", [self.c["ffmpeg"], "-hide_banner", "-loglevel", "error",
                "-ss", str(stamp), "-i", str(path), "-frames:v", "1", "-n", str(path.parent / f"{path.stem}-{index}.jpg")])
        return m

    def pair(self, label, seconds, uri, task=False):
        folder = self.root / ("原始素材" if task else "preflight")
        folder.mkdir()
        screen = folder / "OTTY-screen.mov"
        source = camera_source(self.c)
        camera, progress = camera_recording_paths(source, folder)
        camera_meta = camera_recording_metadata(self.c)
        camera_uri = uri if source == TP_RTSP_SOURCE else None
        camera_role = "camera_window" if source == QUICKTIME_WINDOW_SOURCE else "camera"
        info = {"requested_seconds": seconds, "started_at": now(),
                "camera_source": camera_meta["camera_source"],
                "camera_device": camera_meta["camera_device"],
                "files": {"screen": str(screen.relative_to(self.root)),
                          "camera": str(camera.relative_to(self.root))}}
        if progress is not None:
            info["files"]["camera_progress"] = str(progress.relative_to(self.root))
        self.state["recordings"][label] = info
        processes = []
        ready_source = self.c.get("recorder_ready_source", "log_show")
        info["recorder_ready_source"] = ready_source
        with (folder / "screen-recorder.log").open("x") as sl, (folder / "camera-recorder.log").open("x") as cl:
            if source == QUICKTIME_WINDOW_SOURCE:
                camera_cmd = window_argv(self.c["camera_window_id"], seconds, camera)
            elif source == AVFOUNDATION_SOURCE:
                camera_cmd = camera_argv(
                    self.c["ffmpeg"], camera_uri, seconds, camera, progress, source=source,
                    camera_index=self.c["camera_index"], camera_name=self.c["camera_name"],
                    video_size=self.c["video_size"], framerate=self.c["framerate"])
            else:
                # Preserve the historical five-argument wrapper contract for TP sessions.
                camera_cmd = camera_argv(self.c["ffmpeg"], camera_uri, seconds, camera, progress)
            with recorder_marker_stream(ready_source == "log_stream") as markers:
                end = self.await_recorders_ready(markers, processes, info, source, progress, label, seconds,
                    (("screen", window_argv(self.c["window_id"], seconds, screen), sl),
                     (camera_role, camera_cmd, cl)))
            if any(p.poll() is not None for p in processes):
                raise RuntimeError("recorder exited after ready; task NOT started")
            if task:
                info["task_started_at"] = now()
                self.write_state()
                print("$ " + json.dumps(self.c["task"], ensure_ascii=False), flush=True)
                task_log = (self.root / "日志" / "task-output.txt").open("x")
                command = subprocess.Popen(self.c["task"], cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                           text=True, start_new_session=True)
                self.children.append(("task", command))
                def tee():
                    for line in command.stdout:
                        task_log.write(line)
                        task_log.flush()
                        print(line, end="", flush=True)
                reader = threading.Thread(target=tee, daemon=True)
                reader.start()
                info["task_exit"] = await_task(command, processes, max(1, seconds - 14))
                reader.join(timeout=3)
                task_log.close()
                info["task_finished_at"] = now()
                self.write_state()
                print(f"任务结束 exit={info['task_exit']}；等待两路自然导出，不中断 screencapture", flush=True)
            while any(p.poll() is None for p in processes):
                if time.monotonic() > end:
                    raise TimeoutError("recorder wall-time bound exceeded")
                time.sleep(0.2)
            info["recorder_exits"] = [p.returncode for p in processes]
            if any(p.returncode != 0 for p in processes):
                raise RuntimeError("recorder failed; keep partial output")
        info["finished_at"] = now()
        info["screen"] = self.check_media(label + "-screen", screen, seconds)
        info["camera"] = self.check_media(label + "-camera", camera, seconds)
        launch = [datetime.fromisoformat(info[k + "_launch_at"]) for k in ("screen", "camera")]
        info["launch_delta_seconds"] = (launch[1] - launch[0]).total_seconds()
        self.write_state()

    def await_recorders_ready(self, markers, processes, info, source, progress, label, seconds, jobs):
        for role, argv, log in jobs:
            key = "camera" if role == "camera_window" else role
            info[key + "_launch_at"] = now()
            proc = subprocess.Popen(argv, stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True)
            processes.append(proc)
            self.children.append((role, proc))
            info[key + "_pid"] = proc.pid
        self.write_state()
        started = time.monotonic()
        ready_end = started + min(12, seconds - 2)
        window_camera = source == QUICKTIME_WINDOW_SOURCE
        pids = [p.pid for p in processes] if window_camera else [processes[0].pid]
        tail, seen = b"", set()
        while time.monotonic() < ready_end:
            if any(p.poll() is not None for p in processes):
                raise RuntimeError("recorder exited before ready")
            if markers is None:
                logs = subprocess.run(["/usr/bin/log", "show", "--last", "10s", "--style", "compact", "--predicate", 'process == "screencapture"'], capture_output=True, text=True, timeout=5)
                lines = logs.stdout.splitlines()
                seen = {pid for pid in pids if recorder_ready_from_log(pid, lines)}
            else:
                tail = read_marker_stream(markers, tail, pids, seen)
            camera_ready = (pids[1] in seen if window_camera else
                            progress.is_file() and bool(re.search(r"frame=\s*[1-9]\d*", progress.read_text())))
            if (pids[0] in seen and camera_ready and time.monotonic() < ready_end
                    and all(p.poll() is None for p in processes)):
                info.update(both_ready_at=now(), ready_screencapture_pids=sorted(seen))
                self.write_state()
                print(f"{label}: BOTH_RECORDERS_READY，所选相机 / Otty 录制计时均已确认", flush=True)
                return started + seconds + 20
            time.sleep(0.25)
        raise RuntimeError("recorders not ready; task NOT started")

    def execute(self):
        (self.root / "日志").mkdir()
        try:
            wait_flag(self.root, "SETUP.READY")
            self.c = json.loads((self.root / "setup.json").read_text())
            validate_config(self.c)
            self.state["config"] = self.c
            self.state.update(camera_recording_metadata(self.c))
            self.state["capture_tool_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
            self.state["git_before"] = self.run("git-before", ["/usr/bin/git", "rev-parse", "HEAD"]).strip()
            self.run("dirty-before", ["/usr/bin/git", "-c", "core.quotePath=false", "status", "--short"])
            self.state["branch"] = self.run("branch", ["/usr/bin/git", "branch", "--show-current"]).strip()
            self.verify_capture_windows(self.c)
            uri = self.camera_uri() if camera_source(self.c) == TP_RTSP_SOURCE else None
            self.state["status"] = "preflight"
            self.write_state()
            self.pair("preflight", 8, uri)
            self.state["status"] = "awaiting-preflight-visual-review"
            self.write_state()
            print("短测已保存，须由主 Agent 抽看两路首/中/末帧后写 PREFLIGHT.OK", flush=True)
            wait_flag(self.root, "PREFLIGHT.OK")
            self.verify_capture_windows(self.c)
            self.state["status"] = "recording"
            self.write_state()
            self.pair("formal", self.c["seconds"], uri, task=True)
            self.state["git_after"] = self.run("git-after", ["/usr/bin/git", "rev-parse", "HEAD"]).strip()
            self.run("dirty-after", ["/usr/bin/git", "-c", "core.quotePath=false", "status", "--short"])
            self.state["status"] = "media-validated" if self.state["recordings"]["formal"]["task_exit"] == 0 else "task-failed"
        except BaseException as exc:
            self.state["status"] = "failed"
            self.state["error"] = type(exc).__name__ + ": " + str(exc)
            print(self.state["error"], flush=True)
        finally:
            # Never SIGINT screencapture: let its finite -V finish to preserve the movie.
            # Stop tasks first: they must not keep running while a failed recorder exports.
            for role, proc in reversed(self.children):
                if role not in ("screen", "camera_window"):
                    stop_owned(proc, signal.SIGINT if role == "camera" else signal.SIGTERM)
            for role, proc in self.children:
                if role in ("screen", "camera_window") and proc.poll() is None:
                    try:
                        proc.wait(timeout=self.state.get("config", {}).get("seconds", 15) + 25)
                    except subprocess.TimeoutExpired:
                        os.killpg(proc.pid, signal.SIGKILL)
                        proc.wait()
            self.state["finished_at"] = now()
            self.write_state()
        print("SESSION " + self.state["status"] + " | " + str(self.root), flush=True)
        formal = self.state["recordings"].get("formal", {})
        config = getattr(self, "c", {})
        if should_start_screen_compression(config, self.state):
            self.start_screen_compression()
        elif (config.get("preserve_screen_source", False) and
              self.state["status"] in ("media-validated", "task-failed") and
              formal.get("screen", {}).get("decode") == "PASS"):
            print("preserve_screen_source=true：保留本次窗口 MOV，未启动自动转码", flush=True)
        return 0 if self.state["status"] == "media-validated" else 1

    def start_screen_compression(self):
        """Detach post-processing after final session state; never share its state file."""
        try:
            argv = [sys.executable, str(REPO / "tools" / "compress_otty_recording.py"),
                    "--session-dir", str(self.root), "--ffmpeg", self.c["ffmpeg"],
                    "--all-window-recordings"]
            with (self.root / "日志" / "screen-compression-worker.log").open("x") as log:
                proc = subprocess.Popen(argv, cwd=REPO, stdin=subprocess.DEVNULL,
                                        stdout=log, stderr=log, start_new_session=True, close_fds=True)
            print(f"后台双路/短测 MP4 转码已启动 pid={proc.pid}；查看各 *-compression.json", flush=True)
        except Exception as exc:
            try:
                save(self.root / "screen-compression-launch-error.json", {"error": str(exc), "at": now()})
            except OSError:
                pass  # A full disk must not turn a completed recording into a task failure.
            print(f"后台压缩启动失败，原片保留：{exc}", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--session-dir", required=True, type=Path)
    a = p.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    sys.exit(Session(a.session_dir).execute())
