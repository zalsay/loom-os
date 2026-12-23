"""Native preservation and exact three-root proof, positive and fail-closed cases."""
import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml
from tools import mosaico_native_candidate as native


class NativePolicyTests(unittest.TestCase):
    def setUp(self):
        self.original = dict(version='1.0.0', description='keep all original fields',
            dependencies={'espressif/leaf': dict(version='^1.0', require='public')})
        self.meta = dict(dependencies={'espressif/leaf': dict(name='espressif/leaf',
            version='^1.0', require='private', rules=[], matches=[])})
        self.report = native.semantic.audit_manifest(self.original, self.meta)
        self.before = {'espressif/leaf': dict(name='espressif/leaf', version='^1.0',
            require='private', rules=[], matches=[])}
        self.after = copy.deepcopy(self.before)
        self.after['espressif/leaf']['require'] = 'public'

    def test_preserve_original(self):
        self.assertEqual(native.preserve_native(self.original, self.meta, self.report), self.original)

    def test_deep_copy(self):
        r = native.preserve_native(self.original, self.meta, self.report)
        r['dependencies'].clear(); self.assertTrue(self.original['dependencies'])

    def test_new_conflict_rejected(self):
        self.meta['dependencies']['espressif/leaf']['require'] = 'no'
        with self.assertRaises(ValueError): native.preserve_native(self.original, self.meta, self.report)

    def test_constraint_drift(self):
        self.meta['dependencies']['espressif/leaf']['version'] = '^2'
        with self.assertRaises(ValueError): native.preserve_native(self.original, self.meta, self.report)

    def test_condition_drift(self):
        self.meta['dependencies']['espressif/leaf']['rules'] = [{'if': 'target == esp32'}]
        with self.assertRaises(ValueError): native.preserve_native(self.original, self.meta, self.report)

    def test_valid_semantic_delta(self): native.semantic_delta(self.before, self.after, self.report)

    def test_semantic_inputs_immutable(self):
        a, b = copy.deepcopy(self.before), copy.deepcopy(self.after)
        native.semantic_delta(self.before, self.after, self.report)
        self.assertEqual((a, b), (self.before, self.after))

    def test_missing_change(self):
        with self.assertRaises(ValueError): native.semantic_delta(self.before, self.before, self.report)

    def test_added_edge(self):
        self.after['new'] = copy.deepcopy(self.after['espressif/leaf'])
        with self.assertRaises(ValueError): native.semantic_delta(self.before, self.after, self.report)

    def test_version_change(self):
        self.after['espressif/leaf']['version'] = '^2'
        with self.assertRaises(ValueError): native.semantic_delta(self.before, self.after, self.report)

    def test_visibility_change_unreviewed(self):
        self.after['espressif/leaf']['require'] = 'no'
        with self.assertRaises(ValueError): native.semantic_delta(self.before, self.after, self.report)

    def test_rules_change(self):
        self.after['espressif/leaf']['rules'] = [{'if':'target == esp32'}]
        with self.assertRaises(ValueError): native.semantic_delta(self.before, self.after, self.report)

    def test_policy_exact_snapshot(self):
        data = native.checked_json(native.AUDIT, native.AUDIT_SHA)
        self.assertEqual(tuple(native.policy_rows(data)), native.OWNERS)

    def test_policy_missing_owner(self):
        data = native.checked_json(native.AUDIT, native.AUDIT_SHA); data['components'].pop()
        with self.assertRaises(ValueError): native.policy_rows(data)

    def test_policy_new_edge(self):
        data = native.checked_json(native.AUDIT, native.AUDIT_SHA)
        data['components'][0]['report']['conflicts'].append(copy.deepcopy(self.report['conflicts'][0]))
        with self.assertRaises(ValueError): native.policy_rows(data)

    def test_policy_unaccepted_only(self):
        data = native.checked_json(native.AUDIT, native.AUDIT_SHA); data['strict_graph_accepted'] = True
        with self.assertRaises(ValueError): native.policy_rows(data)

    def test_wrong_snapshot_hash(self):
        with self.assertRaises(ValueError): native.checked_json(native.AUDIT, '0'*64)

    def test_existing_destination_no_mutation(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            with patch.object(native.relocation, 'load_parent', return_value={'new_root':str(root/'old')}), \
                 patch.object(native.relocation, 'destination_path', return_value=root/'source'):
                with self.assertRaises(ValueError): native.prepare(root/'source')
            self.assertEqual(list(root.iterdir()), [])


class ExactRootTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.base = Path(t.name).resolve(); self.old = self.base/'old'; self.new = self.base/'new'
        self.refs = {}; self.contract = dict(old_root=str(self.old), new_root=str(self.new),
            references=self.refs, aliases=[], declaration_proofs=[], expected_nodes={}, direct=list(native.ROOTS),
            old_description=dict(build_component_info={}))
        self.lock = dict(dependencies={}, direct_dependencies=list(native.ROOTS))
        self.description = dict(build_component_info={})
        for side, root in (('before',self.old),('after',self.new)):
            leaf = root/'leaf'; leaf.mkdir(parents=True)
            (leaf/'idf_component.yml').write_text('version: 1.0.0\n')
            (leaf/'CMakeLists.txt').write_text('idf_component_register()\n')
            self.refs.setdefault('espressif/leaf', dict(provenance=dict(version='1.0.0'))).update(
                {side:str(leaf), 'files_'+side:native.graph.inventory(leaf)})
        self.lock['dependencies']['espressif/leaf'] = dict(version='1.0.0',source=dict(type='local',path='leaf'),dependencies=[])
        self.description['build_component_info']['espressif__leaf'] = dict(dir=str(self.new/'leaf'))
        for name in native.ROOTS:
            paths = {}
            for side, root in (('before',self.old),('after',self.new)):
                folder = root/'components'/name; folder.mkdir(parents=True)
                data = dict(version='1.0.0', dependencies={'espressif/leaf':dict(
                    version='^1.0', require='public', override_path=os.path.relpath(root/'leaf',folder))})
                (folder/'idf_component.yml').write_text(yaml.safe_dump(data))
                (folder/'CMakeLists.txt').write_text('idf_component_register()\n')
                paths[side]=folder
            ref = dict(before=str(paths['before']),after=str(paths['after']),
                files_before=native.graph.inventory(paths['before']),files_after=native.graph.inventory(paths['after']),
                provenance=dict(version='1.0.0',dependencies=[],source=dict(type='local',path='components/'+name)))
            self.refs[name]=ref
            raw=native.graph.manifest_edges(yaml.safe_load((paths['after']/'idf_component.yml').read_text()))
            normalized=native.graph.edges(raw,paths['after'],self.refs,[],self.new)
            self.contract['expected_nodes'][name]=dict(version='1.0.0',targets=[],dependencies=normalized)
            self.contract['declaration_proofs'].append(dict(owner=name,kind='omitted',locked_raw=[],
                before_owner=ref['before'],after_owner=ref['after'],normalized=normalized,
                candidate_manifest_sha256=native.graph.sha(paths['after']/'idf_component.yml'),
                original_manifest_sha256=native.graph.sha(paths['before']/'idf_component.yml')))
            info=dict(reqs=['freertos'],priv_reqs=[],managed_reqs=['espressif__leaf'],managed_priv_reqs=[],
                alias='idf::'+name,target='___idf_'+name)
            self.contract['old_description']['build_component_info'][name]=dict(info,dir=ref['before'])
            self.description['build_component_info'][name]=dict(info,dir=ref['after'])
            self.lock['dependencies'][name]=dict(version='1.0.0',dependencies=[],source=dict(type='local',path='components/'+name))

    def run_proof(self): return native.root_serialization_view(self.contract,self.lock,self.description)
    def reject(self):
        with self.assertRaises((ValueError,KeyError)): self.run_proof()
    def test_exact_three_roots(self):
        view,proof=self.run_proof(); self.assertEqual(len(proof),3)
        self.assertTrue(all(view['dependencies'][n]['dependencies'] for n in native.ROOTS))
    def test_raw_lock_immutable(self):
        before=copy.deepcopy(self.lock); self.run_proof(); self.assertEqual(before,self.lock)
    def test_contract_immutable(self):
        before=copy.deepcopy(self.contract); self.run_proof(); self.assertEqual(before,self.contract)
    def test_unknown_empty_node_untouched(self):
        self.lock['dependencies']['unknown']=dict(dependencies=[])
        view,_=self.run_proof(); self.assertEqual(view['dependencies']['unknown'],dict(dependencies=[]))
    def test_missing_historical_proof(self):
        self.contract['declaration_proofs'].pop(); self.reject()
    def test_duplicate_proof(self):
        self.contract['declaration_proofs'].append(copy.deepcopy(self.contract['declaration_proofs'][0])); self.reject()
    def test_nonempty_lock(self):
        self.lock['dependencies'][native.ROOTS[0]]['dependencies']=[dict(name='idf')]; self.reject()
    def test_lock_unknown_field(self):
        self.lock['dependencies'][native.ROOTS[0]]['component_hash']='x'; self.reject()
    def test_lock_version_drift(self):
        self.lock['dependencies'][native.ROOTS[0]]['version']='2.0.0'; self.reject()
    def test_lock_targets_drift(self):
        self.lock['dependencies'][native.ROOTS[0]]['targets']=['esp32']; self.reject()
    def test_lock_source_drift(self):
        self.lock['dependencies'][native.ROOTS[0]]['source']['path']='leaf'; self.reject()
    def test_direct_missing(self):
        self.lock['direct_dependencies'].pop(); self.reject()
    def test_direct_duplicate(self):
        self.lock['direct_dependencies'].append(native.ROOTS[0]); self.reject()
    def test_manifest_drift(self):
        (Path(self.refs[native.ROOTS[0]]['after'])/'idf_component.yml').write_text('version: 2\n'); self.reject()
    def test_complete_source_drift(self):
        (Path(self.refs[native.ROOTS[0]]['before'])/'other.c').write_text('changed'); self.reject()
    def test_target_source_drift(self):
        (self.new/'leaf/CMakeLists.txt').write_text('changed'); self.reject()
    def test_native_edges_drift(self):
        self.contract['expected_nodes'][native.ROOTS[0]]['dependencies']={}; self.reject()
    def test_cmake_public_private_drift(self):
        info=self.description['build_component_info'][native.ROOTS[0]]
        info['managed_priv_reqs']=info['managed_reqs']; info['managed_reqs']=[]; self.reject()
    def test_cmake_req_drift(self):
        self.description['build_component_info'][native.ROOTS[0]]['reqs']=[]; self.reject()
    def test_cmake_owner_drift(self):
        self.description['build_component_info'][native.ROOTS[0]]['dir']=str(self.new/'leaf'); self.reject()
    def test_cmake_target_missing(self):
        del self.description['build_component_info']['espressif__leaf']; self.reject()
    def test_target_node_missing(self):
        del self.lock['dependencies']['espressif/leaf']; self.reject()
    def test_no_general_acceptance_flag(self):
        view,proof=self.run_proof()
        self.assertNotIn('strict_graph_accepted',view)
        self.assertNotIn('strict_graph_accepted',proof[0])


if __name__ == '__main__': unittest.main()
