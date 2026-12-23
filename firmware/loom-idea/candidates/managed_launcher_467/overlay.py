"""Add an in-memory observer to the exact 462 wiring and 415 entry point."""


def replace(source, old, new):
    if source.count(old) != 1:
        raise ValueError("467 overlay source anchor drift")
    return source.replace(old, new, 1)


def wiring(source):
    source = replace(source, "static loom462_startup_t startup_check;\n",
                     "static loom462_startup_t startup_check;\n"
                     "static uint64_t startup_observed_ms;\n"
                     '#include "startup_status.inc"\n')
    return replace(source, "                          loom462_sample(&startup_check, &trial, owner, now_ms);\n",
                   "                          loom462_sample(&startup_check, &trial, owner, now_ms);\n"
                   "    if (observed) startup_observed_ms = now_ms;\n")


def main(source):
    source = replace(source, '#include "health_gate.h"\n',
                     '#include "health_gate.h"\n#include "startup_status.h"\n')
    return replace(source, "    iris_ota_support_start();\n",
                   "    iris_ota_support_start();\n"
                   "    ESP_ERROR_CHECK_WITHOUT_ABORT(loom467_register_startup_status());\n")
