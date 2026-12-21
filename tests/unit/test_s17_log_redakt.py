import io
import logging

import utils.logging as ul
from utils.redakt import instaliraj_redaktor, redaktiraj


def _reset():
    ul.audit_logs.clear()
    ul._AUDIT_LAST.clear()


def test_redaktiraj_oblici():
    for s in ("https://x/y?a=1&key=SECRET1234567", "x-goog-api-key: SECRET1234567",
              "Authorization: Bearer SECRET1234567", "k AIza" + "B" * 30, "gsk_" + "a" * 20,
              "sk-" + "a" * 24, '{"api_key": "SECRET1234567"}'):
        out = redaktiraj(s)
        assert "SECRET" not in out and "BBBBBBBB" not in out and "aaaaaaaa" not in out, out
        assert redaktiraj(out) == out


def test_tvornica_i_traceback():
    instaliraj_redaktor()
    buf = io.StringIO()
    h = logging.StreamHandler(buf)
    h.setFormatter(logging.Formatter("%(message)s"))
    lg = logging.getLogger("s17.test")
    lg.setLevel(logging.INFO)
    lg.propagate = False
    lg.addHandler(h)
    try:
        lg.info("url %s", "https://x?key=SECRET1234567")
        lg.info("neispravno %s %s", "key=SECRET7654321")
        try:
            raise ValueError("https://x?key=SECRET9999999")
        except ValueError:
            lg.exception("pad")
    finally:
        lg.removeHandler(h)
    out = buf.getvalue()
    assert "SECRET" not in out
    assert "url" in out and "pad" in out


def test_html_escape_i_dopustene_oznake():
    _reset()
    ul.add_audit("<script>alert(1)</script> <b>ok</b>", "info", en_text="<img src=x onerror=1>")
    e = ul.audit_logs[-1]
    assert "<script>" not in e and "&lt;script&gt;" in e
    assert "<b>ok</b>" in e
    assert "<img" not in e


def test_audit_redakcija():
    _reset()
    ul.add_audit("poziv https://x?key=SECRET1234567", "warning")
    assert "SECRET" not in ul.audit_logs[-1]


def test_accordion_ostaje_html():
    _reset()
    ul.add_audit("", "accordion", en_text="<div class='x'>EN</div>")
    assert "<div class='x'>EN</div>" in ul.audit_logs[-1]


def test_dedupe_i_skracivanje_na_mjestu(monkeypatch):
    _reset()
    s = {}
    ul.add_audit("isto", "info", shared_stats=s)
    ul.add_audit("isto", "info", shared_stats=s)
    assert len(ul.audit_logs) == 1
    assert s["audit_events"][-1]["tekst"].endswith("(\u00d72)")
    monkeypatch.setattr(ul, "MAX_AUDIT_LINES", 5)
    ident = id(ul.audit_logs)
    for i in range(12):
        ul.add_audit(f"razlicito {i}", "info")
    assert len(ul.audit_logs) == 5 and id(ul.audit_logs) == ident


def test_dedupe_mapa_ne_raste(monkeypatch):
    _reset()
    monkeypatch.setattr(ul, "_AUDIT_LAST_MAX", 3)
    s = {}
    for i in range(10):
        ul.add_audit(f"poruka {i}", "info", shared_stats=s)
    assert len(ul._AUDIT_LAST) <= 3
