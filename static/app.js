"use strict";

// Browser state. The compact roster lives in localStorage so it survives
// reloads and server restarts; the server never stores it.
// Interface texts come from static/i18n.js (t, num, dec, when, applyI18n, setLang, LANG).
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
    unknown: null,     // names missing from the tables, from the last roster answer
    anchor: null,      // veteran fixed as one parent in local search
    career: null,      // last /api/career answer
    careerTrainee: 0,  // character the scenario/deck panel is narrowed to (0 = all umas)
    owned: null,       // {cards: [[support card, limit break]], fileName, loadedAt} from support_card_data.json
    local: null,       // last /api/pairs/local answer
    rental: null,      // last /api/pairs/rental answer
    plan: null,        // last /api/plan answer and its request: {data, body}
    plans: null,       // its plans, each with its search rank in "rank"
    message: null,     // the message shown: {key, params, kind} or {text, kind}
};

// The numbers on a plan card, in order; "key" matches "Rank by" and "Order by".
const PLAN_STATS = [
    { key: "expected", value: (p) => p.expected_whites, digits: 1 },
    { key: "veteran", value: (p) => p.veteran_expected, digits: 1 },
    { key: "child", value: (p) => p.child_expected, digits: 1 },
    { key: "whites", value: (p) => p.white_count, digits: 0 },
    { key: "wishlist", value: (p) => (p.wishlist && p.wishlist.length ? p.wishlist_expected : null), digits: 1 },
    { key: "affinity", value: (p) => p.affinity.total, digits: 0 },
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

// "3 veterans" / "3 veterani".
const count = (key, n) => t(`count.${key}`, { n: num(n) });

// A message is kept as a key, so it follows a change of language (a param can be a function,
// evaluated when drawn); server errors come already translated.
function showMessage(key, params = {}, kind = "error") {
    state.message = { key, params, kind };
    renderMessage();
}

function showText(text, kind = "error") {
    state.message = { text, kind };
    renderMessage();
}

function renderMessage() {
    const box = $("message");
    const m = state.message;
    box.hidden = !m;
    if (!m) return;
    const params = Object.fromEntries(Object.entries(m.params || {}).map(([k, v]) => [k, typeof v === "function" ? v() : v]));
    box.textContent = m.text != null ? m.text : t(m.key, params);
    box.className = `message ${m.kind === "error" ? "error" : "ok"}`;
}

function clearMessage() {
    state.message = null;
    renderMessage();
}

// Errors thrown with an interface text key; others (the server's) are shown as they are.
class UiError extends Error {
    constructor(key, params = {}) {
        super(key);
        this.key = key;
        this.params = params;
    }
}

function showError(e) {
    if (e instanceof UiError) showMessage(e.key, e.params);
    else showText(e.message);
}

// Bodies from this size on are sent gzipped (the server unpacks them): the
// roster and the saved rentals go in about a tenth of the bytes, which a
// phone notices. Browsers without CompressionStream send them as they are.
const GZIP_FROM = 16 * 1024;

async function gzip(blob) {
    if (typeof CompressionStream === "undefined") return null;
    try {
        return await new Response(blob.stream().pipeThrough(new CompressionStream("gzip"))).blob();
    } catch {
        return null;
    }
}

// An uploaded file, gzipped when the browser can (the server recognises it).
async function packFile(file) {
    return (await gzip(file)) || file;
}

async function api(path, { json, form, headers } = {}) {
    const opts = { method: "POST", headers: { "X-Lang": LANG, ...(headers || {}) } };
    if (form) opts.body = form;
    if (json) {
        const text = JSON.stringify(json);
        const packed = text.length >= GZIP_FROM ? await gzip(new Blob([text])) : null;
        opts.body = packed || text;
        opts.headers["Content-Type"] = "application/json";
        if (packed) opts.headers["Content-Encoding"] = "gzip";
    }
    let res;
    try {
        res = await fetch(path, opts);
    } catch {
        throw new UiError("msg.unreachable");
    }
    let data = null;
    try { data = await res.json(); } catch { /* not JSON */ }
    if (!res.ok) {
        if (data && data.error) throw new Error(data.error);
        throw new UiError("msg.http", { status: res.status });
    }
    return data;
}

async function withBusy(button, fn) {
    button.disabled = true;
    button.dataset.busy = "1";
    button.textContent = t("busy");
    clearMessage();
    try {
        await fn();
    } catch (e) {
        showError(e);
    } finally {
        button.disabled = false;
        delete button.dataset.busy;
        button.textContent = t(button.dataset.i18n);
    }
}

function copyTrainerId(id) {
    if (!navigator.clipboard) return;
    navigator.clipboard.writeText(id).then(() => showMessage("copied", { id }, "ok"));
}

// ---------- Storage ----------

function saveRoster() {
    try {
        localStorage.setItem(STORE_ROSTER, JSON.stringify({ meta: state.meta, roster: state.roster }));
    } catch {
        showMessage("msg.save_failed");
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
    const kind = spark.kind === "white" ? spark.subtype : spark.kind;
    return h("span", { class: `chip chip-${kind}`, title: t("spark_title", { kind: t(`kind.${kind}`) }) },
        `${spark.name} ${spark.stars}★`);
}

function colorSparks(sparks) {
    return [...(sparks.blue || []), ...(sparks.pink || []), ...(sparks.green || [])].map(chip);
}

// A white with a percentage: the chance it is inherited, or ends up on the veteran.
function oddsChip(w, extra = "", title = "") {
    return h("span", { class: `chip chip-${w.subtype}${extra}`, title },
        w.name, h("span", { class: "pct" }, `${dec(w.chance)}%`));
}

function stat(value, label, { main = false, title = "", digits = 0 } = {}) {
    return h("div", { class: `stat${main ? " main" : ""}`, title },
        h("span", { class: "stat-value" }, typeof value === "number" ? num(value, digits) : value),
        h("span", { class: "stat-label" }, label));
}

function section(title, ...children) {
    return h("div", { class: "section" }, h("h4", { class: "section-title" }, title), ...children);
}

function legend(...extra) {
    return h("div", { class: "legend" },
        h("span", {}, t("kind.skill")), h("span", { class: "race" }, t("kind.race")),
        h("span", { class: "scenario" }, t("kind.scenario")), ...extra);
}

function cardHead(position, title, ...lines) {
    return h("div", { class: "card-head" },
        h("span", { class: "rank" }, position),
        h("div", { class: "card-title" }, title, ...lines));
}

function pairTitle(a, b, aRole, bRole) {
    return h("div", { class: "pair" },
        a.name, aRole ? h("span", { class: "role" }, ` ${t(aRole)}`) : null,
        h("span", { class: "plus" }, "+"),
        b.name, bRole ? h("span", { class: "role" }, ` ${t(bRole)}`) : null);
}

function trainerLine(r) {
    return h("div", { class: "sub" },
        h("span", {}, `${t("rental_from")} `, h("strong", {}, r.trainer_name)),
        r.follower_num != null ? h("span", {}, count("followers", r.follower_num)) : null,
        h("button", { class: "btn btn-small", onclick: () => copyTrainerId(r.account_id), title: t("copy_id_t") },
            t("copy_id", { id: r.account_id })));
}

// One parent in a card's details: its whites, its own parents, its blue/pink/green.
function parentDetail(role, v) {
    return h("div", { class: "parent" },
        h("span", { class: "role" }, t(role)),
        h("span", { class: "parent-name" }, v.name),
        h("span", {}, count("whites", v.main_white_count),
            v.rank_score != null ? t("parent.rank_score", { n: num(v.rank_score) }) : ""),
        v.parents && v.parents.length ? h("span", {}, t("parent.parents", { list: v.parents.join(", ") })) : null,
        h("div", { class: "chips" }, [...v.blue, ...v.pink, ...v.green].map(chip)));
}

function whitesSection(result) {
    return section(t("pair.all_whites", { n: result.whites.length }),
        h("div", { class: "chips scroll" }, result.whites.map((w) => chip({ ...w, kind: "white" }))), legend());
}

function details(...children) {
    return h("details", { class: "details" }, h("summary", {}, t("details")), h("div", { class: "details-body" }, ...children));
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

function loadedLine(countText, fileName, loadedAt) {
    return h("span", {}, h("span", { class: "ok" }, t("status.loaded", { count: countText })),
        t("status.from", { file: fileName, when: when(loadedAt) }));
}

function updateRosterStatus() {
    const n = state.roster ? state.roster.length : 0;
    setStatus("status-roster", n > 0, n ? count("veterans", n) : t("status.veterans_none"));
    $("roster-status").replaceChildren(n
        ? loadedLine(count("veterans", n), (state.meta && state.meta.fileName) || "file", state.meta && state.meta.loadedAt)
        : t("status.not_loaded"));
    $("roster-clear").hidden = !n;
}

function showUnknown(unknown) {
    state.unknown = unknown;
    const box = $("unknown-warning");
    const sparks = (unknown && unknown.sparks) || [];
    const cards = (unknown && unknown.cards) || [];
    if (!sparks.length && !cards.length) {
        box.hidden = true;
        return;
    }
    const parts = [];
    if (sparks.length) parts.push(count("sparks", sparks.length));
    if (cards.length) parts.push(count("characters", cards.length));
    box.textContent = t("unknown.msg", { parts: parts.join(t("unknown.and")) });
    box.hidden = false;
}

function updateApiKeyStatus() {
    const has = Boolean(apiKey());
    setStatus("status-key", has, has ? t("status.key") : t("status.key_none"));
    $("api-key-status").replaceChildren(has ? h("span", { class: "ok" }, t("status.key_saved")) : t("status.key_missing"));
    $("api-key-clear").hidden = !has;
    $("api-key-input").value = has ? apiKey() : "";
}

function saveApiKey() {
    const value = $("api-key-input").value.trim();
    if (!value) {
        showMessage("msg.paste_key");
        return;
    }
    localStorage.setItem(STORE_API_KEY, value);
    updateApiKeyStatus();
    showMessage("msg.key_saved", {}, "ok");
}

function clearApiKey() {
    localStorage.removeItem(STORE_API_KEY);
    updateApiKeyStatus();
}

// The file pickers show the chosen file's name, or "No file chosen" in the current language.
function showFileName(input) {
    const label = document.querySelector(`[data-file-for="${input.id}"]`);
    const file = input.files[0];
    if (file) {
        label.removeAttribute("data-i18n");
        label.textContent = file.name;
    } else {
        label.dataset.i18n = "no_file";
        label.textContent = t("no_file");
    }
}

function resetFile(input) {
    input.value = "";
    showFileName(input);
}

// ---------- Roster ----------

// Whether to keep a veteran: the server's verdict, plus a white that only this
// veteran carries and that is in the wishlist (the server doesn't see the wishlist).
function keepOf(v) {
    const k = v.keep;
    if (!k) return null;
    const wished = new Set(wishlist().map((w) => w.base));
    const wish = k.unique.filter((s) => wished.has(s.base));
    const reasons = wish.length ? [...k.reasons, "wishlist"] : k.reasons;
    return { ...k, reasons, wish, keep: reasons.length > 0 };
}

function keepReason(reason, k, v) {
    const names = (list) => list.map((s) => `${s.name} ${s.stars}★`).join(", ");
    if (reason === "best_chara" || reason === "best_rank") return t(`keep.r.${reason}`, { name: v.name });
    if (reason === "best_spark") return t("keep.r.best_spark", { sparks: names(k.best_sparks) });
    if (reason === "wishlist") return t("keep.r.wishlist", { sparks: k.wish.map((s) => s.name).join(", ") });
    return t(`keep.r.${reason}`);
}

function keepBlock(v, k) {
    const total = state.veterans.length;
    const params = { e: dec(k.value), name: k.trainee, place: num(k.place), n: num(total) };
    return h("div", { class: "vet-keep" },
        h("div", { title: t("keep.value_t") }, t(k.trainee ? "keep.value" : "keep.value_none", params)),
        k.keep
            ? h("div", { class: "keep-why" }, k.reasons.map((r) => keepReason(r, k, v)).join(" · "))
            : h("div", { class: "keep-why" }, t("keep.better_same", { n: k.better_same, name: v.name })),
        k.unique.length > 0 && h("div", { class: "keep-unique" },
            h("span", {}, t("keep.unique")), h("div", { class: "chips" }, k.unique.map(chip))));
}

function veteranCard(v) {
    const stats = ["SPD", "STA", "PWR", "GUT", "WIT"];
    const whites = v.sparks.white;
    const k = keepOf(v);
    return h("article", { class: "card" },
        h("div", { class: "vet-head" },
            h("div", {},
                h("div", { class: "vet-name" }, h("span", { class: "vet-name-text" }, v.name),
                    k && h("span", { class: `tag ${k.keep ? "ok" : "warn"}` }, t(k.keep ? "keep.tag_keep" : "keep.tag_go"))),
                h("div", { class: "vet-meta" }, [t("roster.rank_score", { n: num(v.rank_score) }), day(v.created)].filter(Boolean).join(" · "))),
            h("div", { class: "vet-count", title: t("roster.count_t") },
                h("div", { class: "stat-value" }, v.main_white_count),
                h("div", { class: "stat-label" }, t("roster.count", { n: v.white_count })))),
        h("div", { class: "vet-stats" },
            stats.map((label, i) => h("div", {}, h("span", {}, label), h("strong", {}, v.stats[i])))),
        k && keepBlock(v, k),
        h("div", { class: "chips" }, colorSparks(v.sparks)),
        h("details", { class: "details" },
            h("summary", {}, t("roster.open")),
            h("div", { class: "details-body" },
                section(count("whites", whites.length),
                    h("div", { class: "chips scroll" }, whites.length ? whites.map(chip) : t("roster.no_whites")), legend()),
                ...v.parents.map((p) => section(t("roster.parent", { name: p.name }) + (p.borrowed ? t("roster.borrowed") : ""),
                    h("div", { class: "chips scroll" }, [...colorSparks(p.sparks), ...p.sparks.white.map(chip)]))))),
        h("button", { class: "btn btn-small", onclick: () => anchorOn(v) }, t("roster.partners")));
}

// The roster is drawn a page at a time: hundreds of cards at once make every
// search keystroke and language change slow on a phone.
const ROSTER_PAGE = 30;
let rosterShown = ROSTER_PAGE;
let rosterSearchTimer = 0;

// A new search, order or view starts again from the first page.
function resetRoster() {
    rosterShown = ROSTER_PAGE;
    renderRoster();
}

function renderRoster() {
    const query = $("roster-search").value.trim().toLowerCase();
    const sortKey = $("roster-sort").value;
    const show = $("roster-show").value;
    const value = (v) => (v.keep ? v.keep.value : 0);
    const keeps = new Map(state.veterans.map((v) => [v, keepOf(v)]));
    const list = state.veterans
        .filter((v) => !query || v.name.toLowerCase().includes(query))
        .filter((v) => show === "all" || !keeps.get(v) || keeps.get(v).keep === (show === "keep"))
        .sort((a, b) => {
            // The ones that can go: the weakest parent first.
            if (show === "go") return value(a) - value(b);
            if (sortKey === "created") return String(b.created).localeCompare(String(a.created));
            if (sortKey === "value") return value(b) - value(a);
            return (b[sortKey] - a[sortKey]) || (b.white_count - a.white_count);
        });
    $("roster-sort").disabled = show === "go";
    $("roster-list").replaceChildren(...list.slice(0, rosterShown).map(veteranCard));
    const rest = list.length - rosterShown;
    $("roster-more").hidden = rest <= 0;
    if (rest > 0) {
        $("roster-more-btn").textContent = t("roster.more", {
            n: num(Math.min(rest, ROSTER_PAGE)), shown: num(rosterShown), total: num(list.length) });
    }
    $("roster-empty").hidden = state.veterans.length > 0;
    renderKeepSummary(keeps, show);
}

function renderKeepSummary(keeps, show) {
    const known = [...keeps.values()].filter(Boolean);
    $("roster-keep").hidden = !known.length;
    if (!known.length) return;
    const go = known.filter((k) => !k.keep).length;
    $("roster-keep-line").textContent = go
        ? t("keep.summary", { go: num(go), n: num(state.veterans.length) }) + (show === "go" ? t("keep.sorted_go") : "")
        : t("keep.summary_none");
    $("roster-keep-show").hidden = !go || show === "go";
    $("roster-keep-how").textContent = t("keep.how");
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
        showMessage("msg.choose_roster");
        return;
    }
    await withBusy($("upload-btn"), async () => {
        const form = new FormData();
        form.append("file", await packFile(file), file.name);
        const data = await api("/api/roster/parse", { form });
        state.roster = data.roster;
        state.meta = { fileName: file.name, loadedAt: new Date().toISOString() };
        state.veterans = data.veterans;
        saveRoster();
        updateRosterStatus();
        showUnknown(data.unknown);
        renderRoster();
        clearResults();
        const n = data.roster.length;
        showMessage("msg.loaded_roster", { count: () => count("veterans", n) }, "ok");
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
    resetFile($("file-input"));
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
        throw new UiError("msg.need_roster");
    }
}

function requireKey() {
    if (!apiKey()) {
        openSetup(true);
        throw new UiError("msg.need_key");
    }
}

function pairStats(result) {
    return h("div", { class: "stats" },
        stat(result.white_count, t("stat.distinct"), { main: true, title: t("stat.whites_t") }),
        stat(result.white_stars, t("stat.stars")),
        stat(result.shared, t("stat.shared"), { title: t("stat.shared_t") }));
}

function localPairCard(p, i) {
    return h("article", { class: "card" },
        cardHead(i + 1, pairTitle(p.a, p.b),
            h("div", { class: "sub" }, t("pair.whites", { a: p.a.main_white_count, b: p.b.main_white_count }))),
        pairStats(p),
        details(
            h("div", { class: "two-col" }, parentDetail("role.parent1", p.a), parentDetail("role.parent2", p.b)),
            whitesSection(p)));
}

function rentalCard(m, i) {
    return h("article", { class: "card" },
        cardHead(i + 1, pairTitle(m.a, m.b, "role.yours", "role.rental"), trainerLine(m.b)),
        pairStats(m),
        details(
            h("div", { class: "two-col" }, parentDetail("role.Yours", m.a), parentDetail("role.Rental", m.b)),
            whitesSection(m)));
}

function renderResults(containerId, items, cardFn, emptyText) {
    $(containerId).replaceChildren(...(items.length ? items.map(cardFn) : [h("p", { class: "empty" }, emptyText)]));
}

function clearResults() {
    state.career = null;
    state.local = null;
    state.rental = null;
    state.rentalSearch = null;
    state.plan = null;
    state.plans = null;
    renderLocal();
    renderRental();
    renderPlans();
    $("plan-career").replaceChildren();
}

function renderLocal() {
    const data = state.local;
    $("local-info").textContent = data
        ? t("local.info", { v: num(data.veterans_considered), p: num(data.pairs_considered) }) : "";
    if (data) renderResults("local-results", data.pairs, localPairCard, t("local.empty"));
    else $("local-results").replaceChildren();
}

function renderRental() {
    const data = state.rental;
    $("rental-info").textContent = data
        ? t("rental.info", { r: num(data.rentals_scanned), v: num(data.veterans_considered) }) + cacheNote(data) : "";
    $("rental-refresh").hidden = !(data && data.rentals_from);
    if (data) renderResults("rental-results", data.results, rentalCard, t("rental.empty"));
    else $("rental-results").replaceChildren();
}

async function runLocal() {
    await withBusy($("local-run"), async () => {
        requireRoster();
        const body = { ...pairOptions(), anchor_id: state.anchor ? state.anchor.id : null };
        state.local = await api("/api/pairs/local", { json: body });
        renderLocal();
    });
}

// The friends' umas of the last uma.moe search, kept in memory for a few minutes:
// sent back with the next search, the server uses them when that search is the same.
const RENTAL_CACHE_MINUTES = 10;

function rentalCacheBody() {
    const c = state.rentalCache;
    if (!c || Date.now() - c.at > RENTAL_CACHE_MINUTES * 60000) return {};
    return { rentals_cache: { search: c.search, items: c.items } };
}

// Keeps the rentals of a new search; returns how many minutes old the ones used are.
function keepRentals(data) {
    if (data.rentals_cache) {
        state.rentalCache = { ...data.rentals_cache, at: Date.now() };
        delete data.rentals_cache;
    }
    return data.rentals_cached && state.rentalCache ? state.rentalCache.at : null;
}

// The very same search again within a few minutes: the results already found, with no request.
function sameSearch(previous, body) {
    return Boolean(previous && previous.at && Date.now() - previous.at < RENTAL_CACHE_MINUTES * 60000
        && JSON.stringify(previous.body) === JSON.stringify(body));
}

function cacheNote(data) {
    if (!data.rentals_from) return "";
    const min = Math.max(1, Math.round((Date.now() - data.rentals_from) / 60000));
    return t("cache.used", { n: min });
}

async function runRental(fresh = false) {
    await withBusy($("rental-run"), async () => {
        requireRoster();
        requireKey();
        if (fresh === true) state.rentalCache = null;
        const body = {
            ...pairOptions(),
            pages: Number($("rental-pages").value),
            min_main_white_count: Number($("rental-min-main-white").value) || null,
        };
        if (fresh !== true && state.rental && sameSearch(state.rentalSearch, body)) {
            state.rental.rentals_from = state.rentalSearch.at;
            renderRental();
            return;
        }
        const data = await api("/api/pairs/rental", {
            json: { ...body, ...rentalCacheBody() }, headers: { "X-Uma-Api-Key": apiKey() },
        });
        data.rentals_from = keepRentals(data);
        state.rental = data;
        state.rentalSearch = { body, at: data.rentals_from || Date.now() };
        renderRental();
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
    renderRoster(); // a white only one veteran has may now be wanted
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
        showMessage("msg.not_white", { name: input.value.trim() });
        return;
    }
    const list = wishlist();
    if (list.length >= MAX_WISHLIST) {
        showMessage("msg.wishlist_full", { n: MAX_WISHLIST });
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
                class: "chip-x", "aria-label": t("wishlist.remove", { name: w.name }),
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
    $("plan-options-count").textContent = used ? t("options.in_use", { n: used }) : "";
}

// ---------- Best plan ----------

function planNotes(p) {
    const notes = [];
    if (p.needs && p.needs.length) {
        notes.push(h("div", {}, t("plan.carries"), p.needs.map((n, i) => [
            i ? ", " : "",
            h("strong", {}, `${n.name} ${n.stars}★`),
            t(n.scope === "lineage" ? "plan.need_scope_lineage" : "plan.need_scope_parents", { n: n.min_stars }),
        ])));
    }
    if (p.wishlist && p.wishlist.length) {
        const have = p.wishlist.filter((w) => w.chance != null).length;
        notes.push(h("div", {}, h("strong", {}, t("plan.wishlist_have", { have, total: p.wishlist.length })), t("plan.wishlist_on")));
    }
    return notes.length ? h("div", { class: "notes" }, notes) : null;
}

function traineeRuns(charaId) {
    return state.career ? state.career.trainees.find((t) => t.chara_id === charaId) : null;
}

function traineeSection(p) {
    const tr = p.trainee;
    const a = p.affinity;
    const parts = [t("plan.aff_yours", { n: a.parent_one }), t("plan.aff_rental", { n: a.parent_two }), t("plan.aff_pair", { n: a.parent_pair })];
    if (a.race) parts.push(t("plan.aff_race", { n: a.race }));
    const o = state.plan && state.plan.data.outlook;
    const runs = traineeRuns(tr.chara_id);
    return section(t("plan.trainee_title", { name: tr.name }),
        h("div", { class: "notes" },
            h("div", {}, h("strong", {}, t("plan.affinity", { n: a.total })), ` = ${parts.join(" + ")}`),
            tr.outlook_whites != null && o
                ? h("div", {}, t("plan.outlook", {
                    name: tr.name, g1: dec(tr.g1), runs: count("runs", tr.runs), mean_g1: dec(o.mean_g1),
                    whites: dec(tr.outlook_whites), mean_whites: dec(o.mean_whites),
                }))
                : h("div", {}, t("plan.no_runs", { name: tr.name })),
            runs
                ? h("div", {}, t("plan.best_scenario", {
                    scenario: runs.best_scenario.name, avg: dec(runs.best_scenario.average), runs: count("runs", runs.best_scenario.runs),
                }), h("button", { class: "btn btn-small", onclick: () => showCareerFor(tr.chara_id) }, t("plan.career_for", { name: tr.name })))
                : null,
            p.alternatives.length
                ? h("div", {}, t("plan.also"), p.alternatives.map((x) => x.outlook_whites != null
                    ? t("plan.alt_vet", { name: x.name, e: num(x.expected_whites, 1), v: dec(x.outlook_whites) })
                    : t("plan.alt", { name: x.name, e: num(x.expected_whites, 1) })).join(", "))
                : null));
}

function planCard(p, i) {
    const sortKey = $("plan-sort").value;
    const mainKey = sortKey === "rank" ? state.plan.body.rank_by : sortKey;
    const stats = PLAN_STATS.filter((s) => s.value(p) != null);
    const grand = p.odds.filter((o) => o.grandparent_only).length;
    return h("article", { class: "card" },
        cardHead(i + 1,
            pairTitle(p.a, p.b, "role.yours", "role.rental"),
            h("div", { class: "train" }, t("plan.train"), h("strong", {}, p.trainee.name),
                p.rank !== i + 1 ? h("span", { class: "moved", title: t("plan.moved_t") }, t("plan.moved", { n: p.rank })) : null),
            trainerLine(p.b)),
        h("div", { class: "stats" }, stats.map((s) =>
            stat(s.value(p), t(`stat.${s.key}`), { main: s.key === mainKey, title: t(`stat.${s.key}_t`), digits: s.digits }))),
        planNotes(p),
        details(
            h("div", { class: "two-col" }, parentDetail("role.Yours", p.a), parentDetail("role.Rental", p.b)),
            traineeSection(p),
            p.wishlist && p.wishlist.length
                ? section(t("plan.wishlist_section"),
                    h("div", { class: "chips" }, p.wishlist.map((w) => w.chance != null
                        ? oddsChip({ ...w, subtype: "skill" })
                        : h("span", { class: "chip missing", title: t("plan.not_on_parents") }, w.name))))
                : null,
            section(t("plan.odds_section", { n: p.odds.length }),
                h("div", { class: "chips scroll" }, p.odds.map((o) => oddsChip(o, o.grandparent_only ? " dim" : "",
                    t(o.grandparent_only ? "plan.odds_grand_t" : "plan.odds_t")))),
                legend(grand ? h("span", {}, h("i", {}, t("plan.italic")), t("plan.italic_note", { n: grand })) : null)),
            p.child && p.child.length
                ? section(t("plan.child_section"),
                    h("div", { class: "chips scroll" }, p.child.map((w) => oddsChip(w))),
                    h("p", { class: "section-note" }, t("plan.child_note")))
                : null));
}

async function runPlan(fresh = false) {
    await withBusy($("plan-run"), async () => {
        requireRoster();
        requireKey();
        if (fresh === true) state.rentalCache = null;
        if ($("plan-rank").value === "wishlist" && !wishlist().length) {
            $("plan-options").open = true;
            throw new UiError("msg.wishlist_empty");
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
        if (fresh !== true && sameSearch(state.plan, body)) {
            state.plan.data.rentals_from = state.plan.at;
            state.plans = state.plan.data.plans.map((p, i) => ({ ...p, rank: i + 1 }));
            $("plan-sort").value = "rank";
            renderPlans();
            return;
        }
        const data = await api("/api/plan", {
            json: { ...body, ...rentalCacheBody() }, headers: { "X-Uma-Api-Key": apiKey() },
        });
        data.rentals_from = keepRentals(data);
        state.plan = { data, body, at: data.rentals_from || Date.now() };
        state.plans = data.plans.map((p, i) => ({ ...p, rank: i + 1 }));
        $("plan-sort").value = "rank";
        renderPlans();
    });
}

function renderPlans() {
    if (!state.plan) {
        $("plan-summary").hidden = true;
        $("plan-results").replaceChildren();
        return;
    }
    const { data, body } = state.plan;
    // Rosters saved by older versions lack G1 wins or the lineage cases.
    const noWins = state.roster && state.roster.every((v) => !("wins" in v));
    $("plan-info").textContent =
        t("plan.info", { r: num(data.rentals_scanned), v: num(data.veterans_considered), t: num(data.trainees_considered) }) +
        cacheNote(data) + (noWins || !data.child_rates.veterans ? t("plan.reload") : "");
    $("plan-refresh").hidden = !data.rentals_from;
    const plans = state.plans || [];
    const value = PLAN_SORTS[$("plan-sort").value];
    const sorted = value ? [...plans].sort((x, y) => (value(y) ?? -1) - (value(x) ?? -1) || x.rank - y.rank) : plans;
    $("plan-summary").hidden = false;
    $("plan-sort").closest(".sort").hidden = plans.length < 2;
    $("plan-sort").querySelector('option[value="wishlist"]').disabled = !plans.some((p) => p.wishlist && p.wishlist.length);
    $("plan-sort").querySelector('option[value="veteran"]').disabled = !plans.some((p) => p.veteran_expected != null);
    renderResults("plan-results", sorted, planCard, t(body.needs.length ? "plan.empty_needs" : "plan.empty"));
}

// ---------- Scenario and deck (from the user's own runs) ----------

// With the owned cards loaded: "not owned", or the user's limit break when lower than in the run.
function ownedNote(c) {
    if (!state.career || !state.career.has_owned) return null;
    if (c.owned_lb == null) return h("span", { class: "tag warn" }, t("career.not_owned"));
    if (c.owned_lb < c.limit_break) return h("span", { class: "tag warn" }, t("career.you_have", { n: c.owned_lb }));
    return null;
}

function supportChip(c) {
    const lb = c.limit_break != null ? ` · LB${c.limit_break}` : "";
    const notOwned = state.career && state.career.has_owned && c.owned_lb == null;
    return h("span", { class: "chip" + (notOwned ? " warn-border" : ""), title: c.title ? `[${c.title}] ${c.name}` : c.name },
        `${c.name} · ${[c.rarity, c.type].filter(Boolean).join(" ")}${lb}`, ownedNote(c));
}

function runsLine(g) {
    return t("career.runs_line", {
        runs: count("runs", g.runs), avg: dec(g.average), best: g.best,
        name: g.best_run.name, date: g.best_run.created, last: g.last_used,
    });
}

function showCareerFor(charaId) {
    state.careerTrainee = charaId;
    switchTab("career");
    loadCareer().then(() => window.scrollTo({ top: 0, behavior: "smooth" })).catch(showError);
}

function renderCards(data, scenarioId) {
    const cards = (data.cards || {})[String(scenarioId)] || [];
    if (!cards.length) return null;
    return section(t("career.cards_title"),
        h("div", { class: "chips" }, cards.map((c) => {
            const sign = c.delta > 0 ? "+" : "";
            return h("span", {
                class: "chip" + (c.few_runs ? " dim" : ""),
                title: `[${c.title || ""}] ${c.name}: ${t("career.card_t", { runs: runsLine(c), avg: dec(c.baseline) })}`,
            },
            `${c.name} · LB${c.limit_break}`,
            h("span", { class: c.delta > 0 ? "delta-up" : "delta-down" }, `${sign}${dec(c.delta)}`),
            h("span", { class: "pct" }, `(${c.runs})`),
            ownedNote(c));
        })),
        h("p", { class: "section-note" }, t("career.cards_note")));
}

function renderDecks(data, scenarioId) {
    const decks = data.decks[String(scenarioId)] || [];
    if (!data.has_decks) return h("p", { class: "warn" }, t("career.reload_decks"));
    if (!decks.length) return h("p", { class: "hint" }, t(data.has_owned ? "career.no_owned_deck" : "career.no_decks"));
    return h("div", { class: "results" }, decks.slice(0, 3).map((d, i) =>
        h("div", { class: `deck${i === 0 ? " best" : ""}` },
            h("div", { class: "deck-head" },
                t("career.deck", { n: i + 1 }),
                i === 0 ? h("span", { class: "tag" }, t("career.recommended")) : null,
                d.few_runs ? h("span", { class: "tag warn", title: t("career.few_runs_t") }, t("career.few_runs")) : null,
                data.has_owned
                    ? (d.missing ? h("span", { class: "tag warn" }, t("career.borrow")) : h("span", { class: "tag ok" }, t("career.own_all")))
                    : null),
            h("div", { class: "chips" }, d.cards.map(supportChip)),
            h("div", { class: "hint" }, runsLine(d)))));
}

function careerPicker(data) {
    const select = h("select", { class: "input", id: "career-trainee" },
        h("option", { value: "" }, t("career.all_umas")),
        data.trainees.map((x) => h("option", { value: String(x.chara_id) }, `${x.name} · ${count("runs", x.runs)}`)));
    select.value = data.trainee ? String(data.trainee) : "";
    select.addEventListener("change", () => showCareerFor(Number(select.value) || 0));
    return h("label", { class: "field" }, h("span", {}, t("career.runs_of")), select);
}

let careerScenario = null;  // scenario shown, kept when the page is redrawn

function renderCareer() {
    const data = state.career;
    const box = $("plan-career");
    if (!data) {
        box.replaceChildren(state.roster ? "" : h("p", { class: "empty" }, t("career.load_first")));
        return;
    }
    const name = data.trainee ? (traineeRuns(data.trainee)?.name || t("career.this_uma")) : null;
    const head = h("div", { class: "career-head" },
        h("div", {},
            h("h2", {}, name ? t("career.title_for", { name }) : t("career.title")),
            h("p", { class: "hint" }, t("career.hint"))),
        careerPicker(data));
    if (!data.scenarios.length) {
        box.replaceChildren(head, h("p", { class: "empty" }, name ? t("career.no_runs", { name }) : t("career.no_scenario")));
        return;
    }
    const decksBox = h("div", { class: "career" });
    const rows = data.scenarios.map((sc, i) => {
        const row = h("tr", { "data-id": sc.scenario_id },
            h("td", {}, h("strong", {}, sc.name),
                i === 0 ? h("span", { class: "tag" }, t("career.best")) : null,
                sc.few_runs ? h("span", { class: "tag warn" }, t("career.few_runs")) : null),
            h("td", { class: "num" }, sc.runs),
            h("td", { class: "num" }, h("strong", {}, dec(sc.average))),
            h("td", { class: "num" }, sc.best),
            h("td", { class: "num" }, sc.last_used));
        row.addEventListener("click", () => select(sc.scenario_id));
        return row;
    });
    function select(id) {
        careerScenario = id;
        for (const row of rows) row.classList.toggle("selected", Number(row.dataset.id) === id);
        const sc = data.scenarios.find((x) => x.scenario_id === id);
        decksBox.replaceChildren(
            section(t("career.best_decks", { scenario: sc.name }), renderDecks(data, id)),
            renderCards(data, id));
    }
    box.replaceChildren(
        head,
        h("div", { class: "table-wrap" },
            h("table", {},
                h("thead", {}, h("tr", {},
                    h("th", {}, t("career.scenario")),
                    h("th", { class: "num" }, t("career.runs")),
                    h("th", { class: "num", title: t("career.avg_t") }, t("career.avg")),
                    h("th", { class: "num" }, t("career.best")),
                    h("th", { class: "num" }, t("career.last")))),
                h("tbody", {}, rows))),
        decksBox,
        h("p", { class: "section-note" }, t("career.note1"), data.trainee ? t("career.note_uma") : "", t("career.note2")));
    const keep = data.scenarios.some((sc) => sc.scenario_id === careerScenario);
    select(keep ? careerScenario : data.scenarios[0].scenario_id);
}

// The scenario/deck data needs no API key: load it when its tab or the plan is open.
function maybeLoadCareer() {
    const tab = localStorage.getItem(STORE_TAB);
    if ((tab === "career" || tab === "plan") && state.roster && !state.career) {
        loadCareer().catch(showError);
    }
    if (tab === "career") renderCareer();
}

async function loadCareer() {
    const data = await api("/api/career", { json: {
        roster: state.roster,
        trainee: state.careerTrainee || null,
        owned_cards: state.owned ? state.owned.cards : null,
    } });
    if (data.trainee !== state.career?.trainee) careerScenario = null;
    state.career = data;
    renderCareer();
}

function reloadCareerIfShown() {
    if (state.roster && state.career) loadCareer().catch(showError);
}

// ---------- Owned support cards (support_card_data.json) ----------

function updateCardsStatus() {
    const o = state.owned;
    $("cards-status").replaceChildren(o ? loadedLine(count("cards", o.cards.length), o.fileName, o.loadedAt) : t("status.cards_none"));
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
        showMessage("msg.choose_cards");
        return;
    }
    await withBusy($("cards-btn"), async () => {
        const form = new FormData();
        form.append("file", await packFile(file), file.name);
        const data = await api("/api/cards/parse", { form });
        state.owned = { cards: data.cards, fileName: file.name, loadedAt: new Date().toISOString() };
        localStorage.setItem(STORE_CARDS, JSON.stringify(state.owned));
        updateCardsStatus();
        const n = data.cards.length;
        const missing = data.unknown.length;
        showMessage("msg.loaded_cards", {
            count: () => count("support_cards", n),
            unknown: () => (missing ? t("msg.cards_unknown", { n: missing }) : ""),
        }, "ok");
        reloadCareerIfShown();
    });
}

function clearCards() {
    localStorage.removeItem(STORE_CARDS);
    state.owned = null;
    resetFile($("cards-file"));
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

// ---------- Language ----------

const RANKS = ["whites", "expected", "veteran", "child", "wishlist"];

// The hint under "Rank by", the tooltip on its i (every ranking in one line) and,
// when opened, the panel with the details of the selected ranking.
function updateRankHint() {
    const rank = $("plan-rank").value;
    $("plan-rank-hint").textContent = t(`hint.${rank}`);
    $("plan-rank-tip").replaceChildren(
        ...RANKS.map(r => h("span", { class: "tip-line" + (r === rank ? " current" : "") },
            h("strong", {}, t(`rank.${r}`)), `: ${t(`rankinfo.${r}.tip`)}`)),
        h("span", { class: "tip-footer" }, t("rankinfo.tip_footer")));
    const panel = $("plan-rank-info");
    if (panel.hidden) return;
    panel.replaceChildren(
        h("div", { class: "info-panel-head" },
            h("h4", {}, t(`rank.${rank}`)),
            h("button", { type: "button", class: "btn btn-small", onclick: () => toggleRankInfo(false) }, t("rankinfo.close"))),
        ...["what", "use", "note"].map(part => h("p", {},
            h("strong", {}, `${t(`rankinfo.${part}`)}: `), t(`rankinfo.${rank}.${part}`))));
}

function toggleRankInfo(open) {
    const panel = $("plan-rank-info");
    panel.hidden = !open;
    $("plan-rank-info-btn").setAttribute("aria-expanded", String(open));
    updateRankHint();
}

// Everything drawn by the script is drawn again in the new language; nothing is fetched.
function changeLang(lang) {
    setLang(lang);
    for (const btn of document.querySelectorAll("[data-busy]")) btn.textContent = t("busy");
    updateRosterStatus();
    updateApiKeyStatus();
    updateCardsStatus();
    showUnknown(state.unknown);
    updateRankHint();
    updateOptionsCount();
    renderWishlist();
    renderMessage();
    renderRoster();
    renderLocal();
    renderRental();
    renderPlans();
    if (state.career || localStorage.getItem(STORE_TAB) === "career") renderCareer();
}

// ---------- Init ----------

document.addEventListener("DOMContentLoaded", async () => {
    // Keys saved by the previous version of the tool.
    const legacyKey = localStorage.getItem(LEGACY_API_KEY);
    if (legacyKey && !apiKey()) localStorage.setItem(STORE_API_KEY, legacyKey);
    localStorage.removeItem(LEGACY_API_KEY);
    localStorage.removeItem("active_tab");

    $("lang").value = LANG;
    $("lang").addEventListener("change", () => changeLang($("lang").value));
    $("setup-toggle").addEventListener("click", () => openSetup($("setup").hidden));
    $("upload-form").addEventListener("submit", uploadRoster);
    $("file-input").addEventListener("change", () => showFileName($("file-input")));
    $("cards-file").addEventListener("change", () => showFileName($("cards-file")));
    $("roster-clear").addEventListener("click", clearRoster);
    $("api-key-save").addEventListener("click", saveApiKey);
    $("api-key-clear").addEventListener("click", clearApiKey);
    $("roster-search").addEventListener("input", () => {
        // Filter once typing pauses, not at every key.
        clearTimeout(rosterSearchTimer);
        rosterSearchTimer = setTimeout(resetRoster, 150);
    });
    $("roster-sort").addEventListener("change", resetRoster);
    $("roster-show").addEventListener("change", resetRoster);
    $("roster-more-btn").addEventListener("click", () => {
        rosterShown += ROSTER_PAGE;
        renderRoster();
    });
    $("roster-keep-show").addEventListener("click", () => {
        $("roster-show").value = "go";
        resetRoster();
    });
    $("local-run").addEventListener("click", runLocal);
    $("rental-run").addEventListener("click", runRental);
    $("plan-run").addEventListener("click", runPlan);
    $("plan-refresh").addEventListener("click", () => runPlan(true));
    $("rental-refresh").addEventListener("click", () => runRental(true));
    $("plan-sort").addEventListener("change", renderPlans);
    $("plan-rank").addEventListener("change", updateRankHint);
    $("plan-rank-info-btn").addEventListener("click", () => toggleRankInfo($("plan-rank-info").hidden));
    updateRankHint();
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
            showMessage("msg.bad_saved", { error: e.message });
        }
    } else {
        renderRoster();
    }
});
