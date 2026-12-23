"""Measure the exact cost of starting Wi-Fi in the separate Loom IDEA image.

The second link only models an existing, same-image network. It is not a
deployable build, even if it were to fit. No binary leaves the temporary tree.
"""
from hashlib import sha256
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.with_name("voice_528")))
import build as original

RECEIPT_528 = original.ARCHIVE / "2026-12-15-ep04-idea-528-voice/build-check/RESULT.json"


def existing_network_only(source):
    start = source.index(b"typedef struct {\n    esp_netif_t *sta;")
    end = source.index(b"static bool loom_voice_clock(void)", start)
    # Retain TCP/IP, verified HTTPS, Audio and NVS; remove station init/stop only.
    # The test deliberately does not add device support or change credentials.
    return source[:start] + b"""typedef struct { unsigned unused; } loom_voice_net;

static bool loom_voice_wifi(loom_voice_net *net, wifi_config_t *cfg)
{
    (void)net;
    (void)cfg;
    esp_netif_ip_info_t ip;
    esp_netif_t *sta = esp_netif_get_handle_from_ifkey("WIFI_STA_DEF");
    return sta && esp_netif_is_netif_up(sta) && esp_netif_get_ip_info(sta, &ip) == ESP_OK && ip.ip.addr;
}

static void loom_voice_wifi_close(loom_voice_net *net) { (void)net; }

""" + source[end:]


def linked_size(work, base, stock, files, binding, recipe):
    elf = original.link(work, base, stock, files, binding)
    image = work / "temporary-not-for-install.bin"
    subprocess.run([sys.executable, "-I", "-B", "-m", "esptool", "--chip", "esp32s31",
                    "elf2image", *recipe.FLAGS, "-o", image, elf], check=True, timeout=20)
    raw = image.read_bytes()
    return dict(bytes=len(raw), sha256=sha256(raw).hexdigest())


def measure(output):
    original.need(Path(sys.executable) == original.SDK and not sys.flags.optimize, "Isolated SDK Python required")
    baseline = json.loads(original.pin(original.SEALED / "RESULT.json",
        "0f698bb65bba06624bf3cfd2c7eb5e2ae147f3eda5cb385ffe02337aa7bfe6b0"))
    original.pin(original.SEALED / "loom-idea-526-main-app.bin", baseline["app"]["sha256"])
    measurement = json.loads(RECEIPT_528.read_bytes())
    original.pin(original.RECIPE, "b413157de169365e9e42626249fb78a494e22072cde9e94b2d4663563342373b")
    module = original.load("voice_profile_recipe", original.RECIPE)
    module.checked(module.PINS)
    recipe, layout, _ = module.load_recipe()
    recipe.toolchain_checks()
    original.need(layout == baseline["vibe_baseline"] and recipe.LIMIT == measurement["capacity_bytes"],
                  "Retained layout changed")
    with original.runtime_pins() as binding, TemporaryDirectory(prefix="loom-voice-529-") as folder:
        work = Path(folder).resolve()
        base, stock, files = original.patches(baseline)
        original.need(binding["pin_sha256"] == measurement["runtime_pin"] and
                      {name: sha256(raw).hexdigest() for name, raw in files.items()} ==
                      measurement["generated_sha256"], "528 sources differ from measured receipt")
        direct = work / "direct"
        direct.mkdir()
        full = linked_size(direct, base, stock, files, binding, recipe)
        original.need(full["bytes"] == measurement["image_bytes"], "528 size not reproducible")
        reused = work / "reuse"
        reused.mkdir()
        files["main/loom_voice.inc"] = existing_network_only(files["main/loom_voice.inc"])
        reused_result = linked_size(reused, base, stock, files, binding, recipe)
        total, compressed = 0, 0
        for name in binding["files"]:
            raw = (original.ROOT / name).read_bytes()
            total += len(raw)
            compressed += len(zlib.compress(raw, level=9))
        result = dict(
            existing_layout=layout, capacity_bytes=recipe.LIMIT, baseline_526=baseline["app"]["bytes"],
            native_direct=full, same_image_existing_network_only=reused_result,
            wifi_start_stop_link_cost_bytes=full["bytes"] - reused_result["bytes"],
            direct_overage_bytes=full["bytes"] - recipe.LIMIT,
            reused_network_headroom_bytes=recipe.LIMIT - reused_result["bytes"],
            asset_zlib_estimate=dict(current_bytes=total, compressed_bytes=compressed,
                                     savings_before_decoder_bytes=total - compressed),
            verified_existing_network_provider_in_526=False,
            device_requests=0, cloud_requests=0, deployment_ready=False)
    with output.open("x") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("output must not exist")
    measure(args.output.absolute())
