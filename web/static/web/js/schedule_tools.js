// The calendar link is selected on a click, ready to copy
document.querySelectorAll("[data-select-all]").forEach((input) => {
  input.addEventListener("focus", () => input.select());
});
