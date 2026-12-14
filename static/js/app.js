// Small behaviours only. Business rules live in the Python services.
(function () {
  "use strict";

  // Open the shared modal once HTMX has loaded its content.
  document.addEventListener("htmx:afterSwap", function (event) {
    if (event.target.id === "modal-content") {
      bootstrap.Modal.getOrCreateInstance(document.getElementById("modal")).show();
    }
  });

  // Slow forms: show that work has started and prevent a second click.
  document.addEventListener("submit", function (event) {
    const button = event.target.querySelector("button[data-busy]");
    if (button) {
      button.dataset.label = button.textContent;
      button.textContent = button.dataset.busy;
      button.disabled = true;
    }
  });
  // Going back can restore the page exactly as it was left, so undo that.
  window.addEventListener("pageshow", function () {
    document.querySelectorAll("button[data-busy][data-label]").forEach(function (button) {
      button.textContent = button.dataset.label;
      button.disabled = false;
    });
  });

  // A failed HTMX request would otherwise look like nothing happened.
  function showError(text) {
    const toast = document.getElementById("error-toast");
    toast.querySelector(".toast-body").textContent = text;
    bootstrap.Toast.getOrCreateInstance(toast).show();
  }
  document.addEventListener("htmx:responseError", function (event) {
    showError(
      event.detail.xhr.status === 403
        ? "You don't have permission to do that."
        : "Something went wrong. Reload the page and try again."
    );
  });
  document.addEventListener("htmx:sendError", function () {
    showError("The server couldn't be reached. Check that it is running.");
  });
})();
