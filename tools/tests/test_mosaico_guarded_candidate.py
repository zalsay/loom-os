"""Exact integration and policy attacks; original 1065 tests remain inherited."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from tools import mosaico_guarded_candidate as c


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.original=c.guard.PROFILE.read_text();self.helper=c.guard.HELPER.read_text()
    def test_exact_proposed_profile(self):
        self.assertEqual(c.envelope.digest(c.profile_payload(self.original,self.helper).encode()),c.PROPOSED_SHA)
    def test_only_profile_inventory_delta(self):
        files={c.PROFILE:c.PROFILE_SHA,'sdkconfig':'config','main.c':'source'}
        before=dict(files);after=c.transformed_files(files,self.original,self.helper)
        self.assertEqual(files,before);self.assertEqual(set(after),set(files))
        self.assertEqual(after['sdkconfig'],'config');self.assertEqual(after[c.PROFILE],c.PROPOSED_SHA)
    def test_unknown_old_profile(self):
        with self.assertRaises(ValueError):c.profile_payload(self.original+'\n',self.helper)
    def test_helper_drift(self):
        with self.assertRaises(ValueError):c.profile_payload(self.original,self.helper+'\n')
    def test_missing_profile(self):
        with self.assertRaises(ValueError):c.transformed_files({},self.original,self.helper)
    def test_forged_source_hash(self):
        with self.assertRaises(ValueError):c.transformed_files({c.PROFILE:'bad'},self.original,self.helper)
    def test_proposal_digest_checked(self):
        with patch.object(c,'PROPOSED_SHA','0'*64):
            with self.assertRaises(ValueError):c.profile_payload(self.original,self.helper)


class TargetGateTests(unittest.TestCase):
    def ninja(self, omit=None, ordinary_block=None, action_unblocked=None):
        rows=['build loom_legacy_no_device: phony']
        for name in c.ORDINARY:
            if name!=omit:rows.append('build '+name+': phony'+(' loom_legacy_no_device' if name==ordinary_block else ''))
        for name in c.DENIED:
            if name!=omit:rows.append('build '+name+': phony'+('' if name==action_unblocked else ' loom_legacy_no_device'))
        return '\n'.join(rows)+'\n'
    def test_ordinary_build_and_all_denials(self):
        r=c.target_gate(self.ninja());self.assertEqual(r['ordinary_count'],5);self.assertEqual(r['denied_count'],17)
        self.assertFalse(r['deployment_ready'])
    def test_each_ordinary_blocker_rejected(self):
        for name in c.ORDINARY:
            with self.subTest(name=name),self.assertRaises(ValueError):c.target_gate(self.ninja(ordinary_block=name))
    def test_each_action_unblocked_rejected(self):
        for name in c.DENIED:
            with self.subTest(name=name),self.assertRaises(ValueError):c.target_gate(self.ninja(action_unblocked=name))
    def test_each_missing_target_rejected(self):
        for name in (*c.ORDINARY,*c.DENIED):
            with self.subTest(name=name),self.assertRaises(ValueError):c.target_gate(self.ninja(omit=name))
    def test_transitive_ordinary_block_rejected(self):
        text=self.ninja().replace('build app: phony','build app: phony intermediate')+'build intermediate: phony loom_legacy_no_device\n'
        with self.assertRaises(ValueError):c.target_gate(text)
    def test_transitive_denial_retained(self):
        text=self.ninja().replace('build flash: phony loom_legacy_no_device','build flash: phony barrier')+'build barrier: phony loom_legacy_no_device\n'
        self.assertEqual(c.target_gate(text)['denied']['flash'],['flash','barrier','loom_legacy_no_device'])


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='loom-guarded-policy-');self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.path=self.root/c.RECEIPT
        self.value=dict(destination=str(self.root/'source'),schema=1,stage=c.STAGE,baseline={'files':{},'links':{},'dirs':[]},
            comparison_contract={},guard_proof={},link_spec={})
        self.path.write_text(json.dumps(self.value));self.digest=c.native.graph.sha(self.path)
    def test_receipt_rederived(self):
        with patch.object(c,'derive',return_value=self.value) as derive:
            self.assertEqual(c.checked_receipt(self.path,self.digest),self.value)
        derive.assert_called_once_with(self.root/'source')
    def test_receipt_hash_drift(self):
        with self.assertRaises(ValueError):c.checked_receipt(self.path,'0'*64)
    def test_receipt_semantic_drift(self):
        expected=copy.deepcopy(self.value);expected['strict_graph_accepted']=True
        with patch.object(c,'derive',return_value=expected),self.assertRaises(ValueError):c.checked_receipt(self.path,self.digest)
    def test_receipt_wrong_name(self):
        p=self.root/'other.json';p.write_bytes(self.path.read_bytes())
        with patch.object(c,'derive',return_value=self.value),self.assertRaises(ValueError):c.checked_receipt(p,self.digest)
    def test_receipt_shared_file(self):
        import os
        os.link(self.path,self.root/'hardlink')
        with self.assertRaises(ValueError):c.checked_receipt(self.path,self.digest)
    def test_prepare_existing_destination_fails_before_derive(self):
        with patch.object(c,'derive') as derive,self.assertRaises(ValueError):c.prepare(self.root/'source')
        derive.assert_not_called()
    def test_preconfigure_preserves_exact_baseline(self):
        plan={'baseline':self.value['baseline'],'destination':str(self.root/'source')}
        with patch.object(c,'policy',return_value=plan),patch.object(c.envelope,'tree',return_value=plan['baseline']):
            actual,seal=c.preconfigure(self.path,self.digest)
        self.assertEqual(actual,plan);self.assertEqual(seal['baseline'],plan['baseline']);self.assertFalse(seal['strict_graph_accepted'])
    def test_preconfigure_rejects_extra_paths(self):
        plan={'baseline':self.value['baseline'],'destination':str(self.root/'source')}
        with patch.object(c,'policy',return_value=plan),patch.object(c.envelope,'tree',return_value={}),self.assertRaises(ValueError):c.preconfigure(self.path,self.digest)
    def test_boundary_rejects_self_asserted_policy(self):
        plan={'receipt_path':str(self.path),'receipt_sha256':self.digest}
        with patch.object(c,'policy',return_value={}),self.assertRaises(ValueError):c.boundary(plan,{}, {})
    def test_directories_skip_only_reviewed_names(self):
        (self.root/'.git').mkdir();(self.root/'__pycache__').mkdir();(self.root/'.keep').mkdir();(self.root/'a/b').mkdir(parents=True)
        self.assertEqual(c.directories(self.root),['.keep','a','a/b'])
    def test_directory_link_rejected(self):
        (self.root/'a').mkdir();(self.root/'alias').symlink_to('a',target_is_directory=True)
        with self.assertRaises(ValueError):c.directories(self.root)


if __name__=='__main__':unittest.main()
