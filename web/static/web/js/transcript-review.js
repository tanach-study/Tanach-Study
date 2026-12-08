/* The transcript review screen (spec 47, second half; staff only, under /admin/).
 * Every line is editable; Save sends them all back as JSON. Times are integer
 * milliseconds on the wire and m:ss.s in the boxes. */
(function () {
  "use strict";
  var dataNode = document.getElementById("trv-data");
  var list = document.querySelector("[data-trv-lines]");
  if (!dataNode || !list) return;
  var data = JSON.parse(dataNode.textContent);
  var audio = document.querySelector("[data-trv-audio]");
  var saveButton = document.querySelector("[data-trv-save]");
  var stateNode = document.querySelector("[data-trv-state]");
  var statusNode = document.querySelector("[data-trv-status]");
  var follow = document.querySelector("[data-trv-follow]");
  var rate = document.querySelector("[data-trv-rate]");
  var editable = !!data.editable;
  var version = data.version;
  var dirty = false;
  var current = -1;

  function csrf() {
    var input = document.querySelector("input[name=csrfmiddlewaretoken]");
    return input ? input.value : "";
  }

  function fmt(ms) {
    var s = Math.max(0, ms) / 1000;
    var h = Math.floor(s / 3600);
    var m = Math.floor((s % 3600) / 60);
    var rest = (s % 60).toFixed(1);
    if (rest.length < 4) rest = "0" + rest;
    return (h ? h + ":" + String(m).padStart(2, "0") : String(m)) + ":" + rest;
  }

  function parse(text) {
    var parts = String(text).trim().split(":");
    if (!parts.length || parts.length > 3) return NaN;
    var total = 0;
    for (var i = 0; i < parts.length; i++) {
      var n = Number(parts[i]);
      if (parts[i] === "" || isNaN(n) || n < 0) return NaN;
      total = total * 60 + n;
    }
    return Math.round(total * 1000);
  }

  function say(text, bad) {
    if (!stateNode) return;
    stateNode.textContent = text;
    stateNode.classList.toggle("is-bad", !!bad);
  }

  function setDirty(value) {
    dirty = value;
    if (saveButton) saveButton.disabled = !value;
    if (value) say("Unsaved changes");
  }

  function field(cls, value, label, attrs) {
    var input = document.createElement("input");
    input.className = cls;
    input.value = value;
    input.setAttribute("aria-label", label);
    input.readOnly = !editable;
    Object.keys(attrs || {}).forEach(function (k) { input.setAttribute(k, attrs[k]); });
    return input;
  }

  function row(line) {
    var li = document.createElement("li");
    li.className = "trv-line";
    var play = document.createElement("button");
    play.type = "button";
    play.className = "trv-play";
    play.title = "Play from here";
    play.setAttribute("aria-label", "Play from " + fmt(line.start_ms));
    play.textContent = "▶";
    var times = document.createElement("div");
    times.className = "trv-times";
    times.append(
      field("trv-start", fmt(line.start_ms), "Start", { inputmode: "decimal", dir: "ltr" }),
      field("trv-end", fmt(line.end_ms), "End", { inputmode: "decimal", dir: "ltr" })
    );
    var text = document.createElement("textarea");
    text.className = "trv-text";
    text.value = line.text;
    text.dir = "auto";
    text.rows = 2;
    text.readOnly = !editable;
    text.setAttribute("aria-label", "Text");
    var extra = document.createElement("div");
    extra.className = "trv-extra";
    extra.append(
      field("trv-speaker", line.speaker || "", "Speaker", { placeholder: "speaker", dir: "auto" }),
      field("trv-ref", line.verse_ref || "", "Pasuk quoted", { placeholder: "pasuk, e.g. 6:11", dir: "ltr" })
    );
    li.append(play, times, text, extra);
    if (editable) {
      var tools = document.createElement("div");
      tools.className = "trv-tools";
      [["split", "Split at the cursor (Alt+S)"], ["merge", "Merge with the next line (Alt+M)"], ["delete", "Delete this line"]].forEach(function (pair) {
        var b = document.createElement("button");
        b.type = "button";
        b.dataset.act = pair[0];
        b.textContent = pair[0][0].toUpperCase() + pair[0].slice(1);
        b.title = pair[1];
        tools.append(b);
      });
      li.append(tools);
    }
    return li;
  }

  function rows() { return Array.prototype.slice.call(list.children); }

  function read(li) {
    return {
      start_ms: parse(li.querySelector(".trv-start").value),
      end_ms: parse(li.querySelector(".trv-end").value),
      text: li.querySelector(".trv-text").value,
      speaker: li.querySelector(".trv-speaker").value,
      verse_ref: li.querySelector(".trv-ref").value
    };
  }

  function render(lines) {
    list.textContent = "";
    lines.forEach(function (line) { list.append(row(line)); });
    current = -1;
  }

  function lineOf(node) { return node && node.closest ? node.closest(".trv-line") : null; }

  function seek(li, andPlay) {
    if (!audio || !li) return;
    var ms = parse(li.querySelector(".trv-start").value);
    if (isNaN(ms)) return;
    audio.currentTime = ms / 1000;
    if (andPlay) audio.play();
  }

  function nowMs() { return audio ? Math.round(audio.currentTime * 1000) : 0; }

  function split(li) {
    var text = li.querySelector(".trv-text");
    var line = read(li);
    var at = text.selectionStart || Math.floor(line.text.length / 2);
    var first = line.text.slice(0, at).trim();
    var second = line.text.slice(at).trim();
    if (!first || !second) { say("Put the cursor inside the text to split it", true); return; }
    var cut = nowMs();
    if (!(cut > line.start_ms && cut < line.end_ms)) {
      cut = Math.round(line.start_ms + (line.end_ms - line.start_ms) * (at / line.text.length));
    }
    var a = Object.assign({}, line, { text: first, end_ms: cut });
    var b = Object.assign({}, line, { text: second, start_ms: cut, verse_ref: "" });
    var head = row(a);
    var next = row(b);
    li.replaceWith(head);
    head.after(next);
    next.querySelector(".trv-text").focus();
    setDirty(true);
  }

  function merge(li) {
    var next = li.nextElementSibling;
    if (!next) { say("This is the last line", true); return; }
    var a = read(li), b = read(next);
    var joined = Object.assign({}, a, {
      text: (a.text.trim() + " " + b.text.trim()).trim(),
      end_ms: Math.max(a.end_ms, b.end_ms),
      verse_ref: a.verse_ref || b.verse_ref
    });
    var fresh = row(joined);
    li.replaceWith(fresh);
    next.remove();
    fresh.querySelector(".trv-text").focus();
    setDirty(true);
  }

  function remove(li) {
    var neighbour = li.nextElementSibling || li.previousElementSibling;
    li.remove();
    if (neighbour) neighbour.querySelector(".trv-text").focus();
    setDirty(true);
  }

  function highlight() {
    if (!audio) return;
    var ms = nowMs();
    var all = rows();
    var lo = 0, hi = all.length - 1, found = -1;
    while (lo <= hi) {
      var mid = (lo + hi) >> 1;
      var start = parse(all[mid].querySelector(".trv-start").value);
      if (start <= ms) { found = mid; lo = mid + 1; } else { hi = mid - 1; }
    }
    if (found === current) return;
    if (current >= 0 && all[current]) all[current].classList.remove("is-now");
    current = found;
    if (found < 0) return;
    all[found].classList.add("is-now");
    var active = document.activeElement;
    var typing = active && list.contains(active);
    if (follow && follow.checked && !typing) {
      all[found].scrollIntoView({ block: "center", behavior: "smooth" });
    }
  }

  function save() {
    if (!editable || !saveButton) return;
    var lines = rows().map(read);
    for (var i = 0; i < lines.length; i++) {
      if (isNaN(lines[i].start_ms) || isNaN(lines[i].end_ms)) {
        say("Line " + (i + 1) + ": a time is not like 1:23.4", true);
        rows()[i].querySelector(".trv-start").focus();
        return;
      }
    }
    saveButton.disabled = true;
    say("Saving…");
    fetch(data.save, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
      body: JSON.stringify({ version: version, lines: lines })
    }).then(function (response) {
      return response.json().then(function (body) { return { ok: response.ok, body: body }; });
    }).then(function (result) {
      if (!result.ok) {
        say(result.body.error || "Not saved", true);
        saveButton.disabled = false;
        return;
      }
      version = result.body.version;
      if (statusNode) statusNode.textContent = result.body.status_label;
      dirty = false;
      say("Saved " + result.body.lines + " lines");
    }).catch(function () {
      say("Not saved: no connection", true);
      saveButton.disabled = false;
    });
  }

  render(data.lines);

  list.addEventListener("input", function () { setDirty(true); });
  list.addEventListener("change", function (event) {
    if (event.target.classList.contains("trv-start")) current = -1;
  });
  list.addEventListener("click", function (event) {
    var li = lineOf(event.target);
    if (!li) return;
    if (event.target.classList.contains("trv-play")) { seek(li, true); return; }
    var act = event.target.dataset ? event.target.dataset.act : "";
    if (act === "split") split(li);
    else if (act === "merge") merge(li);
    else if (act === "delete") remove(li);
  });
  if (saveButton) saveButton.addEventListener("click", save);
  if (audio) {
    audio.addEventListener("timeupdate", highlight);
    audio.addEventListener("seeked", highlight);
  }
  if (rate && audio) rate.addEventListener("change", function () { audio.playbackRate = Number(rate.value); });

  // Markers and chapters: a time box left empty takes the audio's time when
  // the form is sent ("Mark pasuk here"); a marker's time button seeks there
  document.querySelectorAll(".trv-sheet form").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (dirty && !window.confirm("Your changes to the lines are not saved. Continue without them?")) {
        event.preventDefault();
        return;
      }
      form.querySelectorAll("[data-trv-now]").forEach(function (input) {
        var row = input.closest("tr");
        var titled = !row || Array.prototype.some.call(
          row.querySelectorAll("input[name^=title]"), function (t) { return t.value.trim(); }
        );
        if (!input.value.trim() && audio && titled) input.value = fmt(nowMs());
      });
      dirty = false;
    });
  });
  document.addEventListener("click", function (event) {
    var target = event.target.closest ? event.target.closest("[data-trv-seek]") : null;
    if (!target || !audio) return;
    audio.currentTime = Number(target.getAttribute("data-trv-seek")) / 1000;
    audio.play();
  });

  var publish = document.querySelector("[data-trv-publish]");
  if (publish) {
    publish.addEventListener("submit", function (event) {
      if (dirty) {
        event.preventDefault();
        say("Save your changes before publishing", true);
      }
    });
  }

  window.addEventListener("beforeunload", function (event) {
    if (dirty) { event.preventDefault(); event.returnValue = ""; }
  });

  document.addEventListener("keydown", function (event) {
    if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === "s") {
      event.preventDefault();
      save();
      return;
    }
    if (!event.altKey || event.ctrlKey || event.metaKey) return;
    var li = lineOf(document.activeElement);
    var code = event.code;
    var done = true;
    if (code === "KeyK" && audio) { if (audio.paused) audio.play(); else audio.pause(); }
    else if (code === "KeyJ" && audio) audio.currentTime = Math.max(0, audio.currentTime - 5);
    else if (code === "KeyL" && audio) audio.currentTime = audio.currentTime + 5;
    else if (code === "Enter" && li) seek(li, true);
    else if ((code === "ArrowDown" || code === "ArrowUp") && (li || rows().length)) {
      var target = li ? (code === "ArrowDown" ? li.nextElementSibling : li.previousElementSibling) : rows()[0];
      if (target) { target.querySelector(".trv-text").focus(); seek(target, false); }
    }
    else if (code === "KeyT" && li && editable && audio) {
      li.querySelector(".trv-start").value = fmt(nowMs());
      var prev = li.previousElementSibling;
      if (prev) prev.querySelector(".trv-end").value = fmt(nowMs());
      setDirty(true);
    }
    else if (code === "KeyS" && li && editable) split(li);
    else if (code === "KeyM" && li && editable) merge(li);
    else done = false;
    if (done) event.preventDefault();
  });
})();
