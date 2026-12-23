"""Inherited esp_video source proof must track the audited native owner shape."""
import copy
from pathlib import Path
import unittest
from unittest.mock import patch
from tools import mosaico_native_candidate_v2 as native
from tools import mosaico_native_candidate as frozen


class OverrideProofTests(unittest.TestCase):
    def setUp(self):
        self.name=native.OWNERS[0]; self.target=native.preparation.reviewed.VIDEO
        self.before=dict(name=self.target,version='*',require='private',rules=[],matches=[])
        self.after=dict(self.before,require='public')
        self.owner=dict(after_owner='/origin/owner',after_manifest_sha256='old',
                        expected_shape=copy.deepcopy(self.before),before_owner='/native/owner')
        self.proof=dict(target=self.target,replacement_root='/origin/wrapper',
            root_manifest='/origin/main/idf_component.yml',main_after_sha256='main',
            target_files={'source.c':'content'},original_node={'version':'*'},
            owners={self.name:self.owner})
        self.parent=dict(root_override_proofs=[self.proof],references={self.name:dict(after='/origin/owner')})
        self.plan=dict(before='old',after='new',data=dict(dependencies={self.target:dict(version='*',require='public')}),
            report=dict(conflicts=[dict(name=self.target,native='public',api='private')]))
        self.plans={self.name:self.plan}
    def run_proof(self):return native.native_override_proofs(self.parent,self.plans)
    def reject(self):
        with self.assertRaises(ValueError):self.run_proof()
    def test_native_shape_replaces_api_shape(self):
        self.assertEqual(self.run_proof()[0]['owners'][self.name]['expected_shape'],self.after)
    def test_original_proof_unchanged(self):
        old=copy.deepcopy(self.parent);self.run_proof();self.assertEqual(old,self.parent)
    def test_source_and_main_proof_preserved(self):
        result=self.run_proof()[0]
        self.assertEqual({k:v for k,v in result.items() if k!='owners'},
                         {k:v for k,v in self.proof.items() if k!='owners'})
        self.assertEqual(result['owners'][self.name]['after_manifest_sha256'],'new')
    def test_unknown_target_rejected(self):
        self.proof['target']='unknown';self.reject()
    def test_owner_path_drift(self):
        self.owner['after_owner']='/other';self.reject()
    def test_manifest_pin_drift(self):
        self.owner['after_manifest_sha256']='other';self.reject()
    def test_missing_incoming_edge(self):
        self.plan['data']['dependencies']={};self.reject()
    def test_added_selector_rejected(self):
        self.plan['data']['dependencies'][self.target]['path']='elsewhere';self.reject()
    def test_constraint_drift_rejected(self):
        self.plan['data']['dependencies'][self.target]['version']='^2';self.reject()
    def test_unreviewed_visibility_rejected(self):
        self.plan['report']['conflicts']=[];self.reject()
    def test_other_owner_unchanged(self):
        self.proof['owners']['other']=dict(self.owner,after_owner='/origin/other')
        result=self.run_proof();self.assertEqual(result[0]['owners']['other'],self.proof['owners']['other'])
    def test_missing_native_plans_rejected(self):
        with self.assertRaises(ValueError):native.derive_view({},Path('/origin'),Path('/new'),{},self.plans)
    def test_derivation_passes_exact_override_context(self):
        self.parent.update(new_root='/origin',aliases=[],expected_nodes={
            n:dict(dependencies={self.target:copy.deepcopy(self.before)}) for n in native.OWNERS})
        self.parent['references']={n:dict(after='/origin/owner') for n in native.OWNERS}
        plans={n:copy.deepcopy(self.plan) for n in native.OWNERS}
        with patch.object(native.relocation,'comparison_view',side_effect=lambda p,*a:copy.deepcopy(p)), \
             patch.object(native.graph,'edges',return_value={self.target:self.after}) as edges:
            result=native.derive_view(self.parent,Path('/origin'),Path('/new'),{},plans)
        self.assertEqual(edges.call_count,11)
        self.assertEqual(edges.call_args.kwargs['root_overrides'][0]['owners'][self.name]['expected_shape'],self.after)
        self.assertFalse(result['strict_graph_accepted'])
        self.assertEqual(result['expected_nodes'][self.name]['dependencies'][self.target]['require'],'public')
    def test_frozen_v1_remains_missing_override_context(self):
        # Regression reproduces the missing context, not by weakening graph.edges.
        parent=dict(references={n:dict(after='/origin/owner') for n in frozen.OWNERS},aliases=[],
            expected_nodes={n:dict(dependencies={self.target:copy.deepcopy(self.before)}) for n in frozen.OWNERS})
        plans={n:copy.deepcopy(self.plan) for n in frozen.OWNERS}
        def old_edges(*args,**kwargs):
            if 'root_overrides' not in kwargs:raise ValueError('frozen local dependency source selector omitted')
        with patch.object(frozen.relocation,'comparison_view',return_value=copy.deepcopy(parent)), \
             patch.object(frozen.graph,'edges',side_effect=old_edges):
            with self.assertRaisesRegex(ValueError,'selector omitted'):
                frozen.derive_view(parent,Path('/origin'),Path('/new'),{},plans)


if __name__=='__main__':unittest.main()
