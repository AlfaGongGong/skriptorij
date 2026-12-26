"use strict";
// Velike kartice umjesto sitnih kvadratica (zamjenjuje renderiraj_heatmap)
(function () {
    const css = document.createElement("style");
    css.textContent = ".bl-k{border:1px solid var(--bg-3);border-left:8px solid #f59e0b;border-radius:14px;padding:14px;margin:12px 0}"
        + ".bl-k.lose{border-left-color:#e11d48}.bl-k.ok{border-left-color:#10b981}"
        + ".bl-n{font-weight:700;font-size:15px;overflow-wrap:anywhere}.bl-r{font-size:16px;margin:8px 0}"
        + ".bl-i{font-size:14px;opacity:.75;margin-bottom:8px;overflow-wrap:anywhere}"
        + ".bl-g{display:flex;gap:10px}"
        + ".bl-b,.bl-k button.qh-cell{flex:1;width:auto;height:auto;min-height:52px;font-size:16px;font-weight:600;border-radius:12px;"
        + "border:1px solid #64748b;background:var(--bg-3);color:inherit;transform:none!important;outline-offset:2px}"
        + ".bl-k button.qh-cell[style*='outline: 2px']{background:#f59e0b;color:#000}"
        + ".bl-ed{position:fixed;inset:0;z-index:9999;overflow:auto;background:#0e1626;color:#eaf0fa;padding:16px 14px 40px}"
        + ".bl-ed textarea{width:100%;box-sizing:border-box;font-size:17px;line-height:1.5;margin:6px 0;padding:10px;border-radius:10px;background:#16203a;color:#eaf0fa}"
        + ".bl-en{white-space:pre-wrap;background:#16203a;border-radius:10px;padding:12px;font-size:16px}"
        + ".bl-ed .bl-b{display:block;width:100%;margin:10px 0;background:#16203a;color:#eaf0fa}";
    document.head.appendChild(css);
    let zadnje = null, sveUredne = false;

    const knjiga = () => (typeof STATE !== "undefined" && STATE.book) || window._currentBook || "";
    function el(tag, cls, tekst) {
        const e = document.createElement(tag);
        if (cls) e.className = cls;
        if (tekst !== undefined) e.textContent = tekst;
        return e;
    }
    function gumb(tekst, fn) {
        const b = el("button", "bl-b", tekst);
        b.type = "button";
        b.onclick = fn;
        return b;
    }
    async function api(url, tijelo) {
        const r = await fetch(url, tijelo ? {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(tijelo)} : undefined);
        const d = await r.json();
        if (!r.ok || !d.ok) throw new Error(d.greska || r.status);
        return d;
    }
    const naziv = s => s.replace(/\.x?html?_blok_/, " · blok ").replace("_blok_", " · blok ");

    async function uredi(stem) {
        const ed = el("div", "bl-ed");
        ed.appendChild(el("p", "", "Učitavam…"));
        document.body.appendChild(ed);
        const zatvori = gumb("✕ Zatvori", () => ed.remove());
        try {
            const d = await api("/api/blokovi/detalj?blok=" + encodeURIComponent(stem) + "&book=" + encodeURIComponent(knjiga()));
            ed.textContent = "";
            ed.append(zatvori, el("div", "bl-n", naziv(stem)));
            d.razlozi.forEach(r => ed.appendChild(el("div", "bl-r", "⚠ " + r)));
            ed.append(el("h4", "", "Engleski izvornik"), el("div", "bl-en", d.en || "Izvornik nije spremljen."));
            ed.appendChild(el("h4", "", d.neprevedeno ? "Upiši prijevod" : "Prijevod (ispravi ovdje)"));
            const polja = d.odlomci.map(t => {
                const a = el("textarea");
                a.value = t;
                a.rows = d.neprevedeno ? 12 : Math.max(2, Math.ceil(t.length / 34) + 1);
                ed.appendChild(a);
                return a;
            });
            ed.appendChild(gumb("💾 Spremi ispravak", async () => {
                try {
                    await api("/api/blokovi/spremi", {book: knjiga(), blok: stem, odlomci: polja.map(a => a.value)});
                    ed.remove();
                    showToast("Spremljeno. U EPUB ulazi pri sljedećem slaganju.", "success");
                    if (typeof loadQualityScores === "function") loadQualityScores();
                } catch (e) { showToast("Greška: " + e.message, "error"); }
            }));
            if (d.neprevedeno) ed.appendChild(gumb("🔁 Prevedi ponovo pri sljedećem pokretanju", async () => {
                try {
                    await api("/api/blokovi/ponovo", {book: knjiga(), blok: stem});
                    ed.remove();
                    showToast("Blok vraćen na prevođenje. Pokreni knjigu.", "success");
                    if (typeof loadQualityScores === "function") loadQualityScores();
                } catch (e) { showToast("Greška: " + e.message, "error"); }
            }));
        } catch (e) {
            ed.textContent = "";
            ed.append(zatvori, el("p", "", "Greška: " + e.message));
        }
    }

    function kartica(b, info, nema) {
        const k = el("div", "bl-k" + (info.problem ? (info.neprevedeno || b.score < 4 ? " lose" : "") : " ok"));
        k.appendChild(el("div", "bl-n", naziv(b.stem) + "  (" + b.score.toFixed(1) + ")"));
        const razlozi = info.razlozi && info.razlozi.length ? info.razlozi : [info.problem ? nema : "Bez uočenih grešaka"];
        razlozi.forEach(r => k.appendChild(el("div", "bl-r", (info.problem ? "⚠ " : "") + r)));
        if (info.isjecak) k.appendChild(el("div", "bl-i", info.isjecak));
        const g = el("div", "bl-g");
        g.appendChild(gumb("✏️ Ispravi ručno", () => uredi(b.stem)));
        const r = el("button", "qh-cell", "🔧 Za relekturu");
        r.type = "button";
        r.dataset.stem = b.stem;
        r.dataset.score = b.score;
        if (_markedForReview.has(b.stem)) r.style.outline = "2px solid var(--amber)";
        r.onclick = () => {
            const ima = _markedForReview.has(b.stem);
            if (ima) _markedForReview.delete(b.stem); else _markedForReview.add(b.stem);
            r.style.outline = ima ? "" : "2px solid var(--amber)";
            _updateRefixBar();
        };
        g.appendChild(r);
        k.appendChild(g);
        return k;
    }

    function crtaj(box) {
        const {byFile, d} = zadnje;
        const sve = [];
        Object.keys(byFile).sort((a, b) => a.localeCompare(b, undefined, {numeric: true})).forEach(fn => {
            byFile[fn].blocks.slice().sort((a, b) => a.stem.localeCompare(b.stem, undefined, {numeric: true})).forEach(b => {
                const info = Object.assign({}, d.blokovi[b.stem] || {});
                info.problem = info.neprevedeno || b.score < 8.5 || (info.razlozi || []).some(x => x.startsWith("Verifikator"));
                sve.push({b, info});
            });
        });
        const losi = sve.filter(x => x.info.problem);
        box.textContent = "";
        box.appendChild(el("div", "bl-r", losi.length ? losi.length + " blokova za pregled" : "Nema blokova za pregled 🎉"));
        losi.forEach(x => box.appendChild(kartica(x.b, x.info, d.nema)));
        if (sve.length > losi.length) {
            box.appendChild(gumb((sveUredne ? "Sakrij" : "Prikaži") + " uredne (" + (sve.length - losi.length) + ")", () => { sveUredne = !sveUredne; crtaj(box); }));
            if (sveUredne) sve.filter(x => !x.info.problem).forEach(x => box.appendChild(kartica(x.b, x.info, d.nema)));
        }
    }

    window.renderiraj_heatmap = async function (box, byFile) {
        if (!box.childElementCount) box.textContent = "Učitavam greške…";
        try {
            const d = await api("/api/blokovi?book=" + encodeURIComponent(knjiga()));
            zadnje = {byFile, d};
            crtaj(box);
        } catch (e) {
            box.textContent = "Greške se ne mogu učitati: " + e.message;
        }
    };
})();
