const {test} = require('node:test');
const assert = require('node:assert/strict');
const {validReply, coordinates, inject} = require('../mosaico_sim_pointer_bridge.js');
const canvas = () => ({width:480,height:480,getBoundingClientRect:()=>({left:10,top:20,width:240,height:240})});
test('scaled 480 coordinates and edges', () => {
  assert.deepEqual(coordinates(canvas(),{x:240,y:100}),{clientX:130,clientY:70});
  assert.deepEqual(coordinates(canvas(),{x:479,y:479}),{clientX:249.5,clientY:259.5});
});
test('strict coordinates and finite bounded hold', () => {
  for(const p of [{x:true,y:0},{x:480,y:0},{x:0,y:-1},{x:NaN,y:0},{x:1.2,y:0},
    {x:0,y:0,hold_ms:15},{x:0,y:0,hold_ms:251},{x:0,y:0,hold_ms:Infinity}])
    assert.throws(()=>coordinates(canvas(),p));
});
test('wrong size and hidden canvas reject',()=>{
  assert.throws(()=>coordinates({...canvas(),width:800},{x:0,y:0}));
  assert.throws(()=>coordinates({...canvas(),getBoundingClientRect:()=>({width:0,height:0})},{x:0,y:0}));
});
test('id generation scope phase all bound',()=>{
  const r={id:3,generation:2,ok:true,scope:'application_simulation_only',phase:'armed'};
  assert.ok(validReply(r,3,2,'armed'));
  for(const [id,g,p] of [[4,2,'armed'],[3,3,'armed'],[3,2,'observed']]) assert.ok(!validReply(r,id,g,p));
  assert.ok(!validReply({...r,scope:'device'},3,2));
});
class Event {constructor(type,v){this.type=type;Object.assign(this,v);}}
test('down and up use same pointer and requested duration',async()=>{
  const c=canvas(), events=[],holds=[]; c.dispatchEvent=e=>events.push(e);
  await inject(c,{x:240,y:100,hold_ms:80},async ms=>holds.push(ms),Event);
  assert.deepEqual(events.map(e=>[e.type,e.buttons,e.pointerId]),[['pointerdown',1,7001],['pointerup',0,7001]]);
  assert.deepEqual(holds,[80]); assert.equal(events[0].isPrimary,true);
});
test('release on interrupted hold, propagate failure',async()=>{
  const c=canvas(),events=[];c.dispatchEvent=e=>events.push(e.type);
  await assert.rejects(inject(c,{x:1,y:2},async()=>{throw Error('cancel');},Event));
  assert.deepEqual(events,['pointerdown','pointerup']);
});
test('release even if dispatch itself fails',async()=>{
  const c=canvas(),events=[];c.dispatchEvent=e=>{events.push(e.type);if(e.type==='pointerdown')throw Error('fail');};
  await assert.rejects(inject(c,{x:1,y:2},async()=>{},Event));
  assert.deepEqual(events,['pointerdown','pointerup']);
});
