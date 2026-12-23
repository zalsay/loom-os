"""Pure argv checks: no SDK compile, overlay generation, or device I/O."""
from pathlib import Path
import copy,shlex,sys,tempfile,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import display_receipts_compile as candidate

class CompileContext(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='loom-context348-');self.addCleanup(self.temp.cleanup)
        self.source='display_service.c'
        self.old=candidate.UPSTREAM/candidate.COMP/'src'/self.source
        self.output=Path(self.temp.name)/(self.source+'.riscv.o')
        self.argv=[str(candidate.COMPILER),'-I/sdk/include','@'+str(candidate.CFLAGS),'-Wall','-o','old.obj','-c',str(self.old)]
        self.entry=dict(directory=str(candidate.UPSTREAM/'build'),file=str(self.old),command=shlex.join(self.argv))
    def run_context(self):return candidate.compile_argv(self.entry,self.source,self.output)
    def test_include_order(self):
        self.assertEqual(self.run_context()[1:4],['-I'+str(candidate.DEST/candidate.COMP/'include'),
            '-I'+str(candidate.DEST/candidate.COMP/'src'),'-I'+str(candidate.UPSTREAM/candidate.COMP/'src')])
    def test_relocate_input_output(self):
        command=self.run_context()
        self.assertEqual(command[command.index('-c')+1],str(candidate.DEST/candidate.COMP/'src'/self.source))
        self.assertEqual(command[command.index('-o')+1],str(self.output))
        self.assertIn('-I/sdk/include',command)
    def test_original_entry_unchanged(self):
        before=copy.deepcopy(self.entry);self.run_context();self.assertEqual(self.entry,before)
    def test_reject_wrong_directory(self):
        self.entry['directory']=self.temp.name
        with self.assertRaises(AssertionError):self.run_context()
    def test_reject_wrong_source(self):
        self.entry['file']=str(self.old.with_name('other.c'))
        with self.assertRaises(AssertionError):self.run_context()
    def test_reject_duplicate_compile(self):
        self.entry['command']=shlex.join(self.argv+['-c',str(self.old)])
        with self.assertRaises(AssertionError):self.run_context()
    def test_reject_dependency_flags(self):
        for flag in ('-MD','-MMD','-MFold.d','-MJ','-MTtarget'):
            with self.subTest(flag=flag):
                self.entry['command']=shlex.join(self.argv+[flag])
                with self.assertRaises(AssertionError):self.run_context()
    def test_reject_side_outputs(self):
        for flag in ('-save-temps=obj','-fstack-usage','-fdump-tree-all','--coverage'):
            with self.subTest(flag=flag):
                self.entry['command']=shlex.join(self.argv+[flag])
                with self.assertRaises(AssertionError):self.run_context()
    def test_reject_shim(self):
        self.entry['command']=shlex.join(self.argv+['-I/private/shim'])
        with self.assertRaises(AssertionError):self.run_context()
    def test_reject_unknown_response(self):
        self.entry['command']=shlex.join(self.argv+['@/private/unknown'])
        with self.assertRaises(AssertionError):self.run_context()
    def test_reject_protected_output(self):
        self.output=candidate.UPSTREAM/'build'/(self.source+'.riscv.o')
        with self.assertRaises(AssertionError):self.run_context()
    def test_reject_existing_output(self):
        self.output.touch()
        with self.assertRaises(AssertionError):self.run_context()

if __name__=='__main__':unittest.main()
