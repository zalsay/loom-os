"""Offline official-parser/solver contracts; no source/build/device changes."""
import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml
from idf_component_manager.version_solver.version_solver import VersionSolver
from idf_component_tools.manager import ManifestManager
from idf_component_tools.utils import ProjectRequirements

from tools import mosaico_dependency_contract as contract
from tools import mosaico_local_dependencies_v6 as frozen
from tools.mosaico_local_dependencies import inventory


class ContractTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        network = patch('socket.socket.connect', side_effect=AssertionError('network forbidden'))
        network.start();self.addCleanup(network.stop)
        env = patch.dict(os.environ, IDF_TARGET='esp32s31')
        env.start();self.addCleanup(env.stop)
        self.name = 'espressif/fixture_component'
        self.raw_dep = dict(name='fixture_dep', namespace='espressif', source='service',
            registry_url='https://components.espressif.com', spec='^1.2', is_public=False, require=True,
            rules=[], matches=[{'if': 'target == esp32s31'}])
        self.lock = {'dependencies': {self.name: dict(version='1.2.3', component_hash='a'*64, source={'type':'service'})}}
        self.payload = dict(namespace='espressif', name='fixture_component', versions=[dict(
            version='1.2.3', component_hash='a'*64, dependencies=[self.raw_dep])])
        self.original = dict(version='1.2.3', dependencies={'espressif/fixture_dep':dict(
            version='^1.2', require='public', matches=[{'if':'target == esp32s31'}])})

    def snapshot(self, payload=None):
        folder=self.root/'snapshot';folder.mkdir(exist_ok=True)
        (folder/'followed').mkdir(exist_ok=True)
        body=folder/'followed/espressif__fixture_component.body'
        body.write_text(json.dumps(payload or self.payload))
        self.response=dict(component=self.name,version='1.2.3',http_status=200,
            url='https://components-file.espressif.com.cn/components/'+self.name+'.json',
            file='followed/espressif__fixture_component.body',bytes=body.stat().st_size,sha256=contract.sha(body))
        self.index=folder/'FOLLOWED.RESPONSES.json'
        return self.write_index([self.response])

    def write_index(self, rows):
        self.index.write_text(json.dumps(rows))
        return contract.sha(self.index)

    def load(self, payload=None):
        digest=self.snapshot(payload)
        return contract.load_metadata(self.index,digest,self.lock)[self.name]

    def component(self, name, manifest=None):
        path=self.root/name;path.mkdir(parents=True)
        (path/'CMakeLists.txt').write_text('idf_component_register()\n')
        if manifest is not None:(path/'idf_component.yml').write_text(yaml.safe_dump(manifest))
        return path

    def target(self, path=None, provenance=None):
        path=path or self.component('frozen',{'version':'1.2.0'})
        provenance=provenance or dict(version='1.2.0',component_hash='b'*64,source={'type':'service'})
        return contract.verified_target('espressif/fixture_dep',path,self.root,inventory(path),provenance)

    def test_hash_bound_snapshot(self):
        result=self.load()
        self.assertEqual(result['dependencies']['espressif/fixture_dep']['require'],'private')
        self.assertEqual(result['component_hash'],'a'*64)

    def test_index_drift(self):
        digest=self.snapshot();self.index.write_text('[]')
        with self.assertRaisesRegex(ValueError,'index drift'):contract.load_metadata(self.index,digest,self.lock)

    def test_body_hash_drift(self):
        digest=self.snapshot();p=self.index.parent/self.response['file']
        p.write_text(p.read_text().replace('^1.2','^1.3'))
        with self.assertRaisesRegex(ValueError,'hash drift'):contract.load_metadata(self.index,digest,self.lock)

    def test_body_size_drift(self):
        digest=self.snapshot();(self.index.parent/self.response['file']).write_text('{}')
        with self.assertRaisesRegex(ValueError,'size drift'):contract.load_metadata(self.index,digest,self.lock)

    def test_duplicate_component(self):
        self.snapshot();digest=self.write_index([self.response,self.response])
        with self.assertRaisesRegex(ValueError,'duplicate'):contract.load_metadata(self.index,digest,self.lock)

    def test_duplicate_version(self):
        payload=copy.deepcopy(self.payload);payload['versions']*=2
        with self.assertRaisesRegex(ValueError,'version or'):self.load(payload)

    def test_version_mismatch(self):
        payload=copy.deepcopy(self.payload);payload['versions'][0]['version']='9.0.0'
        with self.assertRaisesRegex(ValueError,'version or'):self.load(payload)

    def test_component_hash_mismatch(self):
        payload=copy.deepcopy(self.payload);payload['versions'][0]['component_hash']='c'*64
        with self.assertRaisesRegex(ValueError,'version or'):self.load(payload)

    def test_namespace_mismatch(self):
        payload=copy.deepcopy(self.payload);payload['namespace']='another'
        with self.assertRaisesRegex(ValueError,'identity mismatch'):self.load(payload)

    def test_local_lock_cannot_gain_registry_authority(self):
        self.lock['dependencies'][self.name]['source']['type']='local'
        with self.assertRaisesRegex(ValueError,'original service lock'):self.load()

    def test_redirect_or_failed_http_not_accepted(self):
        self.snapshot();self.response['http_status']=302
        digest=self.write_index([self.response])
        with self.assertRaisesRegex(ValueError,'terminal metadata'):contract.load_metadata(self.index,digest,self.lock)

    def test_body_path_escape(self):
        self.snapshot();self.response['file']='../outside.body';digest=self.write_index([self.response])
        with self.assertRaisesRegex(ValueError,'terminal metadata'):contract.load_metadata(self.index,digest,self.lock)

    def test_exact_url_required(self):
        self.snapshot();self.response['url']='https://evil.espressif.com.cn/a';digest=self.write_index([self.response])
        with self.assertRaisesRegex(ValueError,'endpoint'):contract.load_metadata(self.index,digest,self.lock)

    def test_duplicate_dependency(self):
        payload=copy.deepcopy(self.payload);payload['versions'][0]['dependencies']*=2
        with self.assertRaisesRegex(ValueError,'duplicate'):self.load(payload)

    def test_foreign_registry(self):
        payload=copy.deepcopy(self.payload);payload['versions'][0]['dependencies'][0]['registry_url']='https://evil.test'
        with self.assertRaisesRegex(ValueError,'registry'):self.load(payload)

    def test_visibility_only_and_input_immutable(self):
        before=copy.deepcopy(self.original);bound=contract.bind_api_manifest(self.original,self.load())
        self.assertEqual(self.original,before)
        bound['dependencies']['espressif/fixture_dep']['require']='public'
        self.assertEqual(bound,before)

    def test_official_parser_preserves_condition_constraint_private(self):
        bound=contract.bind_api_manifest(self.original,self.load())
        folder=self.component('consumer',bound)
        req=ManifestManager(folder,'consumer').load().raw_requirements[0]
        self.assertEqual(req.require,'private');self.assertEqual(req.version,'^1.2')
        self.assertEqual(req.matches[0].if_clause,'target == esp32s31')

    def test_conditional_version_preserved(self):
        self.raw_dep['rules']=[{'if':'target == esp32s31','version':'~1.3'}]
        self.original['dependencies']['espressif/fixture_dep']['rules']=copy.deepcopy(self.raw_dep['rules'])
        bound=contract.bind_api_manifest(self.original,self.load())
        self.assertEqual(bound['dependencies']['espressif/fixture_dep']['rules'],self.raw_dep['rules'])

    def test_changed_condition_rejected(self):
        original=copy.deepcopy(self.original);original['dependencies']['espressif/fixture_dep']['matches']=[]
        with self.assertRaisesRegex(ValueError,'condition differs'):contract.bind_api_manifest(original,self.load())

    def test_changed_constraint_rejected(self):
        self.original['dependencies']['espressif/fixture_dep']['version']='*'
        with self.assertRaisesRegex(ValueError,'constraint or'):contract.bind_api_manifest(self.original,self.load())

    def test_missing_edge_rejected(self):
        self.original['dependencies']={}
        with self.assertRaisesRegex(ValueError,'inventory differs'):contract.bind_api_manifest(self.original,self.load())

    def test_no_visibility_is_not_private(self):
        self.raw_dep['require']=False
        bound=contract.bind_api_manifest(self.original,self.load())
        self.assertEqual(bound['dependencies']['espressif/fixture_dep']['require'],'no')

    def test_public_remains_public(self):
        self.raw_dep['is_public']=True
        bound=contract.bind_api_manifest(self.original,self.load())
        self.assertEqual(bound,self.original)

    def test_original_git_source_cannot_be_rebound(self):
        self.original['dependencies']['espressif/fixture_dep']['git']='https://example.invalid/source'
        with self.assertRaisesRegex(ValueError,'local/git'):contract.bind_api_manifest(self.original,self.load())

    def test_special_idf_no_namespace(self):
        self.payload['versions'][0]['dependencies']=[dict(source='idf',name=None,namespace=None,
            spec='>=5.0',is_public=False,require=True,rules=[],matches=[])]
        original={'dependencies':{'idf':{'version':'>=5.0','require':'public'}}}
        bound=contract.bind_api_manifest(original,self.load())
        self.assertEqual(bound,{'dependencies':{'idf':{'version':'>=5.0','require':'private'}}})
        self.assertEqual(contract.canonical('idf'),'idf')
        with self.assertRaises(ValueError):contract.canonical('espressif/idf')

    def test_same_target_alias_identity(self):
        target=self.target();groups=contract.review_alias_groups({'fixture_dep':target,'espressif/fixture_dep':copy.deepcopy(target)})
        self.assertEqual(len(groups),1);self.assertEqual(len(groups['espressif/fixture_dep']['aliases']),2)

    def test_same_content_different_path_rejected(self):
        a=self.target();other=self.component('other',{'version':'1.2.0'});b=self.target(other)
        with self.assertRaisesRegex(ValueError,'conflict'):contract.review_alias_groups({'fixture_dep':a,'espressif/fixture_dep':b})

    def test_alias_provenance_conflict(self):
        a=self.target();b=copy.deepcopy(a);b['provenance']['component_hash']='c'*64
        with self.assertRaisesRegex(ValueError,'conflict'):contract.review_alias_groups({'fixture_dep':a,'espressif/fixture_dep':b})

    def test_target_content_drift(self):
        target=self.target();(Path(target['path'])/'CMakeLists.txt').write_text('changed\n')
        with self.assertRaisesRegex(ValueError,'proof drift'):contract.qualify_frozen_names({'dependencies':{'fixture_dep':'*'}},{target['name']:target})

    def test_symlink_target_rejected(self):
        target=self.target();link=self.root/'link';link.symlink_to(target['path'],target_is_directory=True)
        with self.assertRaises(ValueError):contract.verified_target(target['name'],link,self.root,target['files'],target['provenance'])

    def test_target_escape_rejected(self):
        target=self.target()
        with self.assertRaisesRegex(ValueError,'escapes'):contract.verified_target(target['name'],target['path'],self.root/'unrelated',target['files'],target['provenance'])

    def test_duplicate_qualified_declaration_not_merged(self):
        target=self.target()
        with self.assertRaisesRegex(ValueError,'duplicate qualified'):contract.qualify_frozen_names(
            {'dependencies':{'fixture_dep':'*','espressif/fixture_dep':{'version':'*','require':'private'}}},{target['name']:target})

    def test_only_verified_target_qualified_idf_untouched(self):
        target=self.target();before={'dependencies':{'fixture_dep':'^1.2','other':'*','idf':'>=5.0'}}
        after=contract.qualify_frozen_names(before,{target['name']:target})
        self.assertEqual(after,{'dependencies':{'espressif/fixture_dep':'^1.2','other':'*','idf':'>=5.0'}})

    def test_original_parser_solver_single_frozen_identity(self):
        target=self.target();targets={target['name']:target};roots=[]
        for folder,key in (('consumer_a','fixture_dep'),('consumer_b','espressif/fixture_dep')):
            original={'dependencies':{key:{'version':'^1.2','require':'private','rules':[{'if':'target == esp32s31'}]}}}
            qualified=contract.qualify_frozen_names(original,targets)
            directory=self.root/folder
            redirected=frozen.redirect_manifest(qualified,directory,{target['name']:Path(target['path'])})
            directory=self.component(folder,redirected)
            roots.append(ManifestManager(directory,folder).load())
        solved=VersionSolver(ProjectRequirements(roots)).solve().solved_components
        self.assertIn('espressif/fixture_dep',solved);self.assertNotIn('fixture_dep',solved)
        self.assertTrue(solved['espressif/fixture_dep'].source.resolved_path.samefile(target['path']))

    def test_frozen_strict_gate_still_rejects_aliases(self):
        graph={'target':'esp32s31','direct_dependencies':[],'dependencies':{'fixture_dep':{},'espressif/fixture_dep':{}}}
        with self.assertRaisesRegex(ValueError,'alias collision'):frozen.graph_differences(graph,graph)
