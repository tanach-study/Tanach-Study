/*
 * What the player dock remembers between pages (web/static/web/js/dock.js).
 *
 * One record, under one key ("ts.dock") in localStorage, always overwritten: the
 * recording in the dock, where it is and whether it is playing. It is never a list
 * and never one key per recording. Every read validates it (version, exactly the
 * known fields, plausible values, not stale) and deletes it when it is not valid,
 * and every write is validated too, so a bad or old value cannot be used.
 *
 * Plain JavaScript that runs in the page (window.tsDockStore) and under Node for
 * the tests in web/jstests/.
 */
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  } else {
    root.tsDockStore = api;
  }
})(this, function () {
  'use strict';

  var KEY = 'ts.dock';
  var TAB_KEY = 'ts.tab';
  var VERSION = 1;
  var MAX_AGE_MS = 24 * 60 * 60 * 1000; // a day: older than this is forgotten
  var MAX_SKEW_MS = 5 * 60 * 1000; // a clock that is a little ahead
  var MAX_POSITION = 24 * 60 * 60; // seconds

  var FIELDS = ['v', 'src', 'title', 'teacher', 'recording', 'pageUrl', 'nextUrl',
    'position', 'playing', 'advance', 'owner', 'updatedAt'];

  function isString(value, max) {
    return typeof value === 'string' && value.length <= max;
  }

  // A path on this site ("/tanach-study/..."), or nothing
  function isPath(value) {
    return isString(value, 512) && (value === '' || /^\/(?!\/)\S*$/.test(value));
  }

  function isMediaAddress(value) {
    if (!isString(value, 2048) || value === '') {
      return false;
    }
    try {
      var url = new URL(value);
      return url.protocol === 'https:' || url.protocol === 'http:';
    } catch (e) {
      return false;
    }
  }

  // Is this exactly a record this version wrote, with sane values, and not stale?
  function valid(record, now) {
    if (!record || typeof record !== 'object' || Array.isArray(record)) {
      return false;
    }
    var keys = Object.keys(record);
    if (keys.length !== FIELDS.length) {
      return false;
    }
    for (var i = 0; i < FIELDS.length; i++) {
      if (!Object.prototype.hasOwnProperty.call(record, FIELDS[i])) {
        return false;
      }
    }
    return record.v === VERSION &&
      isMediaAddress(record.src) &&
      isString(record.title, 300) &&
      isString(record.teacher, 300) &&
      typeof record.recording === 'string' && /^(\d{1,12})?$/.test(record.recording) &&
      isPath(record.pageUrl) &&
      isPath(record.nextUrl) &&
      typeof record.position === 'number' && isFinite(record.position) &&
      record.position >= 0 && record.position <= MAX_POSITION &&
      typeof record.playing === 'boolean' &&
      typeof record.advance === 'boolean' &&
      typeof record.owner === 'string' && /^[a-z0-9]{6,32}$/.test(record.owner) &&
      typeof record.updatedAt === 'number' && isFinite(record.updatedAt) &&
      record.updatedAt >= now - MAX_AGE_MS && record.updatedAt <= now + MAX_SKEW_MS;
  }

  function clear(storage) {
    try {
      storage.removeItem(KEY);
    } catch (e) {
      // Storage switched off: there is nothing to forget
    }
  }

  // The record, or null. A value that is not valid is deleted on the way.
  function read(storage, now) {
    var raw;
    try {
      raw = storage.getItem(KEY);
    } catch (e) {
      return null;
    }
    if (raw === null || raw === undefined) {
      return null;
    }
    var record = null;
    try {
      record = JSON.parse(raw);
    } catch (e) {
      record = null;
    }
    if (!valid(record, now)) {
      clear(storage);
      return null;
    }
    return record;
  }

  // Overwrite the one record. `fields` are the ones the dock knows; the version and
  // time are added here. Returns the record, or null if it was not valid (nothing is
  // written then, and what was there is removed rather than left to go stale).
  function write(storage, fields, now) {
    var record = {
      v: VERSION,
      src: fields.src,
      title: fields.title,
      teacher: fields.teacher,
      recording: fields.recording || '',
      pageUrl: fields.pageUrl || '',
      nextUrl: fields.nextUrl || '',
      position: Math.max(0, Math.floor(fields.position || 0)),
      playing: !!fields.playing,
      advance: !!fields.advance,
      owner: fields.owner,
      updatedAt: now
    };
    if (!valid(record, now)) {
      clear(storage);
      return null;
    }
    try {
      storage.setItem(KEY, JSON.stringify(record));
    } catch (e) {
      return null; // full or switched off: the dock just does not come back
    }
    return record;
  }

  // An id for this browser tab, kept for the life of the tab (sessionStorage), so
  // the dock can tell which tab wrote the record
  function tabId(session) {
    var id = null;
    try {
      id = session.getItem(TAB_KEY);
    } catch (e) {
      id = null;
    }
    if (typeof id !== 'string' || !/^[a-z0-9]{6,32}$/.test(id)) {
      id = Math.random().toString(36).slice(2, 12).padEnd(6, '0');
      try {
        session.setItem(TAB_KEY, id);
      } catch (e) {
        // A tab that cannot remember its id gets a new one on each page: it just
        // never counts as the writer after a navigation
      }
    }
    return id;
  }

  return {
    KEY: KEY,
    VERSION: VERSION,
    MAX_AGE_MS: MAX_AGE_MS,
    valid: valid,
    read: read,
    write: write,
    clear: clear,
    tabId: tabId
  };
});
