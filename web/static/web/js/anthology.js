/* The teachers' anthology on the פסוקים (spec 65).
 *
 * The page lists the insights under Go deeper (that is what shows without
 * script). This puts a small marker at the start of each pasuk that has one; a
 * tap opens a side panel (a bottom sheet on a phone) with those insights. The
 * panel is closed by default (J26a). "Listen" plays the class from the moment
 * the insight comes from, when that recording is on the page.
 */
(function () {
  "use strict";
  var source = document.querySelector("[data-anthology]");
  if (!source) return;
  var items = Array.prototype.slice.call(source.querySelectorAll("[data-insight]"));
  if (!items.length) return;
  document.documentElement.classList.add("js-anthology");

  var panel = document.createElement("aside");
  panel.className = "anthology-panel";
  panel.hidden = true;
  panel.setAttribute("role", "dialog");
  panel.setAttribute("aria-label", source.getAttribute("data-t-title") || "");
  var header = document.createElement("header");
  var title = document.createElement("h5");
  title.textContent = source.getAttribute("data-t-title") || "";
  var close = document.createElement("button");
  close.type = "button";
  close.className = "btn-flat";
  close.textContent = source.getAttribute("data-t-close") || "Close";
  close.addEventListener("click", function () { hide(); });
  header.appendChild(title);
  header.appendChild(close);
  var list = document.createElement("ul");
  list.className = "anthology-list";
  panel.appendChild(header);
  panel.appendChild(list);
  document.body.appendChild(panel);
  var opener = null;

  function hide() {
    panel.hidden = true;
    if (opener) opener.focus();
  }
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && !panel.hidden) hide();
  });

  function covers(item, verse) {
    var start = Number(item.getAttribute("data-verse-start"));
    var end = Number(item.getAttribute("data-verse-end")) || start;
    return verse >= start && verse <= end;
  }

  function show(verse, button) {
    list.innerHTML = "";
    items.forEach(function (item) {
      if (covers(item, verse)) list.appendChild(item.cloneNode(true));
    });
    opener = button;
    panel.hidden = false;
    close.focus();
  }

  var marked = {};
  items.forEach(function (item) {
    var start = Number(item.getAttribute("data-verse-start"));
    var end = Number(item.getAttribute("data-verse-end")) || start;
    for (var v = start; v <= end; v++) marked[v] = true;
  });
  document.querySelectorAll(".verse[data-verse]").forEach(function (verse) {
    var n = Number(verse.getAttribute("data-verse"));
    if (!marked[n]) return;
    var target = verse.querySelector("b") || verse;
    var button = document.createElement("button");
    button.type = "button";
    button.className = "anthology-marker";
    button.setAttribute("aria-label", (source.getAttribute("data-t-marker") || "") + " " + n);
    button.textContent = "◆";
    button.addEventListener("click", function () { show(n, button); });
    target.parentNode.insertBefore(button, target);
  });

  document.addEventListener("click", function (e) {
    var link = e.target.closest ? e.target.closest("[data-insight-listen]") : null;
    if (!link) return;
    var audio = document.querySelector('audio[data-recording-id="' + link.getAttribute("data-recording-id") + '"]');
    if (!audio) return;
    e.preventDefault();
    var at = Number(link.getAttribute("data-at")) || 0;
    try {
      audio.currentTime = at;
    } catch (err) {
      audio.addEventListener("loadedmetadata", function once() {
        audio.removeEventListener("loadedmetadata", once);
        audio.currentTime = at;
      });
    }
    audio.play();
  });
})();
