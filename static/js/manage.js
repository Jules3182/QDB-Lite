const byId = (id) => document.getElementById(id);
const form = byId("quote-form");
const fields = ["text", "author", "year", "source", "notes"];
const TOKEN_KEY = "qdb-api-token";
let editingId = null;

function showEditor() {
  byId("login-panel").hidden = true;
  byId("editor-panel").hidden = false;
  loadQuotes();
}

function showLogin(message = "") {
  sessionStorage.removeItem(TOKEN_KEY);
  byId("editor-panel").hidden = true;
  byId("login-panel").hidden = false;
  byId("login-message").textContent = message;
}

async function request(path, options = {}) {
  const token = sessionStorage.getItem(TOKEN_KEY);
  return fetch(path, {
    ...options,
    headers: { ...(options.body ? { "Content-Type": "application/json" } : {}), ...(token ? { "Authorization": `Bearer ${token}` } : {}), ...options.headers },
  });
}

function renderQuotes(quotes) {
  const list = byId("quote-list");
  list.replaceChildren();
  byId("count").textContent = `${quotes.length} ${quotes.length === 1 ? "quote" : "quotes"}`;
  byId("empty-state").hidden = quotes.length !== 0;
  for (const quote of quotes) {
    const card = document.createElement("article");
    card.className = "quote-card";
    const text = document.createElement("p");
    text.className = "quote-text";
    text.textContent = `“${quote.text}”`;
    const author = document.createElement("p");
    author.className = "quote-author";
    author.textContent = `— ${quote.author}`;
    const meta = document.createElement("p");
    meta.className = "quote-meta";
    meta.textContent = [quote.year, quote.source, quote.notes].filter(Boolean).join(" · ");
    const actions = document.createElement("div");
    actions.className = "quote-actions";
    const edit = document.createElement("button");
    edit.type = "button";
    edit.textContent = "Edit details";
    edit.addEventListener("click", () => editQuote(quote));
    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "Delete";
    remove.addEventListener("click", () => deleteQuote(quote));
    actions.append(edit, remove);
    card.append(text, author, meta, actions);
    list.append(card);
  }
}

async function loadQuotes() {
  try {
    const response = await fetch("/api/quotes?limit=500");
    if (!response.ok) {
      byId("form-message").textContent = "Could not load the quote collection.";
      return;
    }
    renderQuotes(await response.json());
  } catch (_) {
    byId("form-message").textContent = "Could not connect to QDB-Lite.";
  }
}

function editQuote(quote) {
  editingId = quote.id;
  for (const key of fields) form.elements[key].value = quote[key] || "";
  byId("form-title").textContent = "Edit quote";
  byId("save-button").innerHTML = 'Save changes <span aria-hidden="true"><i class="fa-solid fa-floppy-disk"></i></span>';
  byId("cancel-edit").hidden = false;
  byId("form-message").textContent = "Editing quote details.";
  byId("quote-form").scrollIntoView({ behavior: "smooth", block: "start" });
}

function resetForm() {
  editingId = null;
  form.reset();
  byId("form-title").textContent = "Add a quote";
  byId("save-button").innerHTML = 'Save quote <span aria-hidden="true"><i class="fa-solid fa-floppy-disk"></i></span>';
  byId("cancel-edit").hidden = true;
}

async function deleteQuote(quote) {
  if (!window.confirm(`Delete this quote by ${quote.author}?`)) return;
  try {
    const response = await request(`/api/quotes/${quote.id}`, { method: "DELETE" });
    const result = await response.json();
    if (!response.ok) {
      byId("form-message").textContent = result.error || "Could not delete quote.";
      if (response.status === 401 || response.status === 503) showLogin(result.error);
      return;
    }
    if (editingId === quote.id) resetForm();
    byId("form-message").textContent = "Quote deleted.";
    await loadQuotes();
  } catch (_) {
    byId("form-message").textContent = "Could not connect to QDB-Lite.";
  }
}

byId("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const token = byId("login-token").value.trim();
  byId("login-message").textContent = "Signing in…";
  try {
    const response = await fetch("/api/auth", { method: "POST", headers: { "Authorization": `Bearer ${token}` } });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Sign in failed.");
    sessionStorage.setItem(TOKEN_KEY, token);
    byId("login-token").value = "";
    showEditor();
  } catch (error) {
    byId("login-message").textContent = error.message;
  }
});

byId("logout-button").addEventListener("click", () => showLogin("You have signed out."));
byId("cancel-edit").addEventListener("click", resetForm);

const importPanel = byId("import-panel");
byId("toggle-import").addEventListener("click", (event) => {
  importPanel.hidden = !importPanel.hidden;
  event.currentTarget.setAttribute("aria-expanded", String(!importPanel.hidden));
  byId("local-import-panel").hidden = true;
  byId("toggle-local-import").setAttribute("aria-expanded", "false");
});

importPanel.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = byId("import-button");
  const message = byId("import-message");
  button.disabled = true;
  message.textContent = "Fetching and importing CSV…";
  try {
    const response = await request("/api/import/csv", {
      method: "POST",
      body: JSON.stringify({ url: byId("csv-url").value.trim() }),
    });
    const result = await response.json();
    if (!response.ok) {
      if (response.status === 401 || response.status === 503) {
        showLogin(result.error || "Please sign in again.");
        return;
      }
      throw new Error(result.error || "CSV import failed.");
    }
    message.textContent = `Imported ${result.imported}; skipped ${result.duplicates} duplicates and ${result.invalid} invalid rows.`;
    await loadQuotes();
  } catch (error) {
    message.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

const localImportPanel = byId("local-import-panel");
byId("toggle-local-import").addEventListener("click", (event) => {
  localImportPanel.hidden = !localImportPanel.hidden;
  event.currentTarget.setAttribute("aria-expanded", String(!localImportPanel.hidden));
  importPanel.hidden = true;
  byId("toggle-import").setAttribute("aria-expanded", "false");
});

localImportPanel.addEventListener("submit", async (event) => {
  event.preventDefault();
  const file = byId("csv-file").files[0];
  const button = byId("local-import-button");
  const message = byId("local-import-message");
  if (!file) return;
  if (file.size > 2 * 1024 * 1024) {
    message.textContent = "CSV files are limited to 2 MiB.";
    return;
  }
  button.disabled = true;
  message.textContent = "Uploading and importing CSV…";
  try {
    const response = await request("/api/import/csv-file", {
      method: "POST",
      body: file,
      headers: { "Content-Type": "text/csv; charset=utf-8" },
    });
    const result = await response.json();
    if (!response.ok) {
      if (response.status === 401 || response.status === 503) {
        showLogin(result.error || "Please sign in again.");
        return;
      }
      throw new Error(result.error || "CSV import failed.");
    }
    message.textContent = `Imported ${result.imported}; skipped ${result.duplicates} duplicates and ${result.invalid} invalid rows.`;
    localImportPanel.reset();
    await loadQuotes();
  } catch (error) {
    message.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const wasEditing = editingId !== null;
  const payload = Object.fromEntries(fields.map((key) => [key, form.elements[key].value.trim()]));
  byId("form-message").textContent = "Saving…";
  try {
    const response = await request(editingId ? `/api/quotes/${editingId}` : "/api/quotes", {
      method: editingId ? "PATCH" : "POST",
      body: JSON.stringify(payload),
    });
    const result = await response.json();
    if (!response.ok) {
      byId("form-message").textContent = result.error || "Could not save quote.";
      if (response.status === 401 || response.status === 503) showLogin(result.error);
      return;
    }
    resetForm();
    byId("form-message").textContent = wasEditing ? "Quote updated." : "Quote added.";
    await loadQuotes();
  } catch (_) {
    byId("form-message").textContent = "Could not connect to QDB-Lite.";
  }
});

const savedToken = sessionStorage.getItem(TOKEN_KEY);
if (savedToken) {
  fetch("/api/auth", { method: "POST", headers: { "Authorization": `Bearer ${savedToken}` } })
    .then((response) => response.ok ? showEditor() : showLogin("Your sign-in expired. Please sign in again."))
    .catch(() => showLogin("Could not verify your sign-in."));
}
