/*
 * Spec 70: download perakim for offline listening (only while
 * OFFLINE_DOWNLOADS_ENABLED; decision D-19, infra O-13).
 *
 * Every <audio data-recording-id> gets a small "Download" button.
 *
 * - In a browser, the MP3 is fetched with CORS from the CDN (it needs the CDN to
 *   send Access-Control-Allow-Origin for www.tanachstudy.com: O-13) and stored in
 *   Cache Storage ("ts-audio") under /offline-audio/<id>. The service worker
 *   answers that address from the store, Range requests included, so the player
 *   seeks offline.
 * - Inside the app (Capacitor), the file is saved with the Filesystem plugin
 *   (no CORS needed) and played from the phone.
 *
 * The list of downloads is kept on the device (localStorage), never on our
 * server, and shown at /downloads/ (a public page that works offline).
 */
(function () {
  'use strict';

  var INDEX = 'ts-downloads';
  var CACHE = 'ts-audio';
  var LIMIT = 60;

  function load() {
    try {
      var list = JSON.parse(window.localStorage.getItem(INDEX) || '[]');
      return Array.isArray(list) ? list : [];
    } catch (e) {
      return [];
    }
  }

  function save(list) {
    try { window.localStorage.setItem(INDEX, JSON.stringify(list)); } catch (e) { /* full */ }
  }

  function find(id) {
    return load().filter(function (item) { return item.id === id; })[0] || null;
  }

  function nativeFs() {
    var cap = window.Capacitor;
    if (!cap || !cap.isNativePlatform || !cap.isNativePlatform()) {
      return null;
    }
    return cap.Plugins && cap.Plugins.Filesystem;
  }

  function localSrc(item) {
    if (item.native) {
      return window.Capacitor.convertFileSrc(item.native);
    }
    return '/offline-audio/' + item.id;
  }

  function add(item) {
    var list = load().filter(function (other) { return other.id !== item.id; });
    list.unshift(item);
    save(list.slice(0, LIMIT));
  }

  function downloadBrowser(id, url) {
    if (!('caches' in window) || !navigator.serviceWorker || !navigator.serviceWorker.controller) {
      return Promise.reject(new Error('no service worker'));
    }
    return fetch(url, { mode: 'cors', credentials: 'omit' }).then(function (response) {
      if (!response.ok) {
        throw new Error('HTTP ' + response.status);
      }
      return caches.open(CACHE).then(function (cache) {
        return cache.put('/offline-audio/' + id, response);
      });
    }).then(function () {
      if (navigator.storage && navigator.storage.persist) {
        navigator.storage.persist();
      }
      return null;
    });
  }

  function downloadNative(fs, id, url) {
    return fs.downloadFile({ url: url, path: 'audio/' + id + '.mp3', directory: 'DATA', recursive: true })
      .then(function (result) { return result.path; });
  }

  function remove(id) {
    var item = find(id);
    save(load().filter(function (other) { return other.id !== id; }));
    if (!item) {
      return Promise.resolve();
    }
    var fs = nativeFs();
    if (item.native && fs) {
      return fs.deleteFile({ path: 'audio/' + id + '.mp3', directory: 'DATA' }).catch(function () {});
    }
    if ('caches' in window) {
      return caches.open(CACHE).then(function (cache) { return cache.delete('/offline-audio/' + id); });
    }
    return Promise.resolve();
  }

  function label(audio) {
    var card = audio.closest('[data-step], .card, article, section');
    var heading = card && card.querySelector('h1, h2, h3, h4');
    return (heading && heading.textContent.trim()) || document.title.replace(/ — Tanach Study$/, '');
  }

  function button(audio) {
    var id = audio.getAttribute('data-recording-id');
    var url = audio.getAttribute('src');
    if (!id || !url || audio.hasAttribute('data-offline-ready')) {
      return;
    }
    audio.setAttribute('data-offline-ready', '');
    var item = find(id);
    if (item) {
      audio.setAttribute('src', localSrc(item));
    }
    var control = document.createElement('button');
    control.type = 'button';
    control.className = 'offline-button';
    control.textContent = item ? 'Downloaded ✓' : 'Download';
    control.addEventListener('click', function () {
      if (find(id)) {
        remove(id).then(function () {
          audio.setAttribute('src', url);
          control.textContent = 'Download';
        });
        return;
      }
      control.disabled = true;
      control.textContent = 'Downloading…';
      var fs = nativeFs();
      var work = fs ? downloadNative(fs, id, url) : downloadBrowser(id, url);
      work.then(function (nativePath) {
        var saved = { id: id, label: label(audio), url: url, page: location.pathname, native: nativePath || null, at: Date.now() };
        add(saved);
        audio.setAttribute('src', localSrc(saved));
        control.textContent = 'Downloaded ✓';
      }).catch(function () {
        control.textContent = 'Download not available yet';
      }).then(function () {
        control.disabled = false;
      });
    });
    audio.insertAdjacentElement('afterend', control);
  }

  function list(box) {
    var items = load();
    box.textContent = '';
    if (!items.length) {
      var empty = document.createElement('p');
      empty.className = 'muted';
      empty.textContent = 'Nothing downloaded yet. Tap “Download” under a class to keep it on this device.';
      box.appendChild(empty);
      return;
    }
    items.forEach(function (item) {
      var row = document.createElement('div');
      row.className = 'offline-row';
      var title = document.createElement('a');
      title.href = item.page || '#';
      title.textContent = item.label;
      var audio = document.createElement('audio');
      audio.controls = true;
      audio.preload = 'none';
      audio.src = localSrc(item);
      var drop = document.createElement('button');
      drop.type = 'button';
      drop.className = 'offline-button';
      drop.textContent = 'Remove';
      drop.addEventListener('click', function () {
        remove(item.id).then(function () { list(box); });
      });
      row.appendChild(title);
      row.appendChild(audio);
      row.appendChild(drop);
      box.appendChild(row);
    });
  }

  function start() {
    var box = document.querySelector('[data-downloads]');
    if (box) {
      list(box);
    }
    Array.prototype.forEach.call(
      document.querySelectorAll('audio[data-recording-id]'), button);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }
})();
