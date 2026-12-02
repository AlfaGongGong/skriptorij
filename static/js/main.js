"use strict";

// ═══════════════════════════════════════════════════════════
// BOOKLYFI TURBO CHARGED — main.js
// Spojeno iz app.js, app-clean.js i svih inline blokova.
// Jedinstveni entry point za frontend.
// ═══════════════════════════════════════════════════════════

// ═══════════════ STATE ══════════════════════════════════
const STATE = {
    step: 1,
    book: null,
    model: "V10_TURBO",
    mode: "FUSION",
    ttsMode: false,
    ttsBook: null,
    processing: false,
    paused: false,
    startTime: null,
    lastPct: 0,
    qualityLoaded: false,
    currentPct: 0,
    epubChapters: [],
    epubChapterIdx: 0
};

// ═══════════════ SESSION ══════════════════════════════════
const SESSION_KEY = "bf_session";
function saveSession(d) {
    try {
        localStorage.setItem(
            SESSION_KEY,
            JSON.stringify({ ...d, ts: Date.now() })
        );
    } catch (_) {}
}
function loadSession() {
    try {
        const r = localStorage.getItem(SESSION_KEY);
        if (!r) return null;
        const s = JSON.parse(r);
        if (Date.now() - s.ts > 48 * 3600 * 1000) {
            localStorage.removeItem(SESSION_KEY);
            return null;
        }
        return s;
    } catch (_) {
        return null;
    }
}
function clearSession() {
    localStorage.removeItem(SESSION_KEY);
    clearOverrides();
}
function getOverrides() {
    try {
        return JSON.parse(localStorage.getItem("bf_overrides") || "{}");
    } catch (_) {
        return {};
    }
}
function setOverride(s, v) {
    const o = getOverrides();
    o[s] = v;
    localStorage.setItem("bf_overrides", JSON.stringify(o));
}
function clearOverrides() {
    localStorage.removeItem("bf_overrides");
}

// ═══════════════ HISTORIJA ═══════════════════════════════
const HISTORY_KEY = "bf_history";
// Global selection state for history bulk actions.
const HISTORY_SELECTED = new Set();
function getHistory() {
    try {
        return JSON.parse(localStorage.getItem(HISTORY_KEY) || "[]");
    } catch (_) {
        return [];
    }
}
function saveHistory(h) {
    try {
        localStorage.setItem(HISTORY_KEY, JSON.stringify(h.slice(0, 20)));
    } catch (_) {}
}

function addHistoryEntry(book, model, avg) {
    const h = getHistory();
    h.unshift({
        book,
        model,
        avg,
        date: new Date().toISOString(),
        id: Date.now()
    });
    saveHistory(h);
    renderHistory();
}

function escapeHtml(value) {
    return String(value == null ? "" : value)
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#39;");
}

function historyEntryId(entry, idx) {
    return String(entry.id ?? `${entry.date || "history"}-${idx}`);
}

function getHistoryWithIds() {
    return getHistory().map((entry, idx) => ({
        ...entry,
        _id: historyEntryId(entry, idx)
    }));
}

function syncHistoryControls(entries = getHistoryWithIds()) {
    const controlsEl = document.getElementById("history-controls");
    const selectAllEl = document.getElementById("history-select-all");
    const selectedCountEl = document.getElementById("history-selected-count");
    const deleteBtn = document.getElementById("btn-history-delete-selected");
    const total = entries.length;
    const selected = entries.filter(entry => HISTORY_SELECTED.has(entry._id)).length;
    if (controlsEl) controlsEl.classList.toggle("hidden", total === 0);
    if (selectAllEl) {
        selectAllEl.disabled = total === 0;
        selectAllEl.checked = total > 0 && selected === total;
        selectAllEl.indeterminate = selected > 0 && selected < total;
    }
    if (deleteBtn) deleteBtn.disabled = selected === 0;
    if (selectedCountEl) {
        selectedCountEl.textContent =
            selected > 0 ? `${selected}/${total} označeno` : `${total} zapisa`;
    }
}

function handleHistorySelectAllChange(e) {
    const checked = Boolean(e?.target?.checked);
    const entries = getHistoryWithIds();
    if (checked) {
        entries.forEach(entry => HISTORY_SELECTED.add(entry._id));
    } else {
        HISTORY_SELECTED.clear();
    }
    document.querySelectorAll("#history-list .history-checkbox").forEach(chk => {
        chk.checked = checked;
        chk.closest(".history-item")?.classList.toggle("selected", checked);
    });
    syncHistoryControls(entries);
}

function handleHistoryDeleteSelectedClick() {
    if (HISTORY_SELECTED.size === 0) return;
    const filtered = getHistory().filter((entry, idx) => {
        const id = historyEntryId(entry, idx);
        return !HISTORY_SELECTED.has(id);
    });
    saveHistory(filtered);
    HISTORY_SELECTED.clear();
    renderHistory();
    showToast("Obrisani označeni zapisi iz historije.", "success");
}

function renderHistory() {
    const listEl = document.getElementById("history-list");
    const emptyEl = document.getElementById("history-empty");
    const selectAllEl = document.getElementById("history-select-all");
    const deleteBtn = document.getElementById("btn-history-delete-selected");
    const h = getHistoryWithIds();

    const validIds = new Set(h.map(entry => entry._id));
    for (const id of Array.from(HISTORY_SELECTED)) {
        if (!validIds.has(id)) HISTORY_SELECTED.delete(id);
    }

    if (!listEl) return;
    if (h.length === 0) {
        HISTORY_SELECTED.clear();
        emptyEl?.classList.remove("hidden");
        listEl.innerHTML = "";
        syncHistoryControls(h);
        return;
    }
    emptyEl?.classList.add("hidden");
    const gradeInfo = avg => {
        if (avg == null) return { cls: "", emoji: "—", text: "Nema podataka" };
        if (avg >= 8.5)
            return {
                cls: "excellent",
                emoji: "🌟",
                text: "Odlično (" + avg.toFixed(1) + "/10)"
            };
        if (avg >= 6.5)
            return {
                cls: "good",
                emoji: "✅",
                text: "Dobro (" + avg.toFixed(1) + "/10)"
            };
        if (avg >= 4.0)
            return {
                cls: "poor",
                emoji: "⚠",
                text: "Treba doradu (" + avg.toFixed(1) + "/10)"
            };
        return {
            cls: "poor",
            emoji: "🔴",
            text: "Slabo (" + avg.toFixed(1) + "/10)"
        };
    };
    listEl.innerHTML = h
        .map(entry => {
            const gi = gradeInfo(entry.avg);
            const d = new Date(entry.date);
            const dateStr =
                d.toLocaleDateString("bs-BA") +
                " " +
                d.toLocaleTimeString("bs-BA", {
                    hour: "2-digit",
                    minute: "2-digit"
                });
            const checked = HISTORY_SELECTED.has(entry._id) ? "checked" : "";
            return `<div class="history-item ${checked ? "selected" : ""}" data-id="${escapeHtml(entry._id)}">
                <label class="history-select" title="Označi zapis">
                    <input type="checkbox" class="history-checkbox" data-id="${escapeHtml(entry._id)}" ${checked} />
                </label>
                <div class="history-icon">📘</div>
                <div class="history-info">
                    <div class="history-title">${escapeHtml(entry.book)}</div>
                    <div class="history-meta">${escapeHtml(entry.model)} · ${dateStr}</div>
                </div>
                <div class="history-grade ${gi.cls}" title="${escapeHtml(`${gi.emoji} ${gi.text}`)}">${gi.emoji} ${gi.text}</div>
            </div>`;
        })
        .join("");

    const entriesById = new Map(h.map(entry => [entry._id, entry]));

    listEl.querySelectorAll(".history-checkbox").forEach(chk => {
        chk.addEventListener("click", e => e.stopPropagation());
        chk.addEventListener("change", () => {
            if (chk.checked) HISTORY_SELECTED.add(chk.dataset.id);
            else HISTORY_SELECTED.delete(chk.dataset.id);
            chk.closest(".history-item")?.classList.toggle("selected", chk.checked);
            syncHistoryControls(h);
        });
    });

    listEl.querySelectorAll(".history-item").forEach(item => {
        item.addEventListener("click", e => {
            if (e.target.closest(".history-select")) return;
            const entry = entriesById.get(item.dataset.id);
            if (entry) loadFromHistory(entry.book, entry.model);
        });
    });

    if (selectAllEl) {
        if (!selectAllEl.dataset.listenerBound) {
            selectAllEl.addEventListener("change", handleHistorySelectAllChange);
            selectAllEl.dataset.listenerBound = "1";
        }
    }
    if (deleteBtn) {
        if (!deleteBtn.dataset.listenerBound) {
            deleteBtn.addEventListener("click", handleHistoryDeleteSelectedClick);
            deleteBtn.dataset.listenerBound = "1";
        }
    }
    syncHistoryControls(h);
}

function loadFromHistory(book, model) {
    STATE.book = book;
    STATE.model = model;
    const msel = document.getElementById("model-select");
    if (msel && Array.from(msel.options).some(o => o.value === model))
        msel.value = model;
    showSetup();
    setWizardStep(2);
    updateSelectedBookDisplay(book);
    showToast("Učitano iz historije: " + book, "info");
}

// ═══════════════ TEMA & TOAST ═══════════════════════════
(function initTheme() {
    const s = localStorage.getItem("bf_theme");
    if (s === "light") {
        document.body.classList.add("light");
    }
    document.getElementById("theme-btn").textContent =
        s === "light" ? "🌙" : "☀";
})();

function toggleTheme() {
    const l = document.body.classList.toggle("light");
    localStorage.setItem("bf_theme", l ? "light" : "dark");
    document.getElementById("theme-btn").textContent = l ? "🌙" : "☀";
    saveAppState();
}

// F: modalni confirm (zamjena za window.confirm)
function showConfirm(title, body, opts = {}) {
    return new Promise((resolve) => {
        const modal = document.getElementById("confirm-modal");
        if (!modal) { resolve(window.confirm(body)); return; }
        document.getElementById("confirm-title").textContent = title;
        document.getElementById("confirm-body").textContent = body;
        const iconEl = document.getElementById("confirm-icon");
        const yesBtn = document.getElementById("confirm-yes");
        const noBtn = document.getElementById("confirm-no");
        if (iconEl) iconEl.textContent = opts.icon || "⚠️";
        if (yesBtn) {
            yesBtn.textContent = opts.yesLabel || "✓ Potvrdi";
            yesBtn.className = "btn btn-sm " + (opts.danger === false ? "btn-primary" : "btn-danger");
        }
        if (noBtn) noBtn.textContent = opts.noLabel || "✕ Odustani";
        const cleanup = (result) => {
            modal.classList.remove("open");
            yesBtn.onclick = null;
            noBtn.onclick = null;
            resolve(result);
        };
        yesBtn.onclick = () => cleanup(true);
        noBtn.onclick = () => cleanup(false);
        modal.classList.add("open");
    });
}
window.showConfirm = showConfirm;

// P3.4 (2026-11-04): modal Esc handler — zatvori bilo koji otvoren modal
document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
        const openModals = document.querySelectorAll(".modal-overlay.open");
        if (openModals.length > 0) {
            openModals.forEach(m => m.classList.remove("open"));
        }
    }
});

// Loading wrapper — doda .btn-loading, čeka asyncFn, ukloni
async function withLoading(btn, asyncFn) {
    if (!btn) return asyncFn();
    btn.classList.add("btn-loading");
    btn.disabled = true;
    try {
        return await asyncFn();
    } finally {
        btn.classList.remove("btn-loading");
        btn.disabled = false;
    }
}
window.withLoading = withLoading;

function showToast(msg, type = "info", d = 3500) {
    const tc = document.getElementById("toast-container");
    const t = document.createElement("div");
    t.className = `toast toast-${type}`;
    t.textContent = msg;
    tc.appendChild(t);
    setTimeout(() => {
        t.style.opacity = "0";
        setTimeout(() => t.remove(), 300);
    }, d);
}

// ═══════════════ WIZARD & UI NAVIGACIJA ═════════════════
function setWizardStep(n) {
    STATE.step = n;
    document
        .getElementById("wizard-page-1")
        ?.classList.toggle("hidden", n !== 1);
    document
        .getElementById("wizard-page-2")
        ?.classList.toggle("hidden", n !== 2);
    const step1 = document.getElementById("step-1");
    const step2 = document.getElementById("step-2");
    if (step1) {
        step1.classList.toggle("active", n === 1);
        step1.classList.toggle("done", n > 1);
    }
    if (step2) {
        step2.classList.toggle("active", n === 2);
    }
}

function wizardNext() {
    const book = STATE.book;
    if (!book) {
        showToast("Odaberi ili učitaj knjigu!", "warning");
        return;
    }
    STATE.book = book;
    localStorage.setItem("bf_last_book", book);
    updateSelectedBookDisplay(book);
    setWizardStep(2);
    saveAppState();
}

function wizardBack() {
    setWizardStep(1);
    saveAppState();
}

function updateSelectedBookDisplay(name) {
    const el = document.getElementById("selected-book-name");
    if (el) el.textContent = name || "—";
}

function showSetup() {
    document.getElementById("setup-panel")?.classList.remove("hidden");
    document.getElementById("dashboard-panel")?.classList.add("hidden");
    saveAppState();
    _updateReturnToDashboardBtn();
}

function showDashboard(startPolling = true) {
    document.getElementById("setup-panel")?.classList.add("hidden");
    document.getElementById("dashboard-panel")?.classList.remove("hidden");
    if (startPolling) startDashboardPolling();
    saveAppState();
}

async function _updateReturnToDashboardBtn() {
    let existing = document.getElementById("btn-return-dashboard");
    try {
        const resp = await fetch("/api/status");
        const s = await resp.json();
        const active =
            s &&
            s.pct > 0 &&
            s.pct < 100 &&
            s.status !== "IDLE" &&
            s.status !== "ZAUSTAVLJENO";
        if (active) {
            if (!existing) {
                const btn = document.createElement("button");
                btn.id = "btn-return-dashboard";
                btn.className = "btn btn-primary";
                btn.style.cssText = "width:100%;margin-bottom:12px";
                btn.textContent = "🔙 Vrati na Dashboard (obrada u toku)";
                const setupPanel = document.getElementById("setup-panel");
                if (setupPanel)
                    setupPanel.insertBefore(btn, setupPanel.firstChild);
            } else {
                existing.style.display = "";
            }
        } else {
            if (existing) existing.style.display = "none";
        }
    } catch (_) {
        if (existing) existing.style.display = "none";
    }
}

function onBookChange(val) {
    STATE.book = val;
    if (val) localStorage.setItem("bf_last_book", val);
}

// TTS mode
function selectTTSMode() {
    STATE.ttsMode = true;
    document.getElementById("tts-panel")?.classList.remove("hidden");
    document.getElementById("auto-mode-display").style.opacity = "0.4";
    showToast("TTS mod aktiviran", "info");
}

function cancelTTSMode() {
    STATE.ttsMode = false;
    document.getElementById("tts-panel")?.classList.add("hidden");
    document.getElementById("auto-mode-display").style.opacity = "";
}

// Tier filter
const TIER_MAP = {
    fast: ["CEREBRAS", "GROQ", "SAMBANOVA"],
    quality: ["GEMINI", "MISTRAL", "COHERE"],
    free: [
        "V12_TURBO",
        "OPENROUTER",
        "TOGETHER",
        "FIREWORKS",
        "CHUTES",
        "HUGGINGFACE",
        "KLUSTER",
        "GEMMA"
    ]
};

function filterTier(tier) {
    const btn = document.querySelector(`.tier-pill[data-tier="${tier}"]`);
    if (!btn) return;
    document
        .querySelectorAll(".tier-pill")
        .forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    const sel = document.getElementById("model-select");
    if (!sel) return;
    const allowed = TIER_MAP[tier];
    Array.from(sel.options).forEach(opt => {
        if (!opt.value) return;
        opt.hidden = allowed
            ? !allowed.some(t => opt.value.toUpperCase().includes(t))
            : false;
    });
}

// ═══════════════ UPLOAD ═════════════════════════════════
function triggerUpload() {
    document.getElementById("file-input")?.click();
}

(function setupUpload() {
    const zone = document.getElementById("upload-zone");
    const input = document.getElementById("file-input");
    const status = document.getElementById("upload-status");
    if (!zone || !input) return;
    input.addEventListener("change", () => {
        if (input.files[0]) doUpload(input.files[0]);
    });
    // Klik na zonu otvara file picker

    zone.addEventListener("click", (e) => {

        if (e.target === input) return;

        input.click();

    });

    

    zone.addEventListener("dragover", e => {
        e.preventDefault();
        zone.classList.add("drag-over");
    });
    zone.addEventListener("dragleave", () =>
        zone.classList.remove("drag-over")
    );
    zone.addEventListener("drop", e => {
        e.preventDefault();
        zone.classList.remove("drag-over");
        if (e.dataTransfer.files[0]) doUpload(e.dataTransfer.files[0]);
    });
    async function doUpload(file) {
        const ext = file.name.split(".").pop().toLowerCase();
        if (!["epub", "mobi"].includes(ext)) {
            showToast("Podržani formati: EPUB, MOBI", "error");
            return;
        }
        status.textContent = `⏳ Učitavam: ${file.name}…`;
        status.style.color = "var(--tx-2)";
        const fd = new FormData();
        fd.append("file", file);
        try {
            const r = await fetch("/api/upload_book", {
                method: "POST",
                body: fd
            });
            const d = await r.json();
            if (d.error) throw new Error(d.error);
            status.textContent = `✅ ${d.name || file.name}`;
            status.style.color = "var(--emerald)";
            showToast(`"${d.name || file.name}" uspješno učitana!`, "success");
            document
                .getElementById("guide-after-upload")
                ?.classList.remove("hidden");
            onBookChange(d.name || file.name);
            updateSelectedBookDisplay(d.name || file.name);
        } catch (e) {
            status.textContent = `❌ ${e.message}`;
            status.style.color = "var(--rose)";
            showToast("Upload nije uspio: " + e.message, "error");
        }
    }
})();

async function loadModels() {
    const sel = document.getElementById("model-select");
    if (!sel) return;
    try {
        const r = await fetch("/api/dev_models");
        const models = await r.json();
        sel.innerHTML = "";
        (models || []).forEach(m => sel.appendChild(new Option(m, m)));
        if (sel.options.length > 0) {
            sel.value =
                Array.from(sel.options).find(o => o.value.includes("TURBO"))
                    ?.value || sel.options[0].value;
            STATE.model = sel.value;
        }
    } catch (_) {
        sel.innerHTML = '<option value="V10_TURBO">V10_TURBO</option>';
    }
}

// ═══════════════ POKRETANJE ═════════════════════════════
function _fmtSec(s) {
    if (!s || s < 0) return "—";
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    if (h > 0) return h + "h " + m + "m";
    if (m > 0) return m + "m " + Math.floor(s % 60) + "s";
    return Math.floor(s) + "s";
}

async function _preflightAndStart(book, model, mode) {
    // Otvori modal sa placeholder-ima
    const modal = document.getElementById("preflight-modal");
    if (!modal) { await _doStart(book, model, mode); return; }
    document.getElementById("preflight-book").textContent = book;
    document.getElementById("preflight-mode").textContent = mode;
    ["files", "blocks", "calls", "eta", "keys"].forEach(k => {
        const el = document.getElementById("preflight-" + k);
        if (el) { el.textContent = "…"; el.className = ""; }
    });
    modal.classList.add("open");

    // Fetch preflight info
    try {
        const r = await fetch("/api/preflight_info?book=" + encodeURIComponent(book));
        if (r.ok) {
            const info = await r.json();
            const setB = (k, txt, cls) => {
                const el = document.getElementById("preflight-" + k);
                if (el) { el.textContent = txt; el.className = cls || ""; }
            };
            setB("files", info.files != null ? info.files : "—");
            setB("blocks", info.blocks != null ? info.blocks : "—");
            const calls = info.blocks ? Math.round(info.blocks * 5) : null;
            setB("calls", calls != null ? "~" + calls : "—");
            const eta = info.blocks ? Math.round(info.blocks * 2.5) : null;
            setB("eta", eta != null ? _fmtSec(eta) : "—");
            const keys = info.active_keys != null ? info.active_keys : null;
            setB("keys", keys != null ? String(keys) : "—",
                 keys === 0 ? "err" : (keys != null && keys < 3 ? "warn" : "ok"));
        } else {
            ["files", "blocks", "calls", "eta", "keys"].forEach(k => {
                const el = document.getElementById("preflight-" + k);
                if (el) el.textContent = "?";
            });
        }
    } catch (_) {}

    return new Promise((resolve) => {
        const cancelBtn = document.getElementById("preflight-cancel");
        const startBtn = document.getElementById("preflight-start");
        const cleanup = () => {
            modal.classList.remove("open");
            cancelBtn.onclick = null;
            startBtn.onclick = null;
        };
        cancelBtn.onclick = () => { cleanup(); resolve(false); };
        startBtn.onclick = async () => {
            cleanup();
            await _doStart(book, model, mode);
            resolve(true);
        };
    });
}

async function _doStart(book, model, mode) {
    clearOverrides();
    const btn = document.getElementById("btn-start");
    if (btn) {
        btn.disabled = true;
        btn.textContent = "⏳ Pokrećem…";
    }
    try {
        const r = await fetch("/api/start", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ book, model, mode })
        });
        const d = await r.json();
        if (d.error) throw new Error(d.error);
        STATE.processing = true;
        STATE.paused = false;
        STATE.startTime = Date.now();
        STATE.lastPct = 0;
        saveSession({ book, model, mode, status: "POKRETANJE..." });
        showDashboard();
        showToast(`Pokrenuto: ${book} [${model}]`, "success");
        updateControlBtns();
        STATE.qualityLoaded = false;
        document.getElementById("quality-content")?.classList.add("hidden");
        document.getElementById("quality-loading")?.classList.remove("hidden");
        if (document.getElementById("quality-loading"))
            document.getElementById("quality-loading").textContent =
                "Obrada u toku — ocjene se generišu...";
    } catch (e) {
        showToast("Greška: " + e.message, "error");
        if (btn) {
            btn.disabled = false;
            btn.textContent = "🚀 Pokreni";
        }
    }
}

async function startProcessing() {
    const book = STATE.book;
    const model = document.getElementById("model-select")?.value || STATE.model;
    const mode = STATE.ttsMode ? "TTS" : "FUSION";

    if (!book) {
        showToast("Odaberi ili učitaj knjigu!", "warning");
        setWizardStep(1);
        return;
    }
    if (!model) {
        showToast("Odaberi model!", "warning");
        return;
    }
    await _preflightAndStart(book, model, mode);
}

async function sendControl(action) {
    if (action === "reset") {
        const book = STATE.book || "";
        const btn = document.getElementById("btn-reset");
        if (btn) {
            btn.disabled = true;
            btn.textContent = "⏳ Resetujem...";
        }
        fetch("/api/reset_full", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ book })
        })
            .then(r => r.json())
            .then(d => {
                if (d.error) {
                    showToast("Reset greška: " + d.error, "error");
                } else {
                    stopDashboardPolling();
                    stopQualityPolling();
                    STATE.processing = false;
                    STATE.paused = false;
                    STATE.startTime = null;
                    clearSession();
                    showSetup();
                    setWizardStep(1);
                    showToast(
                        d.reset?.obrisano_dir
                            ? "🗑️ Reset završen — checkpointi obrisani."
                            : "🔄 Reset završen.",
                        "success"
                    );
                }
            })
            .catch(e => showToast("Reset greška: " + e.message, "error"))
            .finally(() => {
                if (btn) {
                    btn.disabled = false;
                    btn.textContent = "🔄 Reset";
                }
            });
        return;
    }

    // Ostale kontrole
    try {
        await fetch(`/control/${action}`, { method: "POST" });
        if (action === "pause") STATE.paused = true;
        if (action === "resume") STATE.paused = false;
        if (action === "stop") {
            STATE.processing = false;
            clearSession();
            stopDashboardPolling();
        }
        updateControlBtns();
        if (action === "stop" || action === "reset") {
            stopQualityPolling();
        }
    } catch (e) {
        showToast("Greška: " + e.message, "error");
    }
}

function updateControlBtns() {
    const btnPause = document.getElementById("btn-pause");
    const btnResume = document.getElementById("btn-resume");
    if (btnPause) btnPause.classList.toggle("hidden", STATE.paused);
    if (btnResume) btnResume.classList.toggle("hidden", !STATE.paused);
}

// ═══════════════ POLLING ═══════════════════════════════
let _pollTimer = null;
function startDashboardPolling() {
    if (_pollTimer) clearInterval(_pollTimer);
    _pollTimer = setInterval(pollStatus, 2000);
    pollStatus();
    pollFleet();
}
function stopDashboardPolling() {
    if (_pollTimer) {
        clearInterval(_pollTimer);
        _pollTimer = null;
    }
}

// D3: pauziraj glavni poll kad tab skriven (baterija)
document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
        stopDashboardPolling();
    } else {
        startDashboardPolling();
    }
});

let _qualityPollTimer = null;
function startQualityPolling() {
    if (_qualityPollTimer) return;
    _qualityPollTimer = setInterval(loadQualityScores, 15000);
}
function stopQualityPolling() {
    if (_qualityPollTimer) {
        clearInterval(_qualityPollTimer);
        _qualityPollTimer = null;
    }
}

function _checkTimelineStuck(s) {
    // Provera zaglavljivanja: ako je obrada u toku a nema novog loga >25s
    const container = document.getElementById("human-timeline");
    if (!container) return;
    const status = ((s && s.status) || "").toUpperCase();
    const isProcessing = status.includes("TOKU") || status.includes("POKRETANJE");
    if (!isProcessing) {
        // Očisti stuck stanje kad obrada nije aktivna
        const msg = container.querySelector(".timeline-stuck-msg");
        if (msg) msg.remove();
        const stuck = container.querySelector(".timeline-item.stuck");
        if (stuck) stuck.classList.remove("stuck");
        return;
    }
    const elapsed = Date.now() - (window._lastTimelineEventTime || Date.now());
    if (elapsed > 25000) {
        const activeItem = container.querySelector(".timeline-item.active");
        if (activeItem && !activeItem.classList.contains("stuck")) {
            activeItem.classList.add("stuck");
            const icon = activeItem.querySelector(".timeline-icon");
            const header = activeItem.querySelector(".timeline-header");
            if (icon) icon.textContent = "\u26a0\ufe0f";
            if (header) header.innerHTML = "Čekanje na odgovor... <span class='timeline-spinner'></span>";
            let msg = container.querySelector(".timeline-stuck-msg");
            if (!msg) {
                msg = document.createElement("div");
                msg.className = "timeline-stuck-msg";
                msg.innerHTML = "\u26a0\ufe0f Nema odgovora od AI više od " + Math.floor(elapsed / 1000) + "s. Model je možda blokiran ili je mreža pala.";
                container.appendChild(msg);
            }
        }
    } else {
        const msg = container.querySelector(".timeline-stuck-msg");
        if (msg) msg.remove();
        const stuck = container.querySelector(".timeline-item.stuck");
        if (stuck) stuck.classList.remove("stuck");
    }
}

let _pollStatusBusy = false; // _L52_
async function pollStatus() {
    if (_pollStatusBusy) return;
    _pollStatusBusy = true;
    try {
        const r = await fetch("/api/status");
        if (!r.ok) return;
        const d = await r.json();
        updateStatus(d);
        _checkTimelineStuck(d);
    } catch (_) {
    } finally {
        _pollStatusBusy = false;
    }
}

async function pollFleet() {
    try {
        const r = await fetch("/api/fleet");
        if (!r.ok) return;
        const d = await r.json();
        renderFleet(d);
    } catch (_) {}
}

// ═══════════════ STATUS UPDATE ═════════════════════════
let _auditAutoScroll = true;

// Audit filter — chip click toggle
function applyAuditFilter(filter) {
    const log = document.getElementById("audit-log");
    const chips = document.querySelectorAll(".audit-filter-chip");
    if (!log) return;
    chips.forEach(c => c.classList.toggle("active", c.dataset.filter === filter));
    log.classList.remove("filtered", "filter-system", "filter-tech",
                         "filter-success", "filter-warning", "filter-critical");
    if (filter && filter !== "all") {
        const shortName = filter.replace("log-", "filter-");
        log.classList.add("filtered", shortName);
    }
}

function initAuditFilter() {
    document.querySelectorAll(".audit-filter-chip").forEach(chip => {
        chip.addEventListener("click", () => applyAuditFilter(chip.dataset.filter));
    });
}
if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initAuditFilter);
} else {
    initAuditFilter();
}
window.applyAuditFilter = applyAuditFilter;

function auditResumeScroll() {
    _auditAutoScroll = true;
    const log = document.getElementById("audit-log");
    if (log) log.scrollTop = log.scrollHeight;
    const ind = document.getElementById("audit-scroll-indicator");
    if (ind) ind.style.display = "none";
}

function setVal(id, val) {
    const el = document.getElementById(id);
    if (el && el.textContent !== String(val)) el.textContent = val;
}

// Flag za auto-stilizaciju (da se ne pozove više puta)
let _autoStilTriggered = false;
let _lastPct = 0;



// ═══════════════════════════════════════════════════════════
// KNJIGA KONTEKST PANEL
// ═══════════════════════════════════════════════════════════
function azuriraj_kontekst(s) {
    const set = (id, txt) => {
        const el = document.getElementById(id);
        if (el && el.textContent !== txt) el.textContent = txt;
    };

    // ── Ime knjige ──
    let knjiga = s.book_name || "";
    
    // Fallback 1: iz live_audit
    if (!knjiga) {
        const la = (s.live_audit || "").replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
        // Pattern: "Engine inicijaliziran: NAZIV.epub"
        let m = la.match(/Engine inicijaliziran:\s*([^\s]+\.epub)/i);
        if (!m) {
            // Pattern: "V10.2 Engine inicijaliziran: NAZIV"
            m = la.match(/V10\.\d+ Engine inicijaliziran:\s*([^\s]+)/i);
        }
        if (!m) {
            // Pattern: "checkpoint: .../_skr_NAZIV/checkpoints"
            m = la.match(/checkpoint:\s*[^\s]*?\/_skr_([^\s\/]+)\/checkpoints/);
        }
        if (m) knjiga = m[1];
    }
    
    // Fallback 2: iz current_file ako nije HTML
    if (!knjiga) {
        const cf = s.current_file || "";
        if (cf && !cf.endsWith(".html") && !cf.endsWith(".xhtml")) {
            knjiga = cf;
        }
    }
    if (knjiga) {
        knjiga = knjiga.replace(/\.epub$/i, "");
        if (knjiga.includes("--")) {
            knjiga = knjiga.split("--")[0].trim();
        }
        if (knjiga.length > 50) {
            knjiga = knjiga.slice(0, 47) + "…";
        }
    }
    set("kk-knjiga", knjiga || "—");

    // ── Fajl ──
    let fajl = "";
    const cf = s.current_file || "";
    if (cf && (cf.endsWith(".html") || cf.endsWith(".xhtml"))) {
        fajl = cf;
    } else if (s.current_chunk_idx > 0 && s.total_file_chunks > 0) {
        fajl = `Blok ${s.current_chunk_idx} / ${s.total_file_chunks}`;
    } else if (s.current_file_idx > 0 && s.total_files > 0) {
        fajl = `Fajl ${s.current_file_idx} / ${s.total_files}`;
    } else if (s.ok && s.ok !== "0 / 0") {
        fajl = s.ok;
    }
    set("kk-fajl", fajl || "—");

    // ── Faza ──
    let faza = "—";
    let detalj = "";
    const status = (s.status || "").toUpperCase();

    if (status.includes("ZAVRŠ") || s.pct >= 100) {
        faza = "ZAVRŠENO";
        detalj = "";
    } else if (status.includes("RETRO")) {
        faza = "RETRO";
        detalj = "";
    } else if (status.includes("ANALIZ")) {
        faza = "ANALIZA";
        detalj = "priprema knjige";
    } else if (s.knjiga_mode === "PREVOD" && status.includes("TOKU")) {
        faza = "PREVOD";
        detalj = s.knjiga_mode_info || "";
    } else if (s.knjiga_mode === "LEKTURA" && status.includes("TOKU")) {
        faza = "LEKTURA";
        detalj = s.knjiga_mode_info || "";
    } else if (status.includes("TOKU")) {
        faza = "OBRADA";
        detalj = "";
    } else if (status.includes("SPREMAN") || status.includes("IDLE")) {
        faza = "SPREMAN";
        detalj = "";
    } else if (s.knjiga_mode) {
        faza = s.knjiga_mode;
        detalj = s.knjiga_mode_info || "";
    }

    if (detalj && detalj.length > 40) {
        detalj = detalj.slice(0, 37) + "…";
    }
    set("kk-faza", faza);
    set("kk-faza-detalj", detalj);

}

async function showReport(s) {
    const modal = document.getElementById("report-modal");
    if (!modal) return;

    const setB = (id, txt) => { const el = document.getElementById(id); if (el) el.textContent = txt; };

    const knjiga = (s.book_name || s.current_file || "Knjiga").replace(/\.epub$/i, "");
    setB("report-book", knjiga.length > 40 ? knjiga.slice(0, 37) + "…" : knjiga);

    const dur = STATE.startTime ? Math.floor((Date.now() - STATE.startTime) / 1000) : 0;
    const hh = Math.floor(dur / 3600), mm = Math.floor((dur % 3600) / 60), ss = dur % 60;
    setB("report-duration", (hh ? hh + "h " : "") + (mm ? mm + "m " : "") + ss + "s");

    const ok = (s.ok || "0/0").split("/");
    setB("report-blocks", ok.length === 2 ? `${ok[0].trim()} / ${ok[1].trim()}` : (s.ok || "—"));

    try {
        const r = await fetch("/api/quality_scores");
        if (r.ok) {
            const d = await r.json();
            const scores = d.scores || {};
            const vals = Object.values(scores).filter(v => typeof v === "number");
            if (vals.length > 0) {
                const avg = vals.reduce((a, b) => a + b, 0) / vals.length;
                setB("report-avg", avg.toFixed(2) + "/10");
                setB("report-excellent", vals.filter(v => v >= 8.5).length);
                setB("report-good", vals.filter(v => v >= 6.5 && v < 8.5).length);
                setB("report-poor", vals.filter(v => v >= 4.0 && v < 6.5).length);
                setB("report-critical", vals.filter(v => v < 4.0).length);
            }
            const ms = d.metrics_summary || {};
            setB("report-ok", ms.OK || 0);
            setB("report-review", ms.REVIEW || 0);
            setB("report-reject", ms.REJECT || 0);
            setB("report-trunc", ms.TRUNCATED || 0);
        }
    } catch (_) {}

    setB("report-output-path", s.output_file || "—");

    modal.classList.add("open");
    const closeBtn = document.getElementById("report-close");
    const dlBtn = document.getElementById("report-download");
    const close = () => { modal.classList.remove("open"); closeBtn.onclick = null; dlBtn.onclick = null; };
    closeBtn.onclick = close;
    dlBtn.style.display = "none"; // U01: EPUB je vec spremljen na telefon, preuzimanje nema smisla
}
window.showReport = showReport;

// ═══════════════ U01: JASAN KRAJ PROCESA ═══════════════
function _kraj_prikaz(s, st, pct, hasOutput) {
    const strip = document.getElementById("download-strip");
    let box = document.getElementById("kraj-poruka");
    let vrsta = "";
    let tekst = "";
    if (!window._procAktivan) {
        if (st.includes("GREŠKA")) {
            vrsta = "greska";
            tekst = "❌ Obrada nije uspjela: " + (s.status || st) + ". Pogledaj log u tabu Rad.";
        } else if (st === "ZAUSTAVLJENO") {
            vrsta = "stop";
            tekst = "⏹ Obrada je zaustavljena" + (pct ? " na " + pct + "%" : "") + ". Napredak je sačuvan.";
        } else if (pct >= 100 || st.includes("ZAVRŠEN")) {
            vrsta = "ok";
            tekst = "✅ Gotovo. " + (hasOutput
                ? "EPUB je spremljen na telefon: " + String(s.output_file).split("/").pop()
                : "Obrada je završena.");
        }
    }
    if (!vrsta || !strip || !strip.parentNode) {
        if (box) box.remove();
        return;
    }
    const boje = {
        ok: ["rgba(16,185,129,0.45)", "rgba(16,185,129,0.12)"],
        stop: ["rgba(245,158,11,0.45)", "rgba(245,158,11,0.12)"],
        greska: ["rgba(239,68,68,0.45)", "rgba(239,68,68,0.12)"],
    };
    if (!box) {
        box = document.createElement("div");
        box.id = "kraj-poruka";
        const t = document.createElement("div");
        t.id = "kraj-poruka-tekst";
        box.appendChild(t);
        const b = document.createElement("button");
        b.id = "btn-kraj-pocetna";
        b.type = "button";
        b.textContent = "🏠 Natrag na početnu";
        b.style.cssText = "margin-top:10px;padding:10px 14px;border-radius:8px;border:1px solid currentColor;background:transparent;color:inherit;font-size:1rem;";
        b.onclick = () => {
            try { clearSession(); } catch (_) {}
            try { stopDashboardPolling(); } catch (_) {}
            window.location.href = "/";
        };
        box.appendChild(b);
        strip.parentNode.insertBefore(box, strip);
    }
    box.style.cssText = "margin:12px 0;padding:12px 14px;border-radius:10px;line-height:1.45;border:1px solid " + boje[vrsta][0] + ";background:" + boje[vrsta][1] + ";";
    const tt = document.getElementById("kraj-poruka-tekst");
    if (tt) tt.textContent = tekst;
}

function updateStatus(s) {
    if (!s) return;
    try { azuriraj_kontekst(s); } catch (e) { console.error("[kontekst]", e); }
    
    // ── AUTO-STILIZACIJA na kraju obrade ──
    const _pctLocal = s.pct || 0;
    if (!_autoStilTriggered && _lastPct < 100 && _pctLocal >= 100) {
        _autoStilTriggered = true;
        /* U01: izvjestaj-prozor s Download gumbom se vise ne otvara sam; kraj prikazuje traka u tabu Rad */
        const cb = document.getElementById("auto-stil");
        if (cb && cb.checked) {
            const book = s.book || s.output_file || s.file || STATE.book || "";
            if (book) {
                console.log("[AUTO-STIL] Obrada gotova, pokrećem stilizaciju:", book);
                if (typeof _log === "function") _log("✨ Auto-stilizacija u toku...", "system");
                setTimeout(() => {
                    if (typeof auto_stiliziraj === "function") auto_stiliziraj(book);
                }, 1500);
            }
        }
    }
    if (_pctLocal < 100) _autoStilTriggered = false;
    _lastPct = _pctLocal;
    const st = (s.status || "IDLE").toUpperCase();
    const dot = document.getElementById("status-dot");
    const txt = document.getElementById("status-text");
    const logo = document.getElementById("brand-logo");

    if (dot) {
        dot.className = "dot";
        if (st.includes("TOKU") || st.includes("POKRETANJE")) {
            dot.classList.add("dot-active");
            logo?.classList.add("engine-active");
        } else if (st === "PAUZIRANO") {
            dot.classList.add("dot-paused");
            logo?.classList.remove("engine-active");
        } else if (st.includes("GREŠKA")) {
            dot.classList.add("dot-error");
            logo?.classList.remove("engine-active");
        } else {
            dot.classList.add("dot-idle");
            logo?.classList.remove("engine-active");
        }
    }

    const statusLabels = {
        IDLE: "SPREMAN",
        POKRETANJE: "POKRETANJE...",
        ZAUSTAVLJENO: "ZAUSTAVLJENO",
        PAUZIRANO: "PAUZIRANO"
    };
    if (txt) txt.textContent = statusLabels[st] || st;

    if (STATE.processing || st.includes("TOKU") || st.includes("POKRETANJE"))
        saveSession({
            book: s.current_file || STATE.book,
            model: s.active_engine || STATE.model,
            status: st,
            pct: s.pct || 0
        });
    if (st === "IDLE" || st === "ZAUSTAVLJENO" || st.includes("ZAVRŠEN")) {
        clearSession();
        if (st.includes("ZAVRŠEN") && STATE.book) {
            const scores = s.quality_scores || {};
            const vals = Object.values(scores);
            const avg =
                vals.length > 0
                    ? vals.reduce((a, b) => a + b, 0) / vals.length
                    : null;
            addHistoryEntry(STATE.book, STATE.model || "—", avg);
        }
    }

    setVal("stat-engine", s.active_engine || "---");
    // FIX 1.2 — truncate long filename, show full in tooltip
    (function () {
        const raw = s.current_file || "---";
        if (s.current_file) window._currentBook = s.current_file;
        const el = document.getElementById("stat-file");
        if (!el) return;
        el.textContent =
            raw.length > 26 ? raw.slice(0, 11) + "…" + raw.slice(-11) : raw;
        el.title = raw;
        el.style.cssText +=
            ";overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:100%;display:block;";
    })();
    setVal("stat-ok", s.ok || "0 / 0");
    setVal("stat-skipped", s.skipped || "0");
    setVal("stat-fleet-active", s.fleet_active || "0");

    const scores = s.quality_scores || {};
    const overrides = getOverrides();
    for (const [stem, ostatus] of Object.entries(overrides)) {
        if (ostatus === "deleted") delete scores[stem];
        else if (ostatus === "fixed" && scores[stem] !== undefined)
            scores[stem] = 10.0;
    }
    const vals = Object.values(scores);
    if (vals.length > 0) {
        const avg = vals.reduce((a, b) => a + b, 0) / vals.length;
        const avgEl = document.getElementById("stat-avg-quality");
        if (avgEl) {
            let label;
            if (avg >= 8.5) label = "🌟 Odlično";
            else if (avg >= 6.5) label = "✅ Dobro";
            else if (avg >= 4) label = "⚠ Treba retro";
            else label = "🔴 Slabo";
            avgEl.textContent = label;
            avgEl.style.color =
                avg >= 8.5
                    ? "var(--emerald)"
                    : avg >= 6.5
                      ? "var(--accent-2)"
                      : avg >= 4
                        ? "var(--amber)"
                        : "var(--rose)";
        }
    }

    const pct = Math.min(100, Math.max(0, s.pct || 0));
    STATE.currentPct = pct;
    const bar = document.getElementById("progress-bar");
    if (bar) bar.style.width = pct + "%";
    setVal("progress-pct-text", `Završeno: ${pct}%`);
    // ETA + proteklo — jedina logika
    const _etaEl = document.getElementById("progress-eta");
    if (_etaEl) {
        if (pct >= 100) {
            _etaEl.textContent = "✅ Završeno";
        } else if (pct > 0) {
            if (!STATE.startTime) {
                STATE.startTime = Date.now() - (pct / 100) * 60000;
            }
            const elapsed = (Date.now() - STATE.startTime) / 1000;
            const eta = elapsed / (pct / 100) - elapsed;
            _etaEl.textContent = `ETA: ${fmtTime(eta)} | ⏱ ${fmtTime(elapsed)}`;
        } else if (s.est && s.est !== "--:--:--") {
            _etaEl.textContent = `ETA: ${s.est}`;
        } else {
            _etaEl.textContent = "ETA: --:--:--";
        }
    }

    // ── Relektura banner ───────────────────────────────────────────────────
    (function () {
        const banner = document.getElementById("qs-relektura-banner");
        if (!banner) return;
        const refixScores = s.refix_scores || {};
        const refixActive = !!s.refix_active;
        const vals = Object.values(refixScores).filter(v => typeof v === "number");
        if (refixActive || vals.length > 0) {
            const avgEl = document.getElementById("qs-relektura-avg");
            const countEl = document.getElementById("qs-relektura-count");
            const labelEl = document.getElementById("qs-relektura-label");
            const iconEl = document.getElementById("qs-relektura-status-icon");
            if (vals.length > 0) {
                const avg = vals.reduce((a, b) => a + b, 0) / vals.length;
                if (avgEl) avgEl.textContent = avg.toFixed(1) + "/10";
                // Pluralizacija za bosanski/hrvatski: 1→blok, 2-4→bloka, 0/5+→blokova
                const n = vals.length;
                const suffix = n === 1 ? "blok" : (n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 10 || n % 100 >= 20)) ? "bloka" : "blokova";
                if (countEl) countEl.textContent = n + " " + suffix + " završeno";
            }
            if (refixActive) {
                if (labelEl) labelEl.textContent = "Relektura u toku…";
                if (iconEl) iconEl.textContent = "🔄";
            } else {
                if (labelEl) labelEl.textContent = "Relektura završena";
                if (iconEl) iconEl.textContent = "✅";
            }
            banner.style.display = "flex";
            // Ažuriraj quality-badge da pokazuje relektura progres
            const qualBadge = document.getElementById("quality-badge");
            if (qualBadge && refixActive) {
                qualBadge.textContent = vals.length;
                qualBadge.classList.remove("hidden");
            }
        } else {
            banner.style.display = "none";
        }
    })();

    if (s.live_audit) {
        // _L52_: crtaj samo kad je Rad ili Strucnjak (audit-log) vidljiv i kad se sadrzaj promijenio
        const _la52 = String(s.live_audit);
        const _key52 = _la52.length + ":" + _la52.slice(-160) + ":" + (s.pct || 0);
        const _vid52 =
            (document.body.getAttribute("data-view") || "rad") === "rad" ||
            !!document.getElementById("tab-expert")?.classList.contains("active");
        if (_vid52 && _key52 !== window._liveAuditKey52) {
            window._liveAuditKey52 = _key52;
            pollAuditAndUpdate().then(function (ok) {
                if (ok === false) updateAuditLog(s.live_audit);
            });
            extractPreview(s.live_audit);
        }
    }

    const km = s.knjiga_mode;
    if (km) {
        const icons = {
            PREVOD: "🌐",
            LEKTURA: "✍️",
            "AUTO-RETRO": "🔁",
            FUSION: "⚡",
            TTS: "🔊"
        };
        const descs = {
            PREVOD: "Prevod: EN → BS/HR",
            LEKTURA: "Samo lektura",
            "AUTO-RETRO": "Auto re-lektura loših blokova",
            FUSION: "Prevod + lektura u jednom prolazu",
            TTS: "TTS filter mod"
        };
        setVal("auto-mode-icon", icons[km] || "🤖");
        setVal("auto-mode-label", km);
        setVal("auto-mode-desc", descs[km] || "Sistem određuje mod");
    }

    const isFinished =
        pct >= 100 ||
        st === "ZAUSTAVLJENO" ||
        st === "IDLE" ||
        st.includes("ZAVRŠEN");
    const hasOutput = !!s.output_file;
    const strip = document.getElementById("download-strip");
    if (strip) {
        if (hasOutput || (!isFinished && pct > 5)) {
            strip.classList.remove("hidden");
            const titleEl = document.getElementById("download-strip-title");
            const subtitleEl = document.getElementById(
                "download-strip-subtitle"
            );
            const finalBtn = document.getElementById("btn-download-final");
            if (hasOutput && isFinished) {
                titleEl.textContent = "✅ Prijevod završen!";
                subtitleEl.textContent = "EPUB je spremljen na telefon" + (s.output_file ? ": " + String(s.output_file).split("/").pop() : "") + ".";
                strip.style.borderColor = "rgba(16,185,129,0.3)";
                strip.style.background =
                    "linear-gradient(135deg,rgba(16,185,129,0.1),rgba(6,182,212,0.1))";
                finalBtn?.classList.add("hidden");   // U01: nema preuzimanja
                // Sakrij progress kad je gotovo
                const dp = document.getElementById("download-strip-progress");
                const dm = document.getElementById("download-strip-meta");
                if (dp) dp.style.display = "none";
                if (dm) dm.style.display = "none";
                loadEpubPreview();
            } else if (!isFinished && pct > 5) {
                titleEl.textContent = `⏳ U toku — ${pct}%`;
                subtitleEl.textContent = "Obrada u toku...";
                strip.style.borderColor = "rgba(245,158,11,0.3)";
                strip.style.background = "rgba(245,158,11,0.06)";
                finalBtn?.classList.add("hidden");
                // Prikaži progress + ETA u download-strip
                const dp = document.getElementById("download-strip-progress");
                const dm = document.getElementById("download-strip-meta");
                if (dp) dp.style.display = "block";
                if (dm) dm.style.display = "flex";
            }
        } else {
            strip.classList.add("hidden");
        }
    }

    const engineActive =
        st !== "IDLE" &&
        st !== "ZAUSTAVLJENO" &&
        !st.includes("GREŠKA") &&
        pct < 100;

    // U01: jasan kraj procesa (spinner staje, traka s ishodom i povratkom na pocetnu)
    window._procAktivan = engineActive && !st.includes("ZAVRŠEN");
    if (!window._procAktivan) {
        document.querySelectorAll("#human-timeline .timeline-spinner").forEach((e) => e.remove());
    }
    try { _kraj_prikaz(s, st, pct, hasOutput); } catch (e) { console.error("[kraj]", e); }
    if (engineActive) {
        startQualityPolling();
    } else {
        stopQualityPolling();
        if (pct >= 100 || st === "ZAUSTAVLJENO" || st === "IDLE") {
            if (st !== "OBRADA U TOKU..." && st !== "POKRETANJE...") {
                STATE.processing = false;
                stopDashboardPolling();
            }
        }
    }

    if (pct >= 100 || st === "ZAUSTAVLJENO" || st === "IDLE") {
        STATE.processing = false;
        const btn = document.getElementById("btn-start");
        if (btn) {
            btn.disabled = false;
            btn.textContent = "🚀 Pokreni";
        }
    }
}

function _auditClass(text) {
    // Određuje CSS klasu i badge na osnovu sadržaja log retka
    const t = text || "";
    if (/GREŠKA|❌|ERROR|kritično/i.test(t))   return { cls: "log-critical", badge: "ERR" };
    if (/UPOZ|⚠️|halucinacij|pala|nije obrađen/i.test(t)) return { cls: "log-warning", badge: "UPZ" };
    if (/✅|uspješno|završen.*GEMINI|završen.*GROQ|završen.*MISTRAL|završen.*CEREBRAS|završen.*SAMBANOVA/i.test(t)) return { cls: "log-success", badge: "OK" };
    if (/score\s*=\s*([89](\.\d+)?|10)/i.test(t)) return { cls: "log-score-good", badge: "SCR" };
    if (/score\s*=\s*[67](\.\d+)?/i.test(t))      return { cls: "log-score-mid",  badge: "SCR" };
    if (/score\s*=\s*[0-5](\.\d+)?/i.test(t))     return { cls: "log-score-bad",  badge: "SCR" };
    if (/^\s*(SYS|📄|📖|🔍|🚀|📁)/m.test(t))    return { cls: "log-system",  badge: "SYS" };
    if (/^\s*(NET|📦|🔀|🌐|Parallel|Blok\s\d)/m.test(t)) return { cls: "log-tech", badge: "NET" };
    return { cls: "log-info", badge: "INF" };
}

function _parseAuditTime(div) {
    // Izvlači timestamp ako postoji (format HH:MM:SS)
    const m = div.match(/^(\d{2}:\d{2}:\d{2})/);
    return m ? m[1] : "";
}


// ── Skrati dugačke error/log poruke (JSON 429 i sl.) ────────
function _trimLogMessage(text) {
    if (!text) return text;
    let t = String(text);

    // Skini HTML tagove za analizu
    const plain = t.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();

    // Ako sadrži JSON sa code: 429 ili quota — skrati
    if (/\{['"]code['"]\s*:\s*429|quota exceeded|rate.?limit/i.test(plain)) {
        // Nađi početak JSON-a
        const jsonIdx = t.indexOf("{");
        if (jsonIdx > 0) {
            t = t.slice(0, jsonIdx) + " <em style='opacity:0.6'>[429 quota — detalji u logu]</em>";
        }
    }

    // Skrati ako je preko 250 znakova
    if (t.length > 250) {
        t = t.slice(0, 250) + "…";
    }
    return t;
}

function updateAuditLog(html) {
    const log = document.getElementById("audit-log");
    if (!log) return;

    // Ako korisnik ima aktivnu selekciju unutar log-a, ne diraj DOM.
    // Sledeci poll ce azurirati kad selekcija nestane.
    try {
        const sel = window.getSelection();
        if (sel && sel.toString().length > 0 && sel.anchorNode && log.contains(sel.anchorNode)) {
            return;
        }
    } catch (e) {}

    // Parsiramo svaki <div ...> kao log entry
    const parser = new DOMParser();
    const doc = parser.parseFromString(html, "text/html");
    const entries = doc.body.querySelectorAll("div");

    if (entries.length === 0) {
        log.innerHTML = html;
        if (_auditAutoScroll) log.scrollTop = log.scrollHeight;
        return;
    }

    // ── AGREGACIJA: grupiši istovjetne AI pozive ──
    // Pattern: [ULOGA] Šaljem blok N na AI (PROVIDER)
    const parseEntry = (el) => {
        const raw = el.innerHTML || "";
        const text = el.textContent || "";
        const { cls, badge } = _auditClass(text);
        const time = _parseAuditTime(text.trim());
        const clean = text.replace(time, "").trim();

        // Provjeri AI pattern
        const m = clean.match(/\[(\w+)\]\s+Šaljem blok\s+(\d+)\s+na AI\s+\((\w+)\)/);
        if (m) {
            return {
                type: "ai",
                uloga: m[1],
                blok: parseInt(m[2]),
                provider: m[3],
                time: time,
                cls, badge,
            };
        }
        return { type: "raw", html: raw, text, time, cls, badge };
    };

    const parsed = Array.from(entries).map(parseEntry);

    // Grupiši uzastopne AI pozive sa istom ulogom i providerom
    const grouped = [];
    let ai_group = null;
    for (const p of parsed) {
        if (p.type === "ai") {
            if (ai_group && ai_group.uloga === p.uloga && ai_group.provider === p.provider) {
                ai_group.blokovi.push(p.blok);
                ai_group.time_end = p.time;
                continue;
            }
            if (ai_group) grouped.push(ai_group);
            ai_group = {
                type: "ai",
                uloga: p.uloga,
                provider: p.provider,
                blokovi: [p.blok],
                time_start: p.time,
                time_end: p.time,
                cls: p.cls,
                badge: p.badge,
            };
        } else {
            if (ai_group) {
                grouped.push(ai_group);
                ai_group = null;
            }
            grouped.push(p);
        }
    }
    if (ai_group) grouped.push(ai_group);

    // Render
    let output = "";
    for (const g of grouped) {
        if (g.type === "ai") {
            const n = g.blokovi.length;
            const blokovi_str = n === 1 ? `blok ${g.blokovi[0]}` : `${n} bloka`;
            const vremenski = g.time_start === g.time_end ? g.time_start : `${g.time_start}-${g.time_end}`;
            const msg = `[${g.uloga}] ${blokovi_str} → AI (${g.provider})`;
            output += `<div class='log-entry ${g.cls}'>` +
                `<span class='log-time'>${vremenski}</span>` +
                `<span class='log-badge'>${g.badge}</span>` +
                `<span class='log-msg'>${msg}</span>` +
                `</div>`;
        } else {
            // Raw entry — očisti prefikse
            let msgHtml = g.time ? g.html.replace(g.time, "") : g.html;
            msgHtml = msgHtml.replace(
                /^\s*(GREŠKA|UPOZ|SYS|NET|GREŠKAGREŠKA|UPOZUPOZ|SYSSYS|NETNET)\s*/,
                ""
            ).trim();
            output += `<div class='log-entry ${g.cls}'>` +
                `<span class='log-time'>${g.time}</span>` +
                `<span class='log-badge'>${g.badge}</span>` +
                `<span class='log-msg'>${msgHtml}</span>` +
                `</div>`;
        }
    }

    log.innerHTML = output;
    if (_auditAutoScroll) log.scrollTop = log.scrollHeight;
}

// ── JSON audit (P15) — strukturirani događaji → HTML ───────────────
function _nivoToLabel(nivo) {
    const m = {
        system: "SYS", critical: "GREŠKA", error: "GREŠKA",
        warning: "UPOZ", success: "OK", tech: "NET",
        accordion: "AI", info: "INF",
    };
    return m[nivo] || "INF";
}

function _nivoToClass(nivo) {
    if (nivo === "system") return "log-system";
    if (nivo === "critical" || nivo === "error") return "log-critical";
    if (nivo === "warning") return "log-warning";
    if (nivo === "success") return "log-success";
    if (nivo === "tech") return "log-tech";
    return "log-info";
}

function updateAuditLogFromJSON(events) {
    if (events == null || events.length === 0) return;
    let html = "";
    for (const e of events) {
        const cls = _nivoToClass(e.nivo);
        const label = _nivoToLabel(e.nivo);
        const sub = e.sub ? `<div class=log-sub>${e.sub}</div>` : "";
        html += `<div class='log-entry ${cls}'>` +
                `<span class='log-ts'>${e.ts || ""}</span>` +
                `<span class='log-label'>${label}</span>` +
                `<span class='log-msg'>${e.tekst || ""}</span>` +
                sub +
                `</div>`;
    }
    updateAuditLog(html);
}

// ── HUMAN TIMELINE (Claude-style log) ──────────────────────────────────
function _ensureTimelineCSS() {
    // CSS je u static/css/style.css
    return;
    if (document.getElementById("bf-timeline-css")) return;
    const style = document.createElement("style");
    style.id = "bf-timeline-css";
    style.textContent = `
        .human-timeline {
            background: var(--bg-2, #1e1e2e);
            border: 1px solid var(--border, #333);
            border-radius: 12px;
            padding: 16px;
            margin-bottom: 16px;
            font-family: var(--font-main, system-ui, sans-serif);
            box-shadow: 0 4px 20px rgba(0,0,0,0.2);
        }
        .timeline-title {
            font-size: 0.85rem; color: var(--tx-2, #aaa); text-transform: uppercase;
            letter-spacing: 0.5px; margin-bottom: 12px; font-weight: 600;
        }
        .timeline-items {
            display: flex; flex-direction: column; gap: 12px; position: relative;
        }
        .timeline-items::before {
            content: ''; position: absolute; left: 15px; top: 0; bottom: 0;
            width: 2px; background: var(--border, #333); z-index: 0;
        }
        .timeline-item {
            display: flex; gap: 12px; position: relative; z-index: 1;
            opacity: 0.6; transition: all 0.3s ease;
        }
        .timeline-item.active { opacity: 1; }
        .timeline-icon {
            width: 32px; height: 32px; background: var(--bg-3, #2a2a35);
            border: 2px solid var(--border, #444); border-radius: 50%;
            display: flex; align-items: center; justify-content: center;
            font-size: 1rem; flex-shrink: 0; transition: all 0.3s ease;
        }
        .timeline-item.active .timeline-icon {
            border-color: var(--accent-2, #00d2ff);
            box-shadow: 0 0 10px rgba(0, 210, 255, 0.3);
            background: var(--bg-1, #111);
        }
        .timeline-content { flex: 1; display: flex; flex-direction: column; justify-content: center; }
        .timeline-header { font-weight: 600; font-size: 0.9rem; color: var(--tx-1, #fff); margin-bottom: 2px; }
        .timeline-text { font-size: 0.8rem; color: var(--tx-2, #ccc); line-height: 1.4; }
        .timeline-item.active .timeline-header { color: var(--accent-2, #00d2ff); }
        .timeline-item.error .timeline-icon { border-color: #f33; }
        .timeline-item.error .timeline-header { color: #f33; }
        .timeline-item.warn .timeline-icon { border-color: #fc3; }
        .timeline-item.warn .timeline-header { color: #fc3; }
        .timeline-item.success .timeline-icon { border-color: #3d3; }
        .timeline-item.success .timeline-header { color: #3d3; }
    `;
    document.head.appendChild(style);
}

function _ensureTimelineContainer() {
    _ensureTimelineCSS();
    let el = document.getElementById("human-timeline");
    if (!el) {
        el = document.createElement("div");
        el.id = "human-timeline";
        el.className = "human-timeline";
        const dashboard = document.getElementById("dashboard-panel");
        if (dashboard) {
            dashboard.insertBefore(el, dashboard.firstChild);
        }
    }
    return el;
}

function _translateAuditEvent(e) {
    const t = (e.tekst || "").toLowerCase();
    
    if (t.includes("engine inicijaliziran")) return { icon: "🚀", title: "Pokretanje", text: "Pripremam engine..." };
    if (t.includes("glosar:")) return { icon: "📖", title: "Priprema", text: "Učitavam glosar (imena likova)..." };
    if (t.includes("checkpoint:")) return { icon: "📁", title: "Checkpoint", text: "Proveravam prethodne sesije..." };
    if (t.includes("html pre-processing")) return { icon: "🧹", title: "Čišćenje", text: "Sređujem HTML pre prevođenja..." };
    if (t.includes("analiziraj_knjigu") || t.includes("analiza knjige")) return { icon: "🧠", title: "Analiza", text: "Učim stil pisca..." };
    if (t.includes("analiziram knjigu")) return { icon: "🧠", title: "Analiza", text: "Čitam uzorke..." };
    
    if (t.includes("šaljem blok")) {
        const m = t.match(/šaljem blok (\d+) na ai \(([^)]+)\)/i);
        if (m) return { icon: "🌍", title: `Obrada bloka ${m[1]}`, text: `Model ${m[2]} obrađuje...` };
    }
    
    if (t.includes("lektor")) return { icon: "✍️", title: "Lektura", text: "Popravljam gramatiku i stil..." };
    if (t.includes("korektor")) return { icon: "🔍", title: "Korektura", text: "Proveravam tačnost..." };
    if (t.includes("guardian")) return { icon: "🛡️", title: "Guardian", text: "Proveravam halucinacije..." };
    if (t.includes("polish")) return { icon: "✨", title: "Poliranje", text: "Finiširam tekst..." };
    if (t.includes("scorer") || t.includes("score")) return { icon: "⭐", title: "Ocena", text: "Ocenjujem kvalitet..." };
    if (t.includes("retro")) return { icon: "🔁", title: "Retro", text: "Ponavljam obradu..." };
    
    if (t.includes("završ")) return { icon: "✅", title: "Gotovo", text: "Posao završen!", type: "success" };
    if (t.includes("greška") || t.includes("kritično") || t.includes("error") || t.includes("pao") || t.includes("pali")) 
        return { icon: "❌", title: "Problem", text: e.tekst, type: "error" };
    if (t.includes("upoz") || t.includes("halucinacij") || t.includes("prekratak")) 
        return { icon: "⚠️", title: "Pažnja", text: e.tekst, type: "warn" };
        
    if (t.includes("prevod") || t.includes("prevodim") || t.includes("prevodilac")) 
        return { icon: "🌍", title: "Prevod", text: "Prevodim tekst..." };
        
    return null;
}

let _lastTimelineHash = "";
function updateHumanTimeline(events) {
    let container = document.getElementById("human-timeline");
    if (!container) {
        container = document.createElement("div");
        container.id = "human-timeline";
        container.className = "human-timeline";
        const dashboard = document.getElementById("dashboard-panel");
        if (dashboard) dashboard.insertBefore(container, dashboard.firstChild);
        else return;
    }

    const humanEvents = [];
    for (const e of events) {
        const mapped = _translateAuditEvent(e);
        if (mapped) humanEvents.push(mapped);
    }

    // Deduplikacija: uklanja uzastopne identične
    const uniqueEvents = [];
    for (const ev of humanEvents) {
        if (uniqueEvents.length > 0) {
            const last = uniqueEvents[uniqueEvents.length - 1];
            if (last.title === ev.title && last.text === ev.text) continue;
        }
        uniqueEvents.push(ev);
    }

    if (uniqueEvents.length > (window._lastTimelineCount || 0)) {
        window._lastTimelineEventTime = Date.now();
        window._lastTimelineCount = uniqueEvents.length;
    }

    const recent = uniqueEvents.slice(-5);
    const currentHash = JSON.stringify(recent);
    if (currentHash === window._lastTimelineHash) return;
    window._lastTimelineHash = currentHash;

    if (recent.length === 0) {
        if (container.innerHTML === "") {
            container.innerHTML = '<div class="timeline-title">Live Status</div><div class="timeline-items"><div class="timeline-item active"><div class="timeline-icon">⏳</div><div class="timeline-content"><div class="timeline-header">Priprema</div><div class="timeline-text">Čekam prve korake...</div></div></div></div>';
        }
        return;
    }

    let html = `<div class="timeline-title">Live Status</div><div class="timeline-items">`;
    for (let i = 0; i < recent.length; i++) {
        const ev = recent[i];
        const isLast = i === recent.length - 1;
        let cls = "timeline-item" + (isLast ? " active" : "");
        if (ev.type) cls += " " + ev.type;

        const spinner = (isLast && window._procAktivan !== false) ? '<span class="timeline-spinner"></span>' : "";
        html += `
            <div class="${cls}">
                <div class="timeline-icon">${ev.icon}</div>
                <div class="timeline-content">
                    <div class="timeline-header">${ev.title}${spinner}</div>
                    <div class="timeline-text">${ev.text}</div>
                </div>
            </div>
        `;
    }
    html += `</div>`;
    container.innerHTML = html;
}

async function pollAuditAndUpdate() {
    try {
        const r = await fetch("/api/monitor/audit?since=0");
        if (r.ok === false) return false;
        const data = await r.json();
        if (data.events == null || data.events.length === 0) return false;
        updateAuditLogFromJSON(data.events);
        updateHumanTimeline(data.events);
        return true;
    } catch (e) {
        return false;
    }
}

function extractPreview(html) {
    // FIX 1.1 — vise paterna, fallback, nikad ne skriva ako ima sadrzaja
    const block = document.getElementById("live-preview-block");
    const enEl = document.getElementById("preview-en");
    const hrEl = document.getElementById("preview-hr");
    if (!block || !enEl || !hrEl) return;

    // Skini HTML tagove, normaliziraj whitespace
    const flat = html
        .replace(/<[^>]+>/g, " ")
        .replace(/\s+/g, " ")
        .trim();

    let mEn = null,
        mHr = null;

    // Patern A — EN: ... HR:/BS: ...
    const pA = flat.match(/EN:\s*(.{5,220}?)(?=(?:HR|BS|BHS):|$)/i);
    const pB = flat.match(/(?:HR|BS|BHS):\s*(.{5,220}?)(?=EN:|\[|$)/i);
    if (pA) mEn = pA[1].trim().slice(0, 200);
    if (pB) mHr = pB[1].trim().slice(0, 200);

    // Patern B — [ORIGINAL] / [PRIJEVOD]
    if (!mEn || !mHr) {
        const pC = flat.match(/\[ORIGINAL\]\s*(.{5,220}?)(?=\[|$)/i);
        const pD = flat.match(/\[PRIJEVOD\]\s*(.{5,220}?)(?=\[|$)/i);
        if (pC) mEn = pC[1].trim().slice(0, 200);
        if (pD) mHr = pD[1].trim().slice(0, 200);
    }

    // Patern C — strelica →  (samo prijevod bez originala)
    if (!mHr) {
        const pE = flat.match(
            /\u2192\s*([A-Z\u0160\u0110\u010c\u0106\u017d\"\'][^\u2192]{10,200})/
        );
        if (pE) mHr = pE[1].trim().slice(0, 200);
    }

    // Patern D — zadnji log entry koji ima vise od 20 slova BHS abecede
    if (!mHr) {
        const pF = flat.match(
            /([A-Z\u0160\u0110\u010c\u0106\u017da-z\u0161\u0111\u010d\u0107\u017e ,.!?]{20,200})\s*$/
        );
        if (pF) mHr = pF[1].trim().slice(0, 200);
    }

    if (mEn) enEl.textContent = mEn;
    if (mHr) hrEl.textContent = mHr;

    // Prikazi blok ako ima BILO STA korisnog
    block.style.display = mEn || mHr ? "grid" : "none";

    // Sakrij EN box ako nema originala; pokaži ga i prilagodi grid ako ima
    const enBox = document.getElementById("preview-en-box");
    if (enBox) {
        enBox.style.display = mEn ? "" : "none";
        block.style.gridTemplateColumns = mEn ? "1fr 1fr" : "1fr";
    }
}

function fmtTime(s) {
    if (!s || s < 0) return "--:--:--";
    const h = Math.floor(s / 3600),
        m = Math.floor((s % 3600) / 60),
        ss = Math.floor(s % 60);
    return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(ss).padStart(2, "0")}`;
}


// ═══════════════ SAVE APP STATE ═══════════════════════
function saveAppState() {
    try {
        const s = {
            book: STATE.book || "",
            model: document.getElementById("model-select")?.value || "",
            mode:
                document.querySelector('input[name="mode"]:checked')?.value ||
                "FUSION",
            step2: !(
                document
                    .getElementById("wizard-page-2")
                    ?.classList.contains("hidden") ?? true
            ),
            dashboard: !(
                document
                    .getElementById("dashboard-panel")
                    ?.classList.contains("hidden") ?? true
            ),
            theme: document.body.classList.contains("light") ? "light" : "dark"
        };
        localStorage.setItem("bf_state", JSON.stringify(s));
    } catch (_) {}
}

function restoreAppState() {
    try {
        const raw = localStorage.getItem("bf_state");
        if (!raw) return;
        const s = JSON.parse(raw);
        if (s.theme === "light") document.body.classList.add("light");

        // FIX: knjiga se vise ne bira iz liste - vraca se odmah iz STATE,
        // bez cekanja na populaciju bilo kog select-a.
        if (s.book) {
            onBookChange(s.book);
            updateSelectedBookDisplay(s.book);
        }
        if (s.mode) {
            const r = document.querySelector(
                `input[name="mode"][value="${s.mode}"]`
            );
            if (r) r.checked = true;
        }
        if (s.step2) {
            setWizardStep(2);
        }

        const check = setInterval(function () {
            const ms = document.getElementById("model-select");
            if (ms && ms.options.length > 0) {
                if (
                    s.model &&
                    Array.from(ms.options).some(o => o.value === s.model)
                )
                    ms.value = s.model;
                clearInterval(check);
            }
        }, 200);
        setTimeout(() => clearInterval(check), 10000);
    } catch (_) {}
}

// ═══════════════ FLEET ═════════════════════════════════
const KEY_PROV_ICONS = {
    GEMINI: "♊",
    GROQ: "⚡",
    CEREBRAS: "🔬",
    SAMBANOVA: "🧠",
    MISTRAL: "💫",
    COHERE: "🌐",
    OPENROUTER: "🔀",
    GITHUB: "🐙",
    TOGETHER: "🤝",
    FIREWORKS: "🎆",
    CHUTES: "🪣",
    HUGGINGFACE: "🤗",
    KLUSTER: "🔗",
    GEMMA: "🔷"
};

function updateExpertFleetHealthBadge(totalActive, totalKeys) {
    const badge = document.getElementById("expert-fleet-health-badge");
    if (!badge) return;

    if (totalKeys <= 0) {
        badge.classList.remove("has-data");
        const ring = badge.querySelector(".ql-ring");
        const mainEl = badge.querySelector(".ql-score-main");
        const subEl = badge.querySelector(".ql-score-sub");
        if (ring) {
            ring.style.setProperty("--ql-pct", "0%");
            ring.style.background =
                "conic-gradient(var(--accent-2) 0% 0%, var(--bg-3) 0%)";
            ring.setAttribute("data-val", "—");
        }
        if (mainEl) mainEl.textContent = "—";
        if (subEl) subEl.textContent = "zdravlje flote";
        return;
    }

    const pct = Math.round((totalActive / totalKeys) * 100);
    const color =
        pct >= 80
            ? "var(--emerald)"
            : pct >= 60
              ? "var(--accent-2)"
              : pct >= 35
                ? "var(--amber)"
                : "var(--rose)";
    const ring = badge.querySelector(".ql-ring");
    const mainEl = badge.querySelector(".ql-score-main");
    const subEl = badge.querySelector(".ql-score-sub");
    if (ring) {
        ring.style.setProperty("--ql-pct", `${pct}%`);
        ring.style.background = `conic-gradient(${color} 0% ${pct}%, var(--bg-3) 0%)`;
        ring.setAttribute("data-val", String(pct));
    }
    if (mainEl) mainEl.textContent = `${pct}%`;
    if (subEl) subEl.textContent = `${pct}% avg success`;
    badge.classList.add("has-data");
}


async function loadKeys() {
    const container = document.getElementById("keys-list-container");
    if (!container) return;
    const selectedProv = document.getElementById("key-provider-select")?.value || "";
    if (!selectedProv) {
        container.innerHTML = '<div style="color:var(--tx-3);font-size:0.8rem;padding:8px 0">Odaberi provajdera da vidiš ključeve.</div>';
        return;
    }
    const selectedProvUpper = selectedProv.toUpperCase();
    try {
        const [r, monR] = await Promise.all([
            fetch("/api/keys"),
            fetch("/api/monitor/status").catch(() => null),
        ]);
        const data = await r.json();
        let monitor = {};
        if (monR && monR.ok) {
            try {
                const md = await monR.json();
                monitor = md.providers || {};
            } catch (_) {}
        }
        const filtered = Object.entries(data || {}).filter(
            ([prov]) => prov.toUpperCase() === selectedProvUpper
        );
        if (filtered.length === 0 || !filtered[0][1]?.length) {
            container.innerHTML = `<div style="color:var(--tx-3);font-size:0.75rem;padding:8px">Nema ključeva za ${selectedProv}.</div>`;
            return;
        }
        const provData = monitor[selectedProvUpper] || monitor[selectedProv] || {};
        const provKeys = provData.keys || [];
        let html = "";
        filtered.forEach(([prov, keys]) => {
            (keys || []).forEach((masked, idx) => {
                const kd = provKeys[idx] || {};
                const avail = kd.available;
                const cd = kd.cooldown_left || 0;
                const sr = kd.success_rate;
                let statusCls = "ok", statusTxt = "OK";
                if (cd > 0) { statusCls = "cool"; statusTxt = "⏸ " + Math.round(cd) + "s"; }
                else if (avail === false) { statusCls = "err"; statusTxt = "✕"; }
                else if (sr != null && sr < 0.5) { statusCls = "cool"; statusTxt = "⚠ " + Math.round(sr * 100) + "%"; }
                const okCnt = kd.calls_ok != null ? kd.calls_ok : 0;
                const failCnt = kd.calls_failed != null ? kd.calls_failed : 0;
                const lastUsed = kd.last_used_ago != null ? Math.round(kd.last_used_ago) + "s" : "—";
                html += `<div class="key-card${avail === false ? " key-unavail" : ""}">
                    <div class="key-card-head">
                        <span class="key-card-icon">${KEY_PROV_ICONS[prov.toUpperCase()] || "🔑"}</span>
                        <span class="key-card-prov">${prov} #${idx}</span>
                        <span class="key-card-status ${statusCls}">${statusTxt}</span>
                    </div>
                    <div class="key-card-body" title="${masked}">${masked}</div>
                    <div class="key-card-stats">
                        <span>✓ <b>${okCnt}</b> / ✗ <b>${failCnt}</b></span>
                        <span>${lastUsed}</span>
                    </div>
                    <div class="key-card-actions">
                        <button class="key-card-btn ping" data-provider="${prov}" data-index="${idx}">🔍 Testiraj</button>
                        <button class="key-card-btn del" data-provider="${prov}" data-index="${idx}">🗑 Obriši</button>
                    </div>
                </div>`;
            });
        });
        container.innerHTML = html;
        container.querySelectorAll(".key-card-btn.del").forEach(btn => {
            btn.addEventListener("click", () => deleteKey(btn.dataset.provider, btn.dataset.index));
        });
        container.querySelectorAll(".key-card-btn.ping").forEach(btn => {
            btn.addEventListener("click", () => pingKey(btn.dataset.provider, btn.dataset.index, btn));
        });
    } catch (e) {
        container.innerHTML = `<div style="color:var(--rose);padding:8px">❌ ${e.message}</div>`;
    }
}

async function addKey() {
    const provSelect = document.getElementById("key-provider-select");
    const keyInput = document.getElementById("key-value-input");
    const prov = provSelect?.value;
    const key = keyInput?.value?.trim();
    if (!prov || !key || key.length < 8) {
        showToast("Provjeri provajdera i ključ!", "warning");
        return;
    }
    const btn = document.getElementById("btn-add-key");
    if (btn) {
        btn.disabled = true;
        btn.textContent = "⏳";
    }
    try {
        const r = await fetch(`/api/keys/${encodeURIComponent(prov)}`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ key })
        });
        const d = await r.json();
        if (d.error) throw new Error(d.error);
        showToast(`Ključ za ${prov} dodan!`, "success");
        keyInput.value = "";
        await loadKeys();
        pollFleet();
    } catch (e) {
        showToast("Greška: " + e.message, "error");
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.textContent = "➕ Dodaj";
        }
    }
}

async function deleteKey(provider, index) {
    if (!await showConfirm("Obriši ključ", `Obrisati ključ #${index} za ${provider}?`, {icon: "🗑", yesLabel: "🗑 Obriši", danger: true})) return;
    try {
        const r = await fetch(
            `/api/keys/${encodeURIComponent(provider)}/${index}`,
            {
                method: "DELETE"
            }
        );
        const d = await r.json();
        if (d.error) throw new Error(d.error);
        showToast("Ključ obrisan.", "info");
        await loadKeys();
        pollFleet();
    } catch (e) {
        showToast("Greška: " + e.message, "error");
    }
}

async function pingKey(provider, index, btn) {
    const origText = btn.textContent;
    btn.disabled = true;
    btn.textContent = "⏳";
    try {
        const r = await fetch(
            `/api/keys/${encodeURIComponent(provider)}/${index}/ping`,
            { method: "POST" }
        );
        const d = await r.json();
        btn.classList.remove("ok", "warn", "err");
        if (!r.ok) {
            showToast(`${provider}: ❌ ${d.error || "Greška servera"}`, "error");
            btn.textContent = "✕ Greška";
            btn.classList.add("err");
            setTimeout(() => { btn.textContent = origText; btn.disabled = false; btn.classList.remove("err"); }, 3000);
            return;
        }
        if (d.ok) {
            showToast(`${provider} ✅ OK — ${d.latency_ms}ms`, "success");
            btn.textContent = "✅ " + d.latency_ms + "ms";
            btn.classList.add("ok");
        } else {
            const msg = d.error || `HTTP ${d.status_code}`;
            showToast(`${provider} ⚠️ ${msg} (${d.latency_ms}ms)`, "warning");
            btn.textContent = "⚠ " + msg.slice(0, 20);
            btn.classList.add("warn");
        }
        setTimeout(() => { btn.textContent = origText; btn.disabled = false; btn.classList.remove("ok", "warn"); }, 4000);
    } catch (e) {
        showToast(`Ping greška: ${e.message}`, "error");
        btn.textContent = origText;
        btn.disabled = false;
      }
}

// ═══════════════ TABS ═══════════════════════════════


// ═══════════════════════════════════════════════════════════
// REVIEW — otvori blok u Revizija tabu
// ═══════════════════════════════════════════════════════════
async function otvoriReviziju(stem) {
    if (!stem) return;
    console.log("[review] Otvaram:", stem);

    // 1. Postavi fajl ime
    const fnEl = document.getElementById("review-filename");
    if (fnEl) fnEl.textContent = stem;

    // 1b. Zapamti trenutni stem + omogući dugmiće
    window._currentReviewStem = stem;
    const saveBtn = document.getElementById("review-save-btn");
    const delBtn = document.getElementById("review-delete-btn");
    if (saveBtn) saveBtn.disabled = false;
    if (delBtn) delBtn.disabled = false;

    // 2. Sakrij empty banner, prikaži legend
    const empty = document.getElementById("review-empty-banner");
    const legend = document.getElementById("review-legend");
    if (empty) empty.style.display = "none";
    if (legend) legend.classList.remove("hidden");

    // 3. Prebaci na Revizija tab
    if (typeof switchTab === "function") switchTab("tab-review");

    // 4. Učitaj tekst bloka
    try {
        const book = STATE.book || window._currentBook || "";
        if (!book) {
            console.warn("[review] Nema aktivne knjige");
            if (fnEl) fnEl.textContent = stem + " — nema aktivne knjige";
            return;
        }

        const r = await fetch(`/api/review/chunk/${encodeURIComponent(stem)}`);
        console.log("[review] HTTP", r.status);
        
        if (!r.ok) {
            if (fnEl) fnEl.textContent = stem + " — greška " + r.status;
            return;
        }
        const d = await r.json();
        const tekst = d.text || d.tekst || "";

        if (!tekst) {
            console.warn("[review] Prazan tekst");
            if (fnEl) fnEl.textContent = stem + " — prazan blok";
            return;
        }

        // 5. Primeni tekst
        if (window._hlEditor && typeof window._hlEditor.applyText === "function") {
            window._hlEditor.applyText(tekst);
        } else {
            const ta = document.getElementById("review-text");
            if (ta) ta.value = tekst;
        }

        // 6. Reset multi-count
        const mc = document.getElementById("review-multi-count");
        const mc2 = document.getElementById("review-multi-count2");
        if (mc) mc.textContent = "0 označeno";
        if (mc2) mc2.textContent = "0";

    } catch (e) {
        console.error("[review] Greška:", e);
        if (fnEl) fnEl.textContent = stem + " — " + e.message;
    }
}


// FIX: osvježi samo jedan blok-pill bez reload-a cijelog taba
function refreshBlockScore(stem, newScore) {
    const pill = document.querySelector(`.qs-block-pill[data-stem="${CSS.escape(stem)}"]`);
    if (!pill) return;
    pill.textContent = `B${pill.dataset.blockIdx || "?"} ${newScore.toFixed(1)}`;
    pill.className = "qs-block-pill excellent";
    pill.title = `${stem}: ${newScore}/10 — klikni za reviziju`;
    pill.style.background = "#10b981";
    pill.style.color = "#fff";
}
window.refreshBlockScore = refreshBlockScore;

// FIX: osvježi summary brojače
function refreshQualitySummary(summary) {
    if (!summary) return;
    const setVal = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = val; };
    setVal("qs-excellent", summary.excellent || 0);
    setVal("qs-good", summary.good || 0);
    setVal("qs-poor", summary.poor || 0);
    setVal("qs-critical", summary.critical || 0);
    setVal("qs-pct", (summary.pct_print_ready || 0) + "%");
}
window.refreshQualitySummary = refreshQualitySummary;

window.otvoriReviziju = otvoriReviziju;

// ── Praćenje trenutnog chunka u Revizija tabu ──
window._currentReviewStem = null;

async function sacuvajTrenutniChunk() {
    const stem = window._currentReviewStem;
    if (!stem) {
        showToast("Nema odabranog chunka", "warning");
        return;
    }
    const ta = document.getElementById("review-text");
    if (!ta) return;
    const newText = ta.value;
    if (!newText.trim()) {
        showToast("Tekst je prazan!", "warning");
        return;
    }
    try {
        const r = await fetch(`/api/review/chunk/${encodeURIComponent(stem)}`, {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({text: newText}),
        });
        const d = await r.json();
        if (r.ok) {
            const badge = document.getElementById("review-score-badge");
            if (badge) {
                badge.textContent = "✅ Sačuvano — ocjena 10.0 (human)";
                badge.style.color = "#10b981";
            }
            if (typeof _log === "function") {
                _log(`✅ Sačuvano: ${stem} — ocjena 10.0 (human)`, "success");
            }
            // FIX: odmah osvježi Kvalitet tab
            if (typeof loadQualityScores === "function") {
                setTimeout(loadQualityScores, 200);
            }
            // FIX: osvježi i SHARED_STATS kroz /api/status
            setTimeout(async () => {
                try {
                    const sr = await fetch("/api/status");
                    const st = await sr.json();
                    if (st.quality_scores && typeof updateStatus === "function") {
                        updateStatus(st);
                    }
                } catch (_) {}
            }, 300);
        } else {
            showToast("Greška: " + (d.error || "Nepoznata"), "error");
        }
    } catch (e) {
        showToast("Mrežna greška: " + e.message, "error");
    }
}
window.sacuvajTrenutniChunk = sacuvajTrenutniChunk;

async function obrisiTrenutniChunk() {
    const stem = window._currentReviewStem;
    if (!stem) {
        showToast("Nema odabranog chunka", "warning");
        return;
    }
    if (!await showConfirm("Obriši chunk", `Obrisati chunk "${stem}"? AI će ga ponovo obraditi.`, {icon: "🗑", yesLabel: "🗑 Obriši", danger: true})) return;
    try {
        const r = await fetch(`/api/review/chunk/${encodeURIComponent(stem)}`, {
            method: "DELETE",
        });
        const d = await r.json();
        if (r.ok) {
            if (typeof _log === "function") {
                _log(`🗑️ Obrisano: ${stem}`, "info");
            }
            // Reset editora
            const ta = document.getElementById("review-text");
            if (ta) ta.value = "";
        }
    } catch (e) {
        showToast("Mrežna greška: " + e.message, "error");
    }
}
window.obrisiTrenutniChunk = obrisiTrenutniChunk;


// ── Sačuvaj ručno izmijenjeni chunk ──
async function sacuvajReviziju(stem) {
    const textarea = document.querySelector(`[data-chunk-stem="${stem}"] textarea, #revizija-textarea[data-stem="${stem}"]`);
    if (!textarea) {
        console.warn("[review] Nema textarea za stem:", stem);
        return;
    }
    const newText = textarea.value;
    if (!newText.trim()) {
        showToast("Tekst je prazan!", "warning");
        return;
    }

    try {
        const r = await fetch(`/api/review/chunk/${encodeURIComponent(stem)}`, {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({text: newText}),
        });
        const d = await r.json();
        if (r.ok) {
            if (typeof _log === "function") {
                _log(`✅ Sačuvano: ${stem} — automatska ocjena 10.0 (human)`, "success");
            }
            // Osvježi prikaz ako ima skor
            const scoreEl = document.querySelector(`[data-chunk-stem="${stem}"] .review-score`);
            if (scoreEl) {
                scoreEl.textContent = "10.0 (human)";
                scoreEl.classList.add("score-human");
            }
        } else {
            showToast("Greška: " + (d.error || "Nepoznata"), "error");
        }
    } catch (e) {
        showToast("Mrežna greška: " + e.message, "error");
    }
}
window.sacuvajReviziju = sacuvajReviziju;

// ── Obriši chunk (za AI re-obradu) ──
async function obrisiReviziju(stem) {
    if (!await showConfirm("Obriši chunk", `Obrisati chunk "${stem}"? AI će ga ponovo obraditi.`, {icon: "🗑", yesLabel: "🗑 Obriši", danger: true})) return;
    try {
        const r = await fetch(`/api/review/chunk/${encodeURIComponent(stem)}`, {
            method: "DELETE",
        });
        const d = await r.json();
        if (r.ok) {
            if (typeof _log === "function") {
                _log(`🗑️ Obrisano: ${stem}`, "info");
            }
            const el = document.querySelector(`[data-chunk-stem="${stem}"]`);
            if (el) el.remove();
        }
    } catch (e) {
        showToast("Mrežna greška: " + e.message, "error");
    }
}
window.obrisiReviziju = obrisiReviziju;

function switchTab(tabId) {
    document.querySelectorAll(".tab-btn").forEach(b => {
        b.classList.toggle("active", b.dataset.tab === tabId);
        b.setAttribute("aria-selected", b.dataset.tab === tabId ? "true" : "false");
    });
    document.querySelectorAll(".tab-panel").forEach(p => {
        p.classList.toggle("active", p.id === tabId);
    });
    // P3.4 (2026-11-04): scroll active tab into view (mobile tab strip)
    const _activeTabBtn = document.querySelector(`.tab-btn[data-tab="${tabId}"]`);
    if (_activeTabBtn && _activeTabBtn.scrollIntoView) {
        try {
            const _reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
            _activeTabBtn.scrollIntoView({ inline: "center", block: "nearest", behavior: _reduced ? "auto" : "smooth" });
        } catch (_) {}
    }
    if (tabId === "tab-expert") {
        pollFleet();
        loadKeys();
    }
    if (tabId === "tab-quality") loadQualityScores();
    if (tabId === "tab-history") renderHistory();
    if (tabId === "tab-epub") loadEpubPreview();
    // TTS Filter vise nema listu za osvjezavanje pri prelasku na tab
}

// ═══════════════ QUALITY SCORES ═════════════════════

// P2.24: verifier (EN<->HR) umjesto same HR ocjene u headeru
async function _ucitajVerifier() {
    try {
        const r = await fetch("/api/verifier_summary");
        if (!r.ok) return null;
        const v = await r.json();
        return v && v.has_data && v.provjereno > 0 ? v : null;
    } catch (_) {
        return null;
    }
}

function _prikaziVerifier(badge, v, hrAvg) {
    const pct = Math.round((v.ok / v.provjereno) * 100);
    const losShare = v.los / v.provjereno;
    const color =
        losShare <= 0.05
            ? "var(--emerald)"
            : losShare <= 0.15
              ? "var(--accent-2)"
              : losShare <= 0.3
                ? "var(--amber)"
                : "var(--rose)";
    const ring = badge.querySelector(".ql-ring");
    if (ring) {
        ring.style.setProperty("--ql-pct", pct + "%");
        ring.style.background = `conic-gradient(${color} 0% ${pct}%, var(--bg-3) 0%)`;
        ring.setAttribute("data-val", String(pct));
    }
    const mainEl = badge.querySelector(".ql-score-main");
    const subEl = badge.querySelector(".ql-score-sub");
    if (mainEl) mainEl.textContent = pct + "% ✓";
    if (subEl)
        subEl.textContent =
            `${v.los} loših · ${v.sumnjiv} sumnj.` +
            (v.neprovjeren ? ` · ${v.neprovjeren} neprov.` : "");
    badge.title =
        `Verifier (EN↔HR): ${v.ok} ok, ${v.sumnjiv} sumnjivih, ${v.los} loših, ` +
        `${v.neprovjeren} neprovjerenih od ${v.ukupno}. HR ocjena (bez izvornika): ${hrAvg}/10`;
}

// [v2.0.3] Live quality indikator u headeru
async function updateLiveQuality() {
    const badge = document.getElementById("quality-live-badge");
    if (!badge) return;
    try {
        const r = await fetch("/api/quality_scores");
        const data = await r.json();
        if (
            !data.has_data ||
            !data.scores ||
            Object.keys(data.scores).length === 0
        ) {
            badge.classList.remove("has-data");
            return;
        }
        const vals = Object.values(data.scores).filter(
            v => typeof v === "number"
        );
        if (vals.length === 0) {
            badge.classList.remove("has-data");
            return;
        }

        const avg = vals.reduce((a, b) => a + b, 0) / vals.length;
        const ringPct = Math.round((avg / 10) * 100);
        const avgRounded = avg.toFixed(1);

        const color =
            avg >= 8.5
                ? "var(--emerald)"
                : avg >= 6.5
                  ? "var(--accent-2)"
                  : avg >= 4.0
                    ? "var(--amber)"
                    : "var(--rose)";

        const poor = vals.filter(v => v >= 4.0 && v < 6.5).length;
        const critical = vals.filter(v => v < 4.0).length;
        const bad = poor + critical;
        const subText = bad > 0 ? `${bad} treba retro` : `${vals.length} blk ✓`;

        const ring = badge.querySelector(".ql-ring");
        if (ring) {
            ring.style.setProperty("--ql-pct", ringPct + "%");
            ring.style.background = `conic-gradient(${color} 0% ${ringPct}%, var(--bg-3) 0%)`;
            ring.setAttribute("data-val", avgRounded);
        }
        const mainEl = badge.querySelector(".ql-score-main");
        const subEl = badge.querySelector(".ql-score-sub");
        if (mainEl) mainEl.textContent = avgRounded + "/10";
        if (subEl) subEl.textContent = subText;

        badge.classList.add("has-data");

        const vs = await _ucitajVerifier();
        if (vs) _prikaziVerifier(badge, vs, avgRounded);

        // Ažuriraj i badge na tabu kvaliteta
        const qualBadge = document.getElementById("quality-badge");
        if (qualBadge) {
            const badN = vs ? vs.los : bad;
            if (badN > 0) {
                qualBadge.textContent = badN;
                qualBadge.classList.remove("hidden");
            } else {
                qualBadge.classList.add("hidden");
            }
        }
    } catch (_) {
        badge.classList.remove("has-data");
    }
}

function _getQualityGrade(avg) {
    if (avg >= 8.5)
        return {
            cls: "excellent",
            emoji: "🌟",
            text: "Odlično — prijevod je spreman za štampu"
        };
    if (avg >= 6.5)
        return {
            cls: "good",
            emoji: "✅",
            text: "Dobro — sitne korekcije nisu neophodne"
        };
    if (avg >= 4.0)
        return {
            cls: "poor",
            emoji: "⚠",
            text: "Treba doradu — preporučuje se re-lektura"
        };
    return { cls: "critical", emoji: "🔴", text: "Potrebna ponovna obrada" };
}

async function loadQualityScores() {
    const loadingEl = document.getElementById("quality-loading");
    const contentEl = document.getElementById("quality-content");
    try {
        const r = await fetch("/api/quality_scores");
        const d = await r.json();
        const scores = d.scores || {};
        const overrides = getOverrides();
        for (const [stem, ostatus] of Object.entries(overrides)) {
            if (ostatus === "deleted") delete scores[stem];
            else if (ostatus === "fixed" && scores[stem] !== undefined)
                scores[stem] = 10.0;
        }
        const vals = Object.values(scores);
        if (!vals.length) {
            if (loadingEl) loadingEl.textContent = "Nema podataka.";
            loadingEl?.classList.remove("hidden");
            contentEl?.classList.add("hidden");
            return;
        }
        STATE.qualityLoaded = true;
        const avg = vals.reduce((a, b) => a + b, 0) / vals.length;
        const excellent = vals.filter(v => v >= 8.5).length;
        const good = vals.filter(v => v >= 6.5 && v < 8.5).length;
        const poor = vals.filter(v => v >= 4.0 && v < 6.5).length;
        const critical = vals.filter(v => v < 4.0).length;
        const printReadyPct = Math.round((excellent / vals.length) * 100);

        const gi = _getQualityGrade(avg);
        const gradeEl = document.getElementById("qs-grade-display");
        if (gradeEl) {
            gradeEl.className = "qs-grade " + gi.cls;
            gradeEl.innerHTML = `<span>${gi.emoji}</span><span>${gi.text}</span><span style="margin-left:auto;font-family:var(--font-mono);font-size:0.78rem;opacity:0.7">${avg.toFixed(1)}/10</span>`;
        }

        setVal("qs-avg-big", avg.toFixed(2) + "/10");
        setVal("qs-total-label", `${vals.length} blokova ocijenjeno`);
        setVal("qs-excellent", excellent);
        setVal("qs-good", good);
        setVal("qs-poor", poor);
        setVal("qs-critical", critical);

        // F3d: metrike iz quality_metrics.json (deterministicki brojaci)
        const ms = d.metrics_summary || {};
        const _msTotal = (ms.OK || 0) + (ms.REVIEW || 0) + (ms.REJECT || 0) + (ms.TRUNCATED || 0);
        const _metricBox = document.getElementById("qs-metrics-grid");
        if (_metricBox) {
            if (_msTotal > 0) {
                _metricBox.style.display = "grid";
                setVal("qs-metric-ok", ms.OK || 0);
                setVal("qs-metric-review", ms.REVIEW || 0);
                setVal("qs-metric-reject", ms.REJECT || 0);
                setVal("qs-metric-truncated", ms.TRUNCATED || 0);
            } else {
                _metricBox.style.display = "none";
            }
        }

        setVal("qs-print-ready-pct", printReadyPct + "%");
        const bar = document.getElementById("qs-print-ready-bar");
        if (bar) bar.style.width = printReadyPct + "%";
        const ring = document.getElementById("qs-avg-ring");
        if (ring) {
            const ringPct = Math.round((avg / 10) * 100);
            const color =
                avg >= 8.5
                    ? "var(--emerald)"
                    : avg >= 6.5
                      ? "var(--accent-2)"
                      : avg >= 4
                        ? "var(--amber)"
                        : "var(--rose)";
            ring.style.setProperty("--ring-pct", ringPct + "%");
            ring.style.background = `conic-gradient(${color} 0% ${ringPct}%, var(--bg-3) 0%)`;
            ring.setAttribute("data-val", avg.toFixed(1));
        }

        const byFile = {};
        for (const [stem, score] of Object.entries(scores)) {
            const fn = stem.split("_blok_")[0] || stem;
            if (!byFile[fn]) byFile[fn] = { blocks: [], total: 0, count: 0 };
            byFile[fn].blocks.push({ stem, score });
            byFile[fn].total += score;
            byFile[fn].count++;
        }
        const filesHtml = Object.entries(byFile)
            .map(([fn, info]) => {
                const fileAvg = info.total / info.count;
                const gi2 = _getQualityGrade(fileAvg);
                const blocksHtml = info.blocks
                    .map(b => {
                        const cls =
                            b.score >= 8.5
                                ? "excellent"
                                : b.score >= 6.5
                                  ? "good"
                                  : b.score >= 4
                                    ? "poor"
                                    : "critical";
                        const blokNum = b.stem.split("_blok_")[1] || "?";
                        return `<span class="qs-block-pill ${cls}" data-stem="${b.stem}" title="${b.stem}: ${b.score}/10 — klikni za reviziju">B${parseInt(blokNum) || blokNum} ${b.score.toFixed(1)}</span>`;
                    })
                    .join("");
                return `<div class="qs-file-item">
                    <div class="qs-file-header">
                        <span class="qs-file-name">${fn}</span>
                        <span class="qs-file-avg" style="color:var(--${gi2.cls === "excellent" ? "emerald" : gi2.cls === "good" ? "accent-2" : gi2.cls === "poor" ? "amber" : "rose"})">${fileAvg.toFixed(1)}/10</span>
                        <span style="font-size:0.7rem;color:var(--tx-3)">${info.count} blk</span>
                        <span style="color:var(--tx-3)">▾</span>
                    </div>
                    <div class="qs-blocks-grid hidden">${blocksHtml}</div>
                </div>`;
            })
            .join("");
        const fc = document.getElementById("qs-files-container");
        if (fc && typeof window.renderiraj_heatmap === "function") {
            window.renderiraj_heatmap(fc, byFile, scores);
        }

        loadingEl?.classList.add("hidden");
        contentEl?.classList.remove("hidden");

        const qualBadge = document.getElementById("quality-badge");
        if (qualBadge) {
            if (poor + critical > 0) {
                qualBadge.textContent = poor + critical;
                qualBadge.classList.remove("hidden");
            } else qualBadge.classList.add("hidden");
        }

        // Dodaj event listenere za qs-block-pill
        document.querySelectorAll(".qs-block-pill[data-stem]").forEach(pill => {
            pill.onclick = (e) => {
                e.preventDefault(); e.stopPropagation();
                const stem = pill.dataset.stem;
                if (_markedForReview.has(stem)) {
                    _markedForReview.delete(stem); pill.style.outline = "";
                } else {
                    _markedForReview.add(stem); pill.style.outline = "2px solid var(--amber)";
                }
                _updateRefixBar();
            };
            pill.ondblclick = (e) => {
                e.preventDefault(); e.stopPropagation();
                if (typeof otvoriReviziju === "function") otvoriReviziju(pill.dataset.stem);
            };
        });

        // Takođe dodaj toggle za file headers
        document.querySelectorAll(".qs-file-header").forEach(header => {
            header.addEventListener("click", function () {
                const grid =
                    this.parentElement.querySelector(".qs-blocks-grid");
                grid?.classList.toggle("hidden");
            });
        });

        // Osvježi live quality badge u headeru
        updateLiveQuality();
    } catch (e) {
        if (loadingEl) loadingEl.textContent = "Greška: " + e.message;
    }
}

const _markedForReview = new Set();

function _updateRefixBar() {
    const bar = document.getElementById("qs-refix-bar");
    const info = document.getElementById("qs-refix-info");
    const btn = document.getElementById("btn-send-marked");
    const n = _markedForReview.size;
    if (n > 0) {
        if (bar) bar.style.display = "flex";
        if (info)
            info.textContent =
                n + " blok" + (n === 1 ? "" : "a") + " oznaceno za relekturu";
        if (btn) btn.classList.remove("hidden");
    } else {
        if (bar) bar.style.display = "none";
        if (btn) btn.classList.add("hidden");
    }
    const qualBadge = document.getElementById("quality-badge");
    if (qualBadge) {
        if (n > 0) {
            qualBadge.textContent = n;
            qualBadge.classList.remove("hidden");
        } else {
            qualBadge.classList.add("hidden");
        }
    }
}

async function selectBadBlocks(tip) {
    const pills = document.querySelectorAll(".qh-cell[data-stem]");

    // human_review: fetch lista iz API-ja
    let humanReviewStems = null;
    if (tip === "human_review") {
        try {
            const r = await fetch("/api/review/list");
            const data = await r.json();
            const items = Array.isArray(data) ? data : [];
            humanReviewStems = new Set(
                items.map(it => (it.stem || (it.file || "").replace(/\.chk$/, ""))).filter(Boolean)
            );
        } catch (_) {
            humanReviewStems = new Set();
        }
    }

    let selectedCount = 0;
    pills.forEach(function (pill) {
        const score = parseFloat(pill.dataset.score || "10");
        const stem = pill.dataset.stem;
        let treba = false;

        if (tip === "all")            treba = true;
        else if (tip === "excellent") treba = score >= 8.5;
        else if (tip === "good")      treba = score >= 6.5 && score < 8.5;
        else if (tip === "poor")      treba = score >= 4.0 && score < 6.5;
        else if (tip === "critical")  treba = score < 4.0;
        else if (tip === "human_review") treba = humanReviewStems && humanReviewStems.has(stem);

        if (treba) {
            _markedForReview.add(stem);
            pill.style.outline = "2px solid var(--amber)";
            pill.style.transform = "scale(1.2)";
            selectedCount++;
        }
    });

    // Legacy: osvježi vizuelni state na 4 summary boxa
    const poorBox = document.getElementById("qs-box-poor");
    const critBox = document.getElementById("qs-box-critical");
    if (poorBox) poorBox.classList.toggle("qs-selected", tip === "poor" || tip === "all");
    if (critBox) critBox.classList.toggle("qs-selected", tip === "critical" || tip === "all");

    // Otvori sve grupe da vidiš šta je selektovano
    document.querySelectorAll(".qs-blocks-grid.hidden").forEach(function (g) {
        g.classList.remove("hidden");
    });

    // Highlight aktivno dugme u selection baru
    document.querySelectorAll("#qs-select-bar [data-select]").forEach(btn => {
        btn.classList.toggle("active", btn.dataset.select === tip);
    });

    _updateRefixBar();
    if (tip === "human_review" && selectedCount === 0) {
        showToast("Nema blokova u human_review.json", "info");
    } else if (selectedCount > 0) {
        showToast(`Selektovano ${selectedCount} blokova (${tip})`, "success");
    }
}

function clearMarkedBlocks() {
    _markedForReview.clear();
    document
        .querySelectorAll(".qh-cell[data-stem]")
        .forEach(function (el) {
            el.style.outline = "";
            el.style.transform = "";
        });
    const poorBox = document.getElementById("qs-box-poor");
    const critBox = document.getElementById("qs-box-critical");
    if (poorBox) poorBox.classList.remove("qs-selected");
    if (critBox) critBox.classList.remove("qs-selected");
    // Očisti active state u selection baru
    document.querySelectorAll("#qs-select-bar [data-select]").forEach(b => b.classList.remove("active"));
    _updateRefixBar();
}

async function sendMarkedForRefix() {
    if (_markedForReview.size === 0) {
        showToast("Nisi označio nijedan blok.", "warning");
        return;
    }
    const book = STATE.book;
    const model =
        STATE.model ||
        document.getElementById("model-select")?.value ||
        "V10_TURBO";
    const stems = Array.from(_markedForReview);
    if (!book) {
        showToast("Nema aktivne knjige.", "warning");
        return;
    }
    const btn = document.getElementById("btn-send-marked");
    await withLoading(btn, async () => {
        try {
            const r1 = await fetch("/api/review/mark", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ book, stems })
            });
            const d1 = await r1.json();
            if (d1.error) throw new Error(d1.error);
            const r2 = await fetch("/api/start", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ book, model, tool: "REFIX" })
            });
            const d2 = await r2.json();
            if (d2.error) throw new Error(d2.error);
            showToast(
                `🔧 Re-lektura pokrenuta za ${stems.length} blokova!`,
                "success"
            );
            _markedForReview.clear();
            document
                .querySelectorAll(".qs-block-pill[data-stem]")
                .forEach(el => (el.style.outline = ""));
            document.getElementById("qs-box-poor")?.classList.remove("qs-selected");
            document
                .getElementById("qs-box-critical")
                ?.classList.remove("qs-selected");
            _updateRefixBar();
            showDashboard();
        } catch (e) {
            showToast("Greška: " + e.message, "error");
        }
    });
}

// ═══════════════════════════════════════════════════════════
// refreshQualityBlock — FIX 1.3 + 1.4
// Briše ili ažurira pill u Score tabu nakon akcije u Review tabu.
// ═══════════════════════════════════════════════════════════
function refreshQualityBlock(stem, action) {
    // FIX FAZA2 refreshQualityBlock — potpuni DOM sync
    const pill = document.querySelector(
        `.qs-block-pill[data-stem="${CSS.escape(stem)}"]`
    );

    if (action === "deleted") {
        if (pill) {
            const fileItem = pill.closest(".qs-file-item");
            pill.remove();
            if (fileItem) {
                const remaining = fileItem.querySelectorAll(".qs-block-pill");
                if (remaining.length === 0) {
                    fileItem.remove();
                } else {
                    _recalcFileAvg(fileItem);
                }
            }
        }
    } else if (action === "fixed") {
        if (pill) {
            const blokNum = stem.split("_blok_")[1] || "?";
            pill.className = "qs-block-pill excellent";
            pill.style.outline = "2px solid var(--emerald)";
            pill.title = `${stem}: 10.0/10 — ručno sačuvano`;
            pill.innerHTML = `B${parseInt(blokNum) || blokNum} 10.0`;
            const fileItem = pill.closest(".qs-file-item");
            if (fileItem) _recalcFileAvg(fileItem);
        }
    }

    // Ažuriraj quality-badge na tabu
    const badPills = document.querySelectorAll(
        ".qs-block-pill.poor, .qs-block-pill.critical"
    );
    const badge = document.getElementById("quality-badge");
    if (badge) {
        if (badPills.length > 0) {
            badge.textContent = badPills.length;
            badge.classList.remove("hidden");
        } else {
            badge.classList.add("hidden");
        }
    }

    // Osvježi live quality indikator u headeru
    updateLiveQuality();
}

function _recalcFileAvg(fileItem) {
    // Preračunaj prosječnu ocjenu fajla iz trenutnih pill-ova
    const pills = fileItem.querySelectorAll(".qs-block-pill");
    if (!pills.length) return;
    let total = 0,
        count = 0;
    pills.forEach(p => {
        // Izvuci broj iz teksta "B3 7.0"
        const m = p.textContent.match(/([\d.]+)\s*$/);
        if (m) {
            total += parseFloat(m[1]);
            count++;
        }
    });
    if (!count) return;
    const avg = (total / count).toFixed(1);
    const avgEl = fileItem.querySelector(".qs-file-avg");
    if (avgEl) {
        avgEl.textContent = avg + "/10";
        const color =
            avg >= 8.5
                ? "var(--emerald)"
                : avg >= 6.5
                  ? "var(--accent-2)"
                  : avg >= 4.0
                    ? "var(--amber)"
                    : "var(--rose)";
        avgEl.style.color = color;
    }
}

// ═══════════════ EPUB PREGLED ═══════════════════
// [LIVE EPUB] Učitava djelimični EPUB tokom obrade
async function loadEpubPreview() {
    const wrap = document.getElementById("epub-reader-wrap");
    const noContent = document.getElementById("epub-no-content");
    const content = document.getElementById("epub-content");

    if (noContent) {
        noContent.innerHTML =
            '<div style="color:var(--tx-3);text-align:center;padding:32px;font-size:0.8rem">⏳ Učitavam pregled...</div>';
        noContent.classList.remove("hidden");
    }
    if (wrap) wrap.classList.add("hidden");

    try {
        const r = await fetch("/api/epub_preview");
        // Uvijek čitamo kao tekst — nema JSON parsiranja
        const text = await r.text();

        if (!text || text.trim().length === 0) {
            if (noContent)
                noContent.innerHTML = `<div style="color:var(--tx-3);text-align:center;padding:32px">
                    <div style="font-size:1.8rem;margin-bottom:8px">📭</div>
                    <div style="font-size:0.82rem">Nema obrađenog teksta za prikaz.</div>
                    <button onclick="loadEpubPreview()" class="btn btn-sm" style="margin-top:12px">↻ Pokušaj ponovo</button>
                 </div>`;
            return;
        }

        // Prikaži čist tekst — svaki paragraf u <p> tagu
        if (content) {
            // _L52_: crtaj zadnjih 150 odlomaka; ostalo na zahtjev (gumb)
            const _sviOdl = text.split(/\n\n+/).filter(p => p.trim().length > 0);
            const _MAX52 = 150;
            const _crtaj52 = lista =>
                lista
                    .map(
                        p =>
                            `<p style="margin:0 0 0.9em 0;line-height:1.7">${p.trim().replace(/\n/g, "<br>")}</p>`
                    )
                    .join("");
            if (_sviOdl.length > _MAX52) {
                content.innerHTML =
                    `<div class="epub-trunc-note"><button type="button" class="btn btn-sm" id="btn-epub-show-all">Prikazano zadnjih ${_MAX52} od ${_sviOdl.length} odlomaka — prikaži sve</button></div>` +
                    _crtaj52(_sviOdl.slice(-_MAX52));
                document.getElementById("btn-epub-show-all")?.addEventListener("click", () => {
                    content.innerHTML = _crtaj52(_sviOdl);
                });
            } else {
                content.innerHTML = _crtaj52(_sviOdl);
            }
        }

        if (wrap) wrap.classList.remove("hidden");
        if (noContent) noContent.classList.add("hidden");

        // Ažuriraj label
        const label = document.getElementById("epub-chapter-label");
        if (label) label.textContent = "Pregled obrađenog teksta";
    } catch (e) {
        if (noContent)
            noContent.innerHTML = `<div style="color:var(--rose);text-align:center;padding:32px">
                <div style="font-size:0.82rem">Greška: ${e.message}</div>
                <button onclick="loadEpubPreview()" class="btn btn-sm" style="margin-top:12px">↻ Pokušaj ponovo</button>
             </div>`;
        if (wrap) wrap.classList.add("hidden");
        if (noContent) noContent.classList.remove("hidden");
    }
}

function showEpubChapter(idx) {
    const ch = STATE.epubChapters[idx];
    if (!ch) return;
    const content = document.getElementById("epub-content");
    const label = document.getElementById("epub-chapter-label");

    let chapterHtml = ch.html || "<p>" + (ch.text || "—") + "</p>";

    if (ch.partial) {
        chapterHtml =
            '<div class="epub-chapter-partial">' + chapterHtml + "</div>";
        if (label)
            label.textContent =
                "⚡ " +
                (idx + 1) +
                "/" +
                STATE.epubChapters.length +
                ": " +
                (ch.title || "") +
                " (u obradi...)";
    } else {
        if (label)
            label.textContent =
                "Poglavlje " +
                (idx + 1) +
                "/" +
                STATE.epubChapters.length +
                ": " +
                (ch.title || "");
    }

    if (content) content.innerHTML = chapterHtml;
}

function prevEpubChapter() {
    if (STATE.epubChapterIdx > 0) {
        STATE.epubChapterIdx--;
        showEpubChapter(STATE.epubChapterIdx);
    }
}
function nextEpubChapter() {
    if (STATE.epubChapterIdx < STATE.epubChapters.length - 1) {
        STATE.epubChapterIdx++;
        showEpubChapter(STATE.epubChapterIdx);
    }
}

// ═══════════════ DOWNLOAD MODAL ═════════════════════
function closeDownloadModal() {
    const m = document.getElementById("download-modal");
    if (m) m.classList.remove("open");
}

async function confirmDownloadLive() {
    const btn = document.getElementById("btn-confirm-download-live");
    closeDownloadModal();
    await withLoading(btn, async () => {
        try {
            const r = await fetch("/api/download_live");
            if (!r.ok) { showToast("Live download nije dostupan.", "warning"); return; }
            const blob = await r.blob();
            const url = URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.href = url;
            a.download = "live_preview.epub";
            a.click();
            URL.revokeObjectURL(url);
        } catch (e) {
            showToast("Greška: " + e.message, "error");
        }
    });
}

// ═══════════════ INIT ═══════════════════════════
document.addEventListener("DOMContentLoaded", async function () {
    await loadModels();
    renderHistory();
    restoreAppState();

    let showedDashboard = false;
    try {
        const r = await fetch("/api/status");
        const d = await r.json();
        updateStatus(d);
        const st = (d.status || "IDLE").toUpperCase();
        if (
            st.includes("TOKU") ||
            st.includes("POKRETANJE") ||
            st.includes("FIX")
        ) {
            showDashboard();
            STATE.processing = true;
            if (!STATE.startTime)
                STATE.startTime = Date.now() - ((d.pct || 0) / 100) * 60000;
            showedDashboard = true;
        }
        if (!showedDashboard) {
            const sess = loadSession();
            if (sess && sess.book) {
                if (st !== "IDLE" && st !== "ZAUSTAVLJENO") {
                    STATE.book = sess.book;
                    STATE.model = sess.model || STATE.model;
                    showDashboard();
                    showedDashboard = true;
                    showToast(`Sesija obnovljena: ${sess.book}`, "info");
                } else {
                    clearSession();
                }
            }
        }
    } catch (_) {}

    startDashboardPolling();
    setInterval(pollFleet, 20000);

    // Audit scroll
    const log = document.getElementById("audit-log");
    if (log) {
        log.addEventListener("scroll", () => {
            _auditAutoScroll =
                log.scrollHeight - log.scrollTop - log.clientHeight < 40;
            const ind = document.getElementById("audit-scroll-indicator");
            if (ind) ind.style.display = _auditAutoScroll ? "none" : "flex";
        });
    }
    // Dugme "Na kraj"
    const btnResume = document.getElementById("btn-audit-resume");
    if (btnResume) {
        btnResume.addEventListener("click", auditResumeScroll);
    }

    // ══════ EVENT LISTENERI ══════

    // Header / Setup dugmad
    document
        .getElementById("theme-btn")
        ?.addEventListener("click", toggleTheme);
    document
        .getElementById("btn-show-setup")
        ?.addEventListener("click", () => {
            showSetup();
            setWizardStep(1);
        });
    document
        .getElementById("btn-show-setup-dashboard")
        ?.addEventListener("click", () => {
            showSetup();
            setWizardStep(1);
        });

    // Wizard dugmad
    document
        .getElementById("btn-wizard-next")
        ?.addEventListener("click", wizardNext);
    document
        .getElementById("btn-wizard-back")
        ?.addEventListener("click", wizardBack);
    document
        .getElementById("btn-start")
        ?.addEventListener("click", startProcessing);

    // Kontrolna dugmad (dashboard)
    document
        .getElementById("btn-pause")
        ?.addEventListener("click", () => sendControl("pause"));
    document
        .getElementById("btn-resume")
        ?.addEventListener("click", () => sendControl("resume"));
    document
        .getElementById("btn-reset")
        ?.addEventListener("click", () => sendControl("reset"));
    document
        .getElementById("btn-stop")
        ?.addEventListener("click", () => sendControl("stop"));

    // Download dugmad
    document
        .getElementById("btn-download-final")
        ?.addEventListener("click", () => {
            window.location.href = "/api/download";
        });

    // Download modal dugmad
    document
        .getElementById("btn-close-download-modal")
        ?.addEventListener("click", closeDownloadModal);
    document
        .getElementById("btn-confirm-download-live")
        ?.addEventListener("click", confirmDownloadLive);

    // Quality / dugmad
    document
        .getElementById("btn-refresh-quality")
        ?.addEventListener("click", loadQualityScores);
    document
        .getElementById("btn-send-marked")
        ?.addEventListener("click", sendMarkedForRefix);



    // TTS dugmad
    document
        .getElementById("btn-select-tts")
        ?.addEventListener("click", selectTTSMode);
    document
        .getElementById("btn-cancel-tts")
        ?.addEventListener("click", cancelTTSMode);

    // Upload zona klik
    document
        .getElementById("upload-zone")
        ?.addEventListener("click", triggerUpload);

    // Pregled tab — reload dugme
    document
        .getElementById("btn-reload-epub")
        ?.addEventListener("click", loadEpubPreview);

    // Tab buttons
    document.querySelectorAll(".tab-btn").forEach(btn => {
        btn.addEventListener("click", () => {
            switchTab(btn.dataset.tab);
        });
    });

    // Tier pills
    document.querySelectorAll(".tier-pill").forEach(pill => {
        pill.addEventListener("click", () => {
            filterTier(pill.dataset.tier);
        });
    });

    // Guide banner "Dalje" dugme
    document
        .querySelector(".guide-action")
        ?.addEventListener("click", wizardNext);

    // API ključevi — dodavanje i odabir provajdera
    document
        .getElementById("btn-add-key")
        ?.addEventListener("click", addKey);
    document
        .getElementById("key-provider-select")
        ?.addEventListener("change", loadKeys);
});

// ── FIX 2.3: Custom tooltip popover ──────────────────────────────────────────
(function initTooltip() {
    let tip = null;
    let hideTimer = null;

    function _getOrCreate() {
        if (!tip) {
            tip = document.createElement("div");
            tip.id = "bf-tooltip";
            tip.className = "bf-tooltip";
            document.body.appendChild(tip);
        }
        return tip;
    }

    function _showTip(el, text) {
        if (!text) return;
        clearTimeout(hideTimer);
        const t = _getOrCreate();
        t.textContent = text;
        t.style.display = "block";
        t.style.opacity = "0";

        const rect = el.getBoundingClientRect();
        const scrollY = window.scrollY || 0;
        const scrollX = window.scrollX || 0;

        // Pozicioniraj iznad elementa
        let top = rect.top + scrollY - t.offsetHeight - 8;
        let left = rect.left + scrollX + rect.width / 2 - t.offsetWidth / 2;

        // Korekcija za rub ekrana
        if (left < 8) left = 8;
        if (left + t.offsetWidth > window.innerWidth - 8)
            left = window.innerWidth - t.offsetWidth - 8;
        if (top < scrollY + 8) top = rect.bottom + scrollY + 8; // ispod ako nema mjesta

        t.style.top = top + "px";
        t.style.left = left + "px";
        t.style.opacity = "1";
    }

    function _hideTip() {
        hideTimer = setTimeout(() => {
            if (tip) {
                tip.style.opacity = "0";
                setTimeout(() => {
                    if (tip) tip.style.display = "none";
                }, 180);
            }
        }, 120);
    }

    // Delegirani event listener na document
    document.addEventListener("mouseover", e => {
        const el = e.target.closest("[data-tip]");
        if (el) _showTip(el, el.dataset.tip);
    });
    document.addEventListener("mouseout", e => {
        if (e.target.closest("[data-tip]")) _hideTip();
    });
    // Touch (mobilni)
    document.addEventListener(
        "touchstart",
        e => {
            const el = e.target.closest("[data-tip]");
            if (el) {
                e.preventDefault();
                _showTip(el, el.dataset.tip);
                setTimeout(_hideTip, 2800);
            }
        },
        { passive: false }
    );
})();

// ═══════════════ Neon naslov animacija ═══════════════
(function neonTitle() {
    const el = document.getElementById("brand-title");
    if (!el) return;
    const palette = [
        "#6366f1",
        "#06b6d4",
        "#10b981",
        "#f59e0b",
        "#f43f5e",
        "#a78bfa"
    ];
    let idx = 0;
    function flash() {
        const c = palette[idx++ % palette.length];
        el.style.textShadow = `0 0 8px ${c}60, 0 0 24px ${c}40`;
        setTimeout(
            () => {
                el.style.textShadow = "";
            },
            180 + Math.random() * 220
        );
        setTimeout(flash, 600 + Math.random() * 1200);
    }
    setTimeout(flash, 800);
})();

// ═══════════════════════════════════════════════════════════════════
// HIGHLIGHT EDITOR za Review tab — v3.0
// Backdrop + textarea overlay: textarea ostaje editable,
// backdrop prikazuje HTML highlight spanove u realnom vremenu.
// ═══════════════════════════════════════════════════════════════════

(function initHighlightEditor() {
    // ── Interne reference ──────────────────────────────────────────
    let _ta = null; // textarea#review-text
    let _backdrop = null; // div#hl-highlights
    let _statsBar = null; // div#hl-stats-bar
    let _rafPending = false;

    // ── Inicijalizacija (poziva se kad se učita tab ili blok) ──────
    function _init() {
        _ta = document.getElementById("review-text");
        _backdrop = document.getElementById("hl-highlights");
        _statsBar = document.getElementById("hl-stats-bar");
        if (!_ta || !_backdrop) return false;

        // H1c FIX: Sync scroll — textarea scroll povlači backdrop scroll
        _ta.addEventListener("scroll", _syncScroll, { passive: true });
        // Live update na svaki input
        _ta.addEventListener("input", _scheduleUpdate, { passive: true });

        // Osiguraj identičan font/padding između textarea i highlights diva
        // (mora biti identično da se span-ovi podudaraju s riječima)
        _syncFont();

        // Prati promjene dimenzija
        if (window.ResizeObserver) {
            new ResizeObserver(_syncFont).observe(_ta);
        }

        return true;
    }

    function _syncFont() {
        if (!_ta || !_backdrop) return;
        const cs = window.getComputedStyle(_ta);
        const props = [
            "fontFamily",
            "fontSize",
            "fontWeight",
            "lineHeight",
            "letterSpacing",
            "wordSpacing",
            "paddingTop",
            "paddingRight",
            "paddingBottom",
            "paddingLeft",
            "borderTopWidth",
            "borderRightWidth",
            "borderBottomWidth",
            "borderLeftWidth",
            "boxSizing",
            "tabSize"
        ];
        props.forEach(prop => {
            _backdrop.style[prop] = cs[prop];
        });
        // Visina backdrop = visina textarea sadržaja
        _backdrop.parentElement.style.height = _ta.offsetHeight + "px";
    }

    function _syncScroll() {
        // H1 FIX: pomjeri highlights div s translateY umjesto scroll
        // Backdrop je position:absolute i ne scrolluje sam — moramo ručno
        // pomaknuti highlights div za isti iznos kao što textarea scrolluje
        if (_backdrop) {
            _backdrop.scrollTop = _ta.scrollTop;
        }
    }

    function _scheduleUpdate() {
        if (_rafPending) return;
        _rafPending = true;
        requestAnimationFrame(() => {
            _rafPending = false;
            _update();
        });
    }

    // ── Ručno pokretanje highlight-a s tekstom ────────────────────
    function _applyText(text) {
        if (!_ta) _init();
        if (!_ta) return;
        _ta.value = text;
        _update();
    }

    // ── Glavni update: scan → render → stats ─────────────────────
    function _update() {
        if (!_ta || !_backdrop) return;
        const rawText = _ta.value;
        if (!rawText.trim()) {
            _backdrop.innerHTML = "";
            if (_statsBar) _statsBar.style.display = "none";
            return;
        }

        // Koristi postojeći _heuristicScan iz main.js
        const highlights =
            typeof _heuristicScan === "function" ? _heuristicScan(rawText) : [];

        // Render backdrop HTML
        _backdrop.innerHTML = _buildBackdropHTML(rawText, highlights);

        // Render stats bar
        _renderStatsBar(highlights, rawText);
    }

    // ── Gradi backdrop HTML s highlight span-ovima ─────────────────
    function _buildBackdropHTML(text, highlights) {
        if (!highlights.length) {
            // Nema grešaka — samo escapeuj tekst (mora biti isti layout)
            return _escHl(text);
        }

        const CLASS_MAP = {
            en_word: "hl-en",
            anglicizam: "hl-kalk",
            gramatika: "hl-gram",
            word_order: "hl-gram"
        };

        let html = "",
            cursor = 0;
        for (const h of highlights) {
            if (h.start > cursor) {
                html += _escHl(text.slice(cursor, h.start));
            }
            const cls = CLASS_MAP[h.type] || "hl-en";
            const tip = _escAttr(h.reason || "");
            html += `<span class="${cls}" title="${tip}">${_escHl(text.slice(h.start, h.end))}</span>`;
            cursor = h.end;
        }
        if (cursor < text.length) html += _escHl(text.slice(cursor));
        return html;
    }

    // ── Stats bar ─────────────────────────────────────────────────
    function _renderStatsBar(highlights, text) {
        if (!_statsBar) return;
        if (!highlights.length) {
            _statsBar.innerHTML = `<span class="hl-stats-clean">✓ Nema grešaka</span>`;
            _statsBar.style.display = "flex";
            return;
        }

        const enCount = highlights.filter(h => h.type === "en_word").length;
        const kalkCount = highlights.filter(
            h => h.type === "anglicizam"
        ).length;
        const gramCount = highlights.filter(
            h => h.type === "gramatika" || h.type === "word_order"
        ).length;
        const total = highlights.length;

        let chips = "";
        if (enCount)
            chips += `<span class="hl-stat-chip en">🇬🇧 ${enCount} EN</span>`;
        if (kalkCount)
            chips += `<span class="hl-stat-chip kalk">⚠ ${kalkCount} kalk</span>`;
        if (gramCount)
            chips += `<span class="hl-stat-chip gram">~ ${gramCount} gram.</span>`;

        _statsBar.innerHTML =
            chips +
            `<span style="margin-left:auto;color:var(--tx-3)">${total} ukupno · hover za detalj</span>`;
        _statsBar.style.display = "flex";
    }

    // ── Escape helpers ────────────────────────────────────────────
    function _escHl(s) {
        // Moramo sačuvati razmake i newlineove za identičan layout
        return s
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/\n/g, "<br>")
            .replace(/ /g, "&nbsp;");
    }
    function _escAttr(s) {
        return s.replace(/"/g, "&quot;").replace(/'/g, "&#39;");
    }

    // ── Javno API ─────────────────────────────────────────────────
    window._hlEditor = {
        init: _init,
        applyText: _applyText,
        update: _update,
        clear: function () {
            if (_ta) _ta.value = "";
            if (_backdrop) _backdrop.innerHTML = "";
            if (_statsBar) _statsBar.style.display = "none";
        }
    };

    // Auto-init kad DOM bude spreman
    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", _init);
    } else {
        _init();
    }
})();

// ═══════════════════════════════════════════════════════════════════
// REVIEW TAB — inline editor s highlight podrškom + multiselect
// ═══════════════════════════════════════════════════════════════════

const _reviewMultiSelected = new Set();

function _updateReviewMultiBar() {
    const n = _reviewMultiSelected.size;
    const el1 = document.getElementById("review-multi-count");
    const el2 = document.getElementById("review-multi-count2");
    if (el1) el1.textContent = n + " označeno";
    if (el2) el2.textContent = n;
}

function _clearTabEditor() {
    if (window._hlEditor) window._hlEditor.clear();
    const fn = document.getElementById("review-filename");
    if (fn) fn.textContent = "—";
    const emptyBanner = document.getElementById("review-empty-banner");
    if (emptyBanner) emptyBanner.style.display = "none";
    const legend = document.getElementById("review-legend");
    if (legend) legend.style.display = "none";
    const preview = document.getElementById("review-preview-panel");
    if (preview) preview.style.display = "none";
    const hint = document.getElementById("review-hint-count");
    if (hint) hint.textContent = "";
}


function applyHighlights(container, patterns) {
    // D FIX: inline underline span umjesto backdrop div
    // container = DOM element s tekstom (contenteditable ili div)
    if (!container) return;

    // Reset — ukloni stare highlight span-ove
    container.querySelectorAll(".hl-match").forEach(el => {
        el.replaceWith(document.createTextNode(el.textContent));
    });
    container.normalize();

    if (!patterns || patterns.length === 0) return;

    // Iteriraj text nodove i wrap matches u <span class="hl-match hl-COLOR">
    function walkAndHighlight(node) {
        if (node.nodeType === Node.TEXT_NODE) {
            let text = node.textContent;
            let result = null;
            let matchIdx = -1;
            let matchLen = 0;
            let matchClass = "hl-amber";

            for (const pat of patterns) {
                const rx =
                    pat.regex instanceof RegExp
                        ? pat.regex
                        : new RegExp(pat.pattern || pat, "gi");
                const m = rx.exec(text);
                if (m && (matchIdx === -1 || m.index < matchIdx)) {
                    matchIdx = m.index;
                    matchLen = m[0].length;
                    matchClass = pat.color || pat.cls || "hl-amber";
                    result = m;
                }
            }

            if (result === null || matchIdx === -1) return;

            const before = document.createTextNode(text.slice(0, matchIdx));
            const span = document.createElement("span");
            span.className = `hl-match ${matchClass}`;
            span.textContent = text.slice(matchIdx, matchIdx + matchLen);
            const after = document.createTextNode(
                text.slice(matchIdx + matchLen)
            );

            const parent = node.parentNode;
            parent.replaceChild(after, node);
            parent.insertBefore(span, after);
            parent.insertBefore(before, span);

            // Nastavi od "after" node-a
            walkAndHighlight(after);
        } else if (
            node.nodeType === Node.ELEMENT_NODE &&
            !node.classList.contains("hl-match")
        ) {
            Array.from(node.childNodes).forEach(walkAndHighlight);
        }
    }

    walkAndHighlight(container);
}




// ═══════════════════════════════════════════════════════════
// TTS FILTER TAB — identična logika kao NR, ali poziva
// /api/tts/* endpoint (ili isti /api/names/* ako backend isti)
// ═══════════════════════════════════════════════════════════

async function _ttsCheckReplacementFile(book) {
    if (!book) return;
    const infoRow = document.getElementById("tts-replacement-info");
    const statusBadge = document.getElementById("tts-replacement-status");
    const btnPreview = document.getElementById("tts-btn-preview");
    const btnScan = document.getElementById("tts-btn-scan");
    const btnApply = document.getElementById("tts-btn-apply-file");
    if (!infoRow) return;
    try {
        // TTS koristi isti .replacement fajl kao NR — endpoint može biti isti ili /api/tts/status
        const r = await fetch(`/api/names/status?book=${encodeURIComponent(book)}`);
        const d = await r.json();
        infoRow.style.display = "";
        if (d.has_replacement) {
            if (statusBadge) {
                statusBadge.textContent = `✅ .replacement: ${d.pairs_count || 0} parova`;
                statusBadge.className = "nr-badge nr-badge-ok";
            }
            if (btnPreview) btnPreview.style.display = "";
            if (btnApply) { btnApply.disabled = false; btnApply.style.display = ""; }
        } else {
            if (statusBadge) {
                statusBadge.textContent = "ℹ Nema .replacement fajla — generiraj TTS filter";
                statusBadge.className = "nr-badge nr-badge-info";
            }
            if (btnPreview) btnPreview.style.display = "none";
            if (btnApply) { btnApply.disabled = true; btnApply.style.display = "none"; }
        }
        if (btnScan) btnScan.disabled = false;
    } catch (_) {
        if (btnScan) btnScan.disabled = false;
    }
}

async function _ttsRunScan() {
    const book = STATE.ttsBook;
    if (!book) { showToast("Odaberi knjigu!", "warning"); return; }

    const model = document.getElementById("model-select")?.value || STATE.model;
    if (!model) { showToast("Odaberi model na glavnom tabu!", "warning"); return; }

    const btnScan = document.getElementById("tts-btn-scan");
    const statusRow = document.getElementById("tts-status-row");
    const statusTxt = document.getElementById("tts-status-text");
    const resultsCard = document.getElementById("tts-results-card");
    const logCard = document.getElementById("tts-log-card");
    const auditLog = document.getElementById("tts-audit-log");

    if (btnScan) { btnScan.disabled = true; btnScan.querySelector(".btn-label").textContent = "Generira..."; }
    if (statusRow) statusRow.style.display = "";
    if (statusTxt) statusTxt.textContent = "Pokrećem TTS filter...";
    if (logCard) logCard.style.display = "";
    if (auditLog) auditLog.innerHTML = "";

    function ttsLog(msg, cls = "log-info") {
        if (!auditLog) return;
        const d = document.createElement("div");
        d.className = "log-entry " + cls;
        d.innerHTML = `<span class="log-time">${new Date().toLocaleTimeString("bs-BA",{hour:"2-digit",minute:"2-digit",second:"2-digit"})}</span><span class="log-msg">${msg}</span>`;
        auditLog.appendChild(d);
        auditLog.scrollTop = auditLog.scrollHeight;
    }

    try {
        ttsLog("🔊 Pokrenuto generiranje TTS filtera...", "log-system");
        // ISPRAVKA: /api/tts/scan i /api/names/scan nikad nisu postojali.
        // Prava logika (tts.py / start_from_master) vec se pokrece
        // preko /api/start sa mode:"TTS", isto kao glavna obrada —
        // pa se prati preko /api/status kao i glavni dashboard.
        const startResp = await fetch("/api/tts/start", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ book, model, mode: "TTS" })
        });
        const startData = await startResp.json();
        if (startData.error) throw new Error(startData.error);

        const finalStats = await new Promise((resolve, reject) => {
            const timer = setInterval(async () => {
                try {
                    const sr = await fetch("/api/tts/status");
                    const sd = await sr.json();
                    const st = (sd.status || "").toUpperCase();
                    if (statusTxt) statusTxt.textContent = sd.status || "...";
                    if (st.includes("ZAVRŠEN")) {
                        clearInterval(timer);
                        resolve(sd);
                    } else if (st.includes("GREŠKA")) {
                        clearInterval(timer);
                        reject(new Error(sd.status || "Nepoznata greška"));
                    }
                } catch (e) {
                    clearInterval(timer);
                    reject(e);
                }
            }, 2000);
        });

        if (resultsCard) resultsCard.style.display = "";
        const setTTS = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = val; };
        const zamjenaMatch = /\(([\d]+)\s*zamjena\)/.exec(finalStats.live_audit || "");
        setTTS("tts-stat-applied", zamjenaMatch ? zamjenaMatch[1] : "—");
        setTTS("tts-stat-entities", "—");
        setTTS("tts-stat-found", "—");

        if (statusRow) statusRow.style.display = "none";
        ttsLog(`✅ TTS filter generisan!`, "log-success");
        showToast("TTS Filter generisan!", "success");
        if (finalStats.output_file) {
            ttsLog(`📄 Fajl: ${finalStats.output_file.split("/").pop()}`, "log-info");
        }

    } catch (e) {
        ttsLog(`❌ Greška: ${e.message}`, "log-critical");
        showToast("TTS greška: " + e.message, "error");
        if (statusRow) statusRow.style.display = "none";
    } finally {
        if (btnScan) { btnScan.disabled = false; btnScan.querySelector(".btn-label").textContent = "Generiraj TTS filter"; }
    }
}

async function _ttsPreviewFile() {
    const book = STATE.ttsBook;
    if (!book) return;
    const previewCard = document.getElementById("tts-preview-card");
    const textarea = document.getElementById("tts-replacement-textarea");
    const countEl = document.getElementById("tts-pairs-count");
    if (!previewCard || !textarea) return;
    try {
        const r = await fetch(`/api/names/replacement?book=${encodeURIComponent(book)}`);
        const d = await r.json();
        if (d.error) throw new Error(d.error);
        textarea.value = d.content || "";
        const pairs = (d.content || "").split("\n").filter(l => l.includes("#->#") && !l.startsWith("#!")).length;
        if (countEl) countEl.textContent = pairs + " parova";
        previewCard.style.display = "";
    } catch (e) {
        showToast("Greška pri učitavanju: " + e.message, "error");
    }
}

async function _ttsApplyEdited() {
    const book = STATE.ttsBook;
    if (!book) return;
    const textarea = document.getElementById("tts-replacement-textarea");
    const content = textarea?.value || "";
    try {
        const r = await fetch("/api/names/replacement", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ book, content })
        });
        const d = await r.json();
        if (d.error) throw new Error(d.error);
        showToast("✅ TTS zamjene sačuvane!", "success");
        const previewCard = document.getElementById("tts-preview-card");
        if (previewCard) previewCard.style.display = "none";
        await _ttsCheckReplacementFile(book);
    } catch (e) {
        showToast("Greška pri snimanju: " + e.message, "error");
    }
}

function initTTSFilter() {
    const btnScan = document.getElementById("tts-btn-scan");
    if (btnScan && !btnScan.dataset.ttsBound) {
        btnScan.addEventListener("click", _ttsRunScan);
        btnScan.dataset.ttsBound = "1";
    }
    const btnPreview = document.getElementById("tts-btn-preview");
    if (btnPreview && !btnPreview.dataset.ttsBound) {
        btnPreview.addEventListener("click", _ttsPreviewFile);
        btnPreview.dataset.ttsBound = "1";
    }
    const btnApplyEdited = document.getElementById("tts-btn-apply-edited");
    if (btnApplyEdited && !btnApplyEdited.dataset.ttsBound) {
        btnApplyEdited.addEventListener("click", _ttsApplyEdited);
        btnApplyEdited.dataset.ttsBound = "1";
    }
    const btnClosePreview = document.getElementById("tts-btn-close-preview");
    if (btnClosePreview && !btnClosePreview.dataset.ttsBound) {
        btnClosePreview.addEventListener("click", () => {
            const card = document.getElementById("tts-preview-card");
            if (card) card.style.display = "none";
        });
        btnClosePreview.dataset.ttsBound = "1";
    }
    const btnApplyFile = document.getElementById("tts-btn-apply-file");
    if (btnApplyFile && !btnApplyFile.dataset.ttsBound) {
        btnApplyFile.addEventListener("click", async () => {
            const book = STATE.ttsBook;
            if (!book) return;
            try {
                const r = await fetch("/api/names/apply", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ book, mode: "tts" })
                });
                const d = await r.json();
                if (d.error) throw new Error(d.error);
                showToast(`✅ TTS: ${d.applied ?? 0} zamjena primijenjeno`, "success");
            } catch (e) {
                showToast("Greška: " + e.message, "error");
            }
        });
        btnApplyFile.dataset.ttsBound = "1";
    }
    const btnClearLog = document.getElementById("tts-btn-clear-log");
    if (btnClearLog && !btnClearLog.dataset.ttsBound) {
        btnClearLog.addEventListener("click", () => {
            const log = document.getElementById("tts-audit-log");
            if (log) log.innerHTML = "";
            const logCard = document.getElementById("tts-log-card");
            if (logCard) logCard.style.display = "none";
        });
        btnClearLog.dataset.ttsBound = "1";
    }
}

// ── Auto-init NR + TTS kad DOM bude spreman ────────────────
document.addEventListener("DOMContentLoaded", function() {
    initTTSFilter();
});




/* ═══════════════════════════════════════════════════════════
   EPUB STYLER UI — Skriptorij 02.06.2026
   ═══════════════════════════════════════════════════════════ */

const EpubStyler = (() => {
    let _busy    = false;
    let _selBook = '';

    // ── DOM refs ─────────────────────────────────────────────
    let $selectedBookEl, $selectedRow, $fileInput, $btnStyle,
        $statusRow, $statusDot, $statusText,
        $resultCard, $statChapters, $statDropcaps, $statToc,
        $btnDlEpub, $btnDlCss,
        $logCard, $auditLog, $btnClearLog,
        $optDropcaps, $optOrnaments, $optToc, $optAiToc;

    function _el(id) { return document.getElementById(id); }

    // ── Log ─────────────────────────────────────────────────
    function _log(msg, type = 'info') {
        if (!$logCard || !$auditLog) return;
        $logCard.style.display = 'block';
        const icons = {
            system: '🔷', success: '✅', error: '❌',
            warning: '⚠️', tech: '·', info: 'ℹ️',
        };
        const clsMap = {
            system: 'log-system', success: 'log-success', error: 'log-critical',
            warning: 'log-warning', tech: 'log-info', info: 'log-info',
        };
        const ts  = new Date().toLocaleTimeString('hr', { hour12: false });
        const div = document.createElement('div');
        div.className = `log-entry ${clsMap[type] || 'log-info'}`;
        div.innerHTML =
            `<span class="log-ts">${ts}</span>` +
            `<span class="log-label">${icons[type] || 'ℹ️'}</span>` +
            `<span class="log-msg">${String(msg).replace(/&/g,'&amp;').replace(/</g,'&lt;')}</span>`;
        $auditLog.appendChild(div);
        $auditLog.scrollTop = $auditLog.scrollHeight;
        while ($auditLog.childElementCount > 120)
            $auditLog.removeChild($auditLog.firstChild);
    }

    function _setBusy(busy) {
        _busy = busy;
        if ($btnStyle)   $btnStyle.disabled   = busy || !_selBook;
        if ($fileInput)  $fileInput.disabled  = busy;
        if ($statusDot)  $statusDot.className = busy ? 'dot dot-active' : 'dot dot-idle';
        if ($statusRow)  $statusRow.style.display = busy ? 'flex' : 'none';
    }

    // ── Postavi knjigu (poziva upload zone nakon uspjesnog uploada) ──
    function setBook(name) {
        _selBook = name || '';
        if ($selectedBookEl) $selectedBookEl.textContent = _selBook;
        if ($selectedRow) $selectedRow.style.display = _selBook ? 'flex' : 'none';
        if ($btnStyle) $btnStyle.disabled = !_selBook;
    }

    // ── Primijeni stil ───────────────────────────────────────
    async function _doStyle() {
        if (_busy || !_selBook) return;

        const options = {
            add_dropcaps:  $optDropcaps?.checked ?? true,
            add_ornaments: $optOrnaments?.checked ?? true,
            add_toc:       $optToc?.checked ?? true,
            ai_toc_titles: $optAiToc?.checked ?? true,
            bez_ai:        false,
        };

        _setBusy(true);
        if ($statusText) $statusText.textContent = 'AI stilizacija u toku...';
        if ($resultCard) $resultCard.style.display = 'none';
        if ($auditLog)   $auditLog.innerHTML = '';
        _log(`Pokretanje AI stilizacije: ${_selBook}`, 'system');

        // ── LIVE POLLING: prati /api/status svake 2s dok stilizacija traje ──
        let _stylePollTimer = setInterval(async () => {
            try {
                const sr = await fetch('/api/status');
                if (!sr.ok) return;
                const st = await sr.json();
                if (st.live_audit && $auditLog) {
                    // Renderuj live_audit direktno u st-audit-log
                    $auditLog.innerHTML = st.live_audit;
                    $auditLog.scrollTop = $auditLog.scrollHeight;
                }
                if (st.status && $statusText) {
                    $statusText.textContent = st.status;
                }
            } catch (_) {}
        }, 2000);

        try {
            const resp = await fetch('/api/style_epub', {
                method:  'POST',
                headers: { 'Content-Type': 'application/json' },
                body:    JSON.stringify({ file: _selBook, options }),
            });
            const data = await resp.json();

            // Audit poruke
            if (data.audit) data.audit.forEach(a => _log(a.msg, a.type || 'info'));

            if (data.ok) {
                _log('✅ Stilizacija završena!', 'success');
                if ($statusText) $statusText.textContent = 'Gotovo ✓';

                // Statistike
                if ($resultCard)   $resultCard.style.display   = 'block';
                if ($statChapters) $statChapters.textContent   = data.chapters ?? '—';
                if ($statDropcaps) $statDropcaps.textContent   = data.dropcaps_added ?? '—';
                if ($statToc)      $statToc.textContent        = data.toc_created ? 'Kreiran ✓' : 'Postojeći';

                // Download linkovi
                if (data.epub_path && $btnDlEpub) {
                    const epubName = data.epub_path.split('/').pop();
                    $btnDlEpub.href = `/api/download/${encodeURIComponent(epubName)}`;
                    $btnDlEpub.download = epubName;
                    $btnDlEpub.style.display = 'none';   // U01: bez preuzimanja
                    _log('📁 EPUB je spremljen: ' + data.epub_path, 'success');
                }
                if (data.moonreader_css && $btnDlCss) {
                    const cssName = data.moonreader_css.split('/').pop();
                    $btnDlCss.href = `/api/style_epub/preview_css?file=${encodeURIComponent(cssName)}`;
                    $btnDlCss.download = cssName;
                    $btnDlCss.style.display = 'inline-flex';
                }

            } else {
                if (data.g20 && data.poruka_korisniku) _log(`⛔ ${data.poruka_korisniku}`, 'error');
                _log(`Greška: ${data.error || 'Nepoznata greška'}`, 'error');
                if (data.traceback) _log(data.traceback.slice(-300), 'error');
            }
        } catch (e) {
            _log(`Mrežna greška: ${e.message}`, 'error');
        } finally {
            if (typeof _stylePollTimer !== 'undefined') clearInterval(_stylePollTimer);
            _setBusy(false);
        }
    }

    // ── Init ─────────────────────────────────────────────────
    function init() {
        $selectedBookEl = _el('st-selected-book');
        $selectedRow    = _el('st-selected-row');
        $fileInput      = _el('st-file-input');
        $btnStyle       = _el('st-btn-style');
        $statusRow     = _el('st-status-row');
        $statusDot     = _el('st-status-dot');
        $statusText    = _el('st-status-text');
        $resultCard    = _el('st-result-card');
        $statChapters  = _el('st-stat-chapters');
        $statDropcaps  = _el('st-stat-dropcaps');
        $statToc       = _el('st-stat-toc');
        $btnDlEpub     = _el('st-btn-download-epub');
        $btnDlCss      = _el('st-btn-download-css');
        $logCard       = _el('st-log-card');
        $auditLog      = _el('st-audit-log');
        $btnClearLog   = _el('st-btn-clear-log');
        $optDropcaps   = _el('st-opt-dropcaps');
        $optOrnaments  = _el('st-opt-ornaments');
        $optToc        = _el('st-opt-toc');
        $optAiToc      = _el('st-opt-ai-toc');

        if (!$btnStyle) return;

        $btnStyle.addEventListener('click', _doStyle);
        if ($btnClearLog) $btnClearLog.addEventListener('click', () => {
            if ($auditLog) $auditLog.innerHTML = '';
        });
    }

    function onTabChange(_tabId) {
        // Nema vise liste za osvjezavanje - knjiga dolazi iskljucivo
        // preko upload zone (setupPanelUploads -> EpubStyler.setBook).
    }

    if (document.readyState === 'loading')
        document.addEventListener('DOMContentLoaded', init);
    else
        init();

    return { init, onTabChange, setBook };
})();

// Hook u postojeći tab sistem
(function _hookStylerTab() {
    if (typeof window.switchTab === 'function') {
        const _orig = window.switchTab;
        window.switchTab = function(tabId, ...args) {
            _orig.call(this, tabId, ...args);
            EpubStyler.onTabChange(tabId);
        };
    }
    document.addEventListener('DOMContentLoaded', () => {
        document.querySelectorAll('[data-tab]').forEach(btn => {
            btn.addEventListener('click', () => EpubStyler.onTabChange(btn.dataset.tab));
        });
    });
})();


// ═══════════════════════ UPLOAD ZONE: Stil + TTS Filter paneli ═════════════
// Isti mehanizam kao glavni "upload-zone" (POST /api/upload_book).
// Ovo je JEDINI nacin odabira knjige u ovim panelima - nema liste
// postojecih fajlova, iskljucivo native file picker / drag&drop.
function setupPanelUploads() {
    function wire(zoneId, inputId, statusId, afterUpload) {
        const zone = document.getElementById(zoneId);
        const input = document.getElementById(inputId);
        const status = document.getElementById(statusId);
        if (!zone || !input) return;
        input.addEventListener("change", () => {
            if (input.files[0]) doUpload(input.files[0]);
        });

        // Klik na zonu otvara file picker
        zone.addEventListener("click", (e) => {
            if (e.target === input) return;
            input.click();
        });
        zone.addEventListener("dragover", e => {
            e.preventDefault();
            zone.classList.add("drag-over");
        });
        zone.addEventListener("dragleave", () => zone.classList.remove("drag-over"));
        zone.addEventListener("drop", e => {
            e.preventDefault();
            zone.classList.remove("drag-over");
            if (e.dataTransfer.files[0]) doUpload(e.dataTransfer.files[0]);
        });

        async function doUpload(file) {
            const ext = file.name.split(".").pop().toLowerCase();
            if (!["epub", "mobi"].includes(ext)) {
                showToast("Podržani formati: EPUB, MOBI", "error");
                return;
            }
            if (status) {
                status.textContent = `⏳ Učitavam: ${file.name}…`;
                status.style.color = "var(--tx-2)";
            }
            const fd = new FormData();
            fd.append("file", file);
            try {
                const r = await fetch("/api/upload_book", { method: "POST", body: fd });
                const d = await r.json();
                if (d.error) throw new Error(d.error);
                if (status) {
                    status.textContent = `✅ ${d.name || file.name}`;
                    status.style.color = "var(--emerald)";
                }
                showToast(`"${d.name || file.name}" uspješno učitana!`, "success");
                afterUpload(d.name || file.name);
            } catch (e) {
                if (status) {
                    status.textContent = `❌ ${e.message}`;
                    status.style.color = "var(--rose)";
                }
                showToast("Upload nije uspio: " + e.message, "error");
            }
        }
    }

    // Stil panel: knjiga dolazi iskljucivo iz upload callback-a.
    wire("st-upload-zone", "st-file-input", "st-upload-status", (name) => {
        EpubStyler.setBook(name);
    });

    // TTS Filter panel: isto - direktno iz upload callback-a, bez liste.
    wire("tts-upload-zone", "tts-file-input", "tts-upload-status", async (name) => {
        STATE.ttsBook = name;
        const el  = document.getElementById("tts-selected-book");
        const row = document.getElementById("tts-selected-row");
        if (el) el.textContent = name;
        if (row) row.style.display = "flex";
        await _ttsCheckReplacementFile(name);
    });
}
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', setupPanelUploads);
} else {
    setupPanelUploads();
}


// ═══════════════════════ MONITOR TAB ═══════════════════════
document.addEventListener("DOMContentLoaded", function() {
(function() {
    const $utc = document.getElementById("mon-utc");
    const $reset = document.getElementById("mon-reset");
    const $body = document.getElementById("mon-body");
    const $refresh = document.getElementById("mon-refresh");
    const $auto = document.getElementById("mon-auto");
    if (!$body) return;

    let intervalId = null;

    function fmt(s) {
        if (s == null) return "—";
        if (s < 60) return s.toFixed(0) + "s";
        if (s < 3600) return (s/60).toFixed(1) + "m";
        return (s/3600).toFixed(1) + "h";
    }

    function render(d) {
        if ($utc) $utc.textContent = d.utc || "--";
        if ($reset) $reset.textContent = fmt(d.reset_in_s);

        const provs = Object.entries(d.providers || {})
            .sort((a,b) => (b[1].n_available||0) - (a[1].n_available||0));

        let h = "";
        for (const [prov, p] of provs) {
            const ok = p.n_available||0, tot = p.n_total||0;
            const color = ok === tot ? "#3d3" : (ok > 0 ? "#fc3" : "#f33");
            const lim = (p.rpm ? `RPM ${p.rpm}` : "") + (p.rpd ? ` / RPD ${p.rpd}` : "");
            h += `<div class="card" style="padding:10px;margin-bottom:8px">`;
            h += `<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">`;
            h += `<span style="color:${color};font-weight:bold">${prov}</span>`;
            h += `<span style="color:var(--tx-3);font-size:.7rem">${p.model||""}</span>`;
            h += `<span style="font-size:.75rem">${ok}/${tot} <span style="color:var(--tx-3)">${lim}</span></span>`;
            h += `</div>`;
            // F17: sažetak po modelu (poziva danas, blokirano na koliko ključeva)
            const agg = {};
            for (const k of (p.keys||[])) {
                for (const mo of (k.modeli||[])) {
                    const a = agg[mo.model] || (agg[mo.model] = {n: 0, blok: 0, kljuceva: 0});
                    a.n += mo.n; a.kljuceva += 1;
                    if (mo.cd_left > 0) a.blok += 1;
                }
            }
            const aggH = Object.entries(agg).sort((x, y) => y[1].n - x[1].n).map(([mo, a]) =>
                `<div style="display:flex;justify-content:space-between"><span>${mo}</span><span>${a.n} poziva · ${a.blok > 0 ? "⛔ " : ""}${a.blok}/${a.kljuceva} ključeva blokirano</span></div>`
            ).join("");
            if (aggH) h += `<div style="font-size:.7rem;color:var(--tx-2);margin-bottom:6px">${aggH}</div>`;
            h += `<table style="width:100%;font-size:.72rem;font-family:monospace;border-collapse:collapse">`;
            h += `<tr style="color:var(--tx-3);text-align:left"><th></th><th>ključ</th><th>usr</th><th>ok/fail</th><th>zadnji</th><th>CD</th><th></th></tr>`;
            for (const k of (p.keys||[])) {
                const av = k.available ? "🟢" : "🔴";
                const rate = ((k.success_rate||0)*100).toFixed(0)+"%";
                const n = `${k.calls_ok||0}/${k.calls_failed||0}`;
                const ago = fmt(k.last_used_ago);
                const cd = k.cooldown_left > 0
                    ? `<span style="color:#f33">${fmt(k.cooldown_left)}</span>` : "";
                const rs = k.cooldown_reason ? ` title="${k.cooldown_reason}"` : "";
                h += `<tr>`;
                h += `<td>${av}</td>`;
                h += `<td style="color:var(--tx-2)">${k.key}</td>`;
                h += `<td style="text-align:right">${rate}</td>`;
                h += `<td style="text-align:right">${n}</td>`;
                h += `<td style="text-align:right;color:var(--tx-3)">${ago}</td>`;
                h += `<td style="text-align:right"${rs}>${cd}</td>`;
                h += `<td style="text-align:right"><button class="btn btn-sm" style="padding:1px 5px;font-size:.65rem" onclick="window._monReset('${prov}','${k.key.split("…")[0]}')">↻</button></td>`;
                h += `</tr>`;
                if ((k.modeli||[]).length) {  // F17: poziva danas po modelu + cooldown modela
                    const ms = k.modeli.map(mo => {
                        const blok = mo.cd_left > 0
                            ? ` <span style="color:#f33" title="${mo.cd_reason||""}">⛔${fmt(mo.cd_left)}</span>` : "";
                        return `<span style="margin-right:10px">${mo.model} <b>${mo.n}</b>${blok}</span>`;
                    }).join("");
                    h += `<tr><td></td><td colspan="6" style="color:var(--tx-3);font-size:.66rem;padding-bottom:5px">${ms}</td></tr>`;
                }
            }
            h += `</table></div>`;
        }
        $body.innerHTML = h || '<div style="color:var(--tx-3);padding:20px;text-align:center">Nema podataka</div>';
    }

    async function load() {
        console.log("[MONITOR] load() pozvan");
        try {
            const r = await fetch("/api/monitor/status");
            console.log("[MONITOR] fetch status:", r.status);
            if (!r.ok) throw new Error("HTTP " + r.status);
            const data = await r.json();
            console.log("[MONITOR] data:", Object.keys(data.providers || {}).length, "providera");
            render(data);
        } catch(e) {
            console.error("[MONITOR] greška:", e);
            $body.innerHTML = '<div style="color:#f33;padding:20px">Greška: '+e.message+'</div>';
        }
    }

    window._monReset = async (prov, prefix) => {
        if (!await showConfirm("Resetiraj cooldown", `Resetiraj cooldown za ${prov} ključ ${prefix}…?`, {icon: "🔄", yesLabel: "🔄 Resetiraj", danger: false})) return;
        try {
            await fetch("/api/monitor/reset_key", {
                method: "POST",
                headers: {"Content-Type": "application/json"},
                body: JSON.stringify({provider: prov, key_prefix: prefix})
            });
            load();
        } catch(e) { showToast(e.message, "error"); }
    };

    function tick() {
        if ($auto && $auto.checked) load();
    }

    // Auto-load kad se klikne Monitor tab button
    const $btnMon = document.getElementById("tab-btn-monitor");
    if ($btnMon) {
        $btnMon.addEventListener("click", () => {
            load();
            if (!intervalId) intervalId = setInterval(tick, 5000);
        });
    }
    // Prekini interval kad se prebaci na drugi tab
    document.querySelectorAll(".tab-btn").forEach(b => {
        if (b.id !== "tab-btn-monitor") {
            b.addEventListener("click", () => {
                if (intervalId) { clearInterval(intervalId); intervalId = null; }
            });
        }
    });

    if ($refresh) $refresh.addEventListener("click", load);
})();
});


async function auto_stiliziraj(bookName) {
    const $cb = document.getElementById("auto-stil");
    if (!$cb || !$cb.checked) return;
    console.log("[AUTO-STIL] Pokrećem stilizaciju za:", bookName);
    if (typeof _log === "function") _log("✨ Auto-stilizacija u toku...", "system");
    try {
        const r = await fetch("/api/style_epub", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({file: bookName, auto: true}),
        });
        const d = await r.json();
        if (d.ok && d.preskoceno) {
            console.log("[AUTO-STIL] preskočeno:", d.poruka);
        } else if (d.ok) {
            if (typeof _log === "function") _log("✨ Auto-stilizacija završena", "success");
        } else {
            if (typeof _log === "function") _log("⚠️ Auto-stilizacija: " + d.error, "warn");
        }
    } catch(e) {
        console.error("[AUTO-STIL]", e);
    }
}
window.auto_stiliziraj = auto_stiliziraj;

// ── FIX UI: Boxovi za selekciju ──
document.addEventListener("DOMContentLoaded", () => {
    // Legacy: boxovi ostaju klikabilni kao shortcut
    const boxPoor = document.getElementById("qs-box-poor");
    if (boxPoor) boxPoor.onclick = () => selectBadBlocks("poor");
    const boxCritical = document.getElementById("qs-box-critical");
    if (boxCritical) boxCritical.onclick = () => selectBadBlocks("critical");

    // Selection bar: klik obradjuje inline onclick -> window._qsSelect (bez drugog listenera, da se ne zove dvaput)
});
window.selectBadBlocks = selectBadBlocks;
window.clearMarkedBlocks = clearMarkedBlocks;
window.sendMarkedForRefix = sendMarkedForRefix;

// Inline onclick handler za selection bar (radi i ako event listener nije registrovan)
window._qsSelect = function(tip) {
    if (tip === "clear") {
        window.clearMarkedBlocks();
        document.querySelectorAll("#qs-select-bar [data-select]").forEach(b => b.classList.remove("active"));
    } else {
        window.selectBadBlocks(tip);
    }
};


// ═══════════════════════════════════════════════════════════
// ZEN MODE UI CLEANUP (2026-11-03) — čist dashboard
// ═══════════════════════════════════════════════════════════
document.addEventListener("DOMContentLoaded", () => {
    const dashboard = document.getElementById("dashboard-panel");
    if (!dashboard) return;

    // 1. Sakrij tehničke elemente (klasa .stats-grid, ne .stats-row)
    const toHide = [
        dashboard.querySelector(".stats-grid"),
        dashboard.querySelector(".card-pipeline"),  // semafor — Timeline preuzima
    ].filter(Boolean);

    toHide.forEach(el => {
        el.style.display = "none";
        el.dataset.zenHidden = "1";
    });

    // 2. Sakrij sirovi Audit log card
    const auditLog = document.getElementById("audit-log");
    const auditCard = auditLog ? auditLog.closest(".card") : null;
    if (auditCard && auditCard !== dashboard && dashboard.contains(auditCard)) { // _L53_: audit-log je u tabu Strucnjak, ne u dashboardu
        auditCard.style.display = "none";
        auditCard.dataset.zenHidden = "1";
    }

    // 3. (U2) Toggle 'Prikazi tehnicke detalje' uklonjen: podaci su duplo.
    //    Elementi ostaju skriveni (data-zen-hidden), JS koristi njihove ID-eve.

    // 4. Expert tab blago utišan (postoji, ne uklanja se)
    const expertTab = document.querySelector('[data-tab="tab-expert"]');
    if (expertTab) expertTab.style.opacity = "0.7";

    console.log("[ZEN MODE] Dashboard očišćen. Fokus: Human Timeline.");
});

// P2.15 alati: nakon klika na TTS/Stil skrolaj na panel s tabovima
(function () {
    document.querySelectorAll(".tool-nav .tab-btn").forEach(b => {
        b.addEventListener("click", () => {
            const c = document.querySelector(".card-tabs");
            if (c && c.scrollIntoView) {
                try { c.scrollIntoView({ block: "start", behavior: "smooth" }); } catch (_) {}
            }
        });
    });
})();
