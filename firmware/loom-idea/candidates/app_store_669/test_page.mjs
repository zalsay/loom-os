import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import assert from 'node:assert/strict';

const page=readFileSync(new URL('../../../.build-cache/loom669/config.html', import.meta.url),'utf8');
const scripts=Array.from(page.matchAll(/<script>([\s\S]*?)<\/script>/g),m=>m[1]);
assert.equal(scripts.length,2);
assert.match(page,/href="#store"/);
assert.match(page,/href="#upload"/);
const handlers={}, elements={}, requests=[];
for (const id of ['send-app','store-form']) {
  const button={};
  elements[id]={querySelector:()=>button,reset(){},addEventListener:(event,fn)=>{handlers[id]=fn}};
}
elements['app-file']={files:[{size:6000,name:'test.json'}]};
for (const id of ['app-result','store-url','store-result']) elements[id]={};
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
for (const url of ['file:///bad','http://abc/','https://a/test?q=x','https://user:pass@localhost/demo','https://a/app#frag']) {
  elements['store-url'].value=url;
  await submit('store-form');
}
assert.equal(requests.length,0);
const link='https://example.org/store';
elements['store-url'].value=link+'/';
for(response of ['busy','ready','']) {
  await submit('store-form');
  const [path,opts]=requests.at(-1);
  assert.equal(path,'/loom/store');
  assert.equal(opts.body,link);
  assert.equal(opts.headers['Content-Type'],'text/uri-list');
  assert.equal(opts.method,'POST');
  assert.equal(opts.credentials,'omit');
  assert.equal(opts.redirect,'error');
  if(response) assert.equal(elements['store-result'].textContent,response);
  else assert.match(elements['store-result'].textContent,/connection/);
}
response='ready';
await submit('send-app');
assert.equal(requests.at(-1)[0],'/loom/upload');
assert.equal(requests.at(-1)[1].body,elements['app-file'].files[0]);
console.log('PASS embedded web forms: store address, errors, busy, file upload stays separate');
