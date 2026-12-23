"""Exercise the real input-service code on host, then link the S31 candidate."""
from hashlib import sha256
import re
import shlex
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import overlay

STOCK = overlay.BASE / "components/display_service/src"


def stock_function(file, digest, start):
    data = (STOCK / file).read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"sealed display service changed: {file}")
    source = data.decode()
    pos = source.index(start)
    end = source.index("\n}\n", pos) + 3
    return source[pos:end].replace("void IRAM_ATTR display_service_touch_wake_from_isr(",
                                   "static void IRAM_ATTR display_service_touch_wake_from_isr(", 1)


def host_test():
    isr = stock_function("display_service.c",
        "1cd3d1d09bfdd566349fe2ccb4d0c73a379c13ffcddc993727166bf094e03e3a",
        "void IRAM_ATTR display_service_touch_wake_from_isr(")
    read = stock_function("display_service_lvgl.c",
        "2fca7ee0e4e67b9d585095ae453962c416dd14824538f77eac48093b69bf2e4d",
        "static esp_err_t display_service_lvgl_touch_read(")
    with TemporaryDirectory(prefix="loom-touch-fixture-") as tmp:
        (Path(tmp) / "stock_touch_functions.inc").write_text(isr + "\n" + read)
        binary = Path(tmp) / "test_touch"
        subprocess.run(["/usr/bin/clang", "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-I", tmp, str(overlay.CAND / "test_touch.c"), "-o", str(binary)],
                       check=True, timeout=8)
        subprocess.run([str(binary)], check=True, timeout=5)


def run(artifact):
    host_test()
    image_builder = overlay.load(overlay.SEED / "verify_502.py",
                                 "b44271dde37947b5c197fae8ac3ebca0300a160ca9e65222b687ce996ece3257",
                                 "loom_link_502")
    image_builder.overlay = overlay
    result = image_builder.run(artifact)
    cmd = subprocess.check_output([str(image_builder.NINJA), "-t", "commands", "-s", image_builder.ELF],
                                  cwd=image_builder.BUILD, text=True, timeout=8)
    objdump = Path(shlex.split(cmd.split(" && ", 2)[1])[0]).with_name("riscv32-esp-elf-objdump")
    def disassemble(symbol):
        return subprocess.check_output([str(objdump), f"--disassemble={symbol}", str(artifact)],
                                       text=True, timeout=8)
    handler = disassemble("loom_touch_irq")
    platform = disassemble("loom_platform_init") + disassemble("start_board_display") + disassemble("loom_touch_attach")
    wake = disassemble("display_service_touch_wake_from_isr")
    symbols = subprocess.check_output([str(objdump), "-t", str(artifact)], text=True, timeout=8)
    in_iram = lambda name: re.search(r"(?m)^[^\n]*\s\.iram0\.text\s+\S+\s+" + name + r"$", symbols)
    if not (in_iram("loom_touch_irq") and in_iram("display_service_touch_wake_from_isr")
            and re.search(r"<loom_touch_irq>:[\s\S]*<display_service_touch_wake_from_isr>", handler)
            and "<esp_lcd_touch_register_interrupt_callback>" in platform
            and "<display_service_touch_wake_from_isr>:" in wake):
        raise ValueError("S31 target did not retain the IRQ registration and IRAM forwarding path")
    print("PASS S31 IRQ registration and IRAM forwarder linked", flush=True)
    return dict(result, touch_fixture_passed=True, touch_irq_linked=True)
