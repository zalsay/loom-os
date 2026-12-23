import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import assert from 'node:assert/strict';

const page=readFileSync(new URL('../../../.build-cache/loom668/config.html', import.meta.url),'utf8');
const scripts=Array.from(page.matchAll(/<script>([\s\S]*?)<\/script>/g),m=>m[1]);
assert.equal(scripts.length,2);
assert.match(page,/href="#ota"/);
assert.match(page,/href="#upload"/);
const handlers={}, elements={}, requests=[];
for (const id of ['send-app','ota-form']) {
  const button={};
  elements[id]={querySelector:()=>button,reset(){},addEventListener:(event,fn)=>{handlers[id]=fn}};
}
elements['app-file']={files:[{size:6000,name:'test.json'}]};
for (const id of ['app-result','ota-url','ota-result']) elements[id]={};
let response='ready';
runInNewContext(scripts.join('\n'),{URL,document:{getElementById:id=>elements[id]},
  fetch:async (path,opts)=>{
    requests.push([path,opts]);
    if (!response) throw Error('lost');
    return {ok:response==='ready',text:async()=>response};
  }});
async function submit(id) {
  await handlers[id]({preventDefault(){},currentTarget:elements[id]});
  assert.equal(elements[id].querySelector().disabled,false);
}
for (const url of ['file:///bad','https://user:pass@localhost/demo','https://a/app#frag']) {
  elements['ota-url'].value=url;
  await submit('ota-form');
}
assert.equal(requests.length,0);
const link='https://example.org/app.json?build=8&v=1';
elements['ota-url'].value=link;
for(response of ['busy','ready','']) {
  await submit('ota-form');
  const [path,opts]=requests.at(-1);
  assert.equal(path,'/loom/ota');
  assert.equal(opts.body,link);
  assert.equal(opts.headers['Content-Type'],'text/uri-list');
  assert.equal(opts.method,'POST');
  assert.equal(opts.credentials,'omit');
  assert.equal(opts.redirect,'error');
  if(response) assert.equal(elements['ota-result'].textContent,response);
  else assert.match(elements['ota-result'].textContent,/connection/);
}
response='ready';
await submit('send-app');
assert.equal(requests.at(-1)[0],'/loom/upload');
assert.equal(requests.at(-1)[1].body,elements['app-file'].files[0]);
console.log('PASS embedded web forms: link only, errors, busy, file upload stays separate');
