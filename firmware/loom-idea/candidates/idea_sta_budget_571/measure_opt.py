"""Measure -Oz against the same embedded-assets + Wi-Fi SDK link graph as 570."""
import argparse
import json
from pathlib import Path

import budget_detail as detail
import optimize_link
import solid_assets
import font_assets
import compact_route

LINK = "launcher_autostart_504"
HTTP_REFS = ("httpd_start", "httpd_stop", "httpd_register_uri_handler", "httpd_req_get_hdr_value_len",
             "httpd_resp_send", "httpd_resp_send_err", "httpd_resp_set_status", "httpd_resp_set_type")


def measure(out, source_map, with_http, with_compression, with_fonts, with_compact_route):
    out.mkdir(mode=0o700)
    probe = detail.load_probe()
    previous = probe.old.link_with_widgets
    scope_path = out / "OPT-SCOPE.json"

    def build_optimized(base, stock, files, work, source, overlay, pack):
        official_pin = probe.old.b565.pin
        recipe_path = detail.CAND.with_name(LINK) / "verify.py"

        def pin(path, digest):
            raw = official_pin(path, digest)
            if path == recipe_path:
                anchor = "    run(argv, cwd=BUILD)"
                script = str(optimize_link.__file__)
                route_extension = ""
                if with_compact_route:
                    route = str(compact_route.__file__)
                    asset_root = str(compact_route.CAND)
                    route_extension = f'''    import sys
    sys.path.insert(0, {asset_root!r})
    try:
        _compact = spec_from_file_location("compact_route_571_link", {route!r})
        _route_mod = module_from_spec(_compact)
        _compact.loader.exec_module(_route_mod)
        argv = _route_mod.append_route(argv, BUILD, work)
    finally:
        sys.path.remove({asset_root!r})
'''
                new = f'''    from importlib.util import module_from_spec, spec_from_file_location
    _scoped = spec_from_file_location("size_optimizer_571", {script!r})
    _optimizer = module_from_spec(_scoped)
    _scoped.loader.exec_module(_optimizer)
    argv = _optimizer.relink_args(argv, BUILD, work, {str(source_map)!r}, changes)
{route_extension}    run(argv, cwd=BUILD)'''
                raw = probe.old.change.patch(raw, anchor, new)
                if with_compression:
                    surgery = str(solid_assets.__file__)
                    splice = f'''def link(work, stock, changes):
    from importlib.util import module_from_spec, spec_from_file_location
    _packed = spec_from_file_location("solid_system_assets_571", {surgery!r})
    _codec = module_from_spec(_packed)
    _packed.loader.exec_module(_codec)
    _codec.apply(changes, work)
'''
                    raw = probe.old.change.patch(raw, "def link(work, stock, changes):\n", splice)
                if with_fonts:
                    surgery = str(font_assets.__file__)
                    splice = f'''def link(work, stock, changes):
    from importlib.util import module_from_spec, spec_from_file_location
    _packed_fonts = spec_from_file_location("solid_font_assets_571", {surgery!r})
    _font_codec = module_from_spec(_packed_fonts)
    _packed_fonts.loader.exec_module(_font_codec)
    _font_codec.apply(changes, BASE)
'''
                    raw = probe.old.change.patch(raw, "def link(work, stock, changes):\n", splice)
                    token = '        "main/main.c": "main",'
                    raw = probe.old.change.patch(raw, token, token + '\n'
                        '        "vendor/loom_frozen_components/lvgl__lvgl/src/font/lv_font_montserrat_14.c": "lvgl__lvgl",')
                    raw = probe.old.change.patch(raw, "original if font else s31 / name",
                        "original if font and name not in changes else s31 / name")
            return raw

        probe.old.b565.pin = pin
        try:
            if with_compact_route:
                compact_route.replace_legacy_header(files)
            previous(base, stock, files, work, source, overlay, pack)
            scope_path.write_bytes((work / "OPT-SCOPE.json").read_bytes())
            if with_compact_route:
                (out / "ROUTE-RESOURCE.json").write_bytes((work / "ROUTE-RESOURCE.json").read_bytes())
        finally:
            probe.old.b565.pin = official_pin

    probe.old.link_with_widgets = build_optimized
    detail.map_probe(probe, out, HTTP_REFS if with_http else ())
    budget = json.loads((out / "STA-BUDGET.json").read_text())
    asset = detail.pack_assets(probe)
    result = dict(
        sta_linked_bytes=budget["sta_lower_bound_image_bytes"],
        size_mode="-Oz (selected C code)",
        http_sdk_linked=with_http,
        solid_system_archive_actually_linked=with_compression,
        lossless_fonts_actually_linked=with_fonts,
        http_route_started=False,
        compact_public_route_actually_linked=with_compact_route,
        size_mode_optimized_members=json.loads(scope_path.read_text()),
        estimated_asset_savings_before_decoder=asset["savings_before_decoder_bytes"],
        combined_estimated_bytes_before_decoder=None if with_compression else budget["sta_lower_bound_image_bytes"]-asset["savings_before_decoder_bytes"],
        optimistic_solid_and_preview_savings=asset["solid_savings_before_decoder_bytes"] +
                                      asset["preview_raw_bytes"] - asset["preview_deflate_bytes"],
        main_app_capacity=budget["main_app_capacity_bytes"],
        actual_partition_remaining=budget["remaining_bytes"],
        device_requests=0, runtime_http_enabled=False, production_firmware=False,
    )

    result["optimistic_remaining_before_decoder_and_route"] = (
        None if with_compression else budget["remaining_bytes"] + result["optimistic_solid_and_preview_savings"])
    (out / "COMBINED-BUDGET.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("existing_sta_link_map", type=Path)
    parser.add_argument("new_output", type=Path)
    parser.add_argument("--with-http", action="store_true")
    parser.add_argument("--with-compression", action="store_true")
    parser.add_argument("--with-fonts", action="store_true")
    parser.add_argument("--with-compact-route", action="store_true")
    a = parser.parse_args()
    measure(a.new_output.absolute(), a.existing_sta_link_map.absolute(), a.with_http, a.with_compression, a.with_fonts, a.with_compact_route)
