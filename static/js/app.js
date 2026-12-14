// Small behaviours only. Business rules live in the Python services.
(function () {
  "use strict";

  // Open the shared modal once HTMX has loaded its content.
  document.addEventListener("htmx:afterSwap", function (event) {
    if (event.target.id === "modal-content") {
      bootstrap.Modal.getOrCreateInstance(document.getElementById("modal")).show();
    }
  });

  // Background behind icon previews. Remembered, because it suits the icon set being worked on.
  function showPreviewBackground(name) {
    document.body.dataset.previewBackground = name;
    document.querySelectorAll("[data-preview]").forEach(function (button) {
      const chosen = button.dataset.preview === name;
      button.classList.toggle("active", chosen);
      button.setAttribute("aria-pressed", chosen);
    });
  }
  function restorePreviewBackground() {
    showPreviewBackground(localStorage.getItem("previewBackground") || "transparent");
  }
  document.addEventListener("click", function (event) {
    const background = event.target.closest("[data-preview]");
    if (background) {
      localStorage.setItem("previewBackground", background.dataset.preview);
      showPreviewBackground(background.dataset.preview);
    }
    const filler = event.target.closest("[data-fill]");
    if (filler) {
      const field = document.querySelector(filler.dataset.fill);
      field.value = filler.dataset.value;
      field.focus();
    }
  });
  document.addEventListener("htmx:afterSettle", restorePreviewBackground);
  restorePreviewBackground();

  // Selecting icons in the library.
  function updateSelection(form) {
    const boxes = Array.from(form.querySelectorAll("input[name=ids]"));
    const everything = form.querySelector("[data-select-everything]");
    const all = Boolean(everything && everything.checked);
    boxes.forEach(function (box) {
      box.disabled = all;
    });
    const count = boxes.filter((box) => box.checked).length;
    const page = form.querySelector("[data-select-page]");
    page.checked = count > 0 && count === boxes.length;
    page.indeterminate = count > 0 && count < boxes.length;
    form.querySelector("[data-select-count]").textContent = all
      ? "Everything found is selected"
      : count + " selected";
  }
  document.addEventListener("change", function (event) {
    const form = event.target.closest("[data-select]");
    if (!form || !form.querySelector("[data-select-page]")) return;
    if (event.target.matches("[data-select-page]")) {
      form.querySelectorAll("input[name=ids]").forEach(function (box) {
        box.checked = event.target.checked;
      });
    }
    updateSelection(form);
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
