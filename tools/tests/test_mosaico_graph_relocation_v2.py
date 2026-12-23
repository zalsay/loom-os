"""V2 synthetic link and provenance negatives; real task uses unmocked Git/V8."""
import copy
import hashlib
import json
import os
from pathlib import Path
import unittest
from unittest import mock

from tools import mosaico_graph_relocation_v2 as r
from tools.tests import test_mosaico_graph_relocation as fixtures


class LinkRelocationTests(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.RelocationTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        for name in ('root','builds','old','new','parent','parent_path','parent_sha','parent_verify'):
            setattr(self, name, getattr(fixture, name))
        self.original_spec = r.link_spec
        self.spec = r.link_spec()
        self.target_data = b'synthetic documentation\n'
        self.spec.update(target_bytes=len(self.target_data),
                         target_sha256=hashlib.sha256(self.target_data).hexdigest(),
                         target_blob=self.blob(self.target_data), git_commit='a'*40)
        for root in (self.old, Path(self.parent['old_root'])):
            target = root/r.TARGET
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(self.target_data)
            (root/r.LINK).symlink_to('AGENTS.md')
        mock.patch.object(r, 'BUILDS', self.builds).start()
        mock.patch.object(r, 'link_spec', side_effect=lambda:copy.deepcopy(self.spec)).start()
        self.git = mock.patch.object(r, 'git_read', side_effect=self.git_data).start()

    @staticmethod
    def blob(data):
        return hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()

    def git_data(self, repo, *args):
        if args == ('rev-parse','HEAD'):
            return (self.spec['git_commit']+'\n').encode()
        if args[0] == 'ls-tree':
            return (f"100644 blob {self.spec['target_blob']} {len(self.target_data)}\tAGENTS.md\0"
                    f"120000 blob {self.spec['link_blob']} 9\tCLAUDE.md\0").encode()
        if args[0] == 'cat-file':
            return b'AGENTS.md' if args[-1].endswith(':CLAUDE.md') else self.target_data
        raise AssertionError(args)

    def prepare(self):
        return r.prepare(self.new, self.parent_path, self.parent_sha)

    def receipt(self):
        return self.new.parent/r.RECEIPT

    def verify(self):
        return r.verify(self.receipt(),r.graph.sha(self.receipt()))

    def rejected(self):
        with self.assertRaises((ValueError,FileNotFoundError)):
            self.prepare()
        self.assertFalse(self.new.parent.exists())

    def replace_link(self, root, raw):
        link=root/r.LINK;link.unlink();link.symlink_to(raw)

    def edit_receipt(self, edit):
        p=self.receipt();value=json.loads(p.read_text());edit(value);p.write_text(json.dumps(value))

    def test_frozen_production_spec_exact(self):
        s=self.original_spec()
        self.assertEqual(s['git_commit'],'62aaeed7de8f3055615448620dd00ed39fd6af13')
        self.assertEqual(s['target_sha256'],'8be146fd88a2146f9659d17d0eff5ea79f1c83ff3a448e2e4ea3366d682d747a')
        self.assertEqual(s['relative_path'],'third-party/esp-claw/CLAUDE.md')
        self.assertEqual(s['raw_target'],'AGENTS.md')
        self.assertEqual((s['link_mode'],s['target_mode']),('120000','100644'))

    def test_copy_preserves_link_and_independent_verification(self):
        self.prepare();v=self.verify()
        self.assertEqual(v['links'],1);self.assertEqual(v['files'],6)
        self.assertEqual(v['receipt_schema'],2)
        self.assertTrue((self.new/r.LINK).is_symlink())
        self.assertEqual(os.readlink(self.new/r.LINK),'AGENTS.md')

    def test_link_is_not_dereferenced(self):
        self.prepare()
        self.assertEqual((self.new/r.LINK).lstat().st_size,9)
        self.assertEqual((self.new/r.LINK).read_bytes(),self.target_data)

    def test_link_proof_and_full_target_recorded(self):
        v=self.prepare()
        self.assertEqual(v['upstream_link_proof'],self.spec)
        self.assertEqual(v['origin_links'],v['destination_links'])
        self.assertEqual(v['origin_files'][r.TARGET],self.spec['target_sha256'])
        self.assertNotIn(r.LINK,v['origin_files'])

    def test_parent_pins_and_semantics_not_replaced(self):
        v=self.prepare()
        self.assertEqual(v['comparison_view']['pins'],self.parent['pins'])
        self.assertEqual(v['comparison_view']['expected_nodes'],self.parent['expected_nodes'])
        self.assertEqual(v['comparison_view']['stage'],'relocated_comparison_view_requires_receipt_not_solved')

    def test_only_board_diagnostic_changes(self):
        v=self.prepare()
        self.assertEqual({n for n,h in v['origin_files'].items() if v['destination_files'][n]!=h},{r.BOARD})

    def test_lock_config_bytes_unchanged(self):
        self.prepare()
        for n in ('sdkconfig','dependencies.lock'):
            self.assertEqual((self.old/n).read_bytes(),(self.new/n).read_bytes())

    def test_regular_copies_do_not_share_inodes(self):
        v=self.prepare()
        for n in v['origin_files']:
            self.assertFalse((self.old/n).samefile(self.new/n))

    def test_no_solution_or_deployment_claim(self):
        v=self.prepare();checked=self.verify()
        for result in (v,checked):
            self.assertFalse(result['strict_graph_accepted']);self.assertFalse(result['deployment_ready'])

    def test_unknown_file_link_rejected(self):
        (self.old/'unknown.md').symlink_to('sdkconfig');self.rejected()

    def test_unknown_directory_link_rejected(self):
        (self.old/'alias').symlink_to('components',target_is_directory=True);self.rejected()

    def test_unknown_link_in_skip_name_rejected(self):
        (self.old/'.DS_Store').symlink_to('sdkconfig');self.rejected()

    def test_missing_reviewed_link_rejected(self):
        (self.old/r.LINK).unlink();self.rejected()

    def test_regular_file_substitution_rejected(self):
        (self.old/r.LINK).unlink();(self.old/r.LINK).write_bytes(self.target_data);self.rejected()

    def test_absolute_link_target_rejected(self):
        self.replace_link(self.old,str(self.old/r.TARGET));self.rejected()

    def test_dotdot_target_rejected(self):
        self.replace_link(self.old,'../esp-claw/AGENTS.md');self.rejected()

    def test_equivalent_dot_target_still_rejected(self):
        self.replace_link(self.old,'./AGENTS.md');self.rejected()

    def test_wrong_case_target_rejected(self):
        self.replace_link(self.old,'agents.md');self.rejected()

    def test_dangling_link_rejected(self):
        (self.old/r.TARGET).unlink();self.rejected()

    def test_target_same_length_drift_rejected(self):
        (self.old/r.TARGET).write_bytes(b'x'*len(self.target_data));self.rejected()

    def test_target_size_drift_rejected(self):
        (self.old/r.TARGET).write_bytes(self.target_data+b'x');self.rejected()

    def test_target_symlink_rejected(self):
        target=self.old/r.TARGET;target.unlink();target.symlink_to(self.root/'outside');self.rejected()

    def test_target_directory_rejected(self):
        target=self.old/r.TARGET;target.unlink();target.mkdir();self.rejected()

    def test_target_shared_hardlink_rejected(self):
        (self.old/'shared').hardlink_to(self.old/r.TARGET);self.rejected()

    def test_other_shared_regular_file_rejected(self):
        (self.old/'shared').hardlink_to(self.old/'sdkconfig');self.rejected()

    def test_link_parent_symlink_rejected(self):
        folder=self.old/'third-party/esp-claw';moved=self.old/'actual';folder.rename(moved)
        folder.symlink_to(moved,target_is_directory=True);self.rejected()

    def test_native_target_drift_rejected(self):
        (Path(self.parent['old_root'])/r.TARGET).write_bytes(b'x'*len(self.target_data));self.rejected()

    def test_native_link_drift_rejected(self):
        self.replace_link(Path(self.parent['old_root']),'./AGENTS.md');self.rejected()

    def test_upstream_commit_drift_rejected(self):
        original=self.git_data
        self.git.side_effect=lambda repo,*a:b'b'*40 if a[0]=='rev-parse' else original(repo,*a)
        self.rejected()

    def test_upstream_tree_mode_drift_rejected(self):
        original=self.git_data
        self.git.side_effect=lambda repo,*a:original(repo,*a).replace(b'120000',b'100644') if a[0]=='ls-tree' else original(repo,*a)
        self.rejected()

    def test_upstream_tree_blob_drift_rejected(self):
        original=self.git_data
        self.git.side_effect=lambda repo,*a:original(repo,*a).replace(self.spec['link_blob'].encode(),b'0'*40) if a[0]=='ls-tree' else original(repo,*a)
        self.rejected()

    def test_upstream_target_blob_content_drift_rejected(self):
        original=self.git_data
        self.git.side_effect=lambda repo,*a:b'x'*len(self.target_data) if a[0]=='cat-file' and a[-1].endswith(':AGENTS.md') else original(repo,*a)
        self.rejected()

    def test_upstream_link_blob_content_drift_rejected(self):
        original=self.git_data
        self.git.side_effect=lambda repo,*a:b'./AGENTS.md' if a[0]=='cat-file' and a[-1].endswith(':CLAUDE.md') else original(repo,*a)
        self.rejected()

    def test_upstream_duplicate_tree_entry_rejected(self):
        original=self.git_data
        self.git.side_effect=lambda repo,*a:original(repo,*a)*2 if a[0]=='ls-tree' else original(repo,*a)
        self.rejected()

    def test_readonly_git_argv_and_environment(self):
        with mock.patch.dict(os.environ,{'GIT_DIR':'untrusted'}), mock.patch.object(r.subprocess,'check_output',return_value=b'fixed') as call:
            self.assertEqual(r.git_read(self.root,'rev-parse','HEAD'),b'fixed')
        args,kwargs=call.call_args
        self.assertIn('--no-optional-locks',args[0]);self.assertIn('core.fsmonitor=false',args[0])
        self.assertEqual(kwargs['env']['GIT_NO_REPLACE_OBJECTS'],'1');self.assertEqual(kwargs['timeout'],15)
        self.assertNotIn('GIT_DIR',kwargs['env'])

    def test_copy_link_identity_drift_rejected(self):
        self.prepare();self.replace_link(self.new,'./AGENTS.md')
        with self.assertRaises(ValueError):self.verify()

    def test_copy_link_replaced_by_regular_rejected(self):
        self.prepare();(self.new/r.LINK).unlink();(self.new/r.LINK).write_bytes(self.target_data)
        with self.assertRaises(ValueError):self.verify()

    def test_copy_target_hash_drift_rejected(self):
        self.prepare();(self.new/r.TARGET).write_bytes(b'x'*len(self.target_data))
        with self.assertRaises(ValueError):self.verify()

    def test_copy_target_symlink_rejected(self):
        self.prepare();target=self.new/r.TARGET;target.unlink();target.symlink_to(self.old/r.TARGET)
        with self.assertRaises(ValueError):self.verify()

    def test_copy_unknown_link_rejected(self):
        self.prepare();(self.new/'unknown').symlink_to('sdkconfig')
        with self.assertRaises(ValueError):self.verify()

    def test_copy_target_hardlink_rejected(self):
        self.prepare();target=self.new/r.TARGET;target.unlink();target.hardlink_to(self.old/r.TARGET)
        with self.assertRaises(ValueError):self.verify()

    def test_receipt_link_proof_forgery_rejected(self):
        self.prepare();self.edit_receipt(lambda v:v['upstream_link_proof'].update(raw_target='./AGENTS.md'))
        with self.assertRaises(ValueError):self.verify()

    def test_receipt_link_inventory_forgery_rejected(self):
        self.prepare();self.edit_receipt(lambda v:v['destination_links'].clear())
        with self.assertRaises(ValueError):self.verify()

    def test_receipt_parent_pins_forgery_rejected(self):
        self.prepare();self.edit_receipt(lambda v:v['comparison_view']['pins'].clear())
        with self.assertRaises(ValueError):self.verify()

    def test_receipt_claim_accepted_rejected(self):
        self.prepare();self.edit_receipt(lambda v:v.update(strict_graph_accepted=True))
        with self.assertRaises(ValueError):self.verify()

    def test_postconfigure_lock_change_rejected(self):
        self.prepare();(self.new/'dependencies.lock').write_text('new solver output')
        with self.assertRaises(ValueError):self.verify()

    def test_postconfigure_build_tree_rejected(self):
        self.prepare();(self.new/'build').mkdir()
        with self.assertRaises(ValueError):self.verify()

    def test_existing_destination_not_overwritten(self):
        self.new.parent.mkdir();self.rejected_existing()

    def rejected_existing(self):
        with self.assertRaises(ValueError):self.prepare()
        self.assertFalse(self.new.exists())

    def test_copy_does_not_publish_after_link_mutation(self):
        original=r.shutil.copytree
        def changed(*a,**kw):
            result=original(*a,**kw)
            if Path(a[1])==self.new:self.replace_link(self.new,'./AGENTS.md')
            return result
        with mock.patch.object(r.shutil,'copytree',side_effect=changed):
            with self.assertRaises(ValueError):self.prepare()
        self.assertFalse(self.receipt().exists())

    def test_copy_does_not_publish_after_origin_mutation(self):
        original=r.shutil.copytree
        def changed(*a,**kw):
            result=original(*a,**kw)
            if Path(a[1])==self.new:(self.old/'components/other/file.c').write_text('drift')
            return result
        with mock.patch.object(r.shutil,'copytree',side_effect=changed):
            with self.assertRaises(ValueError):self.prepare()
        self.assertFalse(self.receipt().exists())

