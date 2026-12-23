"""Compile a private Loom Voice provider against the cached ESP-Claw host APIs.

No factory image is modified, linked, or exported. The 288 build is used
only for headers and its compiler command, never for its Flash layout.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import shlex
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
OLD = HERE.with_name("voice_528")
HOST = ROOT / "firmware/.build-cache/builds/2026-11-04-legacy-build-288/source"
HOST_BUILD = HOST / "build"


def pin(name, digest):
    data = (OLD / name).read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError("528 prototype changed: " + name)
    return data


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError("Ambiguous 528 prototype anchor: " + old)
    return text.replace(old, new, 1)


def between(text, start, end, new):
    old = text[text.index(start):text.index(end, text.index(start))]
    return replace(text, old, new)


def source():
    text = pin("loom_voice.inc", "d97816e0a6437bb3acb740a463c7ec8423588fc53bd19273ae122f84e8d2d562").decode()
    text = replace(text, "/* SYSTEM-only binding. Audio, TLS and Wi-Fi never run on the LVGL task. */",
                   "/* Probe only: expose the binder to a trusted Claw application startup seam. */")
    text = replace(text, '#include "bsp/esp_mosaico.h"\n#include "esp_codec_dev.h"',
                   '#include "lua.h"\n#include "lauxlib.h"\n#include "wifi_manager.h"')
    for header in ("esp_event.h", "esp_netif.h", "esp_netif_sntp.h", "esp_wifi.h", "nvs_flash.h"):
        text = replace(text, f'#include "{header}"\n', "")
    text = replace(text, '#include "nvs.h"', '#include "nvs.h"\n#include "freertos/FreeRTOS.h"\n#include "freertos/task.h"')
    text = replace(text, "    wifi_config_t sta;\n", "")
    text = replace(text, 'nvs_flash_init() != ESP_OK || nvs_open(', 'nvs_open(')
    text = between(text, "    size_t len = sizeof(cfg->auth) - 7,", "    nvs_close(nvs);", """    size_t len = sizeof(cfg->auth) - 7;
    memcpy(cfg->auth, "Bearer ", 7);
    bool ok = nvs_get_str(nvs, "mr_token", cfg->auth + 7, &len) == ESP_OK && len > 1;
""")
    text = replace(text, "    cfg->sta.sta.threshold.authmode = pass > 1 ? WIFI_AUTH_WPA2_PSK : WIFI_AUTH_OPEN;\n", "")
    text = between(text, "typedef struct {\n    esp_netif_t *sta;", "static void loom_voice_uuid(", """static bool loom_voice_host_ready(void)
{
    wifi_manager_status_t wifi = {0};
    wifi_manager_get_status(&wifi);
    /* The host owns STA and SNTP; this provider must not mutate either. */
    return wifi.sta_connected && time(NULL) >= 1735689600;
}

""")
    text = replace(text, "    loom_voice_net net = {0};\n", "")
    text = replace(text, "!loom_voice_wifi(&net, &cfg->sta) || !loom_voice_clock()", "!loom_voice_host_ready()")
    text = replace(text, "    loom_voice_wifi_close(&net);\n", "")
    text = replace(text, "static void loom_voice_worker(", '#include "capture.inc"\n\nstatic void loom_voice_worker(')
    text = between(text, "    result = VOICE_MIC;", "done:\n    if (wav)", """    size_t size = 0;
    result = VOICE_NETWORK;
    if (!loom_voice_host_ready()) goto done;
    result = loom_voice_capture(wav + LV_VOICE_WAV_HEADER, &size);
    if (result == VOICE_SENDING && !atomic_load(&loom_voice_cancel)) {
        atomic_store(&loom_voice_phase, VOICE_SENDING);
        result = loom_voice_submit(&cfg, wav, size);
    }
""")
    # External C symbol only. There is deliberately no global Lua module,
    # capability descriptor, native RPC or automatic recording registration.
    return replace(text, "static void loom_voice_bind(lua_State *vm)",
                   "void loom_claw_voice_bind(lua_State *vm)")


def compile_probe(work):
    content = source()
    generated = work / "claw_voice.c"
    generated.write_text(content)
    (work / "voice_wire.h").write_bytes(pin(
        "voice_wire.h", "cede2a84369a629fb5ac5af78a597cb2bc87175ed1e207c4b3d71934bf7b6d9a"))
    entries = json.loads((HOST_BUILD / "compile_commands.json").read_bytes())
    main, = [row for row in entries if row["file"] == str(HOST / "main/main.c")]
    argv = shlex.split(main["command"])
    assert argv[-4] == "-o" and argv[-2:] == ["-c", main["file"]]
    includes = []
    for suffix in ("/audio_hub.c", "/cap_lua_runtime.c", "/esp_http_client.c", "/esp_crt_bundle.c", "/nvs_api.cpp"):
        row, = [row for row in entries if row["file"].endswith(suffix)]
        for arg in shlex.split(row["command"]):
            if arg.startswith("-I") and arg not in includes:
                includes.append(arg)
    obj = work / "claw_voice.o"
    flags = [arg for arg in argv[:-4] if not arg.startswith("-fmacro-prefix-map=")]
    subprocess.run([*flags, "-iquote", HERE, *includes, "-o", obj, "-c", generated],
                   cwd=HOST_BUILD, check=True, timeout=30)
    compiler = Path(argv[0])
    assert compiler.name == "riscv32-esp-elf-gcc"
    symbols = subprocess.check_output([compiler.with_name("riscv32-esp-elf-nm"), obj], text=True, timeout=10)
    assert "\n" in symbols and obj.read_bytes()[18:20] == b"\xf3\x00"
    imported = set(re.findall(r"\bU (\w+)$", symbols, re.M))
    required = {"audio_hub_get_capture", "audio_capture_open_subscriber", "audio_capture_sub_read",
                "audio_capture_close_subscriber", "wifi_manager_get_status", "esp_http_client_open"}
    assert required <= imported and re.search(r"\bT loom_claw_voice_bind$", symbols, re.M)
    forbidden = ("esp_wifi_", "esp_codec_", "bsp_audio_", "esp_netif_sntp_", "cap_lua_register_")
    assert not any(name.startswith(forbidden) for name in imported)
    print("PASS S31 object: shared ESP-Claw microphone and Wi-Fi status, private binder, no owner reinitialization")
    return dict(compile_passed=True, sources_sha256=sha256(content.encode()).hexdigest(),
                capture_sha256=sha256((HERE / "capture.inc").read_bytes()).hexdigest(),
                object_bytes=obj.stat().st_size, provider_dependencies=sorted(required),
                registered=False, linked_firmware=False, device_requests=0, cloud_requests=0)


def test_capture(work):
    audio_include = HOST / "third-party/esp-claw/components/common/audio_hub/include"
    sdk_include = HOST.parent.parent / "2026-10-27-native-control-01/esp-idf/components/esp_common/include"
    test = work / "test_capture"
    subprocess.run(["clang", "-std=c11", "-Wall", "-Wextra", "-Werror",
                    "-I", audio_include, "-I", sdk_include, "-I", HOST_BUILD / "config",
                    HERE / "test_capture.c", "-o", test],
                   check=True, timeout=20)
    subprocess.run([test], check=True, timeout=5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args()
    if args.receipt and (args.receipt.exists() or args.receipt.is_symlink()):
        parser.error("receipt path already exists")
    with TemporaryDirectory(prefix="loom-claw-voice-530-") as temp:
        work = Path(temp).resolve()
        test_capture(work)
        result = compile_probe(work)
        result["host_capture_cases_passed"] = 9
    if args.receipt:
        with args.receipt.open("x") as out:
            json.dump(result, out, indent=2)
            out.write("\n")
