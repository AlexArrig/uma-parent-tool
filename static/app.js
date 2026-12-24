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
const TABS = ["plan", "career", "roster", "local", "rental"];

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
    planRank: "expected", // the "Rank by" of the last search
    outlook: null,     // last /api/plan outlook: the user's average whites and G1s, whites per G1
};

// What each "Rank by" means, in one line under the select.
const RANK_HINTS = {
    expected: "Whites the uma you train is expected to inherit in one career, with uma.moe's odds and affinity.",
    veteran: "Whites expected on the veteran you'll get: the uma that wins the most G1s in your runs, plus what this lineage adds.",
    child: "Whites of the parents and grandparents expected to end up on the veteran you'll get, measured on your own veterans.",
    whites: "Distinct whites on the two parents themselves (uma.moe's \"Main white count\").",
    wishlist: "Whites from your wishlist the uma you train is expected to inherit. Add them in More options.",
};

// The numbers on a plan card, in order; "key" matches "Rank by" and "Order by".
const PLAN_STATS = [
    { key: "expected", label: "Inherited", value: (p) => p.expected_whites, digits: 1,
      title: "Whites the uma you train is expected to inherit in one career" },
    { key: "veteran", label: "New veteran", value: (p) => p.veteran_expected, digits: 1,
      title: "Whites expected on the veteran you'll get: what this uma usually ends with, plus what this lineage adds" },
    { key: "child", label: "From the lineage", value: (p) => p.child_expected, digits: 1,
      title: "Whites of the parents and grandparents expected to end up on the veteran you'll get" },
    { key: "whites", label: "Parents' whites", value: (p) => p.white_count, digits: 0,
      title: "Distinct whites on the two parents (a spark both have counts once)" },
    { key: "wishlist", label: "Wishlist", value: (p) => (p.wishlist && p.wishlist.length ? p.wishlist_expected : null), digits: 1,
      title: "Wishlist whites the uma you train is expected to inherit" },
    { key: "affinity", label: "Affinity", value: (p) => p.affinity.total, digits: 0,
      title: "Affinity of the uma you train with the parents and their parents, as uma.moe computes it" },
];

// Values the results can be reordered by, highest first; ties keep the search order.
const PLAN_SORTS = {
    ...Object.fromEntries(PLAN_STATS.map((s) => [s.key, s.value])),
    stars: (p) => p.white_stars,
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

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

function showMessage(text, kind = "error") {
    const box = $("message");
    box.textContent = text;
    box.className = `message ${kind === "error" ? "error" : "ok"}`;
    box.hidden = false;
}

function clearMessage() {
    $("message").hidden = true;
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

function copyTrainerId(id) {
    if (!navigator.clipboard) return;
    navigator.clipboard.writeText(id).then(() => showMessage(`Trainer ID ${id} copied.`, "ok"));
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

// ---------- Small building blocks ----------

function chip(spark) {
    const cls = spark.kind === "white" ? `chip-${spark.subtype}` : `chip-${spark.kind}`;
    return h("span", { class: `chip ${cls}`, title: spark.kind === "white" ? `${spark.subtype} spark` : `${spark.kind} spark` },
        `${spark.name} ${spark.stars}★`);
}

function colorSparks(sparks) {
    return [...(sparks.blue || []), ...(sparks.pink || []), ...(sparks.green || [])].map(chip);
}

// A white with a percentage: the chance it is inherited, or ends up on the veteran.
function oddsChip(w, extra = "", title = "") {
    return h("span", { class: `chip chip-${w.subtype}${extra}`, title },
        w.name, h("span", { class: "pct" }, `${w.chance}%`));
}

function stat(value, label, { main = false, title = "", digits = 0 } = {}) {
    return h("div", { class: `stat${main ? " main" : ""}`, title },
        h("span", { class: "stat-value" }, typeof value === "number" ? value.toFixed(digits) : value),
        h("span", { class: "stat-label" }, label));
}

function section(title, ...children) {
    return h("div", { class: "section" }, h("h4", { class: "section-title" }, title), ...children);
}

function legend() {
    return h("div", { class: "legend" },
        h("span", {}, "Skill"), h("span", { class: "race" }, "Race"), h("span", { class: "scenario" }, "Scenario"));
}

function cardHead(position, title, ...lines) {
    return h("div", { class: "card-head" },
        h("span", { class: "rank" }, position),
        h("div", { class: "card-title" }, title, ...lines));
}

function pairTitle(a, b, aRole, bRole) {
    return h("div", { class: "pair" },
        a.name, aRole ? h("span", { class: "role" }, ` ${aRole}`) : null,
        h("span", { class: "plus" }, "+"),
        b.name, bRole ? h("span", { class: "role" }, ` ${bRole}`) : null);
}

function trainerLine(r) {
    return h("div", { class: "sub" },
        h("span", {}, "Rental from ", h("strong", {}, r.trainer_name)),
        r.follower_num != null ? h("span", {}, plural(r.follower_num, "follower")) : null,
        h("button", { class: "btn btn-small", onclick: () => copyTrainerId(r.account_id), title: "Copy the trainer ID to add them as a friend" },
            `Copy ID ${r.account_id}`));
}

// One parent in a card's details: its whites, its own parents, its blue/pink/green.
function parentDetail(role, v) {
    const rs = v.rank_score != null ? ` · rank score ${v.rank_score.toLocaleString()}` : "";
    return h("div", { class: "parent" },
        h("span", { class: "role" }, role),
        h("span", { class: "parent-name" }, v.name),
        h("span", {}, `${plural(v.main_white_count, "white")}${rs}`),
        v.parents && v.parents.length ? h("span", {}, `Its parents: ${v.parents.join(", ")}`) : null,
        h("div", { class: "chips" }, [...v.blue, ...v.pink, ...v.green].map(chip)));
}

function whitesSection(result) {
    return section(`All ${result.whites.length} whites on the two parents`,
        h("div", { class: "chips scroll" }, result.whites.map((w) => chip({ ...w, kind: "white" }))), legend());
}

function details(...children) {
    return h("details", { class: "details" }, h("summary", {}, "Details"), h("div", { class: "details-body" }, ...children));
}

// ---------- Your data (status in the top bar, files and key in the setup panel) ----------

function setStatus(id, ok, text) {
    $(id).textContent = text;
    $(id).className = `status-item ${ok ? "ok" : "missing"}`;
}

function openSetup(open) {
    $("setup").hidden = !open;
    $("setup-toggle").setAttribute("aria-expanded", String(open));
}

function updateRosterStatus() {
    const n = state.roster ? state.roster.length : 0;
    setStatus("status-roster", n > 0, n ? plural(n, "veteran") : "No veterans");
    if (n) {
        const when = state.meta && state.meta.loadedAt ? new Date(state.meta.loadedAt).toLocaleString() : "";
        const name = (state.meta && state.meta.fileName) || "file";
        $("roster-status").replaceChildren(h("span", { class: "ok" }, `✓ ${plural(n, "veteran")}`), ` from ${name}${when ? `, ${when}` : ""}`);
    } else {
        $("roster-status").textContent = "Not loaded.";
    }
    $("roster-clear").hidden = !n;
}

function showUnknown(unknown) {
    const box = $("unknown-warning");
    const sparks = (unknown && unknown.sparks) || [];
    const cards = (unknown && unknown.cards) || [];
    if (!sparks.length && !cards.length) {
        box.hidden = true;
        return;
    }
    const parts = [];
    if (sparks.length) parts.push(`${sparks.length} sparks`);
    if (cards.length) parts.push(`${cards.length} characters`);
    box.textContent = `${parts.join(" and ")} in your roster have no name yet (shown by ID). Counts are not affected.`;
    box.hidden = false;
}

function updateApiKeyStatus() {
    const has = Boolean(apiKey());
    setStatus("status-key", has, has ? "API key" : "No API key");
    $("api-key-status").replaceChildren(has ? h("span", { class: "ok" }, "✓ Saved") : "Not saved: needed for rentals.");
    $("api-key-clear").hidden = !has;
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

// ---------- Roster ----------

function veteranCard(v) {
    const stats = ["SPD", "STA", "PWR", "GUT", "WIT"];
    const whites = v.sparks.white;
    return h("article", { class: "card" },
        h("div", { class: "vet-head" },
            h("div", {},
                h("div", { class: "vet-name" }, v.name),
                h("div", { class: "vet-meta" }, `Rank score ${v.rank_score.toLocaleString()}`)),
            h("div", { class: "vet-count", title: "Distinct whites on this veteran" },
                h("div", { class: "stat-value" }, v.main_white_count),
                h("div", { class: "stat-label" }, `whites · ${v.white_count} with its parents`))),
        h("div", { class: "vet-stats" },
            stats.map((label, i) => h("div", {}, h("span", {}, label), h("strong", {}, v.stats[i])))),
        h("div", { class: "chips" }, colorSparks(v.sparks)),
        h("details", { class: "details" },
            h("summary", {}, "Whites and parents"),
            h("div", { class: "details-body" },
                section(`${plural(whites.length, "white")}`,
                    h("div", { class: "chips scroll" }, whites.length ? whites.map(chip) : "None"), legend()),
                ...v.parents.map((p) => section(`Parent: ${p.name}${p.borrowed ? " (borrowed)" : ""}`,
                    h("div", { class: "chips scroll" }, [...colorSparks(p.sparks), ...p.sparks.white.map(chip)]))))),
        h("button", { class: "btn btn-small", onclick: () => anchorOn(v) }, "Best partners among my veterans →"));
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
    $("roster-empty").hidden = state.veterans.length > 0;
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
        showMessage(`Loaded ${plural(data.roster.length, "veteran")}.`, "ok");
        if (apiKey()) openSetup(false);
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
        openSetup(true);
        throw new Error("Load your trained_chara_data.json first, in “Your data”.");
    }
}

function requireKey() {
    if (!apiKey()) {
        openSetup(true);
        throw new Error("Save your uma.moe API key first, in “Your data”.");
    }
}

function pairStats(result) {
    return h("div", { class: "stats" },
        stat(result.white_count, "Distinct whites", { main: true, title: "Distinct whites on the two parents (a spark both have counts once)" }),
        stat(result.white_stars, "White stars"),
        stat(result.shared, "In common", { title: "Whites both parents have: they count once" }));
}

function localPairCard(p, i) {
    return h("article", { class: "card" },
        cardHead(i + 1, pairTitle(p.a, p.b),
            h("div", { class: "sub" }, `${p.a.main_white_count} + ${p.b.main_white_count} whites`)),
        pairStats(p),
        details(
            h("div", { class: "two-col" }, parentDetail("Parent 1", p.a), parentDetail("Parent 2", p.b)),
            whitesSection(p)));
}

function rentalCard(m, i) {
    return h("article", { class: "card" },
        cardHead(i + 1, pairTitle(m.a, m.b, "yours", "rental"), trainerLine(m.b)),
        pairStats(m),
        details(
            h("div", { class: "two-col" }, parentDetail("Yours", m.a), parentDetail("Rental", m.b)),
            whitesSection(m)));
}

function renderResults(containerId, items, cardFn, emptyText) {
    $(containerId).replaceChildren(...(items.length ? items.map(cardFn) : [h("p", { class: "empty" }, emptyText)]));
}

function clearResults() {
    $("local-results").replaceChildren();
    $("rental-results").replaceChildren();
    $("plan-results").replaceChildren();
    $("plan-career").replaceChildren();
    state.career = null;
    state.plans = null;
    $("plan-summary").hidden = true;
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
            `${data.veterans_considered} veterans match the filter · ${data.pairs_considered.toLocaleString()} pairs checked`;
        renderResults("local-results", data.pairs, localPairCard, "No valid pairs with the current filter.");
    });
}

async function runRental() {
    await withBusy($("rental-run"), async () => {
        requireRoster();
        requireKey();
        const body = {
            ...pairOptions(),
            pages: Number($("rental-pages").value),
            min_main_white_count: Number($("rental-min-main-white").value) || null,
        };
        const data = await api("/api/pairs/rental", { json: body, headers: { "X-Uma-Api-Key": apiKey() } });
        $("rental-info").textContent =
            `${data.rentals_scanned} rentals checked against ${data.veterans_considered} of your veterans`;
        renderResults("rental-results", data.results, rentalCard, "uma.moe returned no rentals for these settings.");
    });
}

function anchorOn(v) {
    state.anchor = { id: v.id, name: v.name };
    renderAnchor();
    switchTab("local");
    runLocal();
}

function renderAnchor() {
    $("local-anchor").hidden = !state.anchor;
    $("local-anchor-name").textContent = state.anchor ? state.anchor.name : "";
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
        h("span", { class: "chip" }, w.name,
            h("button", {
                class: "chip-x", "aria-label": `Remove ${w.name}`,
                onclick: () => saveWishlist(wishlist().filter((x) => x.base !== w.base)),
            }, "✕"))));
    $("wishlist-clear").hidden = !list.length;
    updateOptionsCount();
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
    updateOptionsCount();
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

// "More options" says how many of its settings are in use, so a forgotten filter shows.
function updateOptionsCount() {
    const used = [
        $("plan-pages").value !== "2",
        Boolean($("plan-min-main-white").value),
        ...NEED_KINDS.map((k) => Boolean($(`need-${k}-base`).value)),
        wishlist().length > 0,
        Boolean($("blue-stat").value),
    ].filter(Boolean).length;
    $("plan-options-count").textContent = used ? `· ${used} in use` : "";
}

// ---------- Best plan ----------

function planNotes(p) {
    const notes = [];
    if (p.needs && p.needs.length) {
        notes.push(h("div", {}, "Carries ", p.needs.map((n, i) => [
            i ? ", " : "",
            h("strong", {}, `${n.name} ${n.stars}★`),
            ` (at least ${n.min_stars}★ ${n.scope === "lineage" ? "with their parents" : "on the two parents"})`,
        ])));
    }
    if (p.wishlist && p.wishlist.length) {
        const have = p.wishlist.filter((w) => w.chance != null).length;
        notes.push(h("div", {}, h("strong", {}, `${have} of ${p.wishlist.length}`), " wishlist whites on these parents"));
    }
    return notes.length ? h("div", { class: "notes" }, notes) : null;
}

function traineeRuns(charaId) {
    return state.career ? state.career.trainees.find((t) => t.chara_id === charaId) : null;
}

function traineeSection(p) {
    const t = p.trainee;
    const a = p.affinity;
    const parts = [`yours ${a.parent_one}`, `rental ${a.parent_two}`, `parents together ${a.parent_pair}`];
    if (a.race) parts.push(`G1 races ${a.race}`);
    const o = state.outlook;
    const runs = traineeRuns(t.chara_id);
    return section(`Uma to train: ${t.name}`,
        h("div", { class: "notes" },
            h("div", {}, h("strong", {}, `Affinity ${a.total}`), ` = ${parts.join(" + ")}`),
            t.outlook_whites != null && o
                ? h("div", {}, `In your runs ${t.name} wins about ${t.g1} G1s (${plural(t.runs, "run")}; your average ${o.mean_g1}), `,
                    `so ≈ ${t.outlook_whites} whites on the veteran (your average ${o.mean_whites}).`)
                : h("div", {}, `You have no runs with ${t.name} yet.`),
            runs
                ? h("div", {}, `Best scenario for it: ${runs.best_scenario.name} (average ${runs.best_scenario.average} whites over ${plural(runs.best_scenario.runs, "run")}). `,
                    h("button", { class: "btn btn-small", onclick: () => showCareerFor(t.chara_id) }, `Scenario & deck for ${t.name} →`))
                : null,
            p.alternatives.length
                ? h("div", {}, "Also good: ", p.alternatives.map((x) => `${x.name} (≈ ${x.expected_whites.toFixed(1)} inherited` +
                    (x.outlook_whites != null ? `, ≈ ${x.outlook_whites} on the veteran` : "") + ")").join(", "))
                : null));
}

function planCard(p, i) {
    const sortKey = $("plan-sort").value;
    const mainKey = sortKey === "rank" ? state.planRank : sortKey;
    const stats = PLAN_STATS.filter((s) => s.value(p) != null);
    const grand = p.odds.filter((o) => o.grandparent_only).length;
    return h("article", { class: "card" },
        cardHead(i + 1,
            pairTitle(p.a, p.b, "yours", "rental"),
            h("div", { class: "train" }, "Train ", h("strong", {}, p.trainee.name),
                p.rank !== i + 1 ? h("span", { class: "moved", title: "Position by the search's Rank by" }, `(#${p.rank} in the search)`) : null),
            trainerLine(p.b)),
        h("div", { class: "stats" }, stats.map((s) =>
            stat(s.value(p), s.label, { main: s.key === mainKey, title: s.title, digits: s.digits }))),
        planNotes(p),
        details(
            h("div", { class: "two-col" }, parentDetail("Yours", p.a), parentDetail("Rental", p.b)),
            traineeSection(p),
            p.wishlist && p.wishlist.length
                ? section("Wishlist: chance each is inherited",
                    h("div", { class: "chips" }, p.wishlist.map((w) => w.chance != null
                        ? oddsChip({ ...w, subtype: "skill" })
                        : h("span", { class: "chip missing", title: "Not on these parents" }, w.name))))
                : null,
            section(`Whites inherited: chance for each of the ${p.odds.length}`,
                h("div", { class: "chips scroll" }, p.odds.map((o) => oddsChip(o, o.grandparent_only ? " dim" : "",
                    o.grandparent_only ? "Only on a grandparent: inherited at a lower affinity" : "Chance it is inherited at least once in the career"))),
                h("div", { class: "legend" }, h("span", {}, "Skill"), h("span", { class: "race" }, "Race"), h("span", { class: "scenario" }, "Scenario"),
                    grand ? h("span", {}, h("i", {}, "Italic"), `: only on a grandparent (${grand})`) : null)),
            p.child && p.child.length
                ? section("Lineage whites: chance each ends up on the new veteran",
                    h("div", { class: "chips scroll" }, p.child.map((w) => oddsChip(w))),
                    h("p", { class: "section-note" }, "From how often a white carried by as many of the parents and grandparents ended up on your own veterans."))
                : null));
}

async function runPlan() {
    await withBusy($("plan-run"), async () => {
        requireRoster();
        requireKey();
        if ($("plan-rank").value === "wishlist" && !wishlist().length) {
            $("plan-options").open = true;
            throw new Error("Add some sparks to the wishlist first (in More options), or rank by something else.");
        }
        await loadCareer();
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
        // Rosters saved by older versions lack G1 wins or the lineage cases.
        const noWins = state.roster.every((v) => !("wins" in v));
        const noCarried = !data.child_rates.veterans;
        $("plan-info").textContent =
            `${data.rentals_scanned} rentals × ${data.veterans_considered} of your veterans · ${data.trainees_considered} umas to train compared` +
            (noWins || noCarried ? " · Load your file again for the full estimates." : "");
        state.outlook = data.outlook;
        state.planRank = body.rank_by;
        $("plan-sort").value = "rank";
        state.plans = data.plans.map((p, i) => ({ ...p, rank: i + 1 }));
        state.plansEmpty = body.needs.length
            ? "No pair carries the blue/pink sparks you asked for. Lower the stars or count their parents too."
            : "No plan found for these settings.";
        renderPlans();
    });
}

function renderPlans() {
    const plans = state.plans || [];
    const value = PLAN_SORTS[$("plan-sort").value];
    const sorted = value ? [...plans].sort((x, y) => (value(y) ?? -1) - (value(x) ?? -1) || x.rank - y.rank) : plans;
    $("plan-summary").hidden = state.plans == null;
    $("plan-sort").closest(".sort").hidden = plans.length < 2;
    $("plan-sort").querySelector('option[value="wishlist"]').disabled = !plans.some((p) => p.wishlist && p.wishlist.length);
    $("plan-sort").querySelector('option[value="veteran"]').disabled = !plans.some((p) => p.veteran_expected != null);
    renderResults("plan-results", sorted, planCard, state.plansEmpty);
}

// ---------- Scenario and deck (from the user's own runs) ----------

// With the owned cards loaded: "not owned", or the user's limit break when lower than in the run.
function ownedNote(c) {
    if (!state.career || !state.career.has_owned) return null;
    if (c.owned_lb == null) return h("span", { class: "tag warn" }, "not owned");
    if (c.owned_lb < c.limit_break) return h("span", { class: "tag warn" }, `you have LB${c.owned_lb}`);
    return null;
}

function supportChip(c) {
    const lb = c.limit_break != null ? ` · LB${c.limit_break}` : "";
    const notOwned = state.career && state.career.has_owned && c.owned_lb == null;
    return h("span", { class: "chip" + (notOwned ? " warn-border" : ""), title: c.title ? `[${c.title}] ${c.name}` : c.name },
        `${c.name} · ${[c.rarity, c.type].filter(Boolean).join(" ")}${lb}`, ownedNote(c));
}

function runsLine(g) {
    return `${plural(g.runs, "run")} · average ${g.average} whites · best ${g.best} ` +
        `(${g.best_run.name}, ${g.best_run.created}) · last used ${g.last_used}`;
}

function showCareerFor(charaId) {
    state.careerTrainee = charaId;
    switchTab("career");
    loadCareer().then(() => window.scrollTo({ top: 0, behavior: "smooth" })).catch((e) => showMessage(e.message));
}

function renderCards(data, scenarioId) {
    const cards = (data.cards || {})[String(scenarioId)] || [];
    if (!cards.length) return null;
    return section("Single cards: whites in the runs that used them, against the scenario average",
        h("div", { class: "chips" }, cards.map((c) => {
            const sign = c.delta > 0 ? "+" : "";
            return h("span", {
                class: "chip" + (c.few_runs ? " dim" : ""),
                title: `[${c.title || ""}] ${c.name}: ${runsLine(c)}. Scenario average ${c.baseline}.`,
            },
            `${c.name} · LB${c.limit_break}`,
            h("span", { class: c.delta > 0 ? "delta-up" : "delta-down" }, `${sign}${c.delta}`),
            h("span", { class: "pct" }, `(${c.runs})`),
            ownedNote(c));
        })),
        h("p", { class: "section-note" },
            "Runs in brackets. A card often used with good parents looks better than it is: read it as a hint."));
}

function renderDecks(data, scenarioId) {
    const decks = data.decks[String(scenarioId)] || [];
    if (!data.has_decks) return h("p", { class: "warn" }, "Load your file again to see the decks of your runs.");
    if (!decks.length) {
        return h("p", { class: "hint" }, data.has_owned
            ? "None of your decks in this scenario can be built with the cards you own (at most one borrowed)."
            : "No decks recorded for this scenario.");
    }
    return h("div", { class: "results" }, decks.slice(0, 3).map((d, i) =>
        h("div", { class: `deck${i === 0 ? " best" : ""}` },
            h("div", { class: "deck-head" },
                `Deck ${i + 1}`,
                i === 0 ? h("span", { class: "tag" }, "Recommended") : null,
                d.few_runs ? h("span", { class: "tag warn", title: "Few runs: less reliable" }, "few runs") : null,
                data.has_owned
                    ? (d.missing ? h("span", { class: "tag warn" }, "borrow one card") : h("span", { class: "tag ok" }, "you own all six"))
                    : null),
            h("div", { class: "chips" }, d.cards.map(supportChip)),
            h("div", { class: "hint" }, runsLine(d)))));
}

function careerPicker(data) {
    const select = h("select", { class: "input", id: "career-trainee" },
        h("option", { value: "" }, "All umas"),
        data.trainees.map((t) => h("option", { value: String(t.chara_id) }, `${t.name} · ${plural(t.runs, "run")}`)));
    select.value = data.trainee ? String(data.trainee) : "";
    select.addEventListener("change", () => showCareerFor(Number(select.value) || 0));
    return h("label", { class: "field" }, h("span", {}, "Runs of"), select);
}

function renderCareer(data) {
    const box = $("plan-career");
    const name = data.trainee ? (traineeRuns(data.trainee)?.name || "this uma") : null;
    const head = h("div", { class: "career-head" },
        h("div", {},
            h("h2", {}, name ? `Scenario and deck for ${name}` : "Scenario and deck for the most whites"),
            h("p", { class: "hint" }, "From your own runs: the whites on the veteran each run produced. Click a scenario to see its decks.")),
        careerPicker(data));
    if (!data.scenarios.length) {
        box.replaceChildren(head, h("p", { class: "empty" }, name ? `You have no runs with ${name} yet.` : "No scenario recorded in your runs."));
        return;
    }
    const decksBox = h("div", { class: "career" });
    const rows = data.scenarios.map((sc, i) => {
        const row = h("tr", { "data-id": sc.scenario_id },
            h("td", {}, h("strong", {}, sc.name),
                i === 0 ? h("span", { class: "tag" }, "Best") : null,
                sc.few_runs ? h("span", { class: "tag warn" }, "few runs") : null),
            h("td", { class: "num" }, sc.runs),
            h("td", { class: "num" }, h("strong", {}, sc.average)),
            h("td", { class: "num" }, sc.best),
            h("td", { class: "num" }, sc.last_used));
        row.addEventListener("click", () => select(sc.scenario_id));
        return row;
    });
    function select(id) {
        for (const row of rows) row.classList.toggle("selected", Number(row.dataset.id) === id);
        const sc = data.scenarios.find((x) => x.scenario_id === id);
        decksBox.replaceChildren(
            section(`Your best decks in ${sc.name}`, renderDecks(data, id)),
            renderCards(data, id));
    }
    box.replaceChildren(
        head,
        h("div", { class: "table-wrap" },
            h("table", {},
                h("thead", {}, h("tr", {},
                    h("th", {}, "Scenario"),
                    h("th", { class: "num" }, "Runs"),
                    h("th", { class: "num", title: "Average pulled towards the overall one when there are few runs" }, "Avg whites"),
                    h("th", { class: "num" }, "Best"),
                    h("th", { class: "num" }, "Last run"))),
                h("tbody", {}, rows))),
        decksBox,
        h("p", { class: "section-note" },
            "Scenarios and decks with few runs are pulled towards the average, so one lucky run doesn't win. ",
            data.trainee ? "With one uma, each scenario is compared with your average there with all umas. " : "",
            "Only cards used in a run appear, with the highest limit break seen; one of the six may have been a friend's."));
    select(data.scenarios[0].scenario_id);
}

// The scenario/deck data needs no API key: load it when its tab or the plan is open.
function maybeLoadCareer() {
    const tab = localStorage.getItem(STORE_TAB);
    if ((tab === "career" || tab === "plan") && state.roster && !state.career) {
        loadCareer().catch((e) => showMessage(e.message));
    }
    if (tab === "career" && !state.roster) {
        $("plan-career").replaceChildren(h("p", { class: "empty" }, "Load your trained_chara_data.json in “Your data” to see your scenarios and decks."));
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

function reloadCareerIfShown() {
    if (state.roster && state.career) loadCareer().catch((e) => showMessage(e.message));
}

// ---------- Owned support cards (support_card_data.json) ----------

function updateCardsStatus() {
    const o = state.owned;
    $("cards-status").replaceChildren(o
        ? h("span", {}, h("span", { class: "ok" }, `✓ ${plural(o.cards.length, "card")}`), ` from ${o.fileName}, ${new Date(o.loadedAt).toLocaleString()}`)
        : "Not loaded: decks are shown whatever cards you own.");
    $("cards-clear").hidden = !o;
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
        showMessage(`Loaded ${plural(data.cards.length, "support card")}.${unknown}`, "ok");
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

// ---------- Tabs ----------

function switchTab(name) {
    if (!TABS.includes(name)) name = "plan";
    for (const btn of document.querySelectorAll(".tab")) {
        btn.setAttribute("aria-selected", String(btn.dataset.tab === name));
    }
    for (const panel of document.querySelectorAll(".tab-panel")) {
        panel.hidden = panel.id !== `tab-${name}`;
    }
    // The blue-spark filter is one block, shown in the options of the tab that uses it.
    const slot = $(`tab-${name}`).querySelector(".filters-slot");
    const filters = $("pair-filters");
    if (slot) slot.append(filters);
    filters.hidden = !slot;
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

    $("setup-toggle").addEventListener("click", () => openSetup($("setup").hidden));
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
    $("plan-rank").addEventListener("change", () => { $("plan-rank-hint").textContent = RANK_HINTS[$("plan-rank").value] || ""; });
    $("plan-rank-hint").textContent = RANK_HINTS[$("plan-rank").value] || "";
    $("cards-form").addEventListener("submit", uploadCards);
    $("cards-clear").addEventListener("click", clearCards);
    restoreCards();
    // Choosing the uma to train narrows the scenario/deck panel to its runs.
    $("plan-trainee").addEventListener("change", () => {
        state.careerTrainee = Number($("plan-trainee").value) || 0;
        reloadCareerIfShown();
    });
    $("wishlist-add").addEventListener("click", addToWishlist);
    $("wishlist-input").addEventListener("keydown", (e) => {
        if (e.key === "Enter") { e.preventDefault(); addToWishlist(); }
    });
    // Picking a suggestion from the list adds it right away.
    $("wishlist-input").addEventListener("change", () => { if (sparkBaseByName($("wishlist-input").value)) addToWishlist(); });
    $("wishlist-clear").addEventListener("click", () => saveWishlist([]));
    restoreNeeds();
    for (const el of document.querySelectorAll(".need-input")) el.addEventListener("change", saveNeeds);
    for (const id of ["plan-pages", "plan-min-main-white", "blue-stat"]) $(id).addEventListener("change", updateOptionsCount);
    renderWishlist();
    $("local-anchor-clear").addEventListener("click", () => { state.anchor = null; renderAnchor(); });
    for (const btn of document.querySelectorAll(".tab")) {
        btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    }

    updateApiKeyStatus();
    const stored = loadStoredRoster();
    if (stored) {
        state.roster = stored.roster;
        state.meta = stored.meta;
    }
    updateRosterStatus();
    // First visit, or something missing: show "Your data".
    openSetup(!stored || !apiKey());
    switchTab(localStorage.getItem(STORE_TAB) || "plan");

    if (stored) {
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
