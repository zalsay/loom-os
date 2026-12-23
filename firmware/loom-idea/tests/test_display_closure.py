"""Filesystem/graph failure tests, not LVGL or physical display tests."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('display_closure', Path(__file__).parents[1]/'tools/display_closure.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

def node(directory, sources=(), **edges):
    return dict(dir=str(directory), sources=list(sources), **{k:list(edges.get(k, ())) for k in m.EDGES})

class DisplayClosureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.comp = self.root/'component'; self.comp.mkdir()
        (self.comp/'a.c').write_text('/* trusted fixture */\n')
        (self.comp/'CMakeLists.txt').write_text('fixture, never executed\n')
        self.sdk = self.root/'sdk'; self.sdk.mkdir()
        self.graph_path = self.root/'graph.json'
        self.missing = self.root/'generated.c'
        self.graph = dict(build_component_info={'display':node(self.comp, [str(self.comp/'a.c'),str(self.missing)])},
            common_component_reqs=[], idf_path=str(self.sdk))
        self.pins = dict(schema=1,provenance='fixture',roots=['display'],graph='graph.json',sdk='sdk',
            nodes={'display':dict(path='component',sdk=False,version='fixture',tree=m.tree_summary(m.inspect_tree(self.comp)))},
            context={},missing_sources=[dict(component='display',path='generated.c')])
        self.bind_graph()

    def bind_graph(self):
        self.graph_path.write_text(json.dumps(self.graph))
        self.pins['context']['graph.json'] = m.regular(self.graph_path)

    def inspect(self): return m._inspect(self.root, self.pins)

    def test_01_cycles_private_managed_edges(self):
        g={'a':node('a',reqs=['b']), 'b':node('b',priv_reqs=['a'],managed_priv_reqs=['c']),
           'c':node('c',managed_reqs=['a'])}
        self.assertEqual(m.closure(g,['a']),['a','b','c'])

    def test_02_implicit_common_requirements(self):
        self.assertEqual(m.closure({'a':node('a'),'sdk':node('sdk')},['a'],['sdk','sdk']),['a','sdk'])

    def test_03_unresolved_dependency_rejected(self):
        with self.assertRaises(ValueError): m.closure({'a':node('a',priv_reqs=['missing'])},['a'])

    def test_04_malformed_component_rejected(self):
        for n in ('../x','.','a/b','a\\b'):
            with self.subTest(n=n),self.assertRaises(ValueError):m.closure({n:node('x')},[n])

    def test_05_invalid_edge_shape_rejected(self):
        for v in (None,'other',[42]):
            g={'a':node('a')};g['a']['priv_reqs']=v
            with self.subTest(v=v),self.assertRaises(ValueError):m.closure(g,['a'])

    def test_06_missing_sources_are_not_readiness(self):
        r=self.inspect()
        self.assertEqual(r['missing_sources'],self.pins['missing_sources'])
        for flag in ('configured_sources_complete','idea_graph_resolved','relocatable','compiled','linked',
                     'owner_initialized','runtime_ready','deployment_ready'):self.assertFalse(r[flag])
        self.assertEqual(r['device_requests'],0)

    def test_07_new_missing_source_rejected(self):
        self.graph['build_component_info']['display']['sources'].append(str(self.root/'new.c'));self.bind_graph()
        with self.assertRaises(ValueError):self.inspect()

    def test_08_filled_missing_source_requires_review(self):
        self.missing.write_text('not silently accepted')
        with self.assertRaises(ValueError):self.inspect()

    def test_09_changed_component_rejected(self):
        (self.comp/'a.c').write_text('changed')
        with self.assertRaises(ValueError):self.inspect()

    def test_10_extra_component_file_rejected(self):
        (self.comp/'extra.h').write_text('extra')
        with self.assertRaises(ValueError):self.inspect()

    def test_11_missing_component_file_rejected(self):
        (self.comp/'a.c').unlink()
        with self.assertRaises(ValueError):self.inspect()

    def test_12_changed_graph_rejected(self):
        self.graph_path.write_text('{}')
        with self.assertRaises(ValueError):self.inspect()

    def test_13_existing_external_source_must_be_bound(self):
        external=self.root/'external.c';external.write_text('external')
        self.graph['build_component_info']['display']['sources'].append(str(external));self.bind_graph()
        with self.assertRaises(ValueError):self.inspect()
        self.pins['context']['external.c']=m.regular(external)
        self.assertEqual(self.inspect()['external_sources'],['external.c'])

    def test_14_source_path_escape_rejected(self):
        self.graph['build_component_info']['display']['sources'].append('/outside/root.c');self.bind_graph()
        with self.assertRaises(ValueError):self.inspect()

    def test_15_noncanonical_relative_paths_rejected(self):
        for n in ('','/etc/passwd','a/../b','./a','a//b','a\\b','.'):
            with self.subTest(n=n),self.assertRaises(ValueError):m.relative(n)

    def test_16_file_and_directory_links_rejected(self):
        target=self.root/'target';target.mkdir();(target/'b.c').write_text('x')
        for n,source in (('file-link',target/'b.c'),('dir-link',target)):
            link=self.comp/n;link.symlink_to(source)
            with self.assertRaises(ValueError):m.inspect_tree(self.comp)
            link.unlink()

    def test_17_special_file_rejected(self):
        os.mkfifo(self.comp/'fifo')
        with self.assertRaises(ValueError):m.inspect_tree(self.comp)

    def test_18_copy_readback_and_no_resume(self):
        expected=m.inspect_tree(self.comp);dest=self.root/'copy'
        m._copy_component(self.comp,dest,expected)
        self.assertEqual(m.inspect_tree(dest),expected)
        with self.assertRaises(FileExistsError):m._copy_component(self.comp,dest,expected)

    def test_19_changed_source_rejected_before_copy(self):
        expected=m.inspect_tree(self.comp);(self.comp/'a.c').write_text('changed');dest=self.root/'copy'
        with self.assertRaises(ValueError):m._copy_component(self.comp,dest,expected)
        self.assertFalse(dest.exists())

    def test_20_corrupted_copy_retained_not_accepted(self):
        dest=self.root/'copy'
        with patch.object(m.shutil,'copyfileobj',side_effect=lambda src,dst:dst.write(b'bad')):
            with self.assertRaises(ValueError):m._copy_component(self.comp,dest,m.inspect_tree(self.comp))
        self.assertTrue(dest.is_dir())
        self.assertTrue((self.comp/'a.c').is_file())

    def test_21_real_pin_digest(self):
        pins=m.load_pins()
        self.assertEqual(pins['schema'],1)
        self.assertEqual(set(pins['roots']),{'lua_module_lvgl','display_service','gen_bmgr_codes'})
        self.assertTrue(pins['missing_sources'])

    def test_22_stage_outside_deps_rejected_without_inspection(self):
        with patch.object(m,'inspect_inputs') as inspect:
            with self.assertRaises(FileExistsError):m.stage_inputs(self.root/'copy')
            inspect.assert_not_called()

    def test_23_existing_report_never_overwritten(self):
        report=self.root/'report.json';report.write_text('original')
        with patch.object(sys,'argv',['display_closure','--report',str(report)]):
            with self.assertRaises(FileExistsError):m.main()
        self.assertEqual(report.read_text(),'original')

    def test_24_failed_report_retained(self):
        report=self.root/'report.json'
        with patch.object(sys,'argv',['display_closure','--report',str(report)]),patch.object(m,'inspect_inputs',side_effect=ValueError('fixture fault')):
            with self.assertRaises(ValueError):m.main()
        self.assertEqual(json.loads(report.read_text())['status'],'failed')

    def test_25_changed_pin_catalog_rejected(self):
        pin=self.root/'pins.json';pin.write_text('{}')
        with patch.object(m,'PIN_FILE',pin):
            with self.assertRaises(ValueError):m.load_pins()

    def test_26_common_unresolved_is_not_ignored(self):
        with self.assertRaises(ValueError):m.closure({'a':node('a')},['a'],['unknown_common'])

if __name__=='__main__':unittest.main()
