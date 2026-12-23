"""Host regression tests for the imported Mosaico charging screen policy."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
POLICY_DIR = (
    ROOT
    / "firmware/esp-mosaico-claw/components/mosaic_ui"
)


class ChargingScreenPolicyTests(unittest.TestCase):
    def test_real_c_policy_with_clang_stub_harness(self) -> None:
        clang = shutil.which("clang")
        self.assertIsNotNone(clang, "clang is required for the C policy harness")
        harness = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include "mosaic_charging_screen_policy.h"

int main(void) {
    const uint32_t timeout_ms = 30000U;

    /* Ordinary no-charge operation still arms and can enter idle sleep. */
    assert(!mosaic_charging_screen_is_charging(false, true));
    assert(!mosaic_charging_screen_is_charging(true, false));
    assert(mosaic_charging_screen_timer_may_arm(
        timeout_ms, false, false, true, true));
    assert(mosaic_charging_screen_sleep_may_start(
        timeout_ms, false, false, true, true, true));

    /* A valid charging transition wakes through the screen-task command. */
    const uint32_t start = mosaic_charging_screen_notification_commands(
        false, true, true);
    assert(start == (MOSAIC_CHARGING_SCREEN_CMD_REARM |
                     MOSAIC_CHARGING_SCREEN_CMD_WAKE));
    assert(!mosaic_charging_screen_timer_may_arm(
        timeout_ms, true, false, true, true));
    /* A previously queued SLEEP cannot pass the policy gate. */
    assert(!mosaic_charging_screen_sleep_may_start(
        timeout_ms, true, false, true, true, true));
    assert(mosaic_charging_screen_abort_paused_sleep(true, false));
    assert(mosaic_charging_screen_abort_paused_sleep(false, true));

    /* Repeated samples do not perturb the timer or issue another wake. */
    assert(mosaic_charging_screen_notification_commands(true, true, true) == 0U);

    /* Unknown telemetry clears the charging inhibit and restores one full cycle. */
    const uint32_t unknown = mosaic_charging_screen_notification_commands(
        true, false, true);
    assert(unknown == MOSAIC_CHARGING_SCREEN_CMD_REARM);
    assert(mosaic_charging_screen_timer_may_arm(
        timeout_ms, false, false, true, true));
    assert(mosaic_charging_screen_timer_period_us(timeout_ms) == 30000000ULL);

    /* Stopping charge also rearms a complete user-configured period. */
    assert(mosaic_charging_screen_notification_commands(true, true, false) ==
           MOSAIC_CHARGING_SCREEN_CMD_REARM);
    assert(mosaic_charging_screen_timer_period_us(120000U) == 120000000ULL);

    /* User-configured timeout 0 remains “never sleep”, even when unplugged. */
    assert(!mosaic_charging_screen_timer_may_arm(
        0U, false, false, true, true));
    assert(!mosaic_charging_screen_sleep_may_start(
        0U, false, false, true, true, true));

    return 0;
}
"""
        with tempfile.TemporaryDirectory(prefix="mosaico-charge-policy-") as temp:
            tempdir = Path(temp)
            source = tempdir / "charging_policy_harness.c"
            binary = tempdir / "charging_policy_harness"
            source.write_text(harness, encoding="utf-8")
            compiled = subprocess.run(
                [
                    str(clang),
                    "-std=c11",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-I",
                    str(POLICY_DIR),
                    str(source),
                    "-o",
                    str(binary),
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            result = subprocess.run(
                [str(binary)], check=False, capture_output=True, text=True
            )
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
