import subprocess
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
POLICY_HEADER = (
    REPO_ROOT
    / "firmware/esp-mosaico-claw/components/http_server/loom_control_path_policy.h"
)


HARNESS = r'''#include <stdio.h>
#include "loom_control_path_policy.h"

static int expect(const char *name, bool actual, bool expected)
{
    if (actual != expected) {
        fprintf(stderr, "%s: got %d expected %d\n", name, actual, expected);
        return 1;
    }
    return 0;
}

int main(void)
{
    int failures = 0;
    failures += expect("root canonical", loom_control_path_is_canonical("/"), true);
    failures += expect("nested canonical", loom_control_path_is_canonical("/apps/demo.lua"), true);
    failures += expect("null rejected", loom_control_path_is_canonical(NULL), false);
    failures += expect("relative rejected", loom_control_path_is_canonical("apps/demo"), false);
    failures += expect("duplicate slash rejected", loom_control_path_is_canonical("/apps//demo"), false);
    failures += expect("trailing slash rejected", loom_control_path_is_canonical("/apps/"), false);
    failures += expect("dot segment rejected", loom_control_path_is_canonical("/apps/./demo"), false);
    failures += expect("dotdot segment rejected", loom_control_path_is_canonical("/apps/../demo"), false);
    failures += expect("percent residue rejected", loom_control_path_is_canonical("/apps/%2e/demo"), false);
    failures += expect("backslash rejected", loom_control_path_is_canonical("/apps\\demo"), false);

    failures += expect("runtime root protected", loom_control_path_is_runtime_subtree("/loom-os-runtime"), true);
    failures += expect("runtime child protected", loom_control_path_is_runtime_subtree("/loom-os-runtime/autostart.json"), true);
    failures += expect("runtime prefix sibling allowed", loom_control_path_is_runtime_subtree("/loom-os-runtime-old"), false);
    failures += expect("unrelated path allowed", loom_control_path_is_runtime_subtree("/apps/demo"), false);

    failures += expect("recursive data root blocked", loom_control_path_is_runtime_delete_target("/"), true);
    failures += expect("recursive runtime root blocked", loom_control_path_is_runtime_delete_target("/loom-os-runtime"), true);
    failures += expect("recursive runtime child blocked", loom_control_path_is_runtime_delete_target("/loom-os-runtime/cache"), true);
    failures += expect("recursive sibling allowed", loom_control_path_is_runtime_delete_target("/loom-os-runtime-old"), false);
    failures += expect("recursive unrelated path allowed", loom_control_path_is_runtime_delete_target("/apps"), false);
    failures += expect("invalid recursive target not canonical", loom_control_path_is_runtime_delete_target("/apps/../"), false);
    return failures == 0 ? 0 : 1;
}
'''


class LoomControlPathPolicyTests(unittest.TestCase):
    def test_host_c_harness(self):
        with tempfile.TemporaryDirectory(prefix="loom-control-path-policy-") as temp_dir:
            temp = Path(temp_dir)
            source = temp / "policy_test.c"
            binary = temp / "policy_test"
            source.write_text(HARNESS, encoding="utf-8")
            subprocess.run(
                [
                    "cc",
                    "-std=c11",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    f"-I{POLICY_HEADER.parent}",
                    str(source),
                    "-o",
                    str(binary),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run([str(binary)], check=True, capture_output=True, text=True)


if __name__ == "__main__":
    unittest.main()
