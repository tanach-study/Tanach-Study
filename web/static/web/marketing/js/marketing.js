// The little bit of behavior the marketing pages need. Squarespace's own
// scripts are not loaded.
(function () {
  var body = document.body;

  // The sections below the fixed header are padded by --header-height, which
  // is the header's own height (Squarespace's script measures it too).
  var header = document.getElementById('header');
  function measureHeader() {
    if (!header) return;
    document.documentElement.style.setProperty('--header-height', header.offsetHeight + 'px');
  }
  measureHeader();
  window.addEventListener('resize', measureHeader);
  window.addEventListener('load', measureHeader);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(measureHeader);
  if (window.ResizeObserver && header) new ResizeObserver(measureHeader).observe(header);

  // Mobile menu: the burger buttons toggle the overlay menu.
  var burgers = document.querySelectorAll('.header-burger-btn');
  function setMenu(open) {
    body.classList.toggle('header--menu-open', open);
    burgers.forEach(function (b) {
      b.setAttribute('aria-expanded', open ? 'true' : 'false');
      var o = b.querySelector('.js-header-burger-open-title');
      var c = b.querySelector('.js-header-burger-close-title');
      if (o) o.hidden = open;
      if (c) c.hidden = !open;
    });
  }
  burgers.forEach(function (b) {
    b.setAttribute('aria-expanded', 'false');
    b.addEventListener('click', function () {
      setMenu(!body.classList.contains('header--menu-open'));
    });
  });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') setMenu(false);
  });
  document.querySelectorAll('.header-menu a').forEach(function (a) {
    a.addEventListener('click', function () {
      setMenu(false);
    });
  });

  // Videos: the thumbnail is replaced by the player when it is clicked.
  function playVideo(overlay) {
    var wrap = overlay.closest('.sqs-video-wrapper');
    var html = wrap && wrap.getAttribute('data-html');
    if (!html) return;
    var tpl = document.createElement('template');
    tpl.innerHTML = html;
    var frame = tpl.content.querySelector('iframe');
    if (!frame) return;
    var src = frame.getAttribute('src') || '';
    if (src.indexOf('//') === 0) src = 'https:' + src;
    frame.setAttribute('src', src + (src.indexOf('?') === -1 ? '?' : '&') + 'autoplay=1');
    frame.setAttribute('title', 'Video');
    frame.removeAttribute('scrolling');
    wrap.textContent = '';
    wrap.appendChild(frame);
  }
  document.querySelectorAll('.sqs-video-overlay').forEach(function (o) {
    o.addEventListener('click', function () {
      playVideo(o);
    });
    o.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        playVideo(o);
      }
    });
  });

  // Contact: there is no mail service yet, so submitting opens the visitor's
  // mail app with the message filled in.
  document.querySelectorAll('form[data-mailto]').forEach(function (f) {
    f.addEventListener('submit', function (e) {
      e.preventDefault();
      var val = function (sel) {
        var el = f.querySelector(sel);
        return el ? el.value.trim() : '';
      };
      var name = [val('[name="fname"]'), val('[name="lname"]')].join(' ').trim();
      var subject = val('[id^="text-"]') || 'Message from tanachstudy.com';
      var body = val('textarea') + '\n\n' + name + '\n' + val('[type="email"]');
      window.location.href =
        'mailto:' + f.getAttribute('data-mailto') +
        '?subject=' + encodeURIComponent(subject) +
        '&body=' + encodeURIComponent(body);
    });
  });

  // Forms are not wired up yet: Sign Up and the Emunah Study list do nothing.
  document.querySelectorAll('form[data-dead-form]').forEach(function (f) {
    f.addEventListener('submit', function (e) {
      e.preventDefault();
    });
  });
})();
