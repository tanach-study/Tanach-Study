'use strict';

const test = require('node:test');
const assert = require('node:assert');
const media = require('../static/web/js/media-exclusive.js');

const YT = 'https://www.youtube.com';

test('reads a state change from YouTube', () => {
  assert.strictEqual(media.playerState(YT, '{"event":"onStateChange","info":1}'), media.PLAYING);
  assert.strictEqual(media.playerState(YT, { event: 'onStateChange', info: 2 }), 2);
});

test('reads the state in an info delivery', () => {
  assert.strictEqual(media.playerState(YT, '{"event":"infoDelivery","info":{"playerState":1}}'), 1);
  assert.strictEqual(media.playerState(YT, '{"event":"infoDelivery","info":{"currentTime":3}}'), null);
});

test('ignores other origins', () => {
  assert.strictEqual(media.playerState('https://evil.example', '{"event":"onStateChange","info":1}'), null);
  assert.strictEqual(media.playerState('http://www.youtube.com', '{"event":"onStateChange","info":1}'), null);
});

test('ignores messages that are not YouTube state', () => {
  assert.strictEqual(media.playerState(YT, 'not json'), null);
  assert.strictEqual(media.playerState(YT, null), null);
  assert.strictEqual(media.playerState(YT, '{"event":"onReady"}'), null);
  assert.strictEqual(media.playerState(YT, '{"event":"onStateChange","info":"1"}'), null);
});

test('builds a player command', () => {
  assert.deepStrictEqual(JSON.parse(media.command('pauseVideo')), { event: 'command', func: 'pauseVideo', args: [] });
});
