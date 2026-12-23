"""Synthetic filesystem attacks; the recorded task separately freezes real inputs."""
import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from tools import mosaico_config_boundary_v2 as b
from tools.tests import test_mosaico_graph_relocation_v2 as link_fixtures


class PolicyPlanningTests(unittest.TestCase):
    def setUp(self):
        self.fixture=link_fixtures.LinkRelocationTests();self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.prepare()
        self.receipt=self.fixture.receipt()
        self.destination=self.fixture.builds/'2026-11-03-legacy-build-260/source'
        reference=self.fixture.root/'reference-build';reference.mkdir()
        (reference/'CMakeCache.txt').write_text('historical cache')
        (reference/'build.ninja').write_text('historical ninja')
        lines=''.join(f'{b.relocation.graph.sha(p)}  {p}\n' for p in sorted(reference.iterdir()))
        self.patches=[]
        for key,value in dict(BASE_RECEIPT=self.receipt,BASE_SHA=b.relocation.graph.sha(self.receipt),
                REFERENCE_BUILD=reference,REFERENCE_SHA=b.digest(lines.encode()),
                PROVENANCE=(self.fixture.old/'CMakeLists.txt',)).items():
            p=mock.patch.object(b,key,value);p.start();self.addCleanup(p.stop)

    def freeze(self):return b.freeze(self.destination)

    def candidate(self):
        b.relocation.prepare(self.destination,self.fixture.parent_path,self.fixture.parent_sha)
        return self.destination.parent/b.relocation.RECEIPT

    def test_freeze_is_readonly_and_unaccepted(self):
        p=self.freeze();self.assertFalse(self.destination.parent.exists())
        self.assertFalse(p['strict_graph_accepted']);self.assertFalse(p['deployment_ready'])
        b.verify_plan(p)

    def test_existing_destination_not_adopted(self):
        self.destination.parent.mkdir()
        with self.assertRaises(ValueError):self.freeze()

    def test_base_cannot_be_configured(self):
        with self.assertRaises(ValueError):b.freeze(self.fixture.new)

    def test_outside_destination(self):
        with self.assertRaises(ValueError):b.freeze(self.fixture.root/'other/source')

    def test_reference_content_drift(self):
        (b.REFERENCE_BUILD/'CMakeCache.txt').write_text('drift')
        with self.assertRaisesRegex(ValueError,'census drift'):self.freeze()

    def test_reference_link_rejected(self):
        (b.REFERENCE_BUILD/'link').symlink_to('CMakeCache.txt')
        with self.assertRaises(ValueError):self.freeze()

    def test_base_source_drift(self):
        p=self.freeze();(self.fixture.new/'CMakeLists.txt').write_text('altered')
        with self.assertRaises(ValueError):b.verify_plan(p)

    def test_plan_catalog_not_expandable(self):
        p=self.freeze();p['catalog']['files'].append('build/evil')
        with self.assertRaises(ValueError):b.verify_plan(p)

    def test_mutable_scope_not_expandable(self):
        p=self.freeze();p['mutable'].append('CMakeLists.txt')
        with self.assertRaises(ValueError):b.verify_plan(p)

    def test_official_pins_cannot_be_removed(self):
        p=self.freeze();p['official_pins']={}
        with self.assertRaises(ValueError):b.verify_plan(p)

    def test_expected_source_hash_cannot_be_changed(self):
        p=self.freeze();p['expected_files']['CMakeLists.txt']='0'*64
        with self.assertRaises(ValueError):b.verify_plan(p)

    def test_baseline_hidden_path_forgery(self):
        p=self.freeze();p['baseline']['dirs'].append('.fake')
        with self.assertRaises(ValueError):b.verify_plan(p)

    def test_base_receipt_identity(self):
        p=self.freeze();p['base_sha256']='0'*64
        with self.assertRaises(ValueError):b.verify_plan(p)

    def test_policy_stage_not_accepted(self):
        p=self.freeze();p['stage']='solved'
        with self.assertRaises(ValueError):b.verify_plan(p)

    def test_plan_deployment_claim_rejected(self):
        p=self.freeze();p['deployment_ready']=True
        with self.assertRaises(ValueError):b.verify_plan(p)

    def test_future_seal_from_actual_synthetic_preparation(self):
        p=self.freeze();r=self.candidate()
        s=b.preconfigure(p,r,b.relocation.graph.sha(r))
        self.assertEqual(s['stage'],'candidate_sealed_before_configuration')
        self.assertEqual(s['baseline']['files'],p['expected_files'])
        self.assertFalse(s['strict_graph_accepted'])

    def test_wrong_receipt_path_rejected(self):
        p=self.freeze()
        with self.assertRaises(ValueError):b.preconfigure(p,self.receipt,b.BASE_SHA)

    def test_candidate_receipt_drift(self):
        p=self.freeze();r=self.candidate()
        with self.assertRaises(ValueError):b.preconfigure(p,r,'0'*64)

    def test_preexisting_generated_before_seal_rejected(self):
        p=self.freeze();r=self.candidate();(self.destination/'build').mkdir()
        with self.assertRaises(ValueError):b.preconfigure(p,r,b.relocation.graph.sha(r))

    def test_extra_empty_preconfiguration_directory_rejected(self):
        p=self.freeze();r=self.candidate();(self.destination/'unexpected').mkdir()
        with self.assertRaises(ValueError):b.preconfigure(p,r,b.relocation.graph.sha(r))

    def test_parent_proof_is_rechecked(self):
        p=self.freeze();self.fixture.parent_path.write_text('altered')
        with self.assertRaises(ValueError):b.verify_plan(p)


class ConfigurationBoundaryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='loom-config-boundary-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.source = self.root/'candidate/source';self.source.mkdir(parents=True)
        self.files = {'dependencies.lock':'old lock', 'sdkconfig':'CONFIG_TEST=y\n',
            'sdkconfig.defaults':'defaults', 'main/idf_component.yml':'manifest',
            'third-party/esp-claw/AGENTS.md':'synthetic documentation'}
        for name, data in self.files.items():
            p=self.source/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(data)
        (self.source/b.relocation.LINK).symlink_to('AGENTS.md')
        before=b.tree(self.source)
        receipt=self.source.parent/b.relocation.RECEIPT;receipt.write_text('{"synthetic":true}')
        outputs=['build/CMakeCache.txt','build/build.ninja','build/config/sdkconfig.json',
            'build/project_description.json','build/component_manager_run_counter.{cmake_pid}']
        self.plan=dict(schema=1,stage='configuration_boundary_planned_not_prepared',
            destination=str(self.source),expected_files=before['files'],baseline=copy.deepcopy(before),
            link_spec={},catalog=dict(files=outputs,dirs=['build','build/config']),
            strict_graph_accepted=False,deployment_ready=False)
        self.seal=dict(stage='candidate_sealed_before_configuration',
            plan_sha256=b.digest(json.dumps(self.plan,sort_keys=True).encode()),
            receipt_path=str(receipt),receipt_sha256=b.relocation.graph.sha(receipt),baseline=before,
            strict_graph_accepted=False,deployment_ready=False)
        self.execution=dict(cmake_pid=123,idf_pid=456)
        self.base={};self.view=dict(expected_nodes={'idf':{}},references={})
        for target,args in ((b,'verify_plan'),(b,'derive'),(b.relocation,'checked_link')):
            patch=mock.patch.object(target,args)
            value=patch.start();self.addCleanup(patch.stop)
            if args=='verify_plan':value.return_value=self.base
            elif args=='derive':value.return_value=(self.plan['expected_files'],self.view)
        self.jsons()

    def write(self,name,value):
        p=self.source/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(value)

    def jsons(self):
        self.write('dependencies.lock','new official lock')
        self.write('build/config/sdkconfig.json',json.dumps({'IDF_TARGET':'esp32s31'}))
        self.write('build/project_description.json',json.dumps({'build_component_info':{}}))
        self.write('build/CMakeCache.txt','cache');self.write('build/build.ninja','ninja')

    def check(self):
        return b.boundary(self.plan,self.seal,self.execution)

    def rejects(self):
        with self.assertRaises((ValueError,FileNotFoundError,IsADirectoryError)):
            self.check()

    def test_valid_envelope_is_not_graph_acceptance(self):
        result=self.check()
        self.assertEqual(result['status'],'configuration_envelope_verified_graph_not_checked')
        self.assertFalse(result['strict_graph_accepted']);self.assertFalse(result['deployment_ready'])

    def test_unknown_root_file(self):
        self.write('new.txt','unexpected');self.rejects()

    def test_unknown_build_file(self):
        self.write('build/new.txt','unexpected');self.rejects()

    def test_hidden_root_file(self):
        self.write('.injected','unexpected');self.rejects()

    def test_hidden_build_file(self):
        self.write('build/.injected','unexpected');self.rejects()

    def test_unknown_empty_directory(self):
        (self.source/'empty').mkdir();self.rejects()

    def test_unknown_empty_build_directory(self):
        (self.source/'build/empty').mkdir();self.rejects()

    def test_original_empty_directory_removed(self):
        self.seal['baseline']['dirs'].append('original-empty')
        self.plan['baseline']['dirs'].append('original-empty')
        self.seal['plan_sha256']=b.digest(json.dumps(self.plan,sort_keys=True).encode())
        self.rejects()

    def test_managed_components_not_a_generated_escape(self):
        (self.source/'managed_components').mkdir();self.rejects()

    def test_manifest_change(self):
        self.write('main/idf_component.yml','evil');self.rejects()

    def test_defaults_change(self):
        self.write('sdkconfig.defaults','evil');self.rejects()

    def test_input_removed(self):
        (self.source/'sdkconfig.defaults').unlink();self.rejects()

    def test_required_generated_file_removed(self):
        (self.source/'build/CMakeCache.txt').unlink();self.rejects()

    def test_old_lock_rejected(self):
        self.write('dependencies.lock','old lock');self.rejects()

    def test_mutated_config_is_allowed_but_not_accepted(self):
        self.write('sdkconfig','CONFIG_TEST=n\n');self.assertFalse(self.check()['strict_graph_accepted'])

    def test_exact_old_backup_allowed(self):
        self.write('sdkconfig.old','CONFIG_TEST=y\n');self.check()

    def test_wrong_old_backup(self):
        self.write('sdkconfig.old','tampered');self.rejects()

    def test_backup_of_backup_rejected(self):
        self.write('sdkconfig.old.old','CONFIG_TEST=y\n');self.rejects()

    def test_unknown_symlink(self):
        (self.source/'build/linked').symlink_to('/tmp');self.rejects()

    def test_required_output_symlink(self):
        p=self.source/'build/CMakeCache.txt';p.unlink();p.symlink_to(self.source/'sdkconfig');self.rejects()

    def test_link_retargeted(self):
        p=self.source/b.relocation.LINK;p.unlink();p.symlink_to('../../sdkconfig');self.rejects()

    def test_link_replaced_with_regular_file(self):
        p=self.source/b.relocation.LINK;p.unlink();p.write_text('AGENTS.md');self.rejects()

    def test_unknown_directory_symlink(self):
        (self.source/'alias').symlink_to(self.source/'main',target_is_directory=True);self.rejects()

    def test_output_hardlink(self):
        p=self.source/'build/CMakeCache.txt';p.unlink();os.link(self.source/'sdkconfig',p);self.rejects()

    def test_input_shared_inode(self):
        os.link(self.source/'sdkconfig.defaults',self.root/'shared');self.rejects()

    def test_fifo_not_regular(self):
        os.mkfifo(self.source/'pipe');self.rejects()

    def test_firmware_elf_not_config_output(self):
        self.write('build/app.elf','ELF');self.rejects()

    def test_firmware_bin_not_probe_exception(self):
        self.write('build/app.bin','bin');self.rejects()

    def test_compiler_objects_rejected(self):
        self.write('build/main.c.o','object');self.rejects()

    def test_exact_pid_counter_allowed(self):
        self.write('build/component_manager_run_counter.123','1');self.check()

    def test_other_pid_counter_rejected(self):
        self.write('build/component_manager_run_counter.124','1');self.rejects()

    def test_missing_pid(self):
        del self.execution['cmake_pid'];self.rejects()

    def test_boolean_pid_not_integer(self):
        self.execution['cmake_pid']=True;self.rejects()

    def test_negative_pid(self):
        self.execution['idf_pid']=-1;self.rejects()

    def test_unknown_execution_field(self):
        self.execution['ignored']=True;self.rejects()

    def test_array_config_rejected(self):
        self.write('build/config/sdkconfig.json','[]');self.rejects()

    def test_array_description_rejected(self):
        self.write('build/project_description.json','[]');self.rejects()

    def test_invalid_config_rejected(self):
        self.write('build/config/sdkconfig.json','invalid');self.rejects()

    def test_seal_stage(self):
        self.seal['stage']='configured';self.rejects()

    def test_seal_policy_hash(self):
        self.seal['plan_sha256']='0'*64;self.rejects()

    def test_seal_receipt_drift(self):
        Path(self.seal['receipt_path']).write_text('altered');self.rejects()

    def test_receipt_symlink_rejected(self):
        p=Path(self.seal['receipt_path']);target=self.root/'receipt-copy'
        target.write_bytes(p.read_bytes());p.unlink();p.symlink_to(target);self.rejects()

    def test_receipt_hardlink_rejected(self):
        os.link(self.seal['receipt_path'],self.root/'receipt-copy');self.rejects()

    def test_pinned_json_digest_rejected(self):
        with self.assertRaises(ValueError):b.checked_json(self.seal['receipt_path'],'0'*64)

    def test_pinned_json_nonobject_rejected(self):
        p=self.root/'array.json';p.write_text('[]')
        with self.assertRaises(ValueError):b.checked_json(p,b.relocation.graph.sha(p))

    def test_walk_permission_error_is_not_ignored(self):
        def denied(*_,**kwargs):
            kwargs['onerror'](PermissionError('synthetic walk denied'))
            return iter(())
        with mock.patch.object(b.os,'walk',side_effect=denied),self.assertRaises(PermissionError):
            b.tree(self.source)

    def test_seal_original_input_forgery(self):
        self.seal['baseline']['files']['sdkconfig.defaults']='0'*64;self.rejects()

    def test_seal_not_graph_claim(self):
        self.seal['strict_graph_accepted']=True;self.rejects()

    def test_protected_source_guard_is_not_skipped(self):
        b.verify_plan.side_effect=ValueError('session258 drift');self.rejects()

    def test_noncanonical_paths(self):
        for p in ('/absolute','../escape','build/../escape','build//x','build/./x','build/x/','a\\b','a\nb',''):
            with self.subTest(p=p),self.assertRaises(ValueError):b.relative(p)

    def test_solution_uses_pure_comparisons_only(self):
        with mock.patch.object(b.relocation.graph,'verify_candidate_config',return_value={'inactive_edges':8}), \
             mock.patch.object(b.relocation.graph,'lock_differences',return_value={}), \
             mock.patch.object(b.relocation.graph,'cmake_differences',return_value={}), \
             mock.patch.object(b.yaml,'safe_load',return_value={}), \
             mock.patch.object(b.relocation.graph,'verify_frozen_inputs',side_effect=AssertionError('not a parent contract')):
            result=b.solution(self.plan,self.seal,self.execution)
        self.assertTrue(result['strict_graph_accepted']);self.assertFalse(result['deployment_ready'])

    def test_graph_difference_rejects(self):
        with mock.patch.object(b.relocation.graph,'verify_candidate_config',return_value={}), \
             mock.patch.object(b.relocation.graph,'lock_differences',return_value={'direct':'drift'}), \
             mock.patch.object(b.relocation.graph,'cmake_differences',return_value={}), \
             mock.patch.object(b.yaml,'safe_load',return_value={}):
            with self.assertRaisesRegex(ValueError,'strict candidate graph'):b.solution(self.plan,self.seal,self.execution)

    def test_solution_detects_changed_output_during_compare(self):
        def compare(*_):
            self.write('build/CMakeCache.txt','changed');return {}
        with mock.patch.object(b.relocation.graph,'verify_candidate_config',return_value={}), \
             mock.patch.object(b.relocation.graph,'lock_differences',side_effect=compare), \
             mock.patch.object(b.relocation.graph,'cmake_differences',return_value={}), \
             mock.patch.object(b.yaml,'safe_load',return_value={}):
            with self.assertRaisesRegex(ValueError,'changed during'):b.solution(self.plan,self.seal,self.execution)

class CatalogOrderingTests(unittest.TestCase):
    """Explicit component-order fixtures, independently constructed hash lines."""
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix='loom-config-order-v2-')
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.reference=self.root/'reference';self.reference.mkdir()
        patch=mock.patch.object(b,'REFERENCE_BUILD',self.reference)
        patch.start();self.addCleanup(patch.stop)

    def lines(self,names):
        return ''.join(f'{hashlib.sha256((self.reference/n).read_bytes()).hexdigest()}  {self.reference/n}\n' for n in names)

    def seed(self,names,outputs=None):
        for n in reversed(names):
            p=self.reference/n;p.parent.mkdir(parents=True,exist_ok=True)
            p.write_text('fixture '+n)
        patch=mock.patch.object(b,'REFERENCE_SHA',hashlib.sha256(self.lines(names).encode()).hexdigest())
        patch.start();self.addCleanup(patch.stop)
        result=b.catalog()
        self.assertEqual(result['files'],sorted('build/'+n for n in names) if outputs is None else outputs)
        self.assertEqual(result['sha256'],b.REFERENCE_SHA)
        return result

    def default(self):
        return self.seed(('config/a/x.cdep','config/a.env','config.env'))

    def rejects(self):
        with self.assertRaises(ValueError):b.catalog()

    def test_nested_before_suffix_sibling(self):
        self.seed(('config/a.cdep','config.env'))

    def test_deep_prefix_before_two_suffix_siblings(self):
        self.default()

    def test_punctuation_component_order(self):
        self.seed(('a-/one.cdep','a.foo','a_/one.cdep'))

    def test_hidden_component_order(self):
        self.seed(('.a/x.cdep','.a.cfg','a/x.cdep','a.env'))

    def test_unicode_component_order(self):
        self.seed(('构建/a.cdep','构建.env'))

    def test_creation_order_does_not_change_digest(self):
        first=self.default()
        for n in ('config.env','config/a.env','config/a/x.cdep'):
            p=self.reference/n;data=p.read_bytes();p.unlink();p.write_bytes(data)
        self.assertEqual(first,b.catalog())

    def test_flat_string_digest_rejected(self):
        self.default()
        flat=hashlib.sha256(self.lines(sorted(b.tree(self.reference)['files'])).encode()).hexdigest()
        self.assertNotEqual(flat,b.REFERENCE_SHA)
        with mock.patch.object(b,'REFERENCE_SHA',flat):self.rejects()

    def test_content_change_rejected(self):
        self.default();(self.reference/'config.env').write_text('drift');self.rejects()

    def test_addition_rejected(self):
        self.default();(self.reference/'config/new.cdep').write_text('new');self.rejects()

    def test_removal_rejected(self):
        self.default();(self.reference/'config.env').unlink();self.rejects()

    def test_rename_rejected(self):
        self.default();(self.reference/'config.env').rename(self.reference/'config.old');self.rejects()

    def test_file_symlink_rejected(self):
        self.default();p=self.reference/'config.env';p.unlink();p.symlink_to('config/a.env');self.rejects()

    def test_directory_symlink_rejected(self):
        self.default();(self.reference/'alias').symlink_to('config',target_is_directory=True);self.rejects()

    def test_external_shared_inode_rejected(self):
        self.default();os.link(self.reference/'config.env',self.root/'shared');self.rejects()

    def test_internal_shared_inode_rejected(self):
        self.default();os.link(self.reference/'config.env',self.reference/'shared');self.rejects()

    def test_fifo_rejected(self):
        self.default();os.mkfifo(self.reference/'pipe');self.rejects()

    def test_unknown_firmware_output_rejected_even_when_hash_matches(self):
        p=self.reference/'firmware.bin';p.write_text('not a config probe')
        h=hashlib.sha256(self.lines(('firmware.bin',)).encode()).hexdigest()
        with mock.patch.object(b,'REFERENCE_SHA',h):
            with self.assertRaisesRegex(ValueError,'firmware/compiled output'):b.catalog()

    def test_exact_compiler_probe_remains_allowed(self):
        self.seed(('CMakeFiles/4.0.3/CompilerIdC/a.out','config/a.cdep','config.env'))

    def test_pid_envelope_substitution_unchanged(self):
        outputs=['build/component_manager_run_counter.{cmake_pid}',
            'build/log/idf_py_stderr_output_{idf_pid}','build/log/idf_py_stdout_output_{idf_pid}']
        self.seed(('component_manager_run_counter.31068','log/idf_py_stderr_output_31068',
                   'log/idf_py_stdout_output_31068'),outputs)

    def test_source_reference_identity_not_redefined(self):
        from tools import mosaico_config_boundary as original
        self.assertEqual(original.REFERENCE_SHA,
            'd6193dba777e2da099f2f4e12c5278c12cc8f79df466f762370893c088c0074a')
        self.assertEqual(b.REFERENCE_SHA,original.REFERENCE_SHA)
        self.assertEqual(b.BASE_SHA,original.BASE_SHA)
        self.assertEqual(b.MUTABLE,original.MUTABLE)
        self.assertEqual(b.REQUIRED,original.REQUIRED)
        self.assertEqual(b.PROBES,original.PROBES)

