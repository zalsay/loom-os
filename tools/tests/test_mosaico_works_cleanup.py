import copy
import io
import json
import unittest
from urllib.parse import unquote
from tools import mosaico_works_cleanup as m

def wire(value): return json.dumps(value).encode()
def fixtures():
    old = {app: {'launcher.json': wire({'id':app,'entry':script}), script:b'-- known public diagnostic\n'}
           for app,script in m.TARGETS.items()}
    new = {'launcher.json':wire({'id':m.NEW,'entry':'scripts/preflight.lua'}),
           'scripts/preflight.lua':b'-- new preflight\n'}
    return old,new

class Fake:
    def __init__(self):
        self.old,self.new=fixtures(); self.tree={}; self.calls=[]
        for app,files in dict(self.old,**{m.NEW:self.new}).items():
            root='/apps/'+app
            self.tree[root]=None; self.tree[root+'/scripts']=None
            for name,body in files.items(): self.tree[root+'/'+name]=body
        for app in ('dino','flappy_bird','album'): self.tree['/apps/'+app]=None
    def request(self,method,path):
        self.calls.append((method,path))
        if path=='/api/status': return 200,wire({'wifi_connected':True,'storage_base_path':'/nand'})
        if path.startswith('/files'): return 200,self.tree[path[6:]]
        root=unquote(path.split('=',1)[1])
        if method=='DELETE':
            if self.tree[root] is None and any(k.startswith(root+'/') for k in self.tree):
                return 409,b'{}'
            del self.tree[root]; return 200,b'{"ok":true}'
        entries=[]
        for key,body in self.tree.items():
            if key.startswith(root+'/') and '/' not in key[len(root)+1:]:
                entries.append({'name':key.split('/')[-1],'path':key,'is_dir':body is None,
                                'size':0 if body is None else len(body)})
        return 200,wire({'path':root,'entries':entries})
    def deletes(self): return [c for c in self.calls if c[0]=='DELETE']

class CleanupTests(unittest.TestCase):
    def test_launcher_only_handles_changed_script_without_reading_or_deleting_it(self):
        f=Fake(); app=next(iter(f.old)); root='/apps/'+app
        f.tree[root+'/'+m.TARGETS[app]]=b'newly changed code, must preserve'
        f.tree[root+'/result.json']=b'private report'; saved=[]
        result=m.remove_launchers(f,f.old,f.new,'/nand/inbox/source.lua',lambda value:saved.append(value))
        self.assertEqual(result['scope'],'launcher_only'); self.assertEqual(len(f.calls),43)
        self.assertEqual(len(f.deletes()),6); self.assertEqual(len(saved[0]),6)
        self.assertEqual(f.tree[root+'/'+m.TARGETS[app]],b'newly changed code, must preserve')
        self.assertIn(root+'/result.json',f.tree)
        self.assertFalse(any(method=='GET' and '/files/apps/loom_' in path and
                             not path.endswith('launcher.json') and m.NEW not in path for method,path in f.calls))
        self.assertTrue(all(path.endswith('launcher.json') for method,path in f.deletes()))

    def test_launcher_only_archive_and_each_delete_failure_stop(self):
        f=Fake()
        def broken(_): raise OSError('backup unavailable')
        with self.assertRaises(OSError): m.remove_launchers(f,f.old,f.new,'/nand/inbox/source.lua',broken)
        self.assertFalse(f.deletes())
        for index in range(6):
            f=Fake(); request=f.request; count=0
            def fail(method,path):
                nonlocal count
                if method=='DELETE':
                    count+=1
                    if count==index+1: f.calls.append((method,path)); return 500,b'{}'
                return request(method,path)
            f.request=fail
            with self.assertRaises(m.Stop): m.remove_launchers(f,f.old,f.new,'/nand/inbox/source.lua',lambda _:None)
            self.assertEqual(len(f.deletes()),index+1)

    def test_launcher_only_transport_refuses_all_old_script_and_directory_routes(self):
        calls=[]; http=m.LauncherHTTP(lambda:None,lambda _:None,lambda *a,**kw:calls.append(a))
        for app,script in m.TARGETS.items():
            for method,path in [('GET','/files/apps/'+app+'/'+script),
                                ('DELETE',m.delete_route('/apps/'+app+'/'+script)),
                                ('DELETE',m.delete_route('/apps/'+app)),
                                ('GET','/files/apps/'+app+'/result.json')]:
                with self.assertRaises(m.Stop): http.request(method,path)
        self.assertFalse(calls)

    def test_success_backups_all_before_delete_preserves_factory_and_new(self):
        f=Fake(); saved=[]
        def archive(value):
            self.assertFalse(f.deletes()); self.assertEqual(value,f.old); saved.append(copy.deepcopy(value))
        result=m.perform(f,f.old,f.new,'/nand/inbox/original.lua',archive)
        self.assertEqual(result['removed_count'],6); self.assertEqual(len(f.deletes()),24)
        self.assertEqual(len(f.calls),85); self.assertEqual(len(saved),1)
        self.assertIn('/apps/dino',f.tree); self.assertIn('/apps/'+m.NEW,f.tree)
        self.assertFalse(any('recursive' in path for method,path in f.calls))

    def test_source_inside_each_target_stops_before_requests(self):
        for app,script in m.TARGETS.items():
            for suffix in ('','/'+script):
                f=Fake()
                with self.assertRaises(m.Stop): m.perform(f,f.old,f.new,'/nand/apps/'+app+suffix,lambda _:None)
                self.assertFalse(f.calls)

    def test_bad_target_or_file_set_or_launcher_refused(self):
        for variation in ('extra','missing','file','id','entry'):
            f=Fake(); old=copy.deepcopy(f.old); app=next(iter(old))
            if variation=='extra': old['dino']=old[app]
            if variation=='missing': old.pop(app)
            if variation=='file': old[app]['extra.lua']=b'bad'
            if variation=='id': old[app]['launcher.json']=wire({'id':'dino','entry':m.TARGETS[app]})
            if variation=='entry': old[app]['launcher.json']=wire({'id':app,'entry':'main.lua'})
            with self.assertRaises(m.Stop): m.perform(f,old,f.new,'/nand/inbox/source.lua',lambda _:None)
            self.assertFalse(f.calls)

    def test_remote_changes_stop_before_any_delete(self):
        for variation in ('bytes','missing_app','new_bytes'):
            f=Fake(); app=next(iter(f.old)); path='/apps/'+app
            if variation=='extra_file': f.tree[path+'/extra.lua']=b'unknown'
            if variation=='extra_directory': f.tree[path+'/unknown']=None
            if variation=='bytes': f.tree[path+'/launcher.json']=b'changed'
            if variation=='missing_app': del f.tree[path]
            if variation=='new_bytes': f.tree['/apps/'+m.NEW+'/scripts/preflight.lua']=b'changed'
            with self.assertRaises(m.Stop): m.perform(f,f.old,f.new,'/nand/inbox/source.lua',lambda _:None)
            self.assertFalse(f.deletes())

    def test_auxiliary_reports_and_unknown_content_preserved_without_reading(self):
        f=Fake(); apps=list(f.old); root='/apps/'+apps[0]; second='/apps/'+apps[1]
        extras={root+'/result.json':b'private report do not read',root+'/started.json':b'original',
                second+'/unknown':None,second+'/scripts/extra.lua':b'unknown do not delete'}
        f.tree.update(extras)
        result=m.perform(f,f.old,f.new,'/nand/inbox/source.lua',lambda _:None)
        self.assertEqual(result['removed_count'],6)
        self.assertEqual(result['auxiliary_directories_retained'],apps[:2])
        self.assertEqual(len(f.deletes()),21)
        for path,body in extras.items():
            self.assertEqual(f.tree[path],body)
            self.assertNotIn(('GET','/files'+path),f.calls)
            self.assertNotIn(('DELETE',m.delete_route(path)),f.calls)

    def test_auxiliary_change_after_archive_stops_without_delete(self):
        f=Fake(); root='/apps/'+next(iter(f.old)); f.tree[root+'/result.json']=b'old'
        def archive(_): f.tree[root+'/result.json']=b'changed length'
        with self.assertRaises(m.Stop): m.perform(f,f.old,f.new,'/nand/inbox/source.lua',archive)
        self.assertFalse(f.deletes())

    def test_archive_failure_means_zero_delete(self):
        f=Fake()
        def broken(_): raise OSError('simulated write failure')
        with self.assertRaises(OSError): m.perform(f,f.old,f.new,'/nand/inbox/source.lua',broken)
        self.assertFalse(f.deletes())

    def test_every_delete_failure_stops_without_retry(self):
        for index in range(24):
            f=Fake(); request=f.request; count=0
            def fail(method,path):
                nonlocal count
                if method=='DELETE':
                    count+=1
                    if count==index+1:
                        f.calls.append((method,path)); return 500,b'{}'
                return request(method,path)
            f.request=fail
            with self.assertRaises(m.Stop): m.perform(f,f.old,f.new,'/nand/inbox/source.lua',lambda _:None)
            self.assertEqual(len(f.deletes()),index+1)

    def test_mutation_after_archive_stops_before_delete(self):
        f=Fake(); app=next(iter(f.old))
        def archive(_): f.tree['/apps/'+app+'/launcher.json']=b'changed'
        with self.assertRaises(m.Stop): m.perform(f,f.old,f.new,'/nand/inbox/source.lua',archive)
        self.assertFalse(f.deletes())

    def test_forbidden_routes_and_gate_failure_make_zero_connections(self):
        calls=[]
        http=m.HTTP(lambda:None,lambda _:None,lambda *a,**kw:calls.append(a))
        for method,path in [('POST','/api/restart'),('DELETE',m.list_route('/apps')),
                            ('DELETE',m.list_route('/apps/dino')),
                            ('GET','/files/inbox/private.binding.json'),
                            ('DELETE',m.delete_route('/apps/'+m.NEW)),
                            ('DELETE',m.delete_route('/apps/'+next(iter(m.TARGETS)))+'&recursive=true')]:
            with self.assertRaises(m.Stop): http.request(method,path)
        self.assertFalse(calls)
        def fail(): raise m.Stop('gate_failed')
        http.guard=fail
        with self.assertRaises(m.Stop): http.request('GET','/api/status')
        self.assertFalse(calls)

    def test_journal_failure_prevents_network(self):
        calls=[]
        def broken(_): raise OSError('journal fail')
        http=m.HTTP(lambda:None,broken,lambda *a,**kw:calls.append(a))
        with self.assertRaises(OSError): http.request('DELETE',next(iter(http.deletes)))
        self.assertFalse(calls)

    def test_wire_redirect_auth_oversize_incomplete_no_retry(self):
        for status,body,length in [(302,b'',0),(401,b'',0),(403,b'',0),
                                   (200,b'{}',m.MAX_BODY+1),(200,b'{}',20)]:
            count=[]
            class Response:
                def __init__(self): self.status=status; self.stream=io.BytesIO(body); self.length=length
                def getheader(self,key): return str(length) if key=='Content-Length' else None
                def read1(self,size):
                    value=self.stream.read(size); self.length-=len(value); return value
            class Connection:
                def __init__(self,*a,**kw): count.append(1)
                def request(self,*a,**kw): pass
                def getresponse(self): return Response()
                def close(self): pass
            http=m.HTTP(lambda:None,lambda _:None,Connection)
            with self.assertRaises(m.Stop): http.request('GET','/api/status')
            self.assertEqual(len(count),1)

if __name__=='__main__': unittest.main()
