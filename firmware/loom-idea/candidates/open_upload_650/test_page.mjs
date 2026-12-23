// Run the embedded page script offline with a file input and fake HTTP transport.
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import assert from 'node:assert/strict';

const page=readFileSync(new URL('../../../.build-cache/loom650/config.html', import.meta.url),'utf8');
assert.match(page,/href="#upload"/);
assert.doesNotMatch(page,/app-code|X-Loom-Code/i);
const script=page.match(/<script>([\s\S]+?)<\/script>/)[1];
let submit, calls=0, resets=0, status=403;
const button={}, result={}, input={files:[]};
const elements={'app-result':result, 'app-file':input, 'send-app':{
    querySelector:()=>button,
    addEventListener:(event,fn)=>{assert.equal(event,'submit');submit=fn},
    reset:()=>resets++
}};
runInNewContext(script,{
    document:{getElementById:id=>elements[id]},
    fetch:async (path,o)=>{
        calls++;
        assert.equal(path,'/loom/upload');
        assert.equal(o.method,'POST');
        assert.equal(o.body,input.files[0]);
        assert.deepEqual(Object.keys(o.headers),['Content-Type']);
        assert.equal(o.headers['Content-Type'],'application/json');
        assert.equal(button.disabled,true);
        if (!status) throw Error('offline');
        return {ok:status===200,text:async()=>String(status)};
    }
});
async function send(size,name='counter.json'){
    input.files=[{size,name}];
    await submit({preventDefault(){}});
}
await send(0);
await send(19,'agent.lna');
await send(65537);
assert.equal(calls,0);
for (status of [403,409,422,503,0,200]){
    await send(65536);
    assert.equal(button.disabled,false);
    assert.equal(resets,status===200?1:0);
    if (status) assert.equal(result.textContent,String(status));
    else assert.match(result.textContent,/Connection lost/);
}
assert.equal(calls,6);
console.log('PASS embedded Upload App form: local file checks, POST without code, error recovery, clear on success');
