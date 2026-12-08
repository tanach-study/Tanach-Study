/*
 * Resume where you stopped, and mark a perek learned, on the study pages.
 *
 * The page is the same for everyone (it is cached); for a signed-in learner
 * this script asks /accounts/progress/ about the page's recordings
 * (<audio data-recording-id>), then:
 *   - offers "Resume at 14:32 · Start over" above a player they left partway,
 *   - saves their place every 15 seconds while playing, on pause, and when the
 *     page is closed, with the seconds actually listened (for the day's count),
 *   - shows each "Mark learned" pill ([data-learned data-recording-id]) with
 *     how many times (the perek page has one; Today has one per perek).
 * Nobody signed in: nothing happens and nothing is requested (see private.js).
 */
(function () {
  'use strict';

  var SAVE_EVERY_MS = 15000;
  var api = window.tsPrivate;

  function clock(seconds) {
    seconds = Math.max(0, Math.floor(seconds));
    var h = Math.floor(seconds / 3600);
    var m = Math.floor((seconds % 3600) / 60);
    var s = String(seconds % 60).padStart(2, '0');
    return h ? h + ':' + String(m).padStart(2, '0') + ':' + s : m + ':' + s;
  }

  function shortDate(iso) {
    var parts = iso.split('-');
    var d = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
    return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
  }

  function Tracker(audio) {
    this.audio = audio;
    this.id = Number(audio.getAttribute('data-recording-id'));
    this.playingSince = null;
    this.listened = 0;
    this.timer = null;
    this.lastSaved = -1;
    var self = this;
    audio.addEventListener('play', function () { self.started(); });
    audio.addEventListener('pause', function () { self.stopped(); self.save(false); });
    audio.addEventListener('ended', function () { self.stopped(); self.save(false); self.ended(); });
  }

  Tracker.prototype.started = function () {
    var self = this;
    this.playingSince = Date.now();
    this.removeBanner();
    if (!this.timer) {
      this.timer = window.setInterval(function () { self.save(false); }, SAVE_EVERY_MS);
    }
  };

  Tracker.prototype.stopped = function () {
    this.tally();
    this.playingSince = null;
    if (this.timer) {
      window.clearInterval(this.timer);
      this.timer = null;
    }
  };

  // Seconds of real listening (wall clock while playing, at any speed)
  Tracker.prototype.tally = function () {
    if (this.playingSince !== null) {
      var now = Date.now();
      this.listened += (now - this.playingSince) / 1000;
      this.playingSince = now;
    }
  };

  Tracker.prototype.save = function (closing) {
    this.tally();
    var position = Math.floor(this.audio.currentTime || 0);
    var listened = Math.round(this.listened);
    if (position === this.lastSaved && listened === 0) {
      return;
    }
    this.lastSaved = position;
    this.listened -= listened;
    api.post('/accounts/progress/position/', {
      recording: this.id,
      position: position,
      duration: isFinite(this.audio.duration) ? Math.floor(this.audio.duration) : 0,
      listened: listened,
      day: api.localDay()
    }, { keepalive: closing });
  };

  Tracker.prototype.removeBanner = function () {
    if (this.banner) {
      this.banner.remove();
      this.banner = null;
    }
  };

  Tracker.prototype.offerResume = function (saved) {
    var self = this;
    var banner = document.createElement('div');
    banner.className = 'resume-banner';
    var resume = document.createElement('button');
    resume.type = 'button';
    resume.className = 'resume-button';
    resume.textContent = (window.tsT && tsT('resume_at', {time: clock(saved.position)})) || ('Resume at ' + clock(saved.position));
    var over = document.createElement('button');
    over.type = 'button';
    over.className = 'resume-over';
    over.textContent = (window.tsT && tsT('start_over')) || 'Start over';
    banner.appendChild(resume);
    banner.appendChild(document.createTextNode(' · '));
    banner.appendChild(over);
    resume.addEventListener('click', function () {
      self.audio.currentTime = saved.position;
      self.audio.play();
    });
    over.addEventListener('click', function () {
      self.audio.currentTime = 0;
      self.removeBanner();
      self.lastSaved = -1;
      self.save(false);
    });
    this.audio.parentNode.insertBefore(banner, this.audio);
    this.banner = banner;
  };

  Tracker.prototype.ended = function () {
    var scope = this.audio.closest('.step') || document;
    var pill = scope.querySelector('[data-learned]');
    if (pill && !pill.hidden) {
      pill.classList.add('learned-nudge');
    }
  };

  function showLearned(pill, learned) {
    var count = pill.querySelector('[data-learned-count]');
    var button = pill.querySelector('[data-learned-button]');
    if (learned && learned.times > 0) {
      count.textContent = learned.last
        ? ((window.tsT && tsT('count_n_last', {n: learned.times, date: shortDate(learned.last)})) ||
           ('Learned ' + learned.times + '× · last ' + shortDate(learned.last)))
        : ((window.tsT && tsT('count_n', {n: learned.times})) ||
           ('Learned ' + learned.times + '×'));
      button.textContent = (window.tsT && tsT('again')) || 'Learned again';
      pill.classList.add('is-learned');
    } else {
      count.textContent = '';
      button.textContent = (window.tsT && tsT('mark')) || 'Mark learned';
      pill.classList.remove('is-learned');
    }
    pill.hidden = false;
  }

  function toast(pill, onUndo) {
    var old = document.querySelector('.learned-toast');
    if (old) {
      old.remove();
    }
    var box = document.createElement('div');
    box.className = 'learned-toast';
    box.setAttribute('role', 'status');
    box.textContent = ((window.tsT && tsT('marked')) || 'Marked learned.') + ' ';
    var undo = document.createElement('button');
    undo.type = 'button';
    undo.textContent = (window.tsT && tsT('undo')) || 'Undo';
    undo.addEventListener('click', function () {
      box.remove();
      onUndo();
    });
    box.appendChild(undo);
    pill.appendChild(box);
    window.setTimeout(function () { box.remove(); }, 8000);
  }

  // Spec 71: the last perek of a ספר was just marked (only when SIYUM_ENABLED)
  function celebrate(siyum) {
    var box = document.createElement('div');
    box.className = 'siyum-toast';
    box.setAttribute('role', 'status');
    var title = document.createElement('strong');
    title.setAttribute('lang', 'he');
    title.textContent = 'מזל טוב! ';
    box.appendChild(title);
    box.appendChild(document.createTextNode(
      'You finished ' + (siyum.title || 'the sefer') + '. '));
    var link = document.createElement('a');
    link.href = siyum.url;
    link.textContent = 'Your certificate';
    box.appendChild(link);
    document.body.appendChild(box);
    window.setTimeout(function () { box.remove(); }, 20000);
  }

  function setUpLearned(pill, learned) {
    var id = Number(pill.getAttribute('data-recording-id'));
    var button = pill.querySelector('[data-learned-button]');
    showLearned(pill, learned);
    button.addEventListener('click', function () {
      button.disabled = true;
      api.post('/accounts/progress/learned/', { recording: id, day: api.localDay() })
        .then(function (result) {
          button.disabled = false;
          if (!result) {
            return;
          }
          pill.classList.remove('learned-nudge');
          showLearned(pill, result);
          // Spec 62: the perek's recap and cards (flashcards.js) show now
          document.dispatchEvent(new CustomEvent('ts:learned', { detail: { recording: id } }));
          if (result.siyum) {
            celebrate(result.siyum);
          }
          toast(pill, function () {
            api.post('/accounts/progress/learned/undo/', { recording: id })
              .then(function (after) {
                if (after) {
                  showLearned(pill, after);
                }
              });
          });
        });
    });
  }

  function start() {
    if (!api || !api.maybeSignedIn()) {
      return;
    }
    var audios = Array.prototype.slice.call(
      document.querySelectorAll('audio[data-recording-id]'));
    var pills = Array.prototype.slice.call(
      document.querySelectorAll('[data-learned][data-recording-id]'));
    var ids = audios.map(function (a) { return a.getAttribute('data-recording-id'); })
      .concat(pills.map(function (p) { return p.getAttribute('data-recording-id'); }));
    ids = ids.filter(function (id, i) { return id && ids.indexOf(id) === i; });
    if (!ids.length) {
      return;
    }
    api.get('/accounts/progress/?recordings=' + ids.join(',')).then(function (data) {
      if (!data) {
        return;
      }
      var trackers = audios.map(function (audio) { return new Tracker(audio); });
      trackers.forEach(function (t) {
        var saved = data.positions[String(t.id)];
        if (saved && saved.resumable) {
          t.offerResume(saved);
        }
      });
      window.addEventListener('pagehide', function () {
        trackers.forEach(function (t) {
          if (t.playingSince !== null) {
            t.save(true);
          }
        });
      });
      pills.forEach(function (pill) {
        setUpLearned(pill, data.learned[pill.getAttribute('data-recording-id')]);
      });
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }
})();
