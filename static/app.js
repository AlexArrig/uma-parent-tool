"use strict";

// Browser state. The compact roster lives in localStorage so it survives
// reloads and server restarts; the server never stores it.
const STORE_ROSTER = "upt.roster.v2";
const STORE_API_KEY = "upt.apiKey";
const LEGACY_API_KEY = "uma_api_key";
const STORE_TAB = "upt.tab";

const state = {
    roster: null,      // compact roster, sent back to the API
    meta: null,        // {fileName, loadedAt}
    veterans: [],      // decorated veterans from the API
    anchor: null,      // veteran fixed as one parent in local search
};

// ---------- DOM helpers ----------

const $ = (id) => document.getElementById(id);

// Builds elements with textContent only, so names from files or uma.moe can't inject HTML.
function h(tag, props, ...children) {
    const el = document.createElement(tag);
    for (const [key, value] of Object.entries(props || {})) {
        if (value == null || value === false) continue;
        if (key === "class") el.className = value;
        else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
        else el.setAttribute(key, value === true ? "" : value);
    }
    for (const child of children.flat()) {
        if (child == null || child === false) continue;
        el.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return el;
}

function showMessage(text, kind = "error") {
    const box = $("message");
    box.textContent = text;
    box.className = "mb-6 rounded-xl border px-4 py-3 text-sm " + (kind === "error"
        ? "border-red-800 bg-red-950/50 text-red-300"
        : "border-emerald-800 bg-emerald-950/40 text-emerald-300");
}

function clearMessage() {
    $("message").className = "hidden";
}

async function api(path, { json, form, headers } = {}) {
    const opts = { method: "POST", headers: { ...(headers || {}) } };
    if (form) opts.body = form;
    if (json) {
        opts.body = JSON.stringify(json);
        opts.headers["Content-Type"] = "application/json";
    }
    let res;
    try {
        res = await fetch(path, opts);
    } catch {
        throw new Error("Could not reach the server. If it was asleep, retry in a few seconds.");
    }
    let data = null;
    try { data = await res.json(); } catch { /* not JSON */ }
    if (!res.ok) throw new Error((data && data.error) || `Request failed (HTTP ${res.status}).`);
    return data;
}

async function withBusy(button, fn) {
    const label = button.textContent;
    button.disabled = true;
    button.textContent = "Working…";
    clearMessage();
    try {
        await fn();
    } catch (e) {
        showMessage(e.message);
    } finally {
        button.disabled = false;
        button.textContent = label;
    }
}

// ---------- Storage ----------

function saveRoster() {
    try {
        localStorage.setItem(STORE_ROSTER, JSON.stringify({ meta: state.meta, roster: state.roster }));
    } catch {
        showMessage("The roster is loaded, but this browser could not save it: you'll need to load the file again next time.");
    }
}

function loadStoredRoster() {
    try {
        const stored = JSON.parse(localStorage.getItem(STORE_ROSTER) || "null");
        if (stored && Array.isArray(stored.roster)) return stored;
    } catch { /* corrupted entry */ }
    return null;
}

function apiKey() {
    return localStorage.getItem(STORE_API_KEY) || "";
}

// ---------- Sparks ----------

function chip(spark) {
    const cls = spark.kind === "white" ? `chip-${spark.subtype}` : `chip-${spark.kind}`;
    return h("span", { class: `chip ${cls}`, title: spark.kind === "white" ? `${spark.subtype} spark` : `${spark.kind} spark` },
        `${spark.name} ${spark.stars}★`);
}

function whiteChip(w) {
    return chip({ ...w, kind: "white" });
}

function colorSparks(sparks) {
    return [...(sparks.blue || []), ...(sparks.pink || []), ...(sparks.green || [])].map(chip);
}

// ---------- Roster ----------

function updateRosterStatus() {
    const n = state.roster ? state.roster.length : 0;
    $("roster-count").textContent = n;
    if (n) {
        const when = state.meta && state.meta.loadedAt ? new Date(state.meta.loadedAt).toLocaleString() : "";
        const name = (state.meta && state.meta.fileName) || "file";
        $("roster-status").textContent = `● ${n} veterans from ${name}${when ? ` (${when})` : ""}`;
        $("roster-status").className = "text-emerald-400 font-medium";
        $("roster-clear").classList.remove("hidden");
    } else {
        $("roster-status").textContent = "No roster loaded.";
        $("roster-status").className = "text-slate-400";
        $("roster-clear").classList.add("hidden");
    }
}

function showUnknown(unknown) {
    const box = $("unknown-warning");
    const sparks = (unknown && unknown.sparks) || [];
    const cards = (unknown && unknown.cards) || [];
    if (!sparks.length && !cards.length) {
        box.classList.add("hidden");
        return;
    }
    const parts = [];
    if (sparks.length) parts.push(`${sparks.length} sparks`);
    if (cards.length) parts.push(`${cards.length} characters`);
    box.textContent = `${parts.join(" and ")} in your roster are missing from the name tables (shown by ID). Counts are not affected.`;
    box.classList.remove("hidden");
}

function veteranCard(v) {
    const stats = ["SPD", "STA", "PWR", "GUT", "WIT"];
    const whites = v.sparks.white;
    return h("article", { class: "card flex flex-col gap-3" },
        h("div", { class: "flex justify-between items-start gap-3" },
            h("div", {},
                h("h3", { class: "font-bold text-lg text-slate-100" }, v.name),
                h("p", { class: "text-xs text-slate-500" }, `Card ${v.card_id} · Rank score ${v.rank_score.toLocaleString()}`)),
            h("div", { class: "text-right space-y-1" },
                h("span", { class: "badge", title: "Distinct white sparks on this veteran" }, `${v.main_white_count} whites`),
                h("div", { class: "text-[11px] text-slate-400", title: "Including the whites of its two parents" }, `${v.white_count} with its parents`))),
        h("div", { class: "grid grid-cols-5 gap-1 text-center bg-slate-950 p-2 rounded-lg border border-slate-800/60 text-xs" },
            stats.map((label, i) => h("div", {},
                h("span", { class: "block text-slate-500 font-semibold" }, label),
                h("span", { class: "font-bold text-slate-200" }, v.stats[i])))),
        h("div", { class: "chips" }, colorSparks(v.sparks)),
        h("details", { class: "text-xs" },
            h("summary", { class: "text-slate-400 font-semibold" }, `Whites (${whites.length})`),
            h("div", { class: "chips scroll mt-2" }, whites.length ? whites.map(chip) : h("span", { class: "text-slate-500" }, "None"))),
        h("details", { class: "text-xs" },
            h("summary", { class: "text-slate-400 font-semibold" }, "Parents"),
            h("div", { class: "space-y-2 mt-2" }, v.parents.map((p) => h("div", {},
                h("div", { class: "text-slate-300" },
                    h("strong", {}, p.name),
                    p.borrowed ? h("span", { class: "text-slate-500" }, " (borrowed)") : null),
                h("div", { class: "chips scroll mt-1" }, [...colorSparks(p.sparks), ...p.sparks.white.map(chip)]))))),
        h("div", { class: "pt-2 border-t border-slate-800" },
            h("button", { class: "btn-ghost", onclick: () => anchorOn(v) }, "Best partners for this veteran →")));
}

function renderRoster() {
    const query = $("roster-search").value.trim().toLowerCase();
    const sortKey = $("roster-sort").value;
    const list = state.veterans
        .filter((v) => !query || v.name.toLowerCase().includes(query))
        .sort((a, b) => sortKey === "created"
            ? String(b.created).localeCompare(String(a.created))
            : (b[sortKey] - a[sortKey]) || (b.white_count - a.white_count));
    $("roster-list").replaceChildren(...list.map(veteranCard));
    $("roster-empty").classList.toggle("hidden", state.veterans.length > 0);
}

async function refreshVeterans() {
    if (!state.roster) {
        state.veterans = [];
        renderRoster();
        return;
    }
    const data = await api("/api/roster/view", { json: { roster: state.roster } });
    state.veterans = data.veterans;
    showUnknown(data.unknown);
    renderRoster();
}

async function uploadRoster(event) {
    event.preventDefault();
    const file = $("file-input").files[0];
    if (!file) {
        showMessage("Choose a trained_chara_data.json file first.");
        return;
    }
    await withBusy($("upload-btn"), async () => {
        const form = new FormData();
        form.append("file", file);
        const data = await api("/api/roster/parse", { form });
        state.roster = data.roster;
        state.meta = { fileName: file.name, loadedAt: new Date().toISOString() };
        state.veterans = data.veterans;
        saveRoster();
        updateRosterStatus();
        showUnknown(data.unknown);
        renderRoster();
        clearResults();
        showMessage(`Loaded ${data.roster.length} veterans.`, "ok");
    });
}

function clearRoster() {
    localStorage.removeItem(STORE_ROSTER);
    state.roster = null;
    state.meta = null;
    state.veterans = [];
    state.anchor = null;
    $("file-input").value = "";
    updateRosterStatus();
    showUnknown(null);
    renderRoster();
    renderAnchor();
    clearResults();
}

// ---------- API key ----------

function updateApiKeyStatus() {
    const has = Boolean(apiKey());
    $("api-key-status").textContent = has ? "● API key saved" : "No API key saved.";
    $("api-key-status").className = has ? "text-emerald-400 font-medium" : "text-slate-400";
    $("api-key-clear").classList.toggle("hidden", !has);
    $("api-key-input").value = has ? apiKey() : "";
}

function saveApiKey() {
    const value = $("api-key-input").value.trim();
    if (!value) {
        showMessage("Paste your uma.moe API key first.");
        return;
    }
    localStorage.setItem(STORE_API_KEY, value);
    updateApiKeyStatus();
    showMessage("API key saved in this browser.", "ok");
}

function clearApiKey() {
    localStorage.removeItem(STORE_API_KEY);
    updateApiKeyStatus();
}

// ---------- Pair searches ----------

function pairOptions() {
    return {
        roster: state.roster,
        blue_stat: $("blue-stat").value || null,
        blue_min_stars: Number($("blue-min-stars").value),
        blue_scope: $("blue-scope").value,
        limit: 30,
    };
}

function requireRoster() {
    if (!state.roster || !state.roster.length) {
        throw new Error("Load your trained_chara_data.json first.");
    }
}

function parentBlock(label, v, extra) {
    return h("div", { class: "space-y-1.5 text-xs" },
        h("div", { class: "flex flex-wrap items-baseline gap-1.5" },
            h("span", { class: "text-slate-400 font-semibold" }, label),
            h("strong", { class: "text-purple-300 text-sm" }, v.name),
            h("span", { class: "text-slate-500" }, extra)),
        v.parents && v.parents.length
            ? h("div", { class: "text-slate-500" }, `Parents: ${v.parents.join(", ")}`)
            : null,
        h("div", { class: "chips" }, [...v.blue, ...v.pink, ...v.green].map(chip)));
}

function scoreHeader(rank, result, aLabel, bLabel) {
    return h("div", { class: "space-y-1" },
        h("div", { class: "flex flex-wrap items-center gap-2" },
            h("span", { class: "text-slate-500 text-sm font-bold" }, `#${rank}`),
            h("span", { class: "badge", title: "Distinct whites on the two parents (a spark both have counts once)" },
                `${result.white_count} distinct whites`)),
        h("div", { class: "text-xs text-slate-400" },
            `${aLabel} ${result.a.main_white_count} + ${bLabel} ${result.b.main_white_count}`,
            result.shared ? ` − ${result.shared} in common` : "",
            ` · ★ ${result.white_stars}`));
}

function whitesBlock(result) {
    return h("details", { class: "text-xs" },
        h("summary", { class: "text-slate-400 font-semibold" }, `The ${result.whites.length} whites`),
        h("div", { class: "chips scroll mt-2" }, result.whites.map(whiteChip)));
}

function localPairCard(p, i) {
    return h("article", { class: "card space-y-3" },
        scoreHeader(i + 1, p, "Parent 1", "Parent 2"),
        parentBlock("Parent 1:", p.a, `${p.a.main_white_count} whites · RS ${p.a.rank_score.toLocaleString()}`),
        h("div", { class: "border-t border-slate-800/80" }),
        parentBlock("Parent 2:", p.b, `${p.b.main_white_count} whites · RS ${p.b.rank_score.toLocaleString()}`),
        whitesBlock(p));
}

function rentalCard(m, i) {
    const r = m.b;
    const copyId = () => navigator.clipboard && navigator.clipboard.writeText(r.account_id)
        .then(() => showMessage(`Trainer ID ${r.account_id} copied.`, "ok"));
    return h("article", { class: "card space-y-3" },
        scoreHeader(i + 1, m, "Mine", "Rental"),
        h("div", { class: "text-[11px] text-slate-400 flex flex-wrap items-center gap-2" },
            "Trainer ", h("strong", { class: "text-slate-200" }, r.trainer_name),
            h("button", { class: "btn-ghost", onclick: copyId, title: "Copy trainer ID" }, `ID ${r.account_id}`),
            r.follower_num != null ? h("span", {}, `${r.follower_num} followers`) : null),
        parentBlock("Rental:", r, `${r.main_white_count} whites`),
        h("div", { class: "border-t border-slate-800/80" }),
        parentBlock("My parent:", m.a, `${m.a.main_white_count} whites · RS ${m.a.rank_score.toLocaleString()}`),
        whitesBlock(m));
}

function affinityLine(a) {
    const parts = [`Mine ${a.parent_one}`, `Rental ${a.parent_two}`, `Parents together ${a.parent_pair}`];
    if (a.race) parts.push(`G1 races ${a.race}`);
    return parts.join(" + ");
}

function planCard(p, i) {
    const r = p.b;
    const copyId = () => navigator.clipboard && navigator.clipboard.writeText(r.account_id)
        .then(() => showMessage(`Trainer ID ${r.account_id} copied.`, "ok"));
    return h("article", { class: "card space-y-3" },
        scoreHeader(i + 1, p, "Mine", "Rental"),
        h("div", { class: "rounded-lg border border-pink-900/60 bg-pink-950/30 px-3 py-2 space-y-1" },
            h("div", { class: "flex flex-wrap items-baseline gap-2" },
                h("span", { class: "text-slate-400 text-xs font-semibold" }, "Train:"),
                h("strong", { class: "text-pink-300 text-base" }, p.trainee.name),
                h("span", { class: "badge", title: "Affinity with the two parents and their parents, as uma.moe computes it" },
                    `Affinity ${p.affinity.total}`)),
            h("div", { class: "text-[11px] text-slate-400" }, affinityLine(p.affinity)),
            p.alternatives.length
                ? h("div", { class: "text-[11px] text-slate-500" },
                    "Also good: ", p.alternatives.map((t) => `${t.name} (${t.affinity})`).join(", "))
                : null),
        h("div", { class: "text-[11px] text-slate-400 flex flex-wrap items-center gap-2" },
            "Trainer ", h("strong", { class: "text-slate-200" }, r.trainer_name),
            h("button", { class: "btn-ghost", onclick: copyId, title: "Copy trainer ID" }, `ID ${r.account_id}`),
            r.follower_num != null ? h("span", {}, `${r.follower_num} followers`) : null),
        parentBlock("Rental:", r, `${r.main_white_count} whites`),
        h("div", { class: "border-t border-slate-800/80" }),
        parentBlock("My parent:", p.a, `${p.a.main_white_count} whites · RS ${p.a.rank_score.toLocaleString()}`),
        whitesBlock(p));
}

function renderResults(containerId, items, cardFn, emptyText) {
    const container = $(containerId);
    container.replaceChildren(...(items.length
        ? items.map(cardFn)
        : [h("p", { class: "empty lg:col-span-2" }, emptyText)]));
}

function clearResults() {
    $("local-results").replaceChildren();
    $("rental-results").replaceChildren();
    $("plan-results").replaceChildren();
    $("local-info").textContent = "";
    $("rental-info").textContent = "";
    $("plan-info").textContent = "";
}

async function runLocal() {
    await withBusy($("local-run"), async () => {
        requireRoster();
        const body = { ...pairOptions(), anchor_id: state.anchor ? state.anchor.id : null };
        const data = await api("/api/pairs/local", { json: body });
        $("local-info").textContent =
            `${data.veterans_considered} veterans match the filter · ${data.pairs_considered.toLocaleString()} valid pairs checked`;
        renderResults("local-results", data.pairs, localPairCard, "No valid pairs with the current filter.");
    });
}

async function runRental() {
    await withBusy($("rental-run"), async () => {
        requireRoster();
        if (!apiKey()) throw new Error("Save your uma.moe API key first, in the box at the top of the page.");
        const body = {
            ...pairOptions(),
            pages: Number($("rental-pages").value),
            min_main_white_count: Number($("rental-min-main-white").value) || null,
        };
        const data = await api("/api/pairs/rental", { json: body, headers: { "X-Uma-Api-Key": apiKey() } });
        $("rental-info").textContent =
            `${data.rentals_scanned} rentals scanned against ${data.veterans_considered} of your veterans`;
        renderResults("rental-results", data.results, rentalCard, "uma.moe returned no rentals for these settings.");
    });
}

async function runPlan() {
    await withBusy($("plan-run"), async () => {
        requireRoster();
        if (!apiKey()) throw new Error("Save your uma.moe API key first, in the box at the top of the page.");
        const body = {
            ...pairOptions(),
            limit: 20,
            trainee: Number($("plan-trainee").value) || null,
            pages: Number($("plan-pages").value),
            min_main_white_count: Number($("plan-min-main-white").value) || null,
        };
        const data = await api("/api/plan", { json: body, headers: { "X-Uma-Api-Key": apiKey() } });
        // Rosters saved before G1 wins were kept have no "wins": race affinity is then 0.
        const noWins = state.roster.every((v) => !("wins" in v));
        $("plan-info").textContent =
            `${data.rentals_scanned} rentals × ${data.veterans_considered} veterans · ` +
            `${data.trainees_considered} umas to train compared` +
            (noWins ? " · Load your file again to include G1 race affinity." : "");
        renderResults("plan-results", data.plans, planCard, "No plan found for these settings.");
    });
}

function anchorOn(v) {
    state.anchor = { id: v.id, name: v.name };
    renderAnchor();
    switchTab("local");
    runLocal();
}

function renderAnchor() {
    const has = Boolean(state.anchor);
    $("local-anchor").classList.toggle("hidden", !has);
    $("local-anchor").classList.toggle("inline-flex", has);
    $("local-anchor-name").textContent = has ? state.anchor.name : "";
}

// ---------- Tabs ----------

function switchTab(name) {
    for (const btn of document.querySelectorAll(".tab")) {
        btn.setAttribute("aria-selected", String(btn.dataset.tab === name));
    }
    for (const panel of document.querySelectorAll(".tab-panel")) {
        panel.classList.toggle("hidden", panel.id !== `tab-${name}`);
    }
    $("pair-filters").classList.toggle("hidden", name === "roster");
    localStorage.setItem(STORE_TAB, name);
}

// ---------- Init ----------

document.addEventListener("DOMContentLoaded", async () => {
    // Keys saved by the previous version of the tool.
    const legacyKey = localStorage.getItem(LEGACY_API_KEY);
    if (legacyKey && !apiKey()) localStorage.setItem(STORE_API_KEY, legacyKey);
    localStorage.removeItem(LEGACY_API_KEY);
    localStorage.removeItem("active_tab");

    $("upload-form").addEventListener("submit", uploadRoster);
    $("roster-clear").addEventListener("click", clearRoster);
    $("api-key-save").addEventListener("click", saveApiKey);
    $("api-key-clear").addEventListener("click", clearApiKey);
    $("roster-search").addEventListener("input", renderRoster);
    $("roster-sort").addEventListener("change", renderRoster);
    $("local-run").addEventListener("click", runLocal);
    $("rental-run").addEventListener("click", runRental);
    $("plan-run").addEventListener("click", runPlan);
    $("local-anchor-clear").addEventListener("click", () => { state.anchor = null; renderAnchor(); });
    for (const btn of document.querySelectorAll(".tab")) {
        btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    }

    switchTab(localStorage.getItem(STORE_TAB) || "roster");
    updateApiKeyStatus();

    const stored = loadStoredRoster();
    if (stored) {
        state.roster = stored.roster;
        state.meta = stored.meta;
        updateRosterStatus();
        try {
            await refreshVeterans();
        } catch (e) {
            showMessage(`Your saved roster could not be read (${e.message}). Load the file again.`);
        }
    } else {
        renderRoster();
    }
});
