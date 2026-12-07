// The Print button on the print pages (a button, so no inline script is needed)
document.querySelectorAll("[data-print]").forEach((button) => {
  button.addEventListener("click", () => window.print());
});
