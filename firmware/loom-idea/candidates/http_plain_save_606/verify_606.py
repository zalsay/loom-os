"""Independently package the linked 606 ELF. Fail closed before writing a main_app."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory

from esptool.bin_image import LoadFirmwareImage
from link_606 import AT, ELF605, P571, elf_resources, exact

sys.path.insert(0, str(P571))
import budget_detail


def verify(build, elf605, dest):
    if not __debug__ or dest.exists():
        raise ValueError("assertions and a fresh output directory required")
    exact(elf605, ELF605)
    elf = build/"sta.elf"
    assets, packed, fonts, page = elf_resources(elf)
    assert (assets, packed, fonts) == elf_resources(elf605)[:3]
    assert gzip.decompress(page) == (AT/"model_config_form.html").read_bytes()
    header = (AT/"public_config_page_606.h").read_text()
    host_page = bytes(int(v,16) for v in re.findall(r'0x([0-9a-f]{2})', header))
    assert gzip.decompress(host_page) == gzip.decompress(page)

    state, _, _ = budget_detail.load_probe().old.b562.native_base()
    assert Path(sys.executable) == state["SDK"]
    overlay = state["overlay"]
    rec = overlay.load("retained_606", state["RECIPE"])
    rec.checked(rec.PINS)
    recipe, layout, _ = rec.load_recipe()
    base, _, _ = overlay.patches()
    db = json.loads((base/"build/compile_commands.json").read_bytes())
    main, = (row for row in db if row["file"] == str(base/"main/main.c"))
    objdump = Path(shlex.split(main["command"])[0]).with_name("riscv32-esp-elf-objdump")

    def check(fn, *targets):
        asm = subprocess.check_output([objdump, "--disassemble="+fn, elf], text=True, timeout=10)
        assert f"<{fn}>:" in asm, fn
        for target in targets:
            assert f"<{target}>" in asm, (fn, target)
        return asm

    boot = check("app_main", "l565_init")
    assert not re.search("httpd_start|esp_wifi_(init|start|connect)|m575_|l605_", boot)
    check("m575_event", "loom_config_static_sta_ready")
    ready = check("loom_config_static_sta_ready", "httpd_start")
    assert ready.count("<httpd_register_uri_handler>") == 3
    check("serve_get", "httpd_resp_send")
    check("serve_post", "httpd_req_recv", "loom_form_submit", "m575_wipe")
    check("loom_form_submit", "m575_load", "m575_save", "m606_write.part.0")
    check("m575_save", "m606_write.part.0")
    check("m606_write.part.0", "m606_crc32", "esp_vfs_fsync", "rename")
    check("m584_storage_worker", "m575_load", "m575_save", "l605_crypt")
    check("l605_observe_connect", "esp_wifi_sta_get_ap_info")
    check("__wrap_esp_ota_mark_app_valid_cancel_rollback", "esp_ota_mark_app_valid_cancel_rollback")
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        for test in ("test_store_606", "test_sta_static_606"):
            subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                            "-fsanitize=address,undefined", AT/(test+".c"), "-o", work/test],
                           cwd=work, check=True, timeout=30)
            subprocess.run([work/test], cwd=work, check=True, timeout=15)
        target = work/"606-main-app.bin"
        subprocess.run([sys.executable, "-I", "-B", "-m", "esptool", "--chip", "esp32s31",
                        "elf2image", *recipe.FLAGS, "-o", target, elf], cwd=work, check=True, timeout=25)
        raw = target.read_bytes()
    image = LoadFirmwareImage("esp32s31", raw)
    assert image.chip_id == 32 and image.calculate_checksum() == image.checksum
    assert image.append_digest and image.calc_digest == image.stored_digest
    assert image.data_length+32 == len(raw) <= recipe.LIMIT
    assert len(raw) == json.loads((build/"STA-BUDGET.json").read_bytes())["sta_lower_bound_image_bytes"]
    assert all(x in raw for x in [page, packed, *fonts, b"/loom/config\0",
               b"/nand/loom-os/model-profile-dev-606\0", b"/nand/loom-os/wifi-sta-v1\0",
               b"loom/settings/wifi-sta/v1/key\0", b"/nand/loom-os/state/loom-usb-install-v1\0"])
    assert b"/nand/loom-os/model-profile-v1\0" not in raw and b"/nand/loom-os/system-bundles/" not in raw
    report = dict(candidate="606 HTTP dev", layout=layout, image_bytes=len(raw),
                  main_app_capacity=recipe.LIMIT, spare_bytes=recipe.LIMIT-len(raw),
                  sha256=sha256(raw).hexdigest(), elf_sha256=sha256(elf.read_bytes()).hexdigest(),
                  baseline_elf=ELF605, verified_system_entries=len(assets), preserved_fonts=len(fonts),
                  form_gzip_bytes=len(page), checksum_and_digest=True, host_tests="passed",
                  model_storage="plaintext, separate file", device_io=0, flashed=False,
                  production_ready=False)
    dest.mkdir(mode=0o700)
    binary = dest/target.name
    with binary.open("xb") as f:
        f.write(raw)
    binary.chmod(0o400)
    assert binary.read_bytes() == raw
    text = json.dumps(report, indent=2)
    (dest/"IMAGE-READBACK.json").write_text(text+"\n")
    print(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("build", "elf605", "fresh_output"):
        parser.add_argument(arg, type=lambda s: Path(s).absolute())
    verify(*vars(parser.parse_args()).values())
