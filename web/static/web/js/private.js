/*
 * The one way the site's scripts talk to the private endpoints under
 * /accounts/. Public pages are cached and the same for everyone, so anything
 * personal is fetched here, after the page loads.
 *
 *   tsPrivate.get(url)        -> Promise of the JSON, or null
 *   tsPrivate.post(url, body) -> Promise of the JSON, or null
 *   tsPrivate.whoami()        -> Promise of {signed_in, name, csrf}, or null
 *
 * Every call resolves to null (and never throws) when nobody is signed in
 * (401), sign-in is off (404), or anything else goes wrong, so callers can
 * simply do nothing.
 */
(function () {
  'use strict';

  var who = null;

  function json(response) {
    if (!response.ok) {
      return null;
    }
    return response.json().catch(function () { return null; });
  }

  function whoami() {
    if (!who) {
      who = fetch('/accounts/whoami/', {
        credentials: 'same-origin',
        headers: { 'Accept': 'application/json' }
      }).then(json).catch(function () { return null; });
    }
    return who;
  }

  function get(url) {
    return fetch(url, {
      credentials: 'same-origin',
      headers: { 'Accept': 'application/json' }
    }).then(json).catch(function () { return null; });
  }

  // keepalive lets a save finish while the page is being closed
  function post(url, body, options) {
    return whoami().then(function (me) {
      if (!me || !me.csrf) {
        return null;
      }
      return fetch(url, {
        method: 'POST',
        credentials: 'same-origin',
        keepalive: Boolean(options && options.keepalive),
        headers: {
          'Accept': 'application/json',
          'Content-Type': 'application/json',
          'X-CSRFToken': me.csrf
        },
        body: JSON.stringify(body || {})
      }).then(json);
    }).catch(function () { return null; });
  }

  // The learner's local date (YYYY-MM-DD), sent with writes that count a day
  function localDay() {
    var d = new Date();
    var m = String(d.getMonth() + 1).padStart(2, '0');
    var day = String(d.getDate()).padStart(2, '0');
    return d.getFullYear() + '-' + m + '-' + day;
  }

  function timeZone() {
    try {
      return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
    } catch (e) {
      return 'UTC';
    }
  }

  window.tsPrivate = {
    whoami: whoami,
    get: get,
    post: post,
    localDay: localDay,
    timeZone: timeZone
  };
})();
