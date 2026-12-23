"""Native configuration envelope attacks; complete regression remains inherited."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from tools import mosaico_native_config as n


class EnvelopeTests(unittest.TestCase):
    def setUp(self):
        self.execution = dict(cmake_pid=123, idf_pid=123)
        files = {'CMakeLists.txt':'source', 'sdkconfig':'config', 'dependencies.lock':'old'}
        generated = sorted(n.envelope.REQUIRED - set(files))
        self.plan = dict(destination='/candidate', baseline=dict(files=files,
            links={'doc':'README'}, dirs=['components']), comparison_contract={},
            catalog=dict(files=generated+['build/counter.{cmake_pid}'],
                dirs=['build','build/config']))
        self.seal = dict(stage='native_candidate_sealed_before_configuration',
            policy_sha256=n.policy_digest(self.plan), baseline=copy.deepcopy(self.plan['baseline']),
            strict_graph_accepted=False, deployment_ready=False)
        self.after = copy.deepcopy(self.plan['baseline'])
        self.after['files'].update({p:'generated' for p in generated})
        self.after['files']['dependencies.lock']='new'
        self.after['dirs']+=['build','build/config']
    def validate(self):n.validate_files(self.plan,self.seal,self.execution,self.after)
    def reject(self):
        with self.assertRaises(ValueError):self.validate()
    def test_valid_generated_only(self):self.validate()
    def test_config_mutable(self):self.after['files']['sdkconfig']='new';self.validate()
    def test_original_backup(self):self.after['files']['sdkconfig.old']='config';self.validate()
    def test_forged_backup(self):self.after['files']['sdkconfig.old']='new';self.reject()
    def test_old_lock(self):self.after['files']['dependencies.lock']='old';self.reject()
    def test_removed_input(self):del self.after['files']['CMakeLists.txt'];self.reject()
    def test_source_change(self):self.after['files']['CMakeLists.txt']='changed';self.reject()
    def test_hidden_file(self):self.after['files']['.hidden']='new';self.reject()
    def test_unknown_generated(self):self.after['files']['build/unknown']='new';self.reject()
    def test_firmware_elf(self):self.after['files']['build/firmware.elf']='new';self.reject()
    def test_firmware_bin(self):self.after['files']['build/firmware.bin']='new';self.reject()
    def test_unknown_empty_dir(self):self.after['dirs'].append('.hidden');self.reject()
    def test_removed_empty_dir(self):self.after['dirs'].remove('components');self.reject()
    def test_changed_link(self):self.after['links']['doc']='other';self.reject()
    def test_added_link(self):self.after['links']['escape']='/tmp';self.reject()
    def test_missing_output(self):del self.after['files']['build/build.ninja'];self.reject()
    def test_seal_baseline(self):self.seal['baseline']['dirs'].append('evil');self.reject()
    def test_seal_digest(self):self.seal['policy_sha256']='bad';self.reject()
    def test_seal_acceptance(self):self.seal['strict_graph_accepted']=True;self.reject()
    def test_seal_deployment(self):self.seal['deployment_ready']=True;self.reject()
    def test_exact_pid(self):self.execution['cmake_pid']=False;self.reject()
    def test_unknown_pid_key(self):self.execution['other']=123;self.reject()
    def test_recorded_pid_allowed(self):self.after['files']['build/counter.123']='new';self.validate()
    def test_other_pid_rejected(self):self.after['files']['build/counter.124']='new';self.reject()
    def test_plan_drift(self):
        with patch.object(n,'expected_policy',return_value={}):
            with self.assertRaises(ValueError):n.validate_plan(self.plan)
    def test_preconfigure_uses_native_verifier(self):
        with patch.object(n.native,'verify') as verify, patch.object(n,'expected_policy',return_value=self.plan), \
             patch.object(n.envelope,'tree',return_value=self.plan['baseline']):
            plan,seal=n.preconfigure()
        verify.assert_called_once_with(n.RECEIPT,n.RECEIPT_SHA)
        self.assertEqual(plan,self.plan);self.assertEqual(seal,self.seal)
    def test_preconfigure_rejects_extra_paths(self):
        with patch.object(n.native,'verify'), patch.object(n,'expected_policy',return_value=self.plan), \
             patch.object(n.envelope,'tree',return_value=self.after):
            with self.assertRaises(ValueError):n.preconfigure()
    def test_postconfigure_never_calls_native_verifier(self):
        with tempfile.TemporaryDirectory() as folder:
            dest=Path(folder);(dest/'build/config').mkdir(parents=True)
            (dest/'build/config/sdkconfig.json').write_text('{}')
            (dest/'build/project_description.json').write_text('{}')
            self.plan['destination']=str(dest)
            self.seal['policy_sha256']=n.policy_digest(self.plan)
            with patch.object(n,'expected_policy',return_value=self.plan), \
                 patch.object(n.envelope,'tree',return_value=self.after), \
                 patch.object(n.native.relocation,'checked_link'), \
                 patch.object(n.native,'verify',side_effect=AssertionError('pre-only called')):
                self.plan['link_spec']={};self.seal['policy_sha256']=n.policy_digest(self.plan)
                result=n.boundary(self.plan,self.seal,self.execution)
            self.assertFalse(result['strict_graph_accepted']);self.assertFalse(result['deployment_ready'])
    def test_tree_rejects_shared_inode(self):
        import os
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder);(p/'a').write_text('a');os.link(p/'a',p/'b')
            with self.assertRaises(ValueError):n.envelope.tree(p)
    def test_comparison_keeps_both_channels(self):
        with patch.object(n.names,'prove_aliases',return_value=['proof']), \
             patch.object(n.names,'spelling_view',return_value={'spelling':1}), \
             patch.object(n.native,'root_serialization_view',return_value=({'root':1},['rootproof'])) as roots, \
             patch.object(n.native.graph,'lock_differences',return_value=[] ) as lock, \
             patch.object(n.native.graph,'cmake_differences',return_value=['private/public']) as cmake:
            r=n.compare({'contract':1},{'raw':1},{'description':1})
        roots.assert_called_once_with({'contract':1},{'spelling':1},{'description':1})
        lock.assert_called_once_with({'contract':1},{'root':1})
        cmake.assert_called_once_with({'contract':1},{'description':1})
        self.assertFalse(r['strict_graph_accepted']);self.assertFalse(r['deployment_ready'])


if __name__=='__main__':unittest.main()
