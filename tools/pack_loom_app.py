"""Create a local foreground Loom App package for the Agent or Launcher."""
import argparse
import json
import re
from pathlib import Path

FOREGROUND_CAPABILITIES = {"ui", "lvgl", "network", "sensor", "gpio", "i2c", "microphone"}


def pack(source, destination):
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8-sig"))
    app_id = manifest["id"]
    if not re.fullmatch(r"[a-z][a-z0-9]*(?:\.[a-z0-9][a-z0-9-]*)+", app_id):
        raise ValueError("invalid App id")
    permissions = manifest.get("permissions", {})
    if not isinstance(permissions, dict) or "services" in manifest or any(
        name not in FOREGROUND_CAPABILITIES and rule is not False for name, rule in permissions.items()
    ):
        raise ValueError("local Apps cannot request system capabilities or background services")
    files = []
    for path in sorted(source.rglob("*")):
        name = path.relative_to(source).as_posix()
        if path.is_symlink():
            raise ValueError("symlinks are not package files")
        if path.is_dir() or name == "manifest.json" or any(s.startswith(".") for s in path.relative_to(source).parts):
            continue
        content = path.read_bytes().decode("utf-8")
        if "\0" in content:
            raise ValueError("only text files are supported")
        files.append({"path": name, "content": content})
    if manifest["entry"] not in {f["path"] for f in files}:
        raise ValueError("entry file missing")
    payload = json.dumps(dict(manifest=manifest, files=files), ensure_ascii=False,
                         separators=(",", ":")).encode("utf-8")
    if len(payload) > 65536:
        raise ValueError("local package exceeds 64 KiB")
    destination.mkdir(parents=True, exist_ok=True)
    output = destination / (app_id + ".json")
    with output.open("xb") as fp:
        fp.write(payload)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(pack(args.source, args.destination))
