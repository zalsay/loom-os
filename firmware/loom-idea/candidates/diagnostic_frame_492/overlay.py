"""Use the exact 491 source recipe with a display-targeted screen."""
from hashlib import sha256
import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
PARENT = HERE.with_name("diagnostic_frame_491")
RECIPE_SHA256 = "1401c86af816a9aa46e240cf3ca21f24ed73422b731e970a94744e82b8d4aa3d"
recipe = PARENT / "overlay.py"
if sha256(recipe.read_bytes()).hexdigest() != RECIPE_SHA256:
    raise ValueError("491 source recipe changed")
spec = importlib.util.spec_from_file_location("diag491_overlay", recipe)
prior = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prior)
BASE, GEN, ADAPTER, PRESENTER = prior.BASE, prior.GEN, prior.ADAPTER, prior.PRESENTER


def source_set(stage):
    state, changes = prior.source_set(stage)
    changed = prior.LOOM_DISPLAY + "/loom_diag_render.inc"
    if changed not in changes:
        raise ValueError("missing 491 diagnostic screen")
    changes[changed] = (HERE / "loom_diag_render.inc").read_bytes()
    return state, changes
