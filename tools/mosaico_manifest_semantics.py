"""Audit native/API visibility without silently rewriting native semantics.

This independent guard does not replace frozen preparation or accept a graph.
It reuses all original metadata shape checks, reports visibility conflicts and
refuses automatic binding when those conflicts exist. No files or network I/O.
"""
import copy

from idf_component_tools.manifest import ComponentRequirement
from idf_component_tools.registry.api_models import DependencyResponse
from tools import mosaico_dependency_contract as previous


def effective(req):
    return 'public' if req.is_public else 'private' if req.is_required else 'no'


def api_visibility(raw):
    # Do not convert missing flags into evidence of an explicit private/no edge.
    if any(type(raw.get(key)) is not bool for key in ('is_public', 'require')):
        raise ValueError('explicit boolean API visibility flags required')
    return effective(ComponentRequirement.from_dependency_response(
        DependencyResponse.model_validate(raw)))


def audit_manifest(original, metadata):
    """Shape-check both inputs, return explicit differences, leave both untouched."""
    bound = previous.bind_api_manifest(original, metadata)
    rows = []
    for name, value in original.get('dependencies', {}).items():
        spec = {'version': value} if isinstance(value, str) else value
        native = ComponentRequirement(name=name, **spec)
        target = bound['dependencies'][name]
        api = ComponentRequirement(name=name, **target)
        rows.append(dict(name=previous.canonical(name), native=effective(native),
                         api=effective(api), shape=previous._shape(native)))
    rows.sort(key=lambda row: row['name'])
    conflicts = [row for row in rows if row['native'] != row['api']]
    return dict(edges=rows, conflicts=conflicts, equivalent=not conflicts,
                strict_graph_accepted=False, deployment_ready=False)


def bind_native_manifest(original, metadata):
    """Fail closed on API/native disagreement; otherwise preserve original fields."""
    report = audit_manifest(original, metadata)
    if report['conflicts']:
        raise ValueError('native/API visibility conflict: ' +
                         ', '.join(row['name'] for row in report['conflicts']))
    return copy.deepcopy(original)
