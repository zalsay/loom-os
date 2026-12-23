"""Relocation is a separate preparation proof, never a solved graph."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from tools import mosaico_graph_relocation as r


class RelocationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='loom-graph-relocation-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.builds = self.root / 'builds'; self.builds.mkdir()
        self.old = self.builds / '2026-10-31-legacy-build-244/source'
        self.new = self.builds / '2026-11-01-legacy-build-256/source'
        (self.old / r.BOARD).parent.mkdir(parents=True)
        for name, value in {
            'CMakeLists.txt': 'project(example)\n', 'sdkconfig': 'CONFIG_IDF_TARGET="esp32s31"\n',
            'dependencies.lock': 'original locked bytes\n',
            r.BOARD: f'message(STATUS "Board Path: {self.old}/boards/esp_mosaico")\n',
            'components/other/file.c': 'unchanged\n',
        }.items():
            p = self.old / name; p.parent.mkdir(exist_ok=True, parents=True); p.write_text(value)
        owner = str(self.old / 'components/gen_bmgr_codes')
        self.parent = dict(schema=3, graph_revision=8, stage='prepared_graph_contract_not_solved',
            new_root=str(self.old), old_root=str(self.root/'native'),
            strict_graph_accepted=False, deployment_ready=False,
            pins={str(self.root/'fixed-input'): 'a'*64},
            references={'owner': dict(before=str(self.root/'native/components/gen_bmgr_codes'),
                after=owner, files_before={'CMakeLists.txt':'b'*64},
                files_after={'CMakeLists.txt':r.graph.sha(self.old/r.BOARD)}, provenance={'fixed':True})},
            expected_nodes={'owner': {'version':'1.0','dependencies':{'target':{'version':'^2'}}}},
            historical_substitutions=[dict(after_owner=owner,replacement_root=owner)],
            root_override_proofs=[dict(replacement_root=owner,root_manifest=str(self.old/'CMakeLists.txt'),
                owners={'owner':dict(after_owner=owner)})],
            git_constraint_proofs=[dict(after_owner=owner,expected_shape={'version':'^2'})],
            inactive_identity_proofs=[dict(after_owner=owner)],
            declaration_proofs=[dict(after_owner=owner,locked_raw=[],candidate_raw=[{'path':'../target'}])],
            inactive_local_sources=dict(proofs=[dict(after_owner=owner,after_target=owner)],config_boundary={'A':False}))
        self.parent_path = self.root/'GRAPH.CONTRACT.json'
        self.parent_path.write_text(json.dumps(self.parent))
        self.parent_sha = r.graph.sha(self.parent_path)
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(r, 'BUILDS', self.builds).start()
        # Synthetic graphs do not impersonate a real V8 freeze. Real source
        # integration uses the unmocked verifier in the recorded task.
        self.parent_verify = mock.patch.object(r.graph, 'verify_frozen_inputs').start()

    def prepare(self):
        return r.prepare(self.new, self.parent_path, self.parent_sha)

    def receipt(self):
        return self.new.parent/r.RECEIPT

    def verify(self):
        return r.verify(self.receipt(), r.graph.sha(self.receipt()))

    def edit_receipt(self, edit):
        p=self.receipt(); value=json.loads(p.read_text()); edit(value); p.write_text(json.dumps(value))

    def test_complete_fresh_copy_and_independent_verification(self):
        value=self.prepare(); result=self.verify()
        self.assertEqual(result['files'],5)
        self.assertFalse(result['strict_graph_accepted']); self.assertFalse(result['deployment_ready'])
        self.assertEqual(value['origin_files']['sdkconfig'], value['destination_files']['sdkconfig'])
        self.assertEqual(value['origin_files']['dependencies.lock'],value['destination_files']['dependencies.lock'])
        self.assertGreaterEqual(self.parent_verify.call_count,3)

    def test_exactly_one_diagnostic_path_is_changed(self):
        value=self.prepare()
        self.assertEqual({n for n in value['origin_files'] if value['origin_files'][n]!=value['destination_files'][n]}, {r.BOARD})
        self.assertIn(str(self.new), (self.new/r.BOARD).read_text())
        self.assertIn(str(self.old), (self.old/r.BOARD).read_text())

    def test_copy_not_hardlinks(self):
        self.prepare()
        self.assertFalse((self.old/'sdkconfig').samefile(self.new/'sdkconfig'))

    def test_parent_contract_and_pins_unchanged(self):
        before=self.parent_path.read_bytes(); p=self.prepare()
        self.assertEqual(self.parent_path.read_bytes(),before)
        self.assertEqual(p['comparison_view']['pins'],self.parent['pins'])
        self.assertEqual(p['comparison_view']['expected_nodes'],self.parent['expected_nodes'])

    def test_old_lock_and_config_are_exact_not_regenerated(self):
        self.prepare()
        for n in ('dependencies.lock','sdkconfig'):
            self.assertEqual((self.new/n).read_bytes(),(self.old/n).read_bytes())

    def test_comparison_paths_use_new_root_not_global_text_replace(self):
        v=self.prepare()['comparison_view']
        self.assertEqual(v['declaration_proofs'][0]['candidate_raw'],[{'path':'../target'}])
        self.assertEqual(v['references']['owner']['provenance'],{'fixed':True})
        self.assertEqual(v['references']['owner']['after'],str(self.new/'components/gen_bmgr_codes'))
        self.assertEqual(v['inactive_local_sources']['proofs'][0]['after_target'],str(self.new/'components/gen_bmgr_codes'))
        self.assertEqual(v['root_override_proofs'][0]['root_manifest'],str(self.new/'CMakeLists.txt'))

    def test_parent_digest_drift_rejected_before_copy(self):
        self.parent_path.write_text('{}')
        with self.assertRaises(ValueError):self.prepare()
        self.assertFalse(self.new.parent.exists())

    def test_parent_state_cannot_claim_accepted(self):
        self.parent['strict_graph_accepted']=True; self.parent_path.write_text(json.dumps(self.parent))
        with self.assertRaises(ValueError):r.load_parent(self.parent_path,r.graph.sha(self.parent_path))

    def test_parent_verifier_failure_propagates(self):
        self.parent_verify.side_effect=ValueError('frozen input drift')
        with self.assertRaises(ValueError):self.prepare()
        self.assertFalse(self.new.parent.exists())

    def test_existing_destination_parent_not_adopted(self):
        self.new.parent.mkdir()
        with self.assertRaises(ValueError):self.prepare()

    def test_same_origin_rejected(self):
        with self.assertRaises(ValueError):r.destination_path(self.old,self.old)

    def test_invalid_destination_name_rejected(self):
        with self.assertRaises(ValueError):r.destination_path(self.builds/'other/source',self.old)

    def test_relative_destination_rejected(self):
        with self.assertRaises(ValueError):r.safe_path(Path('relative/source'))

    def test_dotdot_destination_rejected(self):
        with self.assertRaises(ValueError):r.safe_path(self.builds/'other/../source')

    def test_symlink_destination_parent_rejected(self):
        self.new.parent.symlink_to(self.old.parent,target_is_directory=True)
        with self.assertRaises(ValueError):self.prepare()

    def test_symlink_origin_file_rejected(self):
        (self.old/'link.c').symlink_to(self.old/'sdkconfig')
        with self.assertRaises(ValueError):self.prepare()

    def test_symlink_origin_directory_rejected(self):
        (self.old/'link').symlink_to(self.old/'components',target_is_directory=True)
        with self.assertRaises(ValueError):self.prepare()

    def test_nonregular_origin_rejected(self):
        import os
        os.mkfifo(self.old/'fifo')
        with self.assertRaises(ValueError):self.prepare()

    def test_build_tree_rejected(self):
        (self.old/'build').mkdir();(self.old/'build/cache').write_text('cache')
        with self.assertRaises(ValueError):self.prepare()

    def test_managed_components_rejected(self):
        (self.old/'managed_components').mkdir();(self.old/'managed_components/x').write_text('x')
        with self.assertRaises(ValueError):self.prepare()

    def test_empty_build_directory_also_rejected(self):
        (self.old/'build').mkdir()
        with self.assertRaises(ValueError):self.prepare()

    def test_empty_managed_directory_also_rejected(self):
        (self.old/'managed_components').mkdir()
        with self.assertRaises(ValueError):self.prepare()

    def test_missing_required_source_rejected(self):
        (self.old/'CMakeLists.txt').unlink()
        with self.assertRaises(ValueError):self.prepare()

    def test_changed_board_message_rejected(self):
        (self.old/r.BOARD).write_text('unreviewed path')
        with self.assertRaises(ValueError):self.prepare()

    def test_extra_origin_path_occurrence_rejected(self):
        p=self.old/r.BOARD;p.write_text(p.read_text()+str(self.old))
        with self.assertRaises(ValueError):self.prepare()

    def test_changed_copied_source_rejected(self):
        self.prepare();(self.new/'components/other/file.c').write_text('drift')
        with self.assertRaises(ValueError):self.verify()

    def test_added_source_file_rejected(self):
        self.prepare();(self.new/'added').write_text('drift')
        with self.assertRaises(ValueError):self.verify()

    def test_deleted_source_file_rejected(self):
        self.prepare();(self.new/'sdkconfig').unlink()
        with self.assertRaises(ValueError):self.verify()

    def test_changed_origin_file_rejected(self):
        self.prepare();(self.old/'components/other/file.c').write_text('origin drift')
        with self.assertRaises(ValueError):self.verify()

    def test_lock_change_deliberately_rejected_preconfigure(self):
        self.prepare();(self.new/'dependencies.lock').write_text('new solver output')
        with self.assertRaises(ValueError):self.verify()

    def test_config_change_deliberately_rejected_preconfigure(self):
        self.prepare();(self.new/'sdkconfig').write_text('new config')
        with self.assertRaises(ValueError):self.verify()

    def test_hardlink_substitution_rejected(self):
        self.prepare();p=self.new/'sdkconfig';p.unlink();p.hardlink_to(self.old/'sdkconfig')
        with self.assertRaises(ValueError):self.verify()

    def test_forged_comparison_semantics_rejected_even_if_rehashed(self):
        self.prepare();self.edit_receipt(lambda v:v['comparison_view']['expected_nodes'].clear())
        with self.assertRaises(ValueError):self.verify()

    def test_forged_parent_pin_set_rejected_even_if_rehashed(self):
        self.prepare();self.edit_receipt(lambda v:v['comparison_view']['pins'].clear())
        with self.assertRaises(ValueError):self.verify()

    def test_forged_inventory_rejected_even_if_rehashed(self):
        self.prepare();self.edit_receipt(lambda v:v['origin_files'].clear())
        with self.assertRaises(ValueError):self.verify()

    def test_receipt_digest_drift_rejected(self):
        self.prepare()
        with self.assertRaises(ValueError):r.verify(self.receipt(),'0'*64)

    def test_comparison_path_escape_rejected(self):
        parent=copy.deepcopy(self.parent);parent['declaration_proofs'][0]['after_owner']=str(self.root/'elsewhere')
        with self.assertRaises(ValueError):r.comparison_view(parent,self.old,self.new,r.tree_files(self.old))

    def test_selected_inventory_drift_rejected(self):
        parent=copy.deepcopy(self.parent);parent['references']['owner']['files_after']['unknown']='f'*64
        with self.assertRaises(ValueError):r.comparison_view(parent,self.old,self.new,r.tree_files(self.old))

    def test_unexpected_copy_mutation_does_not_publish_receipt(self):
        original=r.shutil.copytree
        def corrupt(*args,**kwargs):
            result=original(*args,**kwargs)
            if Path(args[1])==self.new:(self.new/'sdkconfig').write_text('corrupt')
            return result
        with mock.patch.object(r.shutil,'copytree',side_effect=corrupt):
            with self.assertRaises(ValueError):self.prepare()
        self.assertFalse(self.receipt().exists())
