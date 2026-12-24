"use strict";

// Browser state. The compact roster lives in localStorage so it survives
// reloads and server restarts; the server never stores it.
const STORE_ROSTER = "upt.roster.v2";
const STORE_CARDS = "upt.cards.v1";
const STORE_API_KEY = "upt.apiKey";
const LEGACY_API_KEY = "uma_api_key";
const STORE_TAB = "upt.tab";
const STORE_WISHLIST = "upt.wishlist";
const STORE_NEEDS = "upt.needs";
const NEED_KINDS = ["blue", "pink"];
const MAX_WISHLIST = 40;

const state = {
    roster: null,      // compact roster, sent back to the API
    meta: null,        // {fileName, loadedAt}
    veterans: [],      // decorated veterans from the API
    anchor: null,      // veteran fixed as one parent in local search
    career: null,      // last /api/career answer
    careerTrainee: 0,  // character the scenario/deck panel is narrowed to (0 = all umas)
    owned: null,       // {cards: [[support card, limit break]], fileName, loadedAt} from support_card_data.json
    plans: null,       // last /api/plan plans, each with its search rank in "rank"
    plansEmpty: "",    // message when the search found no plan
    outlook: null,     // last /api/plan outlook: the user's average whites and G1s, whites per G1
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
        maybeLoadCareer();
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

function planHeader(position, p) {
    return h("div", { class: "space-y-1" },
        h("div", { class: "flex flex-wrap items-center gap-2" },
            h("span", { class: "text-slate-500 text-sm font-bold" }, `#${position}`),
            p.rank != null && p.rank !== position
                ? h("span", { class: "text-[11px] text-slate-500", title: "Position by the search's \"Rank by\"" }, `(ranked #${p.rank})`)
                : null,
            h("span", { class: "badge", title: "Distinct whites the trainee is expected to inherit in one career (two inheritance events), with this affinity" },
                `≈ ${p.expected_whites.toFixed(1)} whites inherited`),
            p.veteran_expected != null
                ? h("span", { class: "badge", title: "Whites expected on the veteran: what this uma usually ends with in your runs, plus how much this lineage beats your usual one" },
                    `≈ ${p.veteran_expected.toFixed(1)} on the veteran`)
                : null,
            p.child_expected != null
                ? h("span", { class: "badge", title: "Lineage whites expected on the uma you train, from your own veterans" },
                    `≈ ${p.child_expected.toFixed(1)} on the child`)
                : null,
            h("span", { class: "text-xs text-slate-300 font-semibold" }, `${p.white_count} distinct whites`)),
        h("div", { class: "text-xs text-slate-400" },
            `Mine ${p.a.main_white_count} + Rental ${p.b.main_white_count}`,
            p.shared ? ` − ${p.shared} in common` : "",
            ` · ★ ${p.white_stars}`));
}

function childBlock(p) {
    if (!p.child || !p.child.length) return null;
    return h("details", { class: "text-xs" },
        h("summary", { class: "text-slate-400 font-semibold" },
            `≈ ${p.child_expected.toFixed(1)} lineage whites on the child`),
        h("p", { class: "text-[11px] text-slate-500 mt-1" },
            "Chance each white of the parents and their parents ends up on the uma you train, from how often that happened " +
            "on your veterans with as many ancestors carrying it."),
        h("div", { class: "chips scroll mt-2" }, p.child.map((w) =>
            h("span", { class: `chip chip-${w.subtype}`, title: "Chance it is on the child" }, `${w.name} · ${w.chance}%`))));
}

// In a plan card: the G1s the chosen uma usually wins in your runs and the whites that suggests.
function outlookLine(trainee) {
    if (trainee.outlook_whites == null || !state.outlook) return null;
    const o = state.outlook;
    return h("div", { class: "text-[11px] text-slate-400", title: `In your runs each G1 won goes with about ${o.slope} more whites` },
        `${trainee.name} usually wins ≈ ${trainee.g1} G1s (${trainee.runs} run${trainee.runs === 1 ? "" : "s"}; ` +
        `your average ${o.mean_g1}) → ≈ ${trainee.outlook_whites} whites (your average ${o.mean_whites})`);
}

function oddsBlock(p) {
    const fromGrand = p.odds.filter((o) => o.grandparent_only).length;
    return h("details", { class: "text-xs" },
        h("summary", { class: "text-slate-400 font-semibold" },
            `The ${p.odds.length} whites and their odds` + (fromGrand ? ` (${fromGrand} only on a grandparent)` : "")),
        h("div", { class: "chips scroll mt-2" }, p.odds.map((o) =>
            h("span", {
                class: `chip chip-${o.subtype}` + (o.grandparent_only ? " opacity-60 italic" : ""),
                title: o.grandparent_only
                    ? "Only on a grandparent (a parent's own parent): inherited at a lower affinity"
                    : "Chance the trainee inherits it at least once in a career, from the parents and their parents",
            }, `${o.name} · ${o.chance}%`))));
}

function planCard(p, i) {
    const r = p.b;
    const copyId = () => navigator.clipboard && navigator.clipboard.writeText(r.account_id)
        .then(() => showMessage(`Trainer ID ${r.account_id} copied.`, "ok"));
    return h("article", { class: "card space-y-3" },
        planHeader(i + 1, p),
        h("div", { class: "rounded-lg border border-pink-900/60 bg-pink-950/30 px-3 py-2 space-y-1" },
            h("div", { class: "flex flex-wrap items-baseline gap-2" },
                h("span", { class: "text-slate-400 text-xs font-semibold" }, "Train:"),
                h("strong", { class: "text-pink-300 text-base" }, p.trainee.name),
                h("span", { class: "badge", title: "Affinity with the two parents and their parents, as uma.moe computes it" },
                    `Affinity ${p.affinity.total}`)),
            h("div", { class: "text-[11px] text-slate-400" }, affinityLine(p.affinity)),
            p.alternatives.length
                ? h("div", { class: "text-[11px] text-slate-500" },
                    "Also good: ", p.alternatives.map((t) => `${t.name} (≈ ${t.expected_whites.toFixed(1)}` +
                        (t.outlook_whites != null ? `, ${t.g1} G1 → ≈ ${t.outlook_whites}` : "") + ")").join(", "))
                : null,
            outlookLine(p.trainee),
            traineeRunsLine(p.trainee)),
        needsBlock(p),
        wishlistBlock(p),
        h("div", { class: "text-[11px] text-slate-400 flex flex-wrap items-center gap-2" },
            "Trainer ", h("strong", { class: "text-slate-200" }, r.trainer_name),
            h("button", { class: "btn-ghost", onclick: copyId, title: "Copy trainer ID" }, `ID ${r.account_id}`),
            r.follower_num != null ? h("span", {}, `${r.follower_num} followers`) : null),
        parentBlock("Rental:", r, `${r.main_white_count} whites`),
        h("div", { class: "border-t border-slate-800/80" }),
        parentBlock("My parent:", p.a, `${p.a.main_white_count} whites · RS ${p.a.rank_score.toLocaleString()}`),
        oddsBlock(p),
        childBlock(p));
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
    $("plan-career").replaceChildren();
    $("plan-career").classList.add("hidden");
    state.career = null;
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

// ---------- Wishlist (white sparks the user wants) ----------

function wishlist() {
    try {
        const list = JSON.parse(localStorage.getItem(STORE_WISHLIST) || "[]");
        return Array.isArray(list) ? list.filter((w) => w && Number.isInteger(w.base) && typeof w.name === "string") : [];
    } catch {
        return [];
    }
}

function saveWishlist(list) {
    localStorage.setItem(STORE_WISHLIST, JSON.stringify(list));
    renderWishlist();
    restoreNeeds();
    for (const el of document.querySelectorAll(".need-input")) el.addEventListener("change", saveNeeds);
}

function sparkBaseByName(name) {
    const wanted = name.trim().toLowerCase();
    for (const opt of $("white-spark-list").options) {
        if (opt.value.toLowerCase() === wanted) return { base: Number(opt.dataset.base), name: opt.value };
    }
    return null;
}

function addToWishlist() {
    const input = $("wishlist-input");
    if (!input.value.trim()) return;
    const spark = sparkBaseByName(input.value);
    if (!spark) {
        showMessage(`"${input.value.trim()}" is not a white spark. Pick one from the list.`);
        return;
    }
    const list = wishlist();
    if (list.length >= MAX_WISHLIST) {
        showMessage(`The wishlist holds at most ${MAX_WISHLIST} sparks.`);
        return;
    }
    if (!list.some((w) => w.base === spark.base)) saveWishlist([...list, spark]);
    input.value = "";
    clearMessage();
}

function renderWishlist() {
    const list = wishlist();
    $("wishlist-chips").replaceChildren(...list.map((w) =>
        h("span", { class: "chip chip-skill inline-flex items-center gap-1" }, w.name,
            h("button", {
                class: "text-slate-400 hover:text-white", "aria-label": `Remove ${w.name}`,
                onclick: () => saveWishlist(wishlist().filter((x) => x.base !== w.base)),
            }, "✕"))));
    $("wishlist-clear").classList.toggle("hidden", !list.length);
}

// ---------- Blue/pink the pair must carry ----------

function needs() {
    return NEED_KINDS
        .filter((kind) => $(`need-${kind}-base`).value)
        .map((kind) => ({
            base: Number($(`need-${kind}-base`).value),
            min_stars: Number($(`need-${kind}-stars`).value),
            scope: $(`need-${kind}-scope`).value,
        }));
}

function saveNeeds() {
    const saved = {};
    for (const kind of NEED_KINDS) {
        saved[kind] = ["base", "stars", "scope"].map((f) => $(`need-${kind}-${f}`).value);
    }
    localStorage.setItem(STORE_NEEDS, JSON.stringify(saved));
}

function restoreNeeds() {
    let saved = {};
    try { saved = JSON.parse(localStorage.getItem(STORE_NEEDS) || "{}") || {}; } catch { /* ignore */ }
    for (const kind of NEED_KINDS) {
        const values = Array.isArray(saved[kind]) ? saved[kind] : [];
        ["base", "stars", "scope"].forEach((f, i) => {
            const el = $(`need-${kind}-${f}`);
            if (values[i] != null && [...el.options].some((o) => o.value === values[i])) el.value = values[i];
        });
    }
}

function needsBlock(p) {
    if (!p.needs || !p.needs.length) return null;
    return h("div", { class: "text-[11px] text-slate-300 flex flex-wrap gap-x-3" },
        p.needs.map((n) => h("span", {},
            h("strong", {}, `${n.name} ${n.stars}★`),
            h("span", { class: "text-slate-500" },
                ` (needed ${n.min_stars}★, ${n.scope === "lineage" ? "with their parents" : "on the two parents"})`))));
}

function wishlistBlock(p) {
    if (!p.wishlist || !p.wishlist.length) return null;
    const have = p.wishlist.filter((w) => w.chance != null);
    return h("div", { class: "text-[11px] space-y-1" },
        h("div", { class: "text-slate-300 font-semibold" },
            `Wishlist: ${have.length}/${p.wishlist.length} on these parents · ≈ ${p.wishlist_expected.toFixed(1)} inherited`),
        h("div", { class: "chips" }, p.wishlist.map((w) => w.chance != null
            ? h("span", { class: "chip chip-skill", title: "Chance the trainee inherits it" }, `${w.name} · ${w.chance}%`)
            : h("span", { class: "chip opacity-50 line-through", title: "Not on these parents" }, w.name))));
}

// ---------- Scenario and deck (from the user's own runs) ----------

// With the owned cards loaded: "not owned", or the user's limit break when lower than in the run.
function ownedNote(c) {
    if (!state.career || !state.career.has_owned) return null;
    if (c.owned_lb == null) return h("span", { class: "text-amber-300 font-semibold" }, " · not owned");
    if (c.owned_lb < c.limit_break) return h("span", { class: "text-amber-300" }, ` · you have LB${c.owned_lb}`);
    return null;
}

function supportChip(c) {
    const lb = c.limit_break != null ? ` · LB${c.limit_break}` : "";
    const notOwned = state.career && state.career.has_owned && c.owned_lb == null;
    return h("span", {
        class: "chip chip-support" + (notOwned ? " border-amber-500/60" : ""),
        title: c.title ? `[${c.title}] ${c.name}` : c.name,
    }, `${c.name} · ${[c.rarity, c.type].filter(Boolean).join(" ")}${lb}`, ownedNote(c));
}

function runsLine(g) {
    return `${g.runs} run${g.runs === 1 ? "" : "s"} · avg ${g.average} whites · best ${g.best} ` +
        `(${g.best_run.name}, ${g.best_run.created}) · last used ${g.last_used}`;
}

function traineeRuns(charaId) {
    return state.career ? state.career.trainees.find((t) => t.chara_id === charaId) : null;
}

// In a plan card: how the user's own runs with the chosen uma went, and a link to its decks.
function traineeRunsLine(trainee) {
    const t = traineeRuns(trainee.chara_id);
    if (!t) return h("div", { class: "text-[11px] text-slate-500" }, `You have no runs with ${trainee.name} yet.`);
    const sc = t.best_scenario;
    return h("div", { class: "text-[11px] text-slate-400 flex flex-wrap items-center gap-2" },
        `Your runs with ${t.name}: ${t.runs} · best in ${sc.name} (avg ${sc.average} whites over ${sc.runs})`,
        h("button", { class: "btn-ghost", onclick: () => showCareerFor(t.chara_id) }, "Its decks"));
}

function showCareerFor(charaId) {
    state.careerTrainee = charaId;
    loadCareer()
        .then(() => $("plan-career").scrollIntoView({ behavior: "smooth", block: "start" }))
        .catch((e) => showMessage(e.message));
}

function renderCards(data, scenarioId) {
    const cards = (data.cards || {})[String(scenarioId)] || [];
    if (!cards.length) return null;
    return h("div", { class: "space-y-2" },
        h("h3", { class: "text-sm font-semibold text-slate-300" }, "Cards in the runs with more whites"),
        h("div", { class: "flex flex-wrap gap-2" }, cards.map((c) => {
            const sign = c.delta > 0 ? "+" : "";
            return h("span", {
                class: "chip chip-support inline-flex items-center gap-1" + (c.few_runs ? " opacity-70" : ""),
                title: `[${c.title || ""}] ${c.name}: ${runsLine(c)}. Scenario average ${c.baseline}.`,
            },
            `${c.name} · ${[c.rarity, c.type].filter(Boolean).join(" ")} · LB${c.limit_break}`,
            h("strong", { class: c.delta > 0 ? "text-emerald-300" : "text-slate-400" }, ` ${sign}${c.delta}`),
            h("span", { class: "text-slate-500" }, ` (${c.runs})`),
            ownedNote(c));
        })),
        h("p", { class: "text-[11px] text-slate-500" },
            "Each card by the runs that used it: whites above (+) or below the scenario average, number of runs in brackets. ",
            "A card often used with good parents looks better than it is: read it as a hint."));
}

function renderDecks(data, scenarioId) {
    const decks = data.decks[String(scenarioId)] || [];
    if (!data.has_decks) {
        return h("p", { class: "text-xs text-amber-300" }, "Load your file again to see the decks of your runs.");
    }
    if (!decks.length) {
        return h("p", { class: "text-xs text-slate-500" }, data.has_owned
            ? "None of your decks in this scenario can be built with the cards you own (at most one borrowed)."
            : "No decks recorded for this scenario.");
    }
    return h("div", { class: "space-y-3" }, decks.slice(0, 3).map((d, i) =>
        h("div", { class: "rounded-lg border border-slate-800 p-3 space-y-2" + (i === 0 ? " border-purple-800/70" : "") },
            h("div", { class: "flex flex-wrap items-center gap-2 text-xs" },
                h("span", { class: "text-slate-500 font-bold" }, `Deck ${i + 1}`),
                i === 0 ? h("span", { class: "badge" }, "Recommended") : null,
                d.few_runs ? h("span", { class: "text-amber-400/80", title: "Few runs: less reliable" }, "few runs") : null,
                data.has_owned
                    ? (d.missing
                        ? h("span", { class: "text-amber-300" }, "borrow the card you don't own from a friend")
                        : h("span", { class: "text-emerald-300" }, "you own all six"))
                    : null),
            h("div", { class: "chips" }, d.cards.map(supportChip)),
            h("div", { class: "text-[11px] text-slate-400" }, runsLine(d)))));
}

function careerPicker(data) {
    const select = h("select", { class: "input md:w-72", id: "career-trainee", "aria-label": "Runs of" },
        h("option", { value: "" }, "All umas"),
        data.trainees.map((t) => h("option", { value: String(t.chara_id) }, `${t.name} · ${t.runs} run${t.runs === 1 ? "" : "s"}`)));
    select.value = data.trainee ? String(data.trainee) : "";
    select.addEventListener("change", () => showCareerFor(Number(select.value) || 0));
    return h("div", { class: "flex flex-wrap items-center gap-2 text-xs text-slate-400" },
        h("label", { for: "career-trainee", class: "font-semibold" }, "Runs of"), select);
}

function renderCareer(data) {
    const box = $("plan-career");
    box.classList.remove("hidden");
    const title = h("h2", { class: "text-base font-bold text-pink-300" },
        data.trainee ? `Scenario and deck for ${traineeRuns(data.trainee)?.name || "this uma"}` : "Scenario and deck for the most whites");
    if (!data.scenarios.length) {
        box.replaceChildren(title, careerPicker(data), h("p", { class: "text-xs text-slate-500" },
            data.trainee ? "You have no runs with this uma yet." : "No scenario recorded in your runs."));
        return;
    }
    let selected = data.scenarios[0].scenario_id;
    const decksBox = h("div", {});
    const rows = data.scenarios.map((sc, i) => {
        const row = h("tr", { class: "cursor-pointer hover:bg-slate-800/60", "data-id": sc.scenario_id },
            h("td", { class: "py-1.5 pr-3" },
                h("span", { class: "font-semibold text-slate-200" }, sc.name),
                i === 0 ? h("span", { class: "badge ml-2" }, "Best") : null,
                sc.few_runs ? h("span", { class: "ml-2 text-amber-400/80 text-[11px]" }, "few runs") : null),
            h("td", { class: "py-1.5 pr-3 text-right" }, sc.runs),
            h("td", { class: "py-1.5 pr-3 text-right font-semibold text-purple-300" }, sc.average),
            h("td", { class: "py-1.5 pr-3 text-right" }, sc.best),
            h("td", { class: "py-1.5 text-right text-slate-500" }, sc.last_used));
        row.addEventListener("click", () => select(sc.scenario_id));
        return row;
    });
    function select(id) {
        selected = id;
        for (const row of rows) row.classList.toggle("bg-purple-950/50", Number(row.dataset.id) === id);
        const sc = data.scenarios.find((x) => x.scenario_id === id);
        decksBox.replaceChildren(
            h("h3", { class: "text-sm font-semibold text-slate-300 mb-2" }, `Your best decks in ${sc.name}`),
            renderDecks(data, id),
            h("div", { class: "mt-4" }, renderCards(data, id)));
    }
    box.replaceChildren(
        title,
        careerPicker(data),
        h("p", { class: "text-[11px] text-slate-500" },
            "From your own runs: whites on the veteran each run produced. Scenarios and decks with few runs are ranked by an ",
            "average pulled towards the overall one, so a single lucky run doesn't win. Click a scenario to see its decks.",
            data.trainee ? " With one uma, each scenario is pulled towards your average in it with all umas." : ""),
        h("div", { class: "overflow-x-auto" },
            h("table", { class: "w-full text-xs" },
                h("thead", {}, h("tr", { class: "text-slate-500 text-left" },
                    h("th", { class: "font-medium pb-1" }, "Scenario"),
                    h("th", { class: "font-medium pb-1 text-right pr-3" }, "Runs"),
                    h("th", { class: "font-medium pb-1 text-right pr-3" }, "Avg whites"),
                    h("th", { class: "font-medium pb-1 text-right pr-3" }, "Best"),
                    h("th", { class: "font-medium pb-1 text-right" }, "Last run"))),
                h("tbody", {}, rows))),
        decksBox,
        h("p", { class: "text-[11px] text-slate-500" },
            "Only cards you have used in a run appear, with the highest limit break seen. One of the six may have been a friend's card."));
    select(selected);
}

// Shown as soon as the Best plan tab is open with a roster: it needs no API key.
function maybeLoadCareer() {
    const onPlan = localStorage.getItem(STORE_TAB) === "plan";
    if (onPlan && state.roster && $("plan-career").classList.contains("hidden")) {
        loadCareer().catch((e) => showMessage(e.message));
    }
}

async function loadCareer() {
    const data = await api("/api/career", { json: {
        roster: state.roster,
        trainee: state.careerTrainee || null,
        owned_cards: state.owned ? state.owned.cards : null,
    } });
    state.career = data;
    renderCareer(data);
}

// ---------- Owned support cards (support_card_data.json) ----------

function updateCardsStatus() {
    const o = state.owned;
    $("cards-status").textContent = o
        ? `● ${o.cards.length} support cards from ${o.fileName} (${new Date(o.loadedAt).toLocaleString()})`
        : "No support cards loaded: decks are shown whatever cards you own.";
    $("cards-status").classList.toggle("text-emerald-400", Boolean(o));
    $("cards-clear").classList.toggle("hidden", !o);
}

function restoreCards() {
    try {
        const stored = JSON.parse(localStorage.getItem(STORE_CARDS) || "null");
        state.owned = stored && Array.isArray(stored.cards) ? stored : null;
    } catch {
        state.owned = null;
    }
    updateCardsStatus();
}

function reloadCareerIfShown() {
    if (state.roster && !$("plan-career").classList.contains("hidden")) {
        loadCareer().catch((e) => showMessage(e.message));
    }
}

async function uploadCards(event) {
    event.preventDefault();
    const file = $("cards-file").files[0];
    if (!file) {
        showMessage("Choose a support_card_data.json file first.");
        return;
    }
    await withBusy($("cards-btn"), async () => {
        const form = new FormData();
        form.append("file", file);
        const data = await api("/api/cards/parse", { form });
        state.owned = { cards: data.cards, fileName: file.name, loadedAt: new Date().toISOString() };
        localStorage.setItem(STORE_CARDS, JSON.stringify(state.owned));
        updateCardsStatus();
        const unknown = data.unknown.length ? ` ${data.unknown.length} of them have no name yet.` : "";
        showMessage(`Loaded ${data.cards.length} support cards.${unknown}`, "ok");
        reloadCareerIfShown();
    });
}

function clearCards() {
    localStorage.removeItem(STORE_CARDS);
    state.owned = null;
    $("cards-file").value = "";
    updateCardsStatus();
    reloadCareerIfShown();
}

async function runPlan() {
    await withBusy($("plan-run"), async () => {
        requireRoster();
        await loadCareer();
        if (!apiKey()) throw new Error("Save your uma.moe API key first, in the box at the top of the page.");
        if ($("plan-rank").value === "wishlist" && !wishlist().length) {
            throw new Error("Add some sparks to the wishlist first, or rank by another criterion.");
        }
        const body = {
            ...pairOptions(),
            limit: 20,
            trainee: Number($("plan-trainee").value) || null,
            rank_by: $("plan-rank").value,
            wishlist: wishlist().map((w) => w.base),
            needs: needs(),
            pages: Number($("plan-pages").value),
            min_main_white_count: Number($("plan-min-main-white").value) || null,
        };
        const data = await api("/api/plan", { json: body, headers: { "X-Uma-Api-Key": apiKey() } });
        // Rosters saved before G1 wins were kept have no "wins": race affinity is then 0.
        const noWins = state.roster.every((v) => !("wins" in v));
        // Rosters saved before "carried" was kept: the child estimate uses the default rates only.
        const noCarried = !data.child_rates.veterans;
        $("plan-info").textContent =
            `${data.rentals_scanned} rentals × ${data.veterans_considered} veterans · ` +
            `${data.trainees_considered} umas to train compared` +
            (noWins ? " · Load your file again to include G1 race affinity." : "") +
            (noCarried ? " · Load your file again so the child estimate learns from your veterans." : "");
        state.outlook = data.outlook;
        state.plans = data.plans.map((p, i) => ({ ...p, rank: i + 1 }));
        state.plansEmpty = body.needs.length
            ? "No pair carries the blue/pink sparks you asked for. Lower the stars or count their parents too."
            : "No plan found for these settings.";
        renderPlans();
    });
}

// Values the results can be reordered by, highest first; ties keep the search order.
const PLAN_SORTS = {
    veteran: (p) => p.veteran_expected,
    expected: (p) => p.expected_whites,
    child: (p) => p.child_expected,
    whites: (p) => p.white_count,
    wishlist: (p) => p.wishlist_expected,
    affinity: (p) => p.affinity.total,
    stars: (p) => p.white_stars,
};

function renderPlans() {
    const plans = state.plans || [];
    const value = PLAN_SORTS[$("plan-sort").value];
    const sorted = value ? [...plans].sort((x, y) => (value(y) ?? 0) - (value(x) ?? 0) || x.rank - y.rank) : plans;
    const bar = $("plan-sort-bar");
    bar.classList.toggle("hidden", plans.length < 2);
    bar.classList.toggle("flex", plans.length >= 2);
    $("plan-sort").querySelector('option[value="wishlist"]').disabled = !plans.some((p) => p.wishlist && p.wishlist.length);
    renderResults("plan-results", sorted, planCard, state.plansEmpty);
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
    maybeLoadCareer();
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
    $("plan-sort").addEventListener("change", renderPlans);
    $("cards-form").addEventListener("submit", uploadCards);
    $("cards-clear").addEventListener("click", clearCards);
    restoreCards();
    // Choosing the uma to train narrows the scenario/deck panel to its runs.
    $("plan-trainee").addEventListener("change", () => {
        state.careerTrainee = Number($("plan-trainee").value) || 0;
        if (state.roster && !$("plan-career").classList.contains("hidden")) {
            loadCareer().catch((e) => showMessage(e.message));
        }
    });
    $("wishlist-add").addEventListener("click", addToWishlist);
    $("wishlist-input").addEventListener("keydown", (e) => {
        if (e.key === "Enter") { e.preventDefault(); addToWishlist(); }
    });
    // Picking a suggestion from the list adds it right away.
    $("wishlist-input").addEventListener("change", () => { if (sparkBaseByName($("wishlist-input").value)) addToWishlist(); });
    $("wishlist-clear").addEventListener("click", () => saveWishlist([]));
    renderWishlist();
    restoreNeeds();
    for (const el of document.querySelectorAll(".need-input")) el.addEventListener("change", saveNeeds);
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
            maybeLoadCareer();
        } catch (e) {
            showMessage(`Your saved roster could not be read (${e.message}). Load the file again.`);
        }
    } else {
        renderRoster();
    }
});
