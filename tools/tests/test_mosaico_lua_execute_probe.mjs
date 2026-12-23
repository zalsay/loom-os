import assert from 'node:assert/strict';
import test from 'node:test';

import {
  classify,
  createLegacyChatEventTracker,
  legacyExchangeComplete,
} from '../mosaico_lua_execute_probe.mjs';

const nonce = 'a'.repeat(32);
const chatId = 'legacy-chat-for-offline-test';
const args = JSON.stringify({
  path: `/nand/inbox/mosaico_lua_probe_${nonce}.lua`,
  timeout_ms: 5000,
});
const toolCall = `I (100) claw_core: tool_call request=7 name=lua_run_script args=${args}`;
const toolResult = (err = 'ESP_OK', output = `"MOSAICO_LUA_PROBE ${nonce} PASS:ok"`) =>
  `I (101) claw_core: tool_result request=7 name=lua_run_script err=${err} output=${output}`;

test('assistant events before POST are metadata only and cannot count as this reply', () => {
  const tracker = createLegacyChatEventTracker(chatId);
  assert.equal(tracker.receive({chat_id: chatId, type: 'message', role: 'assistant', seq: 4, text: 'private'}, 't0'), true);
  tracker.beginPost();

  assert.equal(tracker.hasAssistantReply(), false);
  assert.deepEqual(tracker.diagnostics(), []);
  assert.equal(legacyExchangeComplete({execution: 'confirmed'}, tracker.hasAssistantReply()), false);
  assert.deepEqual(tracker.snapshot(), [{
    type: 'message', role: 'assistant', seq: 4,
    received_before_post: true, received_after_post: false,
    received_at: 't0', text_bytes: 7,
  }]);
  assert.equal(JSON.stringify(tracker.snapshot()).includes('private'), false);
});

test('a post-POST assistant event without a real tool result does not finish early', () => {
  const tracker = createLegacyChatEventTracker(chatId);
  tracker.beginPost();
  tracker.receive(JSON.stringify({chat_id: chatId, role: 'assistant', seq: 5, text: 'queued'}), 't1');

  assert.equal(tracker.hasAssistantReply(), true);
  assert.equal(legacyExchangeComplete(classify([], nonce), tracker.hasAssistantReply()), false);
  assert.equal(legacyExchangeComplete(classify([toolCall], nonce), tracker.hasAssistantReply()), false);
});

test('a matching tool result plus a post-POST assistant event completes the exchange', () => {
  const tracker = createLegacyChatEventTracker(chatId);
  tracker.beginPost();
  tracker.receive({chat_id: chatId, role: 'assistant', seq: 6, text: 'result'}, 't2');
  const classification = classify([toolCall, toolResult()], nonce);

  assert.deepEqual(classification, {
    execution: 'confirmed', surface: 'PASS', detail: ':ok', request_id: '7',
  });
  assert.equal(legacyExchangeComplete(classification, tracker.hasAssistantReply()), true);
  assert.deepEqual(tracker.snapshot()[0], {
    type: null, role: 'assistant', seq: 6,
    received_before_post: false, received_after_post: true,
    received_at: 't2', text_bytes: 6,
  });
  assert.equal(JSON.stringify(tracker.snapshot()).includes('result'), false);
});

test('an associated error result is distinguishable from no result, but is not confirmed success', () => {
  const failed = classify([toolCall, toolResult('ESP_FAIL', '"device error"')], nonce);
  assert.equal(failed.execution, 'tool-error-or-truncated');
  assert.equal(legacyExchangeComplete(failed, true), true);
  assert.equal(legacyExchangeComplete(failed, false), false);
});

test('legacy assistant text yields only allowlisted hints and never becomes tool evidence', () => {
  const tracker = createLegacyChatEventTracker(chatId);
  tracker.beginPost();
  const messages = [
    'Request failed: invalid API key sk_test_sensitive_value',
    'Unknown tool: lua_run_script',
    'The request timed out',
    'HTTP 502 upstream response',
    'I completed the task successfully: PASS',
  ];
  for (const text of messages) tracker.receive({chat_id: chatId, role: 'assistant', text});

  assert.deepEqual(tracker.diagnostics(), [
    'model_authentication_hint', 'tool_unavailable_hint', 'timeout_hint',
    'upstream_failure_hint', 'unknown',
  ]);
  const persistedMetadata = JSON.stringify({events: tracker.snapshot(), diagnostics: tracker.diagnostics()});
  for (const sensitive of ['invalid API key', 'sk_test_sensitive_value', 'lua_run_script']) {
    assert.equal(persistedMetadata.includes(sensitive), false);
  }
  const classification = classify([], nonce);
  assert.equal(classification.execution, 'unverified');
  assert.equal(legacyExchangeComplete(classification, tracker.hasAssistantReply()), false);
});

test('legacy assistant diagnostics are bounded to a finite set of labels', () => {
  const tracker = createLegacyChatEventTracker(chatId);
  tracker.beginPost();
  for (let i = 0; i < 25; i++) tracker.receive({chat_id: chatId, role: 'assistant', text: `normal response ${i}`});

  assert.equal(tracker.diagnostics().length, 20);
  assert.ok(tracker.diagnostics().every(item => item === 'unknown'));
});

test('strict call and result classification still rejects wrong arguments and repeated calls', () => {
  const wrongArgs = `I (100) claw_core: tool_call request=7 name=lua_run_script args=${JSON.stringify({
    path: `/nand/inbox/mosaico_lua_probe_${nonce}.other`, timeout_ms: 5000,
  })}`;
  assert.equal(classify([wrongArgs, toolResult()], nonce).execution, 'unexpected_tool_arguments');
  assert.equal(classify([toolCall, toolCall, toolResult()], nonce).execution, 'unexpected_tool_sequence');
  assert.equal(classify([toolCall], nonce).execution, 'unverified');
  assert.equal(classify([toolCall, toolResult('ESP_OK', '"no probe marker"')], nonce).execution, 'tool-error-or-truncated');
});

test('unrelated sessions and assistant frames without role evidence do not count', () => {
  const tracker = createLegacyChatEventTracker(chatId);
  tracker.beginPost();
  assert.equal(tracker.receive({chat_id: 'other-chat', role: 'assistant', seq: 8, text: 'HTTP 401'}), false);
  assert.equal(tracker.receive({chat_id: chatId, type: 'status', seq: 9, text: 'ignore'}), true);
  assert.equal(tracker.hasAssistantReply(), false);
  assert.deepEqual(tracker.diagnostics(), []);
});
