"""Default visibility is semantic private, not a new graph change."""
import unittest
from idf_component_tools.manifest import ComponentRequirement
from tools import mosaico_dependency_contract as contract


class DefaultVisibilityTests(unittest.TestCase):
    def test_default_private_becomes_explicit_without_semantic_change(self):
        metadata={'dependencies':{'espressif/fixture':dict(name='espressif/fixture',version='*',rules=[],matches=[],require='private')}}
        before={'dependencies':{'espressif/fixture':'*'}}
        after=contract.bind_api_manifest(before,metadata)
        a=ComponentRequirement(name='espressif/fixture',version='*')
        b=ComponentRequirement(name='espressif/fixture',**after['dependencies']['espressif/fixture'])
        self.assertIsNone(a.require);self.assertEqual(b.require,'private')
        self.assertEqual((a.is_public,a.is_required),(b.is_public,b.is_required))

    def test_public_alias_is_semantically_public(self):
        req=ComponentRequirement(name='espressif/fixture',public=True)
        self.assertIsNone(req.require);self.assertTrue(req.is_public);self.assertTrue(req.is_required)

    def test_false_public_alias_is_private_not_disabled(self):
        req=ComponentRequirement(name='espressif/fixture',public=False)
        self.assertFalse(req.is_public);self.assertTrue(req.is_required)

    def test_no_and_false_both_disabled(self):
        for value in ('no',False):
            req=ComponentRequirement(name='espressif/fixture',require=value)
            self.assertFalse(req.is_public);self.assertFalse(req.is_required)

    def test_special_idf_default_stays_special_and_private(self):
        req=ComponentRequirement(name='idf',version='>=5.0')
        self.assertEqual(req.name,'idf');self.assertFalse(req.is_public);self.assertTrue(req.is_required)
