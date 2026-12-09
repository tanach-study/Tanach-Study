/*
 * Behavior for the public site, replacing the React components of the old
 * Gatsby site. Plain JavaScript, no build step.
 *
 * Pages are server-rendered with every variant of a selection (part,
 * language, audio/video) already in the HTML; these scripts only show and
 * hide them.
 */
(function () {
  'use strict';

  // Mobile navigation: the menu icon toggles the full-screen menu.
  function initMobileNav() {
    var nav = document.getElementById('tsnav');
    var list = document.getElementById('nav-list');
    var activator = document.getElementById('mobile-activator');
    if (!nav || !list || !activator) {
      return;
    }
    activator.addEventListener('click', function () {
      nav.classList.toggle('is-active');
      list.classList.toggle('is-active');
    });
  }

  function each(nodeList, callback) {
    Array.prototype.forEach.call(nodeList, callback);
  }

  // Stop any audio inside a node that is being hidden, so a hidden recording
  // does not keep playing.
  function pauseAudio(node) {
    each(node.querySelectorAll('audio'), function (audio) {
      audio.pause();
    });
  }

  // Torah text: show only the chapters and verses of a part. A part with no
  // chapter range shows nothing (the "Entire Parasha" tab has none, as on the
  // Gatsby site). The same rule is applied by the server for the part that is
  // selected when the page opens (web/torah.py: is_visible).
  //
  // The tab is only highlighted when it is clicked itself (mark is true). As
  // on the Gatsby site, no tab is highlighted when the page opens or when the
  // part is picked from the list of parts, because that code compared a
  // number with a string.
  function showTextPart(viewer, tab, mark) {
    each(viewer.querySelectorAll('[data-action="select-text-part"]'), function (item) {
      item.classList.toggle('tanach-active-part', mark && item === tab);
    });
    var hasRange = tab.hasAttribute('data-start-chapter');
    var start = parseInt(tab.getAttribute('data-start-chapter'), 10);
    var end = parseInt(tab.getAttribute('data-end-chapter'), 10);
    var endVerse = tab.hasAttribute('data-end-verse')
      ? parseInt(tab.getAttribute('data-end-verse'), 10)
      : null;
    each(viewer.querySelectorAll('[data-chapter]'), function (node) {
      var chapter = parseInt(node.getAttribute('data-chapter'), 10);
      var verse = node.hasAttribute('data-verse')
        ? parseInt(node.getAttribute('data-verse'), 10)
        : null;
      var show =
        hasRange &&
        chapter >= start &&
        chapter <= end &&
        (verse === null || chapter < end || endVerse === null || verse <= endVerse);
      node.hidden = !show;
    });
  }

  // Videos are only loaded once they are shown: an iframe holds its address in
  // data-src until it is in a part of the page that is not hidden.
  function loadVisibleVideos(root) {
    each(root.querySelectorAll('iframe[data-src]'), function (frame) {
      if (!frame.hasAttribute('src') && !frame.closest('[hidden]')) {
        frame.setAttribute('src', frame.getAttribute('data-src'));
      }
    });
  }

  // Clicks on elements marked data-action="<name>" run the matching function.
  // The pages contain every variant of a selection; these only show and hide.
  var actions = {
    // A teacher chip shows that teacher's card.
    'select-teacher': function (el) {
      var index = el.getAttribute('data-index');
      each(document.querySelectorAll('[data-teacher-card]'), function (card) {
        card.hidden = card.getAttribute('data-teacher-card') !== index;
      });
    },

    // A language button shows Hebrew, English or both side by side.
    'select-language': function (el) {
      var viewer = el.closest('[data-text-viewer]');
      var language = el.getAttribute('data-language');
      if (!viewer) {
        return;
      }
      each(viewer.querySelectorAll('[data-language-variant]'), function (variant) {
        variant.hidden = variant.getAttribute('data-language-variant') !== language;
      });
    },

    // Picking a part (a tab, or an item of a list) swaps the player and anything
    // else tied to that part. A list whose group has data-active-class (the
    // mishnayot of a perek, the parashot of Parasha Plus) also marks the picked
    // item; on Parasha Study the label of the picked part is bold and the text
    // below follows it.
    'select-part': function (el) {
      var group = el.closest('[data-part-group]');
      var index = el.getAttribute('data-index');
      if (!group) {
        return;
      }
      var activeClass = group.getAttribute('data-active-class');
      each(group.querySelectorAll('[data-part]'), function (node) {
        var hide = node.getAttribute('data-part') !== index;
        if (hide) {
          pauseAudio(node);
        }
        node.hidden = hide;
      });
      each(group.querySelectorAll('[data-action="select-part"]'), function (item) {
        var picked = item.getAttribute('data-index') === index;
        if (activeClass) {
          item.classList.toggle('active', picked);
          item.classList.toggle(activeClass, picked);
        }
        var label = item.querySelector('[data-part-label]');
        if (label) {
          label.classList.toggle('bold', picked);
        }
      });
      var viewer = document.querySelector('[data-text-viewer]');
      var tab =
        viewer &&
        viewer.querySelector(
          '[data-action="select-text-part"][data-index="' + (parseInt(index, 10) + 1) + '"]'
        );
      if (tab) {
        showTextPart(viewer, tab, false);
      }
      loadVisibleVideos(group);
    },

    // The Audio / Video tabs of the player. The choice applies to every item
    // of the list, so it stays when another item is picked.
    'select-media': function (el) {
      var group = el.closest('[data-part-group]');
      var media = el.getAttribute('data-media');
      if (!group) {
        return;
      }
      each(group.querySelectorAll('[data-action="select-media"]'), function (tab) {
        tab.parentNode.classList.toggle('mp-active-tab', tab.getAttribute('data-media') === media);
      });
      each(group.querySelectorAll('[data-media-variant]'), function (variant) {
        var hide = variant.getAttribute('data-media-variant') !== media;
        if (hide) {
          pauseAudio(variant);
        }
        variant.hidden = hide;
      });
      loadVisibleVideos(group);
    },

    // A tab above the Torah text shows that part's verses (the audio is not
    // changed).
    'select-text-part': function (el) {
      var viewer = el.closest('[data-text-viewer]');
      if (viewer) {
        showTextPart(viewer, el, true);
      }
    },

    // A reader tab swaps the teamim recording in its card.
    'select-reader': function (el) {
      var card = el.closest('.card');
      var index = el.getAttribute('data-index');
      if (!card) {
        return;
      }
      each(card.querySelectorAll('[data-reader]'), function (reader) {
        var hide = reader.getAttribute('data-reader') !== index;
        if (hide) {
          pauseAudio(reader);
        }
        reader.hidden = hide;
      });
      each(card.querySelectorAll('[data-action="select-reader"]'), function (tab) {
        tab.classList.toggle('teamim-active-reader', tab.getAttribute('data-index') === index);
      });
    }
  };

  document.addEventListener('click', function (event) {
    var el = event.target.closest('[data-action]');
    var action = el && actions[el.getAttribute('data-action')];
    if (action) {
      action(el, event);
    }
  });

  // The playback speed selector changes the speed of the audio in its card.
  document.addEventListener('change', function (event) {
    var el = event.target;
    if (!el.matches || !el.matches('[data-action="change-speed"]')) {
      return;
    }
    var content = el.closest('.card-content');
    var audio = content && content.querySelector('audio');
    if (audio) {
      audio.playbackRate = parseFloat(el.value);
    }
  });

  // Never autoplay with sound: nothing on the site starts playing until the
  // learner presses play. Templates carry no autoplay attribute (and the video
  // iframes do not grant it); this removes one if a future edit adds it, and
  // stops an iframe address from asking for it.
  function blockAutoplay(root) {
    each(root.querySelectorAll('audio[autoplay], video[autoplay]'), function (media) {
      media.removeAttribute('autoplay');
      media.autoplay = false;
      media.pause();
    });
    each(root.querySelectorAll('iframe[data-src], iframe[src]'), function (frame) {
      ['data-src', 'src'].forEach(function (name) {
        var value = frame.getAttribute(name);
        if (value && /[?&]autoplay=1(&|$)/.test(value)) {
          frame.setAttribute(name, value.replace(/([?&])autoplay=1(&|$)/, '$1autoplay=0$2'));
        }
      });
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    blockAutoplay(document);
    initMobileNav();
  });
})();
