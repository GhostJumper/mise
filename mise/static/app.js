"use strict";

const $ = (sel) => document.querySelector(sel);
const state = { id: null, version: null, latest: null, theme: localStorage.getItem("theme") || "classic", servings: null, recipe: null, themes: [] };

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: opts.body ? { "Content-Type": "application/json" } : {},
    ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch { /* keep status text */ }
    throw new Error(msg);
  }
  const type = res.headers.get("content-type") || "";
  return type.includes("json") ? res.json() : res.text();
}

function setStatus(msg, kind = "") {
  const el = $("#status");
  if (!msg) { el.hidden = true; return; }
  el.hidden = false;
  el.className = `status ${kind}`;
  el.textContent = msg;
}

function busy(on, msg) {
  for (const id of ["#convertBtn", "#regenBtn", "#saveJsonBtn"]) $(id).disabled = on;
  if (on) setStatus(msg, "busy");
}

function timer(label) {
  const start = Date.now();
  const tick = () => setStatus(`${label} (${Math.round((Date.now() - start) / 1000)} s)`, "busy");
  tick();
  const h = setInterval(tick, 1000);
  return () => clearInterval(h);
}

// --- history --------------------------------------------------------------

async function loadHistory() {
  const items = await api("/api/recipes");
  const ul = $("#history");
  ul.innerHTML = "";
  if (!items.length) {
    ul.innerHTML = '<li class="empty">Noch keine Rezepte.</li>';
    return;
  }
  for (const it of items) {
    const li = document.createElement("li");
    const b = document.createElement("button");
    b.type = "button";
    b.className = it.id === state.id ? "active" : "";
    b.innerHTML = `<span></span><small></small>`;
    b.querySelector("span").textContent = it.title;
    b.querySelector("small").textContent =
      `${new Date(it.updated_at).toLocaleDateString("de-DE")} · ${it.versions} Version${it.versions > 1 ? "en" : ""}`;
    b.onclick = () => openRecipe(it.id);
    li.appendChild(b);
    ul.appendChild(li);
  }
}

// --- themes ---------------------------------------------------------------

function renderThemes() {
  const box = $("#themes");
  box.innerHTML = "";
  for (const t of state.themes) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "theme" + (t.id === state.theme ? " active" : "");
    b.title = t.tagline;
    b.innerHTML = `<span class="sw">${t.swatches.map((c) => `<i style="background:${c}"></i>`).join("")}</span><span></span>`;
    b.lastChild.textContent = t.name;
    b.onclick = async () => {
      state.theme = t.id;
      localStorage.setItem("theme", t.id);
      renderThemes();
      await renderPreview();
      if (state.id) api(`/api/recipes/${state.id}/theme`, { method: "PUT", body: { theme: t.id } }).catch(() => {});
    };
    box.appendChild(b);
  }
}

// --- recipe view ----------------------------------------------------------

function query() {
  const p = new URLSearchParams({ theme: state.theme, version: state.version });
  if (state.servings) p.set("servings", state.servings);
  return p.toString();
}

async function renderPreview() {
  if (!state.id) return;
  $("#preview").innerHTML = await api(`/api/recipes/${state.id}/render?${query()}`);
}

async function renderShoppingList() {
  if (!state.id) return;
  try {
    $("#shoppingListText").value = await api(`/api/recipes/${state.id}/shopping-list?${query()}`);
  } catch (e) {
    setStatus(`Einkaufsliste konnte nicht geladen werden: ${e.message}`, "error");
  }
}

const fmtInt = (n) => Math.round(n).toLocaleString("de-DE");
const fmtDec = (n) => n.toLocaleString("de-DE", { maximumFractionDigits: 2 });

function renderUsage(v) {
  const el = $("#usageInfo");
  el.textContent = "";
  if (!v || v.origin === "manual") { el.hidden = true; return; }
  const u = v.usage;
  const parts = [];
  const add = (label, value, title) => {
    const span = document.createElement("span");
    if (title) span.title = title;
    span.append(`${label} `);
    const b = document.createElement("b");
    b.textContent = value;
    span.append(b);
    parts.push(span);
  };
  add("Modell", u?.model_name || v.model || "Standard");
  if (u) {
    const cached = u.cache_read_tokens + u.cache_write_tokens;
    add("Eingabe", `${fmtInt(u.input_tokens)} Tokens`,
      cached ? `davon ${fmtInt(u.cache_read_tokens)} aus Cache gelesen, ${fmtInt(u.cache_write_tokens)} in Cache geschrieben` : "");
    add("Ausgabe", `${fmtInt(u.output_tokens)} Tokens`);
    add("Premium-Requests", fmtDec(u.premium_requests), "Abrechnung über dein Copilot-Kontingent (Modell-Multiplikator)");
    if (u.ai_credits) add("AI Credits", fmtDec(u.ai_credits));
    add("Dauer", `${fmtDec(u.duration_s)} s`);
    if (u.calls > 1) add("API-Aufrufe", String(u.calls), "inkl. automatischer Wiederholungen bei leerer Antwort");
  }
  parts.forEach((p, i) => { if (i) el.append(" · "); el.append(p); });
  el.hidden = false;
}

async function openRecipe(id, version = null) {
  const data = await api(`/api/recipes/${id}${version ? `?version=${version}` : ""}`);
  state.id = data.id;
  state.version = data.version;
  state.latest = data.versions[data.versions.length - 1].n;
  state.recipe = data.recipe;
  state.servings = data.recipe.servings || null;
  if (data.theme) state.theme = data.theme;
  location.hash = `#/r/${id}`;

  $("#recipeText").value = data.source_text;
  $("#servings").value = state.servings ?? "";
  $("#servings").disabled = !data.recipe.servings;
  $("#jsonEdit").value = JSON.stringify(data.recipe, null, 2);
  $("#feedback").value = "";

  const sel = $("#versionSelect");
  sel.innerHTML = "";
  const origins = { parse: "erstellt", regenerate: "neu generiert", manual: "manuell" };
  for (const v of data.versions) {
    const o = document.createElement("option");
    o.value = v.n;
    o.textContent = `v${v.n} · ${origins[v.origin] || v.origin}`;
    if (v.feedback) o.title = v.feedback;
    o.selected = v.n === data.version;
    sel.appendChild(o);
  }
  renderUsage(data.versions.find((v) => v.n === data.version));

  $("#resultCard").hidden = false;
  renderThemes();
  await Promise.all([renderPreview(), renderShoppingList()]);
  loadHistory();
}

function newRecipe() {
  state.id = null;
  location.hash = "";
  $("#recipeText").value = "";
  $("#resultCard").hidden = true;
  setStatus("");
  loadHistory();
  $("#recipeText").focus();
}

// --- actions --------------------------------------------------------------

async function convert() {
  const text = $("#recipeText").value.trim();
  if (text.length < 20) { setStatus("Bitte ein vollständiges Rezept einfügen.", "error"); return; }
  busy(true);
  const stop = timer("Copilot analysiert das Rezept …");
  try {
    const { id } = await api("/api/recipes", { method: "POST", body: { text, model: $("#modelSelect").value || null } });
    stop();
    setStatus("");
    await openRecipe(id);
    $("#resultCard").scrollIntoView({ behavior: "smooth" });
  } catch (e) {
    stop();
    setStatus(`Fehler: ${e.message}`, "error");
  } finally {
    busy(false);
  }
}

async function regenerate() {
  busy(true);
  const stop = timer("Copilot erstellt eine neue Version …");
  try {
    const { version } = await api(`/api/recipes/${state.id}/regenerate`, {
      method: "POST",
      body: { feedback: $("#feedback").value, version: state.version, model: $("#modelSelect").value || null },
    });
    stop();
    setStatus(`Version ${version} erstellt.`);
    await openRecipe(state.id, version);
  } catch (e) {
    stop();
    setStatus(`Fehler: ${e.message}`, "error");
  } finally {
    busy(false);
  }
}

async function saveJson() {
  let doc;
  try { doc = JSON.parse($("#jsonEdit").value); } catch (e) { setStatus(`JSON-Fehler: ${e.message}`, "error"); return; }
  try {
    const { version } = await api(`/api/recipes/${state.id}`, { method: "PUT", body: doc });
    setStatus(`Version ${version} gespeichert.`);
    await openRecipe(state.id, version);
  } catch (e) {
    setStatus(`Fehler: ${e.message}`, "error");
  }
}

function slug() {
  const t = (state.recipe?.title || "rezept").toLowerCase()
    .replace(/ä/g, "ae").replace(/ö/g, "oe").replace(/ü/g, "ue").replace(/ß/g, "ss");
  return t.replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "rezept";
}

async function downloadPng() {
  const fig = $("#preview .rgf");
  if (!fig) return;
  const prev = fig.style.cssText;
  // Render at full content width so wide tables are not clipped.
  fig.style.width = `${Math.max(fig.scrollWidth, 760)}px`;
  fig.style.overflow = "visible";
  try {
    setStatus("PNG wird erstellt …", "busy");
    const blob = await htmlToImage.toBlob(fig, { pixelRatio: 2, cacheBust: true });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${slug()}.png`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
    setStatus("");
  } catch (e) {
    setStatus(`PNG-Fehler: ${e.message || e}`, "error");
  } finally {
    fig.style.cssText = prev;
  }
}

async function remove() {
  if (!state.id || !confirm("Dieses Rezept inklusive aller Versionen löschen?")) return;
  await api(`/api/recipes/${state.id}`, { method: "DELETE" });
  newRecipe();
}

// --- wiring ---------------------------------------------------------------

function changeServings(v) {
  if (!Number.isFinite(v) || v <= 0) return;
  state.servings = Math.round(v * 2) / 2;
  $("#servings").value = state.servings;
  renderPreview();
  renderShoppingList();
}

async function copyShoppingList() {
  const field = $("#shoppingListText");
  try {
    await navigator.clipboard.writeText(field.value);
    setStatus("Einkaufsliste kopiert.");
  } catch {
    field.select();
    setStatus("Kopieren nicht möglich. Die Liste ist markiert – bitte manuell kopieren.", "error");
  }
}

$("#convertBtn").onclick = convert;
$("#regenBtn").onclick = regenerate;
$("#saveJsonBtn").onclick = saveJson;
$("#newBtn").onclick = newRecipe;
$("#pngBtn").onclick = downloadPng;
$("#printBtn").onclick = () => window.print();
$("#htmlBtn").onclick = () => { location.href = `/api/recipes/${state.id}/export?${query()}`; };
$("#deleteBtn").onclick = remove;
$("#copyShoppingListBtn").onclick = copyShoppingList;
$("#versionSelect").onchange = (e) => openRecipe(state.id, Number(e.target.value));
$("#servings").onchange = (e) => changeServings(parseFloat(e.target.value));
for (const b of document.querySelectorAll(".stepper button")) {
  b.onclick = () => {
    const cur = parseFloat($("#servings").value) || state.recipe?.servings || 1;
    const step = cur < 2 && b.dataset.step === "-1" ? -0.5 : Number(b.dataset.step);
    changeServings(cur + step);
  };
}
$("#recipeText").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) convert();
});

(async function init() {
  state.themes = await api("/api/themes");
  await loadHistory();
  api("/api/models").then((models) => {
    const sel = $("#modelSelect");
    for (const m of models) {
      const o = document.createElement("option");
      o.value = o.textContent = m;
      sel.appendChild(o);
    }
  }).catch(() => {});
  const m = location.hash.match(/^#\/r\/(\d+)/);
  if (m) openRecipe(Number(m[1])).catch(() => newRecipe());
})();

window.addEventListener("hashchange", () => {
  const m = location.hash.match(/^#\/r\/(\d+)/);
  if (m && Number(m[1]) !== state.id) openRecipe(Number(m[1])).catch(() => newRecipe());
  else if (!m && state.id) newRecipe();
});
