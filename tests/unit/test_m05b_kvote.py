import json
import time


def _novi(tmp_path):
    from network.quota_tracker import QuotaTracker
    t = QuotaTracker()
    t._PERSIST_PATH = str(tmp_path / "q.json")
    return t


def test_rpd_lokalno_samo_za_ne_google(tmp_path):
    t = _novi(tmp_path)
    t.register_key("GROQ", "kljuc-aaa", rpm_safe=15, rpd_safe=3, min_gap_s=0)
    t.register_key("GEMINI", "kljuc-bbb", rpm_safe=15, rpd_safe=3, min_gap_s=0)
    for _ in range(3):
        t.record_request("GROQ", "kljuc-aaa")
        t.record_request("GEMINI", "kljuc-bbb")
    ok, reason = t.is_key_available("GROQ", "kljuc-aaa")
    assert not ok and "rpd_gate" in reason
    assert t.is_key_available("GEMINI", "kljuc-bbb")[0] is True


def test_pauza_providera_ima_ucinak(tmp_path):
    t = _novi(tmp_path)
    t.register_key("GROQ", "kljuc-ccc", min_gap_s=0)
    assert t.is_key_available("GROQ", "kljuc-ccc")[0] is True
    t.set_provider_cooldown("GROQ", 30, "503 server")
    ok, reason = t.is_key_available("GROQ", "kljuc-ccc")
    assert not ok and "provider cooldown" in reason
    assert t._get_provider("GROQ").get_available_keys() == []


def test_kljuc_nije_u_cistom_tekstu_i_vraca_se(tmp_path):
    t = _novi(tmp_path)
    t.register_key("GROQ", "TAJNI-KLJUC-123456", min_gap_s=0)
    t.set_key_cooldown("GROQ", "TAJNI-KLJUC-123456", 600, "test")
    tekst = (tmp_path / "q.json").read_text("utf-8")
    assert "TAJNI-KLJUC-123456" not in tekst
    assert '"h:' in tekst
    t2 = _novi(tmp_path)
    t2.register_key("GROQ", "TAJNI-KLJUC-123456", min_gap_s=0)
    t2._restore_cooldowns()
    assert t2.is_key_available("GROQ", "TAJNI-KLJUC-123456")[0] is False


def test_stari_oblik_se_i_dalje_cita(tmp_path):
    t = _novi(tmp_path)
    (tmp_path / "q.json").write_text(
        json.dumps({"GROQ": {"STARI-KLJUC-999999": {"cooldown_until": time.time() + 600, "cooldown_reason": "x"}}}),
        "utf-8",
    )
    t.register_key("GROQ", "STARI-KLJUC-999999", min_gap_s=0)
    t._restore_cooldowns()
    assert t.is_key_available("GROQ", "STARI-KLJUC-999999")[0] is False


def test_stanje_flote_koristi_hash(tmp_path):
    import api_fleet

    fm = api_fleet.FleetManager.__new__(api_fleet.FleetManager)
    fm.fleet = {"GROQ": [api_fleet.KeyState("TAJNI-KLJUC-777777", "GROQ", None)]}
    fm.state_path = str(tmp_path / "s.json")
    fm._dirty = True
    fm._flush_state()
    tekst = (tmp_path / "s.json").read_text("utf-8")
    assert "TAJNI-KLJUC-777777" not in tekst
    assert api_fleet._kh("TAJNI-KLJUC-777777") in tekst
