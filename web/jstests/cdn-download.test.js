// Run with: node --test web/jstests/
// The CDN's CloudFront Function (infra/files/cdn_download.js), run as CloudFront
// runs it: a plain script, in strict mode, whose handler gets the event.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const code = fs.readFileSync(path.join(__dirname, '../../infra/files/cdn_download.js'), 'utf8');
const handler = vm.runInNewContext('"use strict";\n' + code + '\nhandler;', {});

function run(querystring) {
  const event = {
    version: '1.0',
    context: { eventType: 'viewer-response' },
    request: { method: 'GET', uri: '/archives/a.mp3', querystring, headers: {}, cookies: {} },
    response: {
      statusCode: 200,
      statusDescription: 'OK',
      headers: { 'content-type': { value: 'audio/mpeg' } },
      cookies: {}
    }
  };
  return handler(event);
}

function disposition(querystring) {
  const header = run(querystring).headers['content-disposition'];
  return header && header.value;
}

test('without ?dl=true the response is unchanged', () => {
  const response = run({});
  assert.deepStrictEqual(Object.keys(response.headers), ['content-type']);
  for (const qs of [{ other: { value: 'true' } }, { dl: { value: '' } }, { dl: { value: 'false' } },
    { dl: { value: 'yes' } }]) {
    assert.strictEqual(disposition(qs), undefined, JSON.stringify(qs));
  }
});

test('?dl=true makes it an attachment, named by the browser after the file', () => {
  assert.strictEqual(disposition({ dl: { value: 'true' } }), 'attachment');
  assert.strictEqual(disposition({ dl: { value: 'true' }, other: { value: 'x' } }), 'attachment');
});
