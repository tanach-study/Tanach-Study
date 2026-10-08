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

    // A part tab swaps the player (and anything else tied to that part).
    'select-part': function (el) {
      var group = el.closest('[data-part-group]');
      var index = el.getAttribute('data-index');
      if (!group) {
        return;
      }
      each(group.querySelectorAll('[data-part]'), function (node) {
        var hide = node.getAttribute('data-part') !== index;
        if (hide) {
          pauseAudio(node);
        }
        node.hidden = hide;
      });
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

  document.addEventListener('DOMContentLoaded', function () {
    initMobileNav();
  });
})();
