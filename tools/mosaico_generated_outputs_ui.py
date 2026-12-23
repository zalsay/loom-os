"""Source text inserted into the pinned bundle builder, not a separate runtime import."""

WRAPPER = '''
def _loom_plain_path(value: Path) -> Path:
    path = Path(value).absolute()
    if path != path.resolve():
        raise RuntimeError(f"noncanonical or linked path: {path}")
    return path


def build_scene(module_dir: Path, gspc: Path, output_dir: Path,
                *, profile: Path | None = None, generator: Path | None = None,
                bundle_name: str | None = None, gsp_root: Path | None = None) -> Path:
    # Generators write relative to __file__, not only MOSAIC_SCENE_OUT_DIR.
    # Keep their complete resource/font layout in a disposable build workspace.
    root = _loom_plain_path(UI_ROOT)
    module_dir = _loom_plain_path(module_dir)
    output_dir = _loom_plain_path(output_dir)
    if (not module_dir.is_relative_to(root) or
            not (module_dir / "app.cmake").is_file()):
        raise RuntimeError("module must be a declared UI module")
    if output_dir.is_relative_to(root) or root.is_relative_to(output_dir):
        raise RuntimeError("output must be outside the UI source tree")
    if bundle_name is not None and (Path(bundle_name).name != bundle_name or
                                   bundle_name in {"", ".", ".."}):
        raise RuntimeError("bundle name must be a basename")
    generator = _loom_plain_path(generator or module_dir / "scene" /
                                ("gen_scenes.py" if module_dir.name == "hub" else "gen_scene.py"))
    if not generator.is_relative_to(root) or not generator.is_file():
        raise RuntimeError("generator must be a regular UI input")
    profile = _loom_plain_path(scene_profile(module_dir, profile))
    if not profile.is_file():
        raise RuntimeError("profile must be a regular input")
    for path in root.rglob("*"):
        if path.is_symlink():
            raise RuntimeError(f"linked UI input: {path}")
    if output_dir.exists():
        for path in output_dir.rglob("*"):
            if path.is_symlink():
                raise RuntimeError(f"linked build output: {path}")
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="loom-ui-", dir=output_dir) as work:
        staged = Path(work) / "ui"
        shutil.copytree(root, staged, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        staged_module = staged / module_dir.relative_to(root)
        staged_generator = staged / generator.relative_to(root)
        staged_profile = staged / profile.relative_to(root) if profile.is_relative_to(root) else profile
        icon = {"settings": "settings_root_icon_data.h",
                "weather": "weather_forecast_icon_data.h"}.get(module_dir.name)
        if icon:
            (staged_module / icon).unlink(missing_ok=True)
        result = _build_scene(staged_module, gspc, output_dir, profile=staged_profile,
                              generator=staged_generator, bundle_name=bundle_name, gsp_root=gsp_root)
        if icon:
            # A separate include namespace prevents fallback to a stale source header.
            header = staged_module / icon
            if not header.is_file() or header.is_symlink():
                raise RuntimeError(f"missing generated icon header: {icon}")
            (output_dir / "loom_icons").mkdir(exist_ok=True)
            shutil.copyfile(header, output_dir / "loom_icons" / icon)
        return result


'''

SKILL_DIRS = '''
def loom_skill_dirs(source_name: str, source_root: Path, build_dir: Path) -> list[Path]:
    # Override only the generated skill, never a component's static skills.
    owned = {"cap_boards": "board_hardware_info",
             "lua_module_builder": "builtin_lua_modules"}.get(source_name)
    skills_dir = source_root / 'skills'
    result = sorted(skills_dir.iterdir()) if skills_dir.is_dir() else []
    if owned is None:
        return result
    result = [p for p in result if p.name != owned]
    staged_root = build_dir / 'loom_generated_skills' / source_name / 'skills'
    generated = staged_root / owned
    if staged_root != staged_root.resolve() or not staged_root.is_dir():
        fail(f'Missing or linked generated skill root: {staged_root}')
    if {p.name for p in staged_root.iterdir()} != {owned}:
        fail(f'Unexpected generated skill ownership: {staged_root}')
    if not (generated / SKILL_DOCUMENT_NAME).is_file():
        fail(f'Missing generated skill: {generated}')
    if generated.is_symlink() or any(p.is_symlink() for p in generated.rglob('*')):
        fail(f'Linked generated skill input: {generated}')
    return sorted([*result, generated])


'''
