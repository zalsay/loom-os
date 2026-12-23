"""Exact Git/local-semver proofs; synthetic negatives plus real 244 inputs."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

import yaml
from tools import mosaico_strict_graph_v4 as graph


class GitConstraintTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='loom-git-semver-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.old, self.new = self.root/'old', self.root/'new'
        self.spec = copy.deepcopy(graph.GIT_CONSTRAINTS[0])
        self.refs = {}
        for role, name in (('owner', self.spec['owner']), ('target', self.spec['target'])):
            ref = {}
            for side, root in (('before', self.old), ('after', self.new)):
                folder = root/self.spec[side+'_'+role]
                folder.mkdir(parents=True)
                (folder/'CMakeLists.txt').write_text('idf_component_register()\n')
                data = dict(version=self.spec['target_version'])
                if role == 'owner':
                    data['dependencies'] = {self.spec['target']: self.spec[side+'_declaration']}
                path = folder/'idf_component.yml'
                path.write_text(yaml.safe_dump(data))
                self.spec[side+'_'+role+'_sha256'] = graph.sha(path)
                ref[side] = str(folder)
                ref['files_'+side] = graph.inventory(folder)
            self.refs[name] = ref
        node = dict(source=copy.deepcopy(self.spec['target_source']),
            version=self.spec['target_revision'], component_hash=self.spec['component_hash'], dependencies=[])
        self.refs[self.spec['target']]['provenance'] = copy.deepcopy(node)
        self.lock = dict(dependencies={self.spec['target']: node,
            self.spec['owner']: dict(dependencies=[copy.deepcopy(self.spec['locked_edge'])])})
        self.description = dict(build_component_info={})
        for role, name in (('owner', self.spec['owner']), ('target', self.spec['target'])):
            key = name.replace('/', '__')
            self.description['build_component_info'][key] = dict(dir=self.refs[name]['before'],
                alias='idf::'+key, target='___idf_'+key, prefix='idf', type='LIBRARY', lib='__idf_'+key,
                reqs=[], priv_reqs=[], managed_reqs=[], managed_priv_reqs=[])

    def prove(self):
        return graph.prove_git_constraint(self.spec, self.lock, self.refs,
            self.description, self.old, self.new)

    def normalize(self, proofs=None, edge=None, owner=None):
        return graph.edges([self.spec['locked_edge'] if edge is None else edge],
            self.refs[self.spec['owner']]['before'] if owner is None else owner,
            self.refs, [], self.old, original=True,
            git_constraints=[self.prove()] if proofs is None else proofs)

    def change_manifest(self, side, role, change, refresh=False):
        name = self.spec[role]
        path = Path(self.refs[name][side])/'idf_component.yml'
        data = yaml.safe_load(path.read_text()); change(data)
        path.write_text(yaml.safe_dump(data))
        if refresh:
            self.spec[side+'_'+role+'_sha256'] = graph.sha(path)
            self.refs[name]['files_'+side] = graph.inventory(path.parent)

    def test_exact_original_constraint_not_git_sha_or_wildcard(self):
        self.assertEqual(self.normalize()[self.spec['target']],
            dict(name=self.spec['target'], version='^0.2', require='private', rules=[], matches=[]))

    def test_no_proof_cannot_default_local_constraint_to_wildcard(self):
        with self.assertRaisesRegex(ValueError, 'missing exact'): self.normalize(proofs=[])

    def test_duplicate_proofs_rejected(self):
        proof=self.prove()
        with self.assertRaisesRegex(ValueError, 'duplicate'): self.normalize(proofs=[proof, proof])

    def test_proof_not_transferable_to_other_owner(self):
        proof=self.prove()
        with self.assertRaises(ValueError):
            self.normalize(proofs=[proof], owner=self.refs[self.spec['target']]['before'])

    def test_proof_not_transferable_to_other_edge(self):
        proof=self.prove(); edge=copy.deepcopy(self.spec['locked_edge']); edge['public']=True
        with self.assertRaisesRegex(ValueError, 'proof edge'): self.normalize(proofs=[proof], edge=edge)

    def test_proof_target_provenance_rechecked(self):
        proof=self.prove();self.refs[self.spec['target']]['provenance']['component_hash']='f'*64
        with self.assertRaisesRegex(ValueError, 'provenance'):self.normalize(proofs=[proof])

    def test_unrelated_git_literal_keeps_git_representation(self):
        self.change_manifest('before','owner',lambda d:d.update(dependencies={self.spec['target']:
            {k:v for k,v in self.spec['locked_edge'].items() if k!='name'}}))
        self.assertEqual(self.normalize(proofs=[])[self.spec['target']]['version'],'*')

    def mutate_edge(self, field, value):
        self.lock['dependencies'][self.spec['owner']]['dependencies'][0][field]=value
        with self.assertRaisesRegex(ValueError, 'locked edge'):self.prove()

    def test_wrong_commit_rejected(self):self.mutate_edge('version','f'*40)
    def test_wrong_git_url_rejected(self):self.mutate_edge('git','https://example.invalid/other')
    def test_wrong_git_subdir_rejected(self):self.mutate_edge('path','components/other')
    def test_wrong_target_rejected(self):self.mutate_edge('name','other')
    def test_wrong_visibility_rejected(self):self.mutate_edge('public',True)
    def test_wrong_rules_rejected(self):self.mutate_edge('rules',[{'if':'target == esp32s31'}])
    def test_wrong_matches_rejected(self):self.mutate_edge('matches',[{'if':'target == esp32s31'}])
    def test_mixed_selector_rejected(self):self.mutate_edge('override_path','.')

    def test_duplicate_locked_edge_rejected(self):
        self.lock['dependencies'][self.spec['owner']]['dependencies'].append(copy.deepcopy(self.spec['locked_edge']))
        with self.assertRaisesRegex(ValueError,'locked edge'):self.prove()

    def mutate_node(self, field, value):
        self.lock['dependencies'][self.spec['target']][field]=value
        self.refs[self.spec['target']]['provenance']=copy.deepcopy(self.lock['dependencies'][self.spec['target']])
        with self.assertRaisesRegex(ValueError,'provenance'):self.prove()

    def test_wrong_component_hash_rejected(self):self.mutate_node('component_hash','f'*64)
    def test_wrong_node_revision_rejected(self):self.mutate_node('version','f'*40)
    def test_wrong_node_source_rejected(self):self.mutate_node('source',{'type':'local','path':'other'})

    def test_missing_owner_rejected(self):
        del self.refs[self.spec['owner']]
        with self.assertRaisesRegex(ValueError,'owner/target missing'):self.prove()

    def test_missing_target_rejected(self):
        del self.refs[self.spec['target']]
        with self.assertRaisesRegex(ValueError,'owner/target missing'):self.prove()

    def test_wrong_owner_root_rejected(self):
        self.refs[self.spec['owner']]['before']=self.refs[self.spec['target']]['before']
        with self.assertRaisesRegex(ValueError,'root differs'):self.prove()

    def test_wrong_target_root_rejected(self):
        self.refs[self.spec['target']]['after']=self.refs[self.spec['owner']]['after']
        with self.assertRaisesRegex(ValueError,'root differs'):self.prove()

    def test_original_manifest_drift_rejected(self):
        self.change_manifest('before','owner',lambda d:d.update(version='9.0.0'))
        with self.assertRaisesRegex(ValueError,'content differs'):self.prove()

    def test_candidate_manifest_drift_rejected(self):
        self.change_manifest('after','owner',lambda d:d.update(version='9.0.0'))
        with self.assertRaisesRegex(ValueError,'content differs'):self.prove()

    def test_target_content_drift_rejected(self):
        (Path(self.refs[self.spec['target']]['after'])/'extra').write_text('unreviewed')
        with self.assertRaisesRegex(ValueError,'content differs'):self.prove()

    def test_original_semver_relaxation_rejected(self):
        self.change_manifest('before','owner',lambda d:d['dependencies'][self.spec['target']].update(version='*'),True)
        with self.assertRaisesRegex(ValueError,'declaration differs'):self.prove()

    def test_candidate_semver_relaxation_rejected(self):
        self.change_manifest('after','owner',lambda d:d['dependencies'][self.spec['target']].update(version='*'),True)
        with self.assertRaisesRegex(ValueError,'declaration differs'):self.prove()

    def test_out_of_range_target_semver_rejected(self):
        self.spec['target_version']='0.3.0'
        for side in ('before','after'):
            self.change_manifest(side,'target',lambda d:d.update(version='0.3.0'),True)
        with self.assertRaisesRegex(ValueError,'semver'):self.prove()

    def test_original_selector_retarget_rejected(self):
        self.spec['before_declaration']['override_path']='.'
        self.change_manifest('before','owner',lambda d:d['dependencies'].update({self.spec['target']:
            self.spec['before_declaration']}),True)
        with self.assertRaisesRegex(ValueError,'selector targets'):self.prove()

    def test_candidate_selector_retarget_rejected(self):
        self.spec['after_declaration']['override_path']='.'
        self.change_manifest('after','owner',lambda d:d['dependencies'].update({self.spec['target']:
            self.spec['after_declaration']}),True)
        with self.assertRaisesRegex(ValueError,'selector targets'):self.prove()

    def test_selector_conflict_rejected(self):
        self.spec['after_declaration']['path']='.'
        self.change_manifest('after','owner',lambda d:d['dependencies'].update({self.spec['target']:
            self.spec['after_declaration']}),True)
        with self.assertRaisesRegex(ValueError,'exactly one'):self.prove()

    def test_candidate_visibility_semantics_rejected(self):
        self.spec['after_declaration']['public']=True
        self.change_manifest('after','owner',lambda d:d['dependencies'].update({self.spec['target']:
            self.spec['after_declaration']}),True)
        with self.assertRaisesRegex(ValueError,'semantics'):self.prove()

    def test_cmake_source_root_rejected(self):
        self.description['build_component_info'][self.spec['target']]['dir']=self.refs[self.spec['owner']]['before']
        with self.assertRaisesRegex(ValueError,'CMake root'):self.prove()

    def test_cmake_owner_identity_rejected(self):
        self.description['build_component_info'][self.spec['owner']]['alias']='idf::other'
        with self.assertRaisesRegex(ValueError,'CMake identity'):self.prove()

    def test_missing_cmake_target_rejected(self):
        del self.description['build_component_info'][self.spec['target']]
        with self.assertRaisesRegex(ValueError,'CMake node missing'):self.prove()

    def test_symlink_target_rejected(self):
        p=Path(self.refs[self.spec['target']]['after']);m=p.parent/'moved';p.rename(m);p.symlink_to(m,target_is_directory=True)
        with self.assertRaisesRegex(ValueError,'symlink'):self.prove()

    def test_v3_contract_cannot_impersonate_v4(self):
        with self.assertRaisesRegex(ValueError,'V4'):graph.verify_frozen_inputs(dict(schema=3))


class Real244Tests(unittest.TestCase):
    def test_all_six_real_local_constraints_and_camera_semantics(self):
        old=graph.preparation.NATIVE/'source'
        new=graph.preparation.BUILDS/'2026-10-31-legacy-build-244/source'
        receipt=json.loads((new.parent/'LOCAL.DEPENDENCIES.json').read_text())
        lock=yaml.safe_load((old/'dependencies.lock').read_text());refs={}
        for name,record in receipt['components'].items():
            refs[name]=dict(before=str(old/graph.preparation.reviewed.component_path(name)),
                after=str(new/record['relative']),files_before=record['files_before'],
                files_after=record['files_after'],provenance=lock['dependencies'][name])
        for name,record in receipt['local_components'].items():
            refs[name]=dict(before=str(old/record['original_relative']),after=str(new/record['relative']),
                files_before=record['files_before'],files_after=record['files_after'],provenance=lock['dependencies'][name])
        description=json.loads((old/'build/project_description.json').read_text())
        proofs=[graph.prove_git_constraint(s,lock,refs,description,old,new) for s in graph.GIT_CONSTRAINTS]
        self.assertEqual(len(proofs),6)
        root=graph.prove_root_override(graph.ROOT_OVERRIDE,lock,refs,description,old,new)
        owner='mosaico_module_camera'
        a=graph.edges(lock['dependencies'][owner]['dependencies'],refs[owner]['before'],refs,[],old,
            original=True,git_constraints=proofs)
        b=graph.edges(graph.manifest_edges(yaml.safe_load((Path(refs[owner]['after'])/'idf_component.yml').read_text())),
            refs[owner]['after'],refs,[],new,root_overrides=[root])
        self.assertEqual(a,b)
        self.assertEqual(a['esp-mosaico-bsp']['version'],'^0.2')
        self.assertEqual(a['mosaico_module_mgr']['version'],'^0.1')
        special=[p for p in proofs if p['target']=='espressif/touch_button'][0]
        self.assertEqual(special['spec']['missing_before_selector'],'managed_components/touch_button')


if __name__ == '__main__':
    unittest.main()
