/* Structure overlays (spec 67). Off by default; a button lays one structure over
 * the verses: each unit gets a coloured border (the pair A and A' share a colour)
 * and, on its first verse, a label with its letter in the outer margin (the left
 * side in the Hebrew text). "Off" takes everything away again, leaving the plain
 * text exactly as the page drew it. The credit shows while a structure is on. */
(function () {
  "use strict";
  var root = document.querySelector("[data-structures]");
  var data = document.getElementById("structures-data");
  if (!root || !data) return;
  var overlays = JSON.parse(data.textContent || "[]");
  var credit = root.querySelector("[data-structure-credit]");
  var buttons = root.querySelectorAll(".structure-toggle");
  var COLOURS = ["#00748d", "#c0392b", "#8e44ad", "#d35400", "#27ae60", "#2c3e50", "#b7950b", "#16a085"];

  function clear() {
    document.querySelectorAll(".structure-label").forEach(function (el) { el.remove(); });
    document.querySelectorAll(".verse[data-structure-unit]").forEach(function (el) {
      el.removeAttribute("data-structure-unit");
      el.style.removeProperty("--structure-colour");
      el.classList.remove("structure-unit", "structure-start");
    });
    credit.hidden = true;
    credit.textContent = "";
  }

  function apply(overlay) {
    clear();
    var bases = [];
    overlay.segments.forEach(function (segment, index) {
      if (bases.indexOf(segment.base) < 0) bases.push(segment.base);
      var colour = COLOURS[bases.indexOf(segment.base) % COLOURS.length];
      for (var v = segment.start; v <= segment.end; v++) {
        document.querySelectorAll('.verse[data-verse="' + v + '"]').forEach(function (el) {
          el.setAttribute("data-structure-unit", String(index));
          el.classList.add("structure-unit");
          el.style.setProperty("--structure-colour", colour);
          if (v === segment.start) {
            el.classList.add("structure-start");
            var label = document.createElement("span");
            label.className = "structure-label";
            label.textContent = segment.letter + (segment.label ? " · " + segment.label : "");
            el.insertBefore(label, el.firstChild);
          }
        });
      }
    });
    credit.textContent = "";
    var text = overlay.title + ", " + (overlay.credit || overlay.source);
    if (overlay.url) {
      var link = document.createElement("a");
      link.href = overlay.url;
      link.target = "_blank";
      link.rel = "noopener";
      link.textContent = text;
      credit.appendChild(link);
    } else {
      credit.textContent = text;
    }
    credit.hidden = false;
  }

  buttons.forEach(function (button) {
    button.addEventListener("click", function () {
      buttons.forEach(function (b) { b.setAttribute("aria-pressed", String(b === button)); });
      var id = Number(button.getAttribute("data-structure-id"));
      var overlay = overlays.filter(function (o) { return o.id === id; })[0];
      if (overlay) apply(overlay); else clear();
    });
  });
})();
