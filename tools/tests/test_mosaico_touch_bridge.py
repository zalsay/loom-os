"""Exercise the real tap lifecycle helper with a compiled host C harness."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class TouchTapTests(unittest.TestCase):
    def test_owned_release_on_every_failure(self):
        clang = shutil.which("clang")
        self.assertIsNotNone(clang, "clang is required; do not silently skip")
        harness = r'''
#include <assert.h>
#include <string.h>
#include "loom_touch_tap.h"
static char calls[16];
static int n, begin_error, press_error, end_error, cancel_error;
static int begin(void *ctx) { assert(ctx == calls); calls[n++]='b'; return begin_error; }
static int press(void *ctx, uint16_t x, uint16_t y) {
    assert(ctx == calls && x == 10 && y == 20); calls[n++]='p'; return press_error;
}
static void wait(void *ctx, uint32_t ms) { assert(ctx == calls && ms == 32); calls[n++]='w'; }
static int end(void *ctx) { assert(ctx == calls); calls[n++]='e'; return end_error; }
static int cancel(void *ctx) { assert(ctx == calls); calls[n++]='c'; return cancel_error; }
static const loom_touch_tap_ops_t ops = { calls, begin, press, wait, end, cancel };
static void reset(void) {
    memset(calls, 0, sizeof(calls)); n=begin_error=press_error=end_error=cancel_error=0;
}
int main(void) {
    reset(); assert(loom_touch_tap_run(&ops,10,20,32)==0); assert(!strcmp(calls,"bpwe"));
    reset(); begin_error=1; assert(loom_touch_tap_run(&ops,10,20,32)==1); assert(!strcmp(calls,"b"));
    reset(); press_error=2; assert(loom_touch_tap_run(&ops,10,20,32)==2); assert(!strcmp(calls,"bpc"));
    reset(); end_error=3; assert(loom_touch_tap_run(&ops,10,20,32)==3); assert(!strcmp(calls,"bpwec"));
    reset(); end_error=3; cancel_error=4;
    assert(loom_touch_tap_run(&ops,10,20,32)==4); assert(!strcmp(calls,"bpwec"));
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix="loom-touch-tap-") as tmp:
            source, binary = Path(tmp) / "test.c", Path(tmp) / "test"
            source.write_text(harness)
            subprocess.run([clang, "-std=c11", "-Wall", "-Wextra", "-Werror",
                            "-I", str(ROOT / "firmware/esp-mosaico-claw/main"),
                            str(source), "-o", str(binary)], check=True, timeout=20)
            subprocess.run([str(binary)], check=True, timeout=5)


if __name__ == "__main__":
    unittest.main()
