"""Pure text preflight, not a Kconfig evaluator or hardware capability claim."""
import re

START = '# --- Board-specific configuration (managed by esp_board_manager) ---'
END = '# --- End of board-specific configuration ---'
C_SOURCES = tuple('gen_board_'+kind+'_'+part+'.c'
    for kind in ('device', 'periph') for part in ('config', 'handles'))
INPUTS = ('board_manager.defaults',) + C_SOURCES
SYMBOL = r'ESP_BOARD_(?:DEV|PERIPH)_[A-Z][A-Z0-9_]*_SUPPORT'


def booleans(text):
    """Reject ambiguity instead of approximating Kconfig's last-value semantics."""
    values = {}
    for line in text.splitlines():
        line = line.strip()
        active = re.fullmatch(r'CONFIG_('+SYMBOL+r')=([yn])', line)
        unset = re.fullmatch(r'# CONFIG_('+SYMBOL+r') is not set', line)
        if active or unset:
            key = (active or unset)[1]
            if key in values:
                raise ValueError('Duplicate board feature: '+key)
            values[key] = active[2] if active else 'n'
        elif re.match(r'CONFIG_ESP_BOARD_(DEV|PERIPH)_', line):
            raise ValueError('Invalid board feature boolean: '+line)
    return values


def requirements(generated):
    """Read generated declarations and cross-check unconditional header references."""
    if set(generated) != set(INPUTS) or not all(isinstance(v, str) for v in generated.values()):
        raise ValueError('Exactly five generated text inputs required')
    lines = generated['board_manager.defaults'].splitlines()
    if lines.count(START) != 1 or lines.count(END) != 1 or lines.index(START) >= lines.index(END):
        raise ValueError('Unique ordered Board-specific markers required')
    first, last = lines.index(START), lines.index(END)
    section = lines[first+1:last]
    declared = booleans('\n'.join(section))
    overrides = []
    for line in section:
        if not line.startswith('# BMGR_CONFIG_OVERRIDE '):
            continue
        match = re.fullmatch(r'# BMGR_CONFIG_OVERRIDE by Board sdkconfig defaults from .+: CONFIG_('
            +SYMBOL+r')=y', line)
        if not match or match[1] in declared:
            raise ValueError('Invalid or duplicate generated feature override')
        key = match[1]
        # The generator moves an overridden declaration into its later defaults
        # section. Verify that exact assignment, without importing that section.
        candidates = [s.strip() for s in lines[last+1:]
            if re.match(r'(?:# )?CONFIG_'+re.escape(key)+r'(?:=| is not set)', s.strip())]
        if candidates != ['CONFIG_'+key+'=y']:
            raise ValueError('Generated feature override not uniquely enabled: '+key)
        declared[key] = 'y'
        overrides.append(key)
    if not declared or any(v != 'y' for v in declared.values()):
        raise ValueError('Nonempty enabled generated features required')
    base = {s for s in declared if '_SUB_' not in s}
    for key in set(declared)-base:
        parent = key.split('_SUB_', 1)[0]+'_SUPPORT'
        if parent not in base:
            raise ValueError('Generated subtype without parent: '+key)
    refs = []
    for name in C_SOURCES:
        # Comments cannot introduce headers or hide a conditional directive.
        body = re.sub(r'/\*.*?\*/|//[^\n]*', '', generated[name], flags=re.S)
        if re.search(r'^\s*#\s*(?:if|ifdef|ifndef|elif|else|endif)\b', body, re.M):
            raise ValueError('Conditional generated source unsupported: '+name)
        if re.search(r'\\\r?\n', body):
            raise ValueError('Generated line continuation unsupported: '+name)
        found = []
        for line in body.splitlines():
            if not re.match(r'\s*#\s*include\b', line):
                continue
            inc = re.fullmatch(r'\s*#\s*include\s*(?:"([^"]+)"|<([^>]+)>)\s*', line)
            if not inc:
                raise ValueError('Nonliteral generated include: '+name)
            header = inc[1] or inc[2]
            if not re.search(r'(?:^|/)(dev_|periph_)', header):
                continue
            feature = re.fullmatch(r'(dev|periph)_([a-z][a-z0-9_]*)\.h', header)
            if not feature:
                raise ValueError('Unknown board feature header: '+header)
            key = 'ESP_BOARD_'+feature[1].upper()+'_'+feature[2].upper()+'_SUPPORT'
            found.append(dict(source=name, header=header, feature=key))
        if not found:
            raise ValueError('No board feature headers: '+name)
        refs.extend(found)
    if {r['feature'] for r in refs} != base:
        raise ValueError('Generated feature declarations and headers disagree')
    return dict(required=sorted(declared), headers=refs, verified_overrides=sorted(overrides),
        scope='explicit_defaults_only_not_kconfig_or_runtime')


def inspect_features(generated, defaults):
    result = requirements(generated)
    explicit = booleans(defaults)
    missing = [key for key in result['required'] if explicit.get(key) != 'y']
    if missing:
        raise ValueError('Board feature configuration mismatch: '+', '.join(missing))
    return result
