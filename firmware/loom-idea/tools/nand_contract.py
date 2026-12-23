"""Read-only text preflight for pinned NAND1.4.4 and the selected board.

Not a general C preprocessor or Kconfig evaluator. display_build separately pins
complete source trees; a real build's sdkconfig must be checked afterwards.
Never builds, generates, mounts, formats, or contacts a device.
"""
from pathlib import Path
import re
from display_closure import regular

SYMBOL = 'CONFIG_NAND_FLASH_ENABLE_BDL'
API = 'spi_nand_flash_init_with_layers'
SIGNATURE = (r'esp_err_t\s+'+API+r'\s*\(\s*spi_nand_flash_config_t\s*\*config\s*,'
    r'\s*esp_blockdev_handle_t\s*\*wl_bdl\s*\)')


def explicit_y(text):
    """One exact enabled boolean, no duplicate, disabled or malformed assignment."""
    relevant = [line.strip() for line in text.splitlines()
        if re.match(r'^\s*(?:'+SYMBOL+r'\b|#\s*'+SYMBOL+r'\b)', line)]
    if relevant != [SYMBOL+'=y']:
        raise ValueError('NAND BDL must be uniquely and explicitly enabled')
    return dict(symbol=SYMBOL, value='y', assignments=1)


def _c(text):
    return re.sub(r'/\*.*?\*/|//[^\n]*', '', text, flags=re.S)


def source_contract(board, header, implementation, kconfig):
    board, header, implementation = map(_c, (board, header, implementation))
    call = (r'\bret\s*=\s*'+API+r'\s*\(\s*\(spi_nand_flash_config_t\s*\*\)'
        r'\s*&nand_config\s*,\s*&wl_bdl\s*\)\s*;')
    if len(re.findall(r'\b'+API+r'\s*\(', board)) != 1 or len(re.findall(call, board)) != 1:
        raise ValueError('Selected board layered NAND call changed')
    if len(re.findall(r'\.format_if_mount_failed\s*=\s*false\s*,', board)) != 1:
        raise ValueError('NAND no-format-on-mount-failure contract changed')
    for text, tail, label in ((header,r';','declaration'),
            (implementation,r'\{[^#]*\}','implementation')):
        if len(re.findall(SIGNATURE, text)) != 1:
            raise ValueError('NAND layered API signature changed: '+label)
        guarded = r'#ifdef[ \t]+'+SYMBOL+r'\s+'+SIGNATURE+r'\s*'+tail+r'\s*#endif\b'
        if len(re.findall(guarded, text)) != 1:
            raise ValueError('NAND layered API BDL guard changed: '+label)
    blocks = re.findall(r'(?ms)^[ \t]*config[ \t]+NAND_FLASH_ENABLE_BDL[ \t]*\n(.*?)'
        r'(?=^[ \t]*(?:config|endmenu)\b|\Z)', kconfig)
    if len(blocks) != 1:
        raise ValueError('NAND BDL Kconfig declaration ambiguous')
    lines = [line.strip() for line in blocks[0].splitlines()]
    if (len([x for x in lines if x.startswith('bool ')]) != 1
            or [x for x in lines if x.startswith('default ')] != ['default n']
            or [x for x in lines if x.startswith('depends on ')] != ['depends on IDF_INIT_VERSION >= "6.0"']):
        raise ValueError('Pinned NAND BDL Kconfig contract changed')
    return dict(api=API, guarded_by=SYMBOL, component_default='n',
        dependency='IDF_INIT_VERSION >= "6.0"', format_if_mount_failed=False)


def inspect(board, component, defaults):
    component = Path(component)
    paths = dict(board=Path(board),header=component/'include/spi_nand_flash.h',
        implementation=component/'src/nand.c',kconfig=component/'Kconfig',defaults=Path(defaults))
    files = {name:regular(path) for name,path in paths.items()}
    text = {name:path.read_text() for name,path in paths.items()}
    source = source_contract(*(text[n] for n in ('board','header','implementation','kconfig')))
    return dict(schema=1, source=source, defaults=explicit_y(text['defaults']), files=files)


def resolved(sdkconfig):
    path = Path(sdkconfig)
    fingerprint = regular(path)
    return dict(config=explicit_y(path.read_text()), file=fingerprint,
        kconfig_evaluated_by='real IDF build', runtime_ready=False, device_requests=0)
