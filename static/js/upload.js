// Sends an upload in small batches, then asks the server to unpack ZIP files step by step.
// Everything is checked on the server; this only moves files and shows progress.
(function () {
  "use strict";

  const BATCH_FILES = 20;
  const BATCH_BYTES = 20 * 1024 * 1024;

  function post(url, body) {
    const token = document.querySelector("[name=csrfmiddlewaretoken]").value;
    return fetch(url, {
      method: "POST",
      body: body,
      headers: { "X-CSRFToken": token, Accept: "application/json" },
    }).then(async function (response) {
      if (response.redirected) throw new Error("You have been logged out. Log in and try again.");
      const type = response.headers.get("Content-Type") || "";
      const content = type.includes("json") ? await response.json() : {};
      if (response.ok) return content;
      const error = new Error(content.error || "The server stopped with an error.");
      error.fields = content.errors;
      throw error;
    });
  }

  async function workUntilFinished(url, report) {
    for (;;) {
      const state = await post(url, new FormData());
      report(state);
      if (state.finished) return;
    }
  }

  // An unfinished upload, opened again later.
  const continueForm = document.getElementById("continue-form");
  if (continueForm) {
    continueForm.addEventListener("submit", function (event) {
      event.preventDefault();
      const button = continueForm.querySelector("button");
      workUntilFinished(continueForm.action, function (state) {
        button.textContent = state.done + " of " + state.total;
      })
        .catch(function (error) {
          window.alert(error.message);
        })
        .finally(function () {
          window.location.reload();
        });
    });
    return;
  }

  const form = document.getElementById("upload-form");
  const picker = document.getElementById("id_files");
  const folderPicker = document.getElementById("id_folder");
  const zone = document.getElementById("drop-zone");
  const chosen = document.getElementById("chosen");
  let queue = []; // [{path, file}]

  if ("webkitdirectory" in folderPicker) {
    folderPicker.disabled = false;
    document.getElementById("folder-label").hidden = false;
  }

  function add(entries) {
    queue = queue.concat(entries);
    const bytes = queue.reduce((sum, entry) => sum + entry.file.size, 0);
    chosen.textContent =
      queue.length +
      (queue.length === 1 ? " file, " : " files, ") +
      (bytes / 1024 / 1024).toFixed(1) +
      " MB";
  }
  function addFromPicker(event) {
    add(
      Array.from(event.target.files, (file) => ({
        path: file.webkitRelativePath || file.name,
        file: file,
      }))
    );
    event.target.value = ""; // so the same files can be chosen again
  }
  picker.addEventListener("change", addFromPicker);
  folderPicker.addEventListener("change", addFromPicker);

  // Dropped folders have to be read entry by entry.
  async function readEntry(entry) {
    if (entry.isFile) {
      const file = await new Promise((resolve, reject) => entry.file(resolve, reject));
      return [{ path: entry.fullPath.replace(/^\//, ""), file: file }];
    }
    const reader = entry.createReader();
    const found = [];
    for (;;) {
      // The browser returns at most 100 entries at a time.
      const some = await new Promise((resolve, reject) => reader.readEntries(resolve, reject));
      if (!some.length) return found;
      for (const child of some) found.push(...(await readEntry(child)));
    }
  }
  ["dragenter", "dragover"].forEach(function (name) {
    zone.addEventListener(name, function (event) {
      event.preventDefault();
      zone.classList.add("dragging");
    });
  });
  ["dragleave", "drop"].forEach(function (name) {
    zone.addEventListener(name, function (event) {
      event.preventDefault();
      zone.classList.remove("dragging");
    });
  });
  zone.addEventListener("drop", async function (event) {
    // Entries must all be taken before the first await; the list is emptied afterwards.
    const entries = Array.from(event.dataTransfer.items || [])
      .map((item) => item.webkitGetAsEntry && item.webkitGetAsEntry())
      .filter(Boolean);
    const plain = Array.from(event.dataTransfer.files, (file) => ({ path: file.name, file: file }));
    if (!entries.length) return add(plain);
    for (const entry of entries) add(await readEntry(entry));
  });

  function batches() {
    const result = [];
    let batch = [];
    let bytes = 0;
    queue.forEach(function (entry) {
      if (batch.length && (batch.length >= BATCH_FILES || bytes + entry.file.size > BATCH_BYTES)) {
        result.push(batch);
        batch = [];
        bytes = 0;
      }
      batch.push(entry);
      bytes += entry.file.size;
    });
    if (batch.length) result.push(batch);
    return result;
  }

  function showErrors(error) {
    const box = document.getElementById("form-errors");
    box.className = "alert alert-danger";
    box.setAttribute("role", "alert");
    const messages = error.fields ? Object.values(error.fields).flat() : [error.message];
    box.textContent = messages.join(" ");
    box.scrollIntoView({ block: "center" });
  }

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    if (!queue.length) return showErrors(new Error("Choose at least one file."));
    const start = document.getElementById("start");
    start.disabled = true;
    let urls;
    try {
      const details = new FormData(form);
      details.delete("files");
      urls = await post(form.action || window.location.href, details);
    } catch (error) {
      start.disabled = false;
      return showErrors(error);
    }

    const text = document.getElementById("progress-text");
    const bar = document.getElementById("progress-bar");
    form.hidden = true;
    document.getElementById("upload-progress").hidden = false;
    const warn = (leaving) => leaving.preventDefault();
    window.addEventListener("beforeunload", warn);
    try {
      let sent = 0;
      for (const batch of batches()) {
        const body = new FormData();
        batch.forEach(function (entry) {
          body.append("files", entry.file);
          body.append("paths", entry.path);
        });
        text.textContent = "Uploading: " + sent + " of " + queue.length + " files";
        await post(urls.files, body);
        sent += batch.length;
        bar.value = (100 * sent) / queue.length;
      }
      await workUntilFinished(urls.work, function (state) {
        if (!state.total) return;
        text.textContent = "Adding icons: " + state.done + " of " + state.total;
        bar.value = (100 * state.done) / state.total;
      });
      window.removeEventListener("beforeunload", warn);
      window.location.href = urls.page;
    } catch (error) {
      window.removeEventListener("beforeunload", warn);
      text.className = "alert alert-danger";
      text.textContent = error.message + " Files sent before this were kept.";
      const link = document.getElementById("retry");
      link.href = urls.page;
      link.hidden = false;
    }
  });
})();
