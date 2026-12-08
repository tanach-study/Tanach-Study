// Tiny catalog for strings JavaScript writes. Django prints each one as a
// data-* attribute on #ts-i18n (in the language of the page). Placeholders
// are {name}.
(function (global) {
  "use strict";
  var catalog;
  function load() {
    if (catalog) return catalog;
    catalog = {};
    var node = document.getElementById("ts-i18n");
    if (!node) return catalog;
    Array.prototype.forEach.call(node.attributes, function (attr) {
      if (attr.name.indexOf("data-") !== 0) return;
      catalog[attr.name.slice(5).replace(/-/g, "_")] = attr.value;
    });
    return catalog;
  }
  global.tsT = function (key, vars) {
    var template = load()[key] || "";
    Object.keys(vars || {}).forEach(function (name) {
      template = template.split("{" + name + "}").join(String(vars[name]));
    });
    return template;
  };
})(window);
