/*
 * Spec 70: turn on the daily notification on this device (reminders page, only
 * while PUSH_ENABLED). Inside the Tanach Study app (Capacitor) it uses the
 * native push plugin; in a browser, Web Push through the service worker.
 * The token or subscription goes to POST /accounts/devices/.
 */
(function () {
  'use strict';

  var box = document.querySelector('[data-push]');
  var api = window.tsPrivate;
  if (!box || !api) {
    return;
  }
  var on = box.querySelector('[data-push-on]');
  var off = box.querySelector('[data-push-off]');
  var status = box.querySelector('[data-push-status]');
  var key = box.getAttribute('data-push-key');
  var STORE = 'ts-push-token';

  function say(text) { status.textContent = text; }

  function remember(token) {
    try { window.localStorage.setItem(STORE, token); } catch (e) { /* private mode */ }
  }

  function saved() {
    try { return window.localStorage.getItem(STORE); } catch (e) { return null; }
  }

  function register(platform, token) {
    return api.post('/accounts/devices/', { platform: platform, token: token })
      .then(function (result) {
        if (result) {
          remember(token);
          on.hidden = true;
          off.hidden = false;
          say('Notifications are on for this device.');
        } else {
          say('We could not turn them on. Please try again.');
        }
      });
  }

  function nativePush() {
    var cap = window.Capacitor;
    if (!cap || !cap.isNativePlatform || !cap.isNativePlatform()) {
      return null;
    }
    return cap.Plugins && cap.Plugins.PushNotifications;
  }

  function urlKey(base64) {
    var padded = (base64 + '===='.slice((base64.length % 4) || 4)).replace(/-/g, '+').replace(/_/g, '/');
    var raw = window.atob(padded);
    var out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) { out[i] = raw.charCodeAt(i); }
    return out;
  }

  function turnOn() {
    var plugin = nativePush();
    if (plugin) {
      plugin.addListener('registration', function (token) {
        register(window.Capacitor.getPlatform(), token.value);
      });
      plugin.addListener('registrationError', function () {
        say('Your phone did not allow notifications.');
      });
      plugin.requestPermissions().then(function (result) {
        if (result.receive === 'granted') {
          plugin.register();
        } else {
          say('Notifications are blocked in your phone settings.');
        }
      });
      return;
    }
    if (!key || !('serviceWorker' in navigator) || !('PushManager' in window)) {
      say('This browser cannot show notifications. Add the site to your home screen first, or use the app.');
      return;
    }
    navigator.serviceWorker.ready.then(function (registration) {
      return registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: urlKey(key)
      });
    }).then(function (subscription) {
      return register('web', JSON.stringify(subscription));
    }).catch(function () {
      say('Notifications are blocked for this site in your browser settings.');
    });
  }

  function turnOff() {
    var token = saved();
    if (!token) {
      return;
    }
    api.post('/accounts/devices/remove/', { token: token }).then(function () {
      on.hidden = false;
      off.hidden = true;
      say('Notifications are off for this device.');
    });
  }

  if (saved()) {
    on.hidden = true;
    off.hidden = false;
  }
  on.addEventListener('click', turnOn);
  off.addEventListener('click', turnOff);
})();
