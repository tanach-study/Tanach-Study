/* Share a pasuk or a class from a minute (spec 57): the Web Share API on
   phones, copy the link elsewhere. Only loaded while SHARE_CARDS is on. No
   requests, no cookies: the links are built from the page. */
(function () {
  'use strict';

  function t(key, fallback, vars) {
    var text = window.tsT ? window.tsT(key, vars) : '';
    if (!text) {
      text = fallback;
      Object.keys(vars || {}).forEach(function (name) { text = text.split('{' + name + '}').join(String(vars[name])); });
    }
    return text;
  }

  function toast(text) {
    var node = document.createElement('div');
    node.className = 'share-toast';
    node.setAttribute('role', 'status');
    node.textContent = text;
    document.body.appendChild(node);
    setTimeout(function () { node.remove(); }, 2200);
  }

  function share(url, title) {
    var full = new URL(url, window.location.origin).toString();
    if (navigator.share) {
      navigator.share({ title: title, url: full }).catch(function () {});
      return;
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(full).then(function () { toast(t('link_copied', 'Link copied')); },
        function () { window.prompt(title, full); });
      return;
    }
    window.prompt(title, full);
  }

  function clock(seconds) {
    var m = Math.floor(seconds / 60), s = Math.floor(seconds % 60);
    return m + ':' + (s < 10 ? '0' : '') + s;
  }

  // The share landing: people go on to the perek (crawlers don't run script)
  var landing = document.querySelector('[data-share-landing]');
  if (landing) {
    var go = landing.getAttribute('data-go');
    if (go && !/bot|crawl|spider|facebookexternalhit|whatsapp/i.test(navigator.userAgent)) {
      window.location.replace(go);
    }
    return;
  }

  var perek = document.querySelector('[data-share-base]');
  if (!perek) { return; }
  var base = perek.getAttribute('data-share-base');
  var title = perek.getAttribute('data-share-title') || document.title;

  // #v11: show and mark the pasuk someone shared
  var wanted = /^#v(\d{1,3})$/.exec(window.location.hash);
  if (wanted) {
    var verse = document.querySelector('#hebText .verse[data-verse="' + wanted[1] + '"]');
    if (verse) {
      verse.classList.add('is-shared');
      if (verse.scrollIntoView) { verse.scrollIntoView({ block: 'center' }); }
      setTimeout(function () { verse.classList.remove('is-shared'); }, 6000);
    }
  }

  // Tap a pasuk's number to share it
  Array.prototype.forEach.call(document.querySelectorAll('.verse[data-verse] > b, .verse[data-verse] p > b'), function (number) {
    var holder = number.closest('[data-verse]');
    var n = holder.getAttribute('data-verse');
    number.setAttribute('data-share-verse', n);
    number.setAttribute('role', 'button');
    number.setAttribute('tabindex', '0');
    number.setAttribute('title', t('share_pasuk', 'Share this pasuk'));
    function go(event) {
      if (event.type === 'keydown' && event.key !== 'Enter' && event.key !== ' ') { return; }
      event.preventDefault();
      share(base + n + '/', title + ':' + n);
    }
    number.addEventListener('click', go);
    number.addEventListener('keydown', go);
  });

  // "Share from 12:20" under each recording in the listen rail
  Array.prototype.forEach.call(document.querySelectorAll('.listen-rail audio[data-recording-id]'), function (audio) {
    var button = document.createElement('button');
    button.type = 'button';
    button.className = 'share-clip';
    function label() {
      var at = Math.floor(audio.currentTime || 0);
      button.textContent = at > 0 ? t('share_from', 'Share from {time}', { time: clock(at) }) : t('share_class', 'Share this class');
    }
    label();
    audio.addEventListener('timeupdate', label);
    button.addEventListener('click', function () {
      var at = Math.floor(audio.currentTime || 0);
      var url = window.location.pathname + (at > 0 ? '?t=' + at + '&r=' + audio.getAttribute('data-recording-id') : '');
      share(url, title);
    });
    audio.insertAdjacentElement('afterend', button);
  });
})();
