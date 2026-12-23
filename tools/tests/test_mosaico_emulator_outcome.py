import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mosaico_emulator_outcome import classify, validate_uart_only_profile


class OutcomeTests(unittest.TestCase):
    def test_wrapper_is_not_application(self):
        self.assertFalse(classify("Calling app_main()\n", 0)["real_application_entered"])

    def test_previous_usb_failure(self):
        raw = ("Calling app_main()\ncheck_dwc2 177: ASSERT FAILED\n"
               "ESP_ERROR_CHECK failed: 0x107\nabort() was called\nSW_CPU_RESET\n")
        result = classify(raw, 0)
        self.assertEqual(result["status"], "blocked_before_real_app_main")
        self.assertEqual(result["abort_count"], 1)
        self.assertEqual(result["simulated_reset_count"], 1)
        self.assertTrue(result["fatal_lines"])

    def test_real_main_with_failure(self):
        result = classify("I (1) app: Starting app\nESP_ERROR_CHECK failed\n", 0)
        self.assertEqual(result["status"], "application_entered_then_failed")

    def test_entry_is_still_not_runtime_acceptance(self):
        result = classify("\x1b[32mI (1) app: Starting app\x1b[0m\n", 0)
        self.assertEqual(result["status"], "application_entered_unverified")
        self.assertEqual(result["runtime"], "not_verified")
        self.assertFalse(result["hardware_acceptance"])

    def test_host_failure(self):
        self.assertEqual(classify("", 124)["status"], "host_execution_failed")

    def test_profile_is_exactly_one_change(self):
        baseline = "CONFIG_USB_HS_CONSOLE_USB_CDC_AUTO_INIT=y\nCONFIG_ESP_CONSOLE_UART_DEFAULT=y\n"
        derived = baseline.replace("CONFIG_USB_HS_CONSOLE_USB_CDC_AUTO_INIT=y",
                                   "# CONFIG_USB_HS_CONSOLE_USB_CDC_AUTO_INIT is not set")
        self.assertEqual(len(validate_uart_only_profile(baseline, derived)), 1)

    def test_reject_unrelated_config_weakening(self):
        baseline = "CONFIG_USB_HS_CONSOLE_USB_CDC_AUTO_INIT=y\nCONFIG_ESP_CONSOLE_UART_DEFAULT=y\n"
        with self.assertRaises(ValueError):
            validate_uart_only_profile(baseline, baseline.replace("=y", "=n"))


if __name__ == "__main__":
    unittest.main()
