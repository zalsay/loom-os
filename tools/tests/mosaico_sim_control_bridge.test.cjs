const {test} = require('node:test');
const assert = require('node:assert/strict');
const {validReply, paths} = require('../mosaico_sim_control_bridge.js');
test('fixed guest-memory mailbox, no host paths', () => {
  assert.equal(Object.keys(paths).length, 3);
  for (const value of Object.values(paths)) assert.match(value, /^\/storage\/loom-control-sim-[a-z]+\.json$/);
});
test('reply requires correct id, generation and explicit simulation scope', () => {
  const good = {id: 2, generation: 3, ok: true, scope: 'application_simulation_only'};
  assert.equal(validReply(good, 2, 3), true);
  for (const bad of [{...good, id: 1}, {...good, generation: 2}, {...good, ok: 1},
    {...good, scope: 'physical_device'}]) assert.equal(validReply(bad, 2, 3), false);
});
