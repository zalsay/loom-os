"""Fail-closed recognition of CMake/Ninja's forced-glob dry-run prediction.

This is a preflight, not a build runner. Never edits Ninja files, timestamps or
configuration, and never disables regeneration. Callers must separately validate
the sealed source/dependency/target gates before and after this check.
"""
import hashlib
import json
import re
import shlex
import stat
import subprocess
from pathlib import Path


class PreflightError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise PreflightError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical(path):
    path = Path(path).absolute()
    require(path.resolve() == path and '..' not in path.parts, 'noncanonical or linked path')
    return path


def tokens(text):
    require(not any(c in text for c in '$\\\n\r\x00'), 'unsupported Ninja syntax')
    result = shlex.split(text)
    require(all(not any(c.isspace() for c in word) for word in result), 'unsupported spaced path')
    return result


def rule(text, name):
    pattern = r'^rule ' + re.escape(name) + r'\n((?:  [^\n]*\n)+)'
    found = re.findall(pattern, text, re.M)
    require(len(found) == 1, 'unknown or duplicate rule: ' + name)
    values = {}
    for line in found[0].splitlines():
        key, separator, value = line.strip().partition(' = ')
        require(separator and key not in values, 'invalid rule binding')
        values[key] = value
    return values


def edge(text, name):
    pattern = r'^build ([^\n]*): ' + re.escape(name) + r'(?: ([^\n]*))?\n((?:  [^\n]*\n)*)'
    found = re.findall(pattern, text, re.M)
    require(len(found) == 1, 'unknown or duplicate edge: ' + name)
    return found[0]


def glob_script(text, stamp, source):
    """Accept only the observed generated comparator grammar, not arbitrary -P."""
    text = '\n'.join(line for line in text.splitlines() if line and not line.startswith('#')) + '\n'
    pattern = re.compile(
        r'file\((GLOB(?:_RECURSE)?) NEW_GLOB LIST_DIRECTORIES (true|false) "([^";\\\n$]+)"\)\n'
        r'set\(OLD_GLOB\n((?:  "[^";\\\n$]+"\n)*)  \)\n'
        r'if\(NOT "\$\{NEW_GLOB\}" STREQUAL "\$\{OLD_GLOB\}"\)\n'
        r'  message\("-- GLOB mismatch!"\)\n'
        r'  file\(TOUCH_NOCREATE "' + re.escape(str(stamp)) + r'"\)\nendif\(\)\n')
    matches = list(pattern.finditer(text))
    require(matches and ''.join(m.group(0) for m in matches) == text, 'unrecognized glob comparator')
    groups = []
    for match in matches:
        expression = Path(match[3])
        require(expression.is_absolute() and '..' not in expression.parts
                and expression.is_relative_to(source), 'glob outside candidate source')
        old = re.findall(r'  "([^"]+)"', match[4])
        require(old == sorted(set(old)), 'noncanonical old glob list')
        require(all(Path(p).is_absolute() and Path(p).is_relative_to(source)
                    and '..' not in Path(p).parts for p in old), 'old glob outside source')
        groups.append(dict(kind=match[1], directories=match[2], expression=str(expression), old=old))
    return groups


def inspect(build, cmake, expected):
    """Check hashes, exact forced-glob/restat shape, all outputs and all inputs."""
    build, cmake = canonical(build), canonical(cmake)
    require(build.is_dir() and cmake.is_file(), 'missing build or CMake')
    names = ('build.ninja', 'CMakeFiles/rules.ninja', 'CMakeFiles/VerifyGlobs.cmake',
             'CMakeFiles/cmake.verify_globs')
    require(set(expected) == set(names), 'incomplete pinned generated files')
    for name in names:
        path = canonical(build / name)
        require(path.is_file() and digest(path) == expected[name], 'generated file changed: ' + name)
    manifest = (build / 'build.ninja').read_text()
    rules = (build / 'CMakeFiles/rules.ninja').read_text()
    stamp, force = build / 'CMakeFiles/cmake.verify_globs', build / 'CMakeFiles/VerifyGlobs.cmake_force'
    require(not force.exists() and not force.is_symlink(), 'forced node unexpectedly exists')
    require(manifest.count('build ' + str(force) + ': phony\n') == 1,
            'unrecognized forced phony node')
    require(rule(rules, 'RERUN_CMAKE') == dict(
        command=f'{cmake} --regenerate-during-build -S{build.parent} -B{build}',
        description='Re-running CMake...', generator='1'), 'unrecognized regeneration command')
    require(rule(rules, 'VERIFY_GLOBS') == dict(
        command=f'{cmake} -P {build / "CMakeFiles/VerifyGlobs.cmake"}',
        description='Re-checking globbed directories...', generator='1'), 'unrecognized verification command')
    out, ins, properties = edge(manifest, 'VERIFY_GLOBS')
    require(out == str(stamp) and ins == '| ' + str(force)
            and properties == '  pool = console\n  restat = 1\n', 'glob restat edge changed')
    out, ins, properties = edge(manifest, 'RERUN_CMAKE')
    require(properties == '  pool = console\n', 'unexpected regeneration edge properties')
    raw_inputs = tokens(ins)
    require(raw_inputs[:2] == [str(stamp), '|'] and raw_inputs.count('|') == 1
            and '||' not in raw_inputs, 'regeneration dependency channels changed')
    outputs = [canonical(build / p) for p in tokens(out)]
    inputs = [canonical(build / p) for p in raw_inputs if p != '|']
    require(outputs and outputs[0] == build / 'build.ninja'
            and all(p.is_relative_to(build) for p in outputs), 'regeneration outputs outside build')
    require(len(set(outputs)) == len(outputs) and len(set(inputs)) == len(inputs), 'duplicate path')
    require(all(p.is_file() for p in outputs), 'missing or non-file regeneration output')
    require(all(p.is_file() or p.is_dir() for p in inputs), 'missing regeneration input')
    require(max(p.stat().st_mtime_ns for p in inputs) <= min(p.stat().st_mtime_ns for p in outputs),
            'configuration input newer than regeneration output')
    groups = glob_script((build / names[2]).read_text(), stamp, build.parent)
    return dict(build=str(build), inputs=[str(p) for p in inputs], outputs=[str(p) for p in outputs],
                groups=groups, pinned=dict(expected), cmake_sha256=digest(cmake))


def explain(report, text):
    build = report['build']
    force = build + '/CMakeFiles/VerifyGlobs.cmake_force'
    stamp = build + '/CMakeFiles/cmake.verify_globs'
    expected = [f"ninja: Entering directory `{build}'",
                f"ninja explain: output {force} of phony edge with no inputs doesn't exist",
                f'ninja explain: {force} is dirty', f'ninja explain: {stamp} is dirty',
                '[0/2] Re-checking globbed directories...', '[1/2] Re-running CMake...']
    require(text.splitlines() == expected, 'additional or unrecognized dry-run cause')


def state(paths):
    result = {}
    for name in paths:
        path = canonical(name)
        info = path.stat()
        require(stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode), 'unsupported input type')
        result[name] = dict(mode=info.st_mode, mtime_ns=info.st_mtime_ns, size=info.st_size,
                            sha256=digest(path) if path.is_file() else None)
    return result


def verify(build, cmake, expected, dry_text):
    """Run only the pinned glob comparator in an OS no-network/no-file-write sandbox."""
    report = inspect(build, cmake, expected)
    explain(report, dry_text)
    watched = sorted(set(report['inputs'] + report['outputs']
                         + [str(Path(build) / name) for name in expected] + [str(cmake)]))
    before = state(watched)
    argv = ['/usr/bin/sandbox-exec', '-p', '(version 1)(allow default)(deny network*)(deny file-write*)',
            str(cmake), '-P', str(Path(build) / 'CMakeFiles/VerifyGlobs.cmake')]
    result = subprocess.run(argv, capture_output=True, text=True, timeout=25)
    require(result.returncode == 0 and not result.stdout and not result.stderr,
            'glob mismatch or read-only comparator failure: ' + result.stdout + result.stderr)
    require(state(watched) == before, 'configuration input/output metadata changed')
    require(inspect(build, cmake, expected) == report, 'preflight changed during verification')
    return dict(status='forced_glob_dry_prediction_verified_not_built',
                configuration_inputs=len(report['inputs']), regeneration_outputs=len(report['outputs']),
                glob_groups=len(report['groups']), inspected=report,
                verification_argv=argv, observed_state_sha256=hashlib.sha256(
                    json.dumps(before, sort_keys=True).encode()).hexdigest(),
                changes=0, configurations=0, builds=0, deployment_ready=False)
