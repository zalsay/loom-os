"""Conservative log review for host simulation; never hardware acceptance."""
import re


def config_values(text):
    values = {}
    for line in text.splitlines():
        if re.fullmatch(r"CONFIG_[A-Z0-9_]+=.*", line):
            key, value = line.split("=", 1)
            values[key] = value
        else:
            match = re.fullmatch(r"# (CONFIG_[A-Z0-9_]+) is not set", line)
            if match:
                values[match.group(1)] = "n"
    return values


def validate_uart_only_profile(baseline, derived):
    old, new = config_values(baseline), config_values(derived)
    changed = {key: [old.get(key), new.get(key)] for key in old.keys() | new.keys()
               if old.get(key) != new.get(key)}
    expected = {"CONFIG_USB_HS_CONSOLE_USB_CDC_AUTO_INIT": ["y", "n"]}
    if changed != expected:
        raise ValueError("unexpected simulation config delta: " + repr(changed))
    if new.get("CONFIG_ESP_CONSOLE_UART_DEFAULT") != "y":
        raise ValueError("UART console must remain enabled")
    return changed


def classify(text, returncode):
    text = re.sub(r"\x1b\[[0-9;]*m", "", text)
    entered = bool(re.search(r"\bStarting app\s*$", text, re.M))
    errors = [line for line in text.splitlines() if re.search(
        r"ASSERT FAILED|assert failed|ESP_ERROR_CHECK failed|abort\(\) was called|"
        r"Guru Meditation|CPU fault|SW_CPU_RESET|Load access fault|Store access fault",
        line, re.I)]
    status = "application_entered_unverified" if entered else "blocked_before_real_app_main"
    if errors:
        status = "application_entered_then_failed" if entered else "blocked_before_real_app_main"
    elif returncode != 0:
        status = "host_execution_failed"
    return dict(status=status, real_application_entered=entered,
                wrapper_marker_seen="Calling app_main()" in text,
                fatal_lines=errors, abort_count=text.count("abort() was called"),
                simulated_reset_count=text.count("SW_CPU_RESET"),
                host_returncode=returncode, runtime="not_verified", UI="not_verified",
                HTTP="not_verified", hardware_acceptance=False)
