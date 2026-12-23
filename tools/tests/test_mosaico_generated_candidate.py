"""Exact delta, policy forgery and fail-before-write tests; no actual candidate."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from tools import mosaico_generated_candidate as c


class ContentTests(unittest.TestCase):
    def setUp(self):
        self.dest = Path('/fixture/source')
        self.before = dict(c.migration.PINS, untouched='same')
        self.proof = {name:dict(before=h, after='new-'+h, bytes=1)
                      for name,h in c.migration.PINS.items()}
        self.after = dict(self.before)
        self.after.update({name:r['after'] for name,r in self.proof.items()})
        self.contract = dict(references={'ui':dict(after=str(self.dest/'components/mosaic_ui'),
            files_after={n.removeprefix('components/mosaic_ui/'):h for n,h in self.before.items()
                         if n.startswith('components/mosaic_ui/')})},
            aliases={'original':'identity'}, expected_nodes={'root':{'dependencies':{'same':'edge'}}},
            root_override_proofs=[{'same':'proof'}])
    def run_view(self):
        return c.content_view(self.contract,self.dest,self.before,self.after,self.proof)
    def test_exact_nine_hash_delta_only(self):
        result=self.run_view()
        self.assertEqual(result['aliases'],self.contract['aliases'])
        self.assertEqual(result['expected_nodes'],self.contract['expected_nodes'])
        self.assertEqual(result['root_override_proofs'],self.contract['root_override_proofs'])
        for name,h in result['references']['ui']['files_after'].items():
            self.assertEqual(h,self.after['components/mosaic_ui/'+name])
    def test_inputs_not_mutated(self):
        before=copy.deepcopy((self.contract,self.before,self.after,self.proof))
        self.run_view();self.assertEqual(before,(self.contract,self.before,self.after,self.proof))
    def test_added_file_rejected(self):
        self.after['extra']='x'
        with self.assertRaises(ValueError):self.run_view()
    def test_removed_file_rejected(self):
        del self.after['untouched']
        with self.assertRaises(ValueError):self.run_view()
    def test_tenth_changed_file_rejected(self):
        self.after['untouched']='changed'
        with self.assertRaises(ValueError):self.run_view()
    def test_each_missing_delta_rejected(self):
        for name in self.proof:
            with self.subTest(name=name),patch.dict(self.after,{name:self.before[name]}),self.assertRaises(ValueError):self.run_view()
    def test_missing_proof_rejected(self):
        self.proof.pop(next(iter(self.proof)))
        with self.assertRaises(ValueError):self.run_view()
    def test_extra_proof_rejected(self):
        self.proof['extra']=dict(before='x',after='y',bytes=1)
        with self.assertRaises(ValueError):self.run_view()
    def test_each_original_pin_checked(self):
        for name in self.proof:
            row=dict(self.proof[name],before='forged')
            with self.subTest(name=name),patch.dict(self.proof,{name:row}),self.assertRaises(ValueError):self.run_view()
    def test_each_output_pin_checked(self):
        for name in self.proof:
            row=dict(self.proof[name],after='forged')
            with self.subTest(name=name),patch.dict(self.proof,{name:row}),self.assertRaises(ValueError):self.run_view()
    def test_zero_negative_boolean_size_rejected(self):
        name=next(iter(self.proof))
        for size in (0,-1,True,'1'):
            with self.subTest(size=size),patch.dict(self.proof,{name:dict(self.proof[name],bytes=size)}),self.assertRaises(ValueError):self.run_view()
    def test_reference_hash_drift_rejected(self):
        self.contract['references']['ui']['files_after'][next(iter(self.contract['references']['ui']['files_after']))]='drift'
        with self.assertRaises(ValueError):self.run_view()
    def test_reference_outside_candidate_rejected(self):
        self.contract['references']['ui']['after']='/outside'
        with self.assertRaises(ValueError):self.run_view()


class OverlayTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='loom-overlay-proof-');self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.outputs={name:b'fixture-'+name.encode() for name in c.migration.PINS}
        self.derived=dict(schema=3,source='/immutable/source',font_policy='relative_to_each_json_verified_against_original_source_sha256',
            files={name:dict(before=c.migration.PINS[name],after=c.migration.sha(data),bytes=len(data)) for name,data in self.outputs.items()},
            prepared=False,configured=False,built=False,deployment_ready=False)
        self.receipt=copy.deepcopy(self.derived)
        self.receipt['source']=str(c.relocation.BUILDS/'2026-11-04-legacy-build-274/source')
        self.closure=dict(status='archive_closed_real_gsp_cmake_fixtures_passed_not_integrated',integrated=False,deployment_ready=False,
            evidence={'overlay/receipt.json':c.OVERLAY_SHA,**{'overlay/'+n:c.migration.sha(p) for n,p in self.outputs.items()}})
        for name,data in self.outputs.items():
            path=self.root/'overlay'/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
    def run_overlay(self):
        with patch.object(c,'ARCHIVE',self.root),patch.object(c.envelope,'checked_json',side_effect=[self.closure,self.receipt]),patch.object(c.migration,'derive',return_value=(self.outputs,self.derived)):
            return c.verified_overlay(Path('/immutable/source'))
    def test_all_nine_contents_and_source_receipt_bound(self):
        outputs,proof=self.run_overlay();self.assertEqual(outputs,self.outputs)
        self.assertEqual(proof['receipt_sha256'],c.OVERLAY_SHA);self.assertEqual(proof['files'],self.derived['files'])
    def test_unaccepted_fixture_rejected(self):
        self.closure['status']='fixture_failed'
        with self.assertRaises(ValueError):self.run_overlay()
    def test_claimed_deployment_rejected(self):
        self.closure['deployment_ready']=True
        with self.assertRaises(ValueError):self.run_overlay()
    def test_receipt_evidence_digest_rejected(self):
        self.closure['evidence']['overlay/receipt.json']='forged'
        with self.assertRaises(ValueError):self.run_overlay()
    def test_different_font_policy_rejected(self):
        self.receipt['font_policy']='cwd'
        with self.assertRaises(ValueError):self.run_overlay()
    def test_payload_drift_rejected(self):
        (self.root/'overlay'/next(iter(self.outputs))).write_bytes(b'drift')
        with self.assertRaises(ValueError):self.run_overlay()
    def test_shared_overlay_file_rejected(self):
        os.link(self.root/'overlay'/next(iter(self.outputs)),self.root/'shared')
        with self.assertRaises(ValueError):self.run_overlay()
    def test_symbolic_overlay_file_rejected(self):
        path=self.root/'overlay'/next(iter(self.outputs));path.rename(self.root/'original');path.symlink_to(self.root/'original')
        with self.assertRaises(ValueError):self.run_overlay()


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='loom-generated-candidate-')
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.path=self.root/c.RECEIPT
        self.value=dict(destination=str(self.root/'source'),stage=c.STAGE,schema=2,
            baseline=dict(files={},links={},dirs=[]),comparison_contract={},guard_proof={},
            generated_output_proof={},link_spec={})
        self.path.write_text(json.dumps(self.value));self.digest=c.guarded.native.graph.sha(self.path)
    def test_receipt_requires_rederivation(self):
        with patch.object(c,'derive',return_value=self.value) as derive:
            self.assertEqual(c.checked_receipt(self.path,self.digest),self.value)
        derive.assert_called_once_with(self.root/'source')
    def test_wrong_receipt_digest_rejected(self):
        with self.assertRaises(ValueError):c.checked_receipt(self.path,'0'*64)
    def test_wrong_receipt_location_rejected(self):
        path=self.root/'other.json';path.write_bytes(self.path.read_bytes())
        with patch.object(c,'derive',return_value=self.value),self.assertRaises(ValueError):c.checked_receipt(path,self.digest)
    def test_forged_receipt_semantics_rejected(self):
        expected=dict(self.value,strict_graph_accepted=True)
        with patch.object(c,'derive',return_value=expected),self.assertRaises(ValueError):c.checked_receipt(self.path,self.digest)
    def test_receipt_hardlink_rejected(self):
        os.link(self.path,self.root/'alias')
        with self.assertRaises(ValueError):c.checked_receipt(self.path,self.digest)
    def test_symlink_parent_rejected(self):
        (self.root/'alias').symlink_to(self.root,target_is_directory=True)
        with self.assertRaises(ValueError):c.checked_receipt(self.root/'alias'/c.RECEIPT,self.digest)
    def test_existing_destination_rejected_before_derive(self):
        with patch.object(c,'derive') as derive,self.assertRaises(ValueError):c.prepare(self.root/'source')
        derive.assert_not_called()
    def test_failed_policy_rejected_before_writes(self):
        dest=self.root/'new/source'
        with patch.object(c,'derive',side_effect=ValueError('drift')),self.assertRaises(ValueError):c.prepare(dest)
        self.assertFalse(dest.parent.exists())
    def test_exact_seal_is_unaccepted(self):
        plan=dict(destination=str(self.root/'source'),baseline=self.value['baseline'])
        with patch.object(c,'policy',return_value=plan),patch.object(c.envelope,'tree',return_value=plan['baseline']):
            actual,seal=c.preconfigure(self.path,self.digest)
        self.assertEqual(actual,plan);self.assertEqual(seal['baseline'],plan['baseline'])
        self.assertFalse(seal['strict_graph_accepted']);self.assertFalse(seal['deployment_ready'])
    def test_extra_preconfigure_path_rejected(self):
        plan=dict(destination=str(self.root/'source'),baseline=self.value['baseline'])
        with patch.object(c,'policy',return_value=plan),patch.object(c.envelope,'tree',return_value={}),self.assertRaises(ValueError):c.preconfigure(self.path,self.digest)
    def test_boundary_cannot_self_assert_policy(self):
        plan=dict(receipt_path=str(self.path),receipt_sha256=self.digest)
        with patch.object(c,'policy',return_value={}),self.assertRaises(ValueError):c.boundary(plan,{}, {})
