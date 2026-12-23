"""IrisHub event_sink for resident Launcher diagnostics. Does no device I/O.

Use receive from before USB attachment. After verifying the new paired boot
and ELF, pass its live control session's capture_id to report. Console lines
never carry an Iris Boot ID; they cannot establish the cause on their own.
"""
import re

from loom_idea_startup_evidence import boot_id, hex_identity


_STAGE = re.compile(
    r"Launcher diagnostic stage=(bind|first_frame result=not_admitted|"
    r"lua_pcall status=(-?[0-9]{1,6}) top=(-?[0-9]{1,6}) type=(-?[0-9]{1,6}))"
    r"(?:\x1b\[[0-9;]*m)*\r?$"
)


class LauncherLogs:
    def __init__(self, device, control_endpoint):
        if not hex_identity(device, 32) or not control_endpoint:
            raise ValueError("expected pinned device and control endpoint")
        self.device = device
        self.control = control_endpoint
        self.streams = {}
        self.omitted = 0

    async def receive(self, event):
        if event.get("kind") != "log" or not isinstance(event.get("text"), str):
            return
        source = event.get("source")
        device = event.get("device_id")
        if source == "console":
            capture = event.get("capture_id")
            if (event.get("endpoint") != self.control or not hex_identity(capture, 32)
                    or device not in (None, self.device)):
                return
            key = (source, capture)
        elif source in ("stdout", "stderr") and device == self.device and boot_id(event):
            key = (source, boot_id(event))
        else:
            return
        if key not in self.streams and len(self.streams) >= 24:
            self.omitted += 1
            return
        group = self.streams.setdefault(key, {"records": 0, "markers": [], "tail": ""})
        group["records"] += 1
        prefix = "" if event.get("dropped_bytes") else group["tail"]
        lines = (prefix + event["text"]).split("\n")
        group["tail"] = lines.pop()[-512:]
        for line in lines:
            match = _STAGE.search(line)
            if not match:
                continue
            if len(group["markers"]) >= 16:
                self.omitted += 1
                continue
            item = {"stage": match[1].split()[0], "record": group["records"]}
            if match[2] is not None:
                item.update(status=int(match[2]), top=int(match[3]), type=int(match[4]))
            group["markers"].append(item)

    def report(self, status, expected_elf, control_capture_id):
        boot = boot_id(status)
        if (not boot or status.get("device_id") != self.device or not hex_identity(expected_elf, 64)
                or status.get("firmware_sha256") != expected_elf or status.get("firmware_mode") != "normal"
                or not hex_identity(control_capture_id, 32)):
            raise ValueError("unverified status or control capture")
        # Whitelist data to export. Never serialize buffered text, even on error.
        report = dict(boot_id=boot, elf_sha256=expected_elf, framed=[], console_only=[],
                      omitted=self.omitted)
        for (source, identity), group in self.streams.items():
            if source != "console" and identity != boot:
                continue
            row = dict(source=source, records=group["records"], markers=list(group["markers"]))
            if source == "console":
                row.update(boot_id=None, capture_id=identity, same_capture=identity == control_capture_id)
                report["console_only"].append(row)
            else:
                report["framed"].append(row)
        return report
