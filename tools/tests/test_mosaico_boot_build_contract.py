import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
MAIN_CMAKELISTS = REPO_ROOT / "firmware/esp-mosaico-claw/main/CMakeLists.txt"


class MosaicoBootBuildContractTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("cmake"), "cmake is required for the component-registration fixture")
    def test_cap_lua_is_an_early_private_requirement_without_kconfig_value(self):
        """Evaluate the real component file with IDF registration mocked before Kconfig exists."""
        cmake = shutil.which("cmake")
        self.assertIsNotNone(cmake)

        fixture = """\
cmake_minimum_required(VERSION 3.16)
function(idf_component_register)
    set(_arguments "${ARGV}")
    list(FIND _arguments "PRIV_REQUIRES" _private_requires_index)
    if(_private_requires_index EQUAL -1)
        message(FATAL_ERROR "main component did not declare PRIV_REQUIRES")
    endif()
    list(SUBLIST _arguments ${_private_requires_index} -1 _private_requirements)
    list(FIND _private_requirements "cap_lua" _cap_lua_index)
    if(_cap_lua_index EQUAL -1)
        message(FATAL_ERROR "cap_lua missing from early PRIV_REQUIRES registration")
    endif()
endfunction()
include([==[MAIN_CMAKELISTS_PATH]==])
""".replace("MAIN_CMAKELISTS_PATH", MAIN_CMAKELISTS.as_posix())

        with tempfile.TemporaryDirectory(prefix="mosaico-boot-cmake-contract-") as tmp_text:
            fixture_path = Path(tmp_text) / "check_component_requirements.cmake"
            fixture_path.write_text(fixture, encoding="utf-8")
            for config_args in ([], ["-DCONFIG_APP_CLAW_CAP_LUA=OFF"]):
                with self.subTest(config=config_args or "undefined"):
                    result = subprocess.run(
                        [cmake, *config_args, "-P", str(fixture_path)],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(
                        result.returncode,
                        0,
                        f"CMake component-registration fixture failed:\n{result.stdout}\n{result.stderr}",
                    )


if __name__ == "__main__":
    unittest.main()
