// Run with: node --test web/jstests/
// web/static/web/js/top-menu.js: the header's Sign in button becomes "Account"
// for a signed-in visitor (the ts_signed_in hint cookie), in the browser only.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const code = fs.readFileSync(path.join(__dirname, '../static/web/js/top-menu.js'), 'utf8');

function run(cookie) {
  const attrs = { href: '/accounts/login/' };
  const link = {
    textContent: 'Sign in',
    dataset: { signedInHref: '/accounts/profile/', signedInLabel: 'Account' },
    setAttribute(name, value) { attrs[name] = value; }
  };
  const document = {
    cookie,
    querySelectorAll(selector) {
      assert.strictEqual(selector, '.top-menu-sign-in');
      return [link];
    }
  };
  vm.runInNewContext(code, { document });
  return { label: link.textContent, href: attrs.href };
}

test('a visitor who is not signed in keeps Sign in', () => {
  assert.deepStrictEqual(run(''), { label: 'Sign in', href: '/accounts/login/' });
  assert.deepStrictEqual(run('other=1; ts_signed_in=0'), { label: 'Sign in', href: '/accounts/login/' });
});

test('a signed-in visitor sees Account, linking to the account page', () => {
  assert.deepStrictEqual(run('ts_signed_in=1'), { label: 'Account', href: '/accounts/profile/' });
  assert.deepStrictEqual(run('a=b; ts_signed_in=1; c=d'), { label: 'Account', href: '/accounts/profile/' });
});
