"""Read-only build-target diagnosis and an exact SDK-library guard transform.

No candidate writes, configuration, build, device, or process operations.
"""
from collections import deque
from pathlib import Path
import hashlib
import re

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT/'tools/mosaico_legacy_profile/legacy_layout.cmake'
HELPER = ROOT/'tools/mosaico_legacy_profile/legacy_target_guard_v2.cmake'
OLD_CONDITION = '        if(target MATCHES "(^flash$|(^|-)flash$|^erase[-_]|^monitor$|^merge-bin$|efuse)")'
ANCHOR = 'function(loom_legacy_block_directory directory)'


def guarded_profile(original, expected_sha256, helper):
    """Return a new profile, never modify a frozen profile/candidate in place."""
    if hashlib.sha256(original.encode()).hexdigest() != expected_sha256:
        raise ValueError('frozen legacy profile digest differs')
    if original.count(OLD_CONDITION) != 1 or original.count(ANCHOR) != 1:
        raise ValueError('legacy target guard shape differs')
    if helper != HELPER.read_text() or 'function(loom_legacy_target_should_block target result)' not in helper:
        raise ValueError('exact reviewed helper required')
    value = original.replace(ANCHOR, helper+'\n'+ANCHOR, 1)
    return value.replace(OLD_CONDITION,
        '        loom_legacy_target_should_block("${target}" should_block)\n'
        '        if(should_block)', 1)


def ninja_words(value):
    """Decode Ninja escaped spaces, colons and dollars; reject variables."""
    words, word = [], ''
    index = 0
    while index < len(value):
        c = value[index]
        if c == '$':
            index += 1
            if index >= len(value) or value[index] not in '$ :':
                raise ValueError('unexpanded Ninja variable in target path')
            word += value[index]
        elif c.isspace():
            if word:
                words.append(word)
                word = ''
        else:
            word += c
        index += 1
    if word:
        words.append(word)
    return words


def ninja_graph(text):
    graph = {}
    text = re.sub(r'\$\r?\n[ \t]*', '', text)
    # CMake absolute output aliases use this single generated variable.
    text = re.sub(r'\$\{cmake_ninja_workdir\}', '', text)
    for line in text.splitlines():
        if not line.startswith('build '):
            continue
        match = re.search(r'(?<!\$): ', line)
        if not match:
            raise ValueError('invalid Ninja build edge')
        outputs = [n for n in ninja_words(line[6:match.start()]) if n != '|']
        body = ninja_words(line[match.end():])
        if not outputs or not body:
            raise ValueError('missing Ninja outputs/rule')
        dependencies = [n for n in body[1:] if n not in ('|', '||', '|@')]
        for name in outputs:
            if name in graph and graph[name] != dependencies:
                raise ValueError('conflicting Ninja target: '+name)
            graph[name] = dependencies
    return graph


def dependency_path(graph, target, forbidden='loom_legacy_no_device'):
    if target not in graph:
        raise ValueError('missing requested target')
    queue, visited = deque([(target,)]), set()
    while queue:
        path = queue.popleft()
        name = path[-1]
        if name == forbidden:
            return list(path)
        if name in visited:
            continue
        visited.add(name)
        queue.extend(path+(dep,) for dep in graph.get(name, []))
    return None
