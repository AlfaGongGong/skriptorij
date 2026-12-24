/* R2a: pogledi umjesto jedne stranice (Rad, Kvaliteta, Knjiga, Alati) + donja navigacija.
 * Ne mijenja main.js: slusa promjenu aktivnog taba (MutationObserver) pa se pogled prebaci
 * i kad tab prebaci JS (npr. switchTab("tab-review")). id-evi i data-tab ostaju isti. */
(function () {
    "use strict";

    var GROUPS = {
        kvaliteta: ["tab-quality"],
        knjiga: ["tab-epub", "tab-review", "tab-history"],
        alati: ["panel-stil", "tab-expert", "tab-monitor"],
    };
    var VIEWS = ["rad", "kvaliteta", "knjiga", "alati"];
    var lastTab = {};
    var prevActive = null;

    function groupOf(tabId) {
        for (var g in GROUPS) {
            if (GROUPS[g].indexOf(tabId) >= 0) return g;
        }
        return null;
    }

    function activeTab() {
        var b = document.querySelector(".tab-btn.active");
        return b ? b.getAttribute("data-tab") : null;
    }

    function currentView() {
        return document.body.getAttribute("data-view") || "rad";
    }

    function markNav(view) {
        var btns = document.querySelectorAll("#bottom-nav .bn-btn");
        for (var i = 0; i < btns.length; i++) {
            var on = btns[i].getAttribute("data-view") === view;
            btns[i].classList.toggle("active", on);
            if (on) btns[i].setAttribute("aria-current", "page");
            else btns[i].removeAttribute("aria-current");
        }
    }

    function setView(view) {
        if (VIEWS.indexOf(view) < 0) view = "rad";
        document.body.setAttribute("data-view", view);
        markNav(view);
        if (view !== "rad") {
            var ids = GROUPS[view];
            if (ids.indexOf(activeTab()) < 0) {
                var want = lastTab[view] && ids.indexOf(lastTab[view]) >= 0 ? lastTab[view] : ids[0];
                var btn = document.querySelector('.tab-btn[data-tab="' + want + '"]');
                if (btn) btn.click();
            }
        }
        updateTitle();
        try { window.scrollTo(0, 0); } catch (e) { /* nema scrolla */ }
    }

    function onTabChange() {
        var t = activeTab();
        // U3: observer hvata svaku promjenu klase u .tab-nav (npr. badge pri pollingu);
        // pogled se mijenja samo ako se aktivni tab stvarno promijenio.
        if (t === prevActive) return;
        prevActive = t;
        var g = groupOf(t);
        if (!g) return;
        if (t !== "tab-review") lastTab[g] = t;
        if (g !== currentView()) setView(g);
        updateTitle();
    }

    var NAMES = { rad: "Rad", kvaliteta: "Kvaliteta", knjiga: "Knjiga", alati: "Alati" };

    function tabLabel() {
        var b = document.querySelector(".tab-btn.active");
        if (!b) return "";
        var cl = b.cloneNode(true);
        var bd = cl.querySelectorAll(".badge");
        for (var i = 0; i < bd.length; i++) bd[i].remove();
        return (cl.textContent || "").replace(/^[^A-Za-z\u0100-\u017F]+/, "").trim();
    }

    function updateTitle() {
        var el = document.getElementById("view-title");
        if (!el) return;
        var view = currentView();
        var txt = NAMES[view] || "Rad";
        if (GROUPS[view] && GROUPS[view].length > 1) {
            var l = tabLabel();
            if (l) txt += " \u00b7 " + l;
        }
        el.textContent = txt;
    }

    function init() {
        if (!document.body.getAttribute("data-view")) document.body.setAttribute("data-view", "rad");
        markNav(currentView());
        updateTitle();
        var nav = document.getElementById("bottom-nav");
        if (nav) {
            nav.addEventListener("click", function (ev) {
                var b = ev.target.closest ? ev.target.closest(".bn-btn") : null;
                if (b) setView(b.getAttribute("data-view"));
            });
        }
        prevActive = activeTab();
        var tabs = document.querySelector(".tab-nav");
        if (tabs && window.MutationObserver) {
            new MutationObserver(onTabChange).observe(tabs, {
                subtree: true,
                attributes: true,
                attributeFilter: ["class"],
            });
        }
        window.BooklyfiViews = { setView: setView, getView: currentView };
    }

    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
    else init();
})();
