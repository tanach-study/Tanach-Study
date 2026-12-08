{% autoescape off %}/*
 * The Tanach Study service worker (served at /sw.js by web/views/pwa.py).
 *
 * - Stores the site's styles, scripts and the offline page when it installs.
 * - Pages: from the network first; a public page that was opened before is
 *   kept for when there is no connection, and /offline/ is shown otherwise.
 * - Static files: from the store, refreshed in the background.
 * - Never touches anything personal or private (/accounts/, /admin/, feeds,
 *   API), audio (Range requests), other sites' files, or anything but GET.
 * - Push (spec 70, only once the learner turned notifications on): a push has
 *   no payload; the worker asks /accounts/push/latest/ what to show.
 */
'use strict';

var VERSION = '{{ version }}';
var STATIC_CACHE = 'ts-static-' + VERSION;
var PAGE_CACHE = 'ts-pages-' + VERSION;
var OFFLINE_URL = '/offline/';
var PRECACHE = [OFFLINE_URL{% for url in precache %}, '{{ url }}'{% endfor %}];
var NEVER = [{% for prefix in never %}'{{ prefix }}'{% if not forloop.last %}, {% endif %}{% endfor %}];
var MAX_PAGES = 60;

self.addEventListener('install', function (event) {
  event.waitUntil(
    caches.open(STATIC_CACHE)
      .then(function (cache) { return cache.addAll(PRECACHE); })
      .then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener('activate', function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.filter(function (key) {
        return key.indexOf('ts-') === 0 && key !== STATIC_CACHE && key !== PAGE_CACHE;
      }).map(function (key) { return caches.delete(key); }));
    }).then(function () { return self.clients.claim(); })
  );
});

function leaveAlone(request, url) {
  if (request.method !== 'GET' || url.origin !== self.location.origin) {
    return true;
  }
  if (request.headers.has('range')) {
    return true;
  }
  return NEVER.some(function (prefix) { return url.pathname.indexOf(prefix) === 0; });
}

function trim(cache) {
  cache.keys().then(function (keys) {
    if (keys.length > MAX_PAGES) {
      cache.delete(keys[0]).then(function () { trim(cache); });
    }
  });
}

// A response may be kept only if it is public: never one that varies by
// cookie or is marked private / no-store.
function shareable(response) {
  if (!response || !response.ok || response.type !== 'basic') {
    return false;
  }
  var control = response.headers.get('Cache-Control') || '';
  var vary = response.headers.get('Vary') || '';
  return control.indexOf('public') !== -1 &&
    control.indexOf('private') === -1 && control.indexOf('no-store') === -1 &&
    vary.toLowerCase().indexOf('cookie') === -1;
}

function page(request) {
  return fetch(request).then(function (response) {
    if (shareable(response)) {
      var copy = response.clone();
      caches.open(PAGE_CACHE).then(function (cache) {
        cache.put(request, copy).then(function () { trim(cache); });
      });
    }
    return response;
  }).catch(function () {
    return caches.match(request).then(function (cached) {
      return cached || caches.match(OFFLINE_URL);
    });
  });
}

function staticFile(request) {
  return caches.open(STATIC_CACHE).then(function (cache) {
    return cache.match(request).then(function (cached) {
      var fresh = fetch(request).then(function (response) {
        if (response.ok) {
          cache.put(request, response.clone());
        }
        return response;
      }).catch(function () { return cached; });
      return cached || fresh;
    });
  });
}

self.addEventListener('fetch', function (event) {
  var request = event.request;
  var url = new URL(request.url);
  if (leaveAlone(request, url)) {
    return;
  }
  if (request.mode === 'navigate') {
    event.respondWith(page(request));
  } else if (url.pathname.indexOf('/static/') === 0) {
    event.respondWith(staticFile(request));
  }
});

self.addEventListener('push', function (event) {
  var fallback = { title: 'Tanach Study', body: 'Your learning for today', url: '/accounts/today/?source=push' };
  event.waitUntil(
    fetch('/accounts/push/latest/', { credentials: 'same-origin', cache: 'no-store' })
      .then(function (response) { return response.ok ? response.json() : fallback; })
      .catch(function () { return fallback; })
      .then(function (message) {
        return self.registration.showNotification(message.title, {
          body: message.body,
          icon: '{{ push_icon }}',
          tag: 'ts-daily',
          data: { url: message.url }
        });
      })
  );
});

self.addEventListener('notificationclick', function (event) {
  event.notification.close();
  var target = (event.notification.data && event.notification.data.url) || '/accounts/today/';
  if (target.charAt(0) !== '/') {
    target = '/accounts/today/';
  }
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(function (windows) {
      for (var i = 0; i < windows.length; i++) {
        if ('focus' in windows[i]) {
          windows[i].navigate(target);
          return windows[i].focus();
        }
      }
      return self.clients.openWindow(target);
    })
  );
});
{% endautoescape %}
