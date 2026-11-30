import ast
import pathlib

SRC = pathlib.Path(__file__).resolve().parents[2] / "network" / "http_client.py"


def _fn():
    text = SRC.read_text(encoding="utf-8")
    tree = ast.parse(text)
    for n in ast.walk(tree):
        if isinstance(n, ast.AsyncFunctionDef) and n.name == "_call_gemini_with_full_rotation":
            return n, text
    raise AssertionError("nema funkcije _call_gemini_with_full_rotation")


def test_pomocni_provider_i_model_nisu_ugradjeni():
    fn, _ = _fn()
    n_poziva = 0
    for c in ast.walk(fn):
        if isinstance(c, ast.Call) and getattr(c.func, "id", None) == "_call_single_provider":
            n_poziva += 1
            assert len(c.args) >= 3
            assert not isinstance(c.args[1], ast.Constant)
            assert not isinstance(c.args[2], ast.Constant)
    assert n_poziva >= 1


def test_lanac_provjerava_kljuc_i_uzima_model_iz_flote():
    fn, text = _fn()
    seg = ast.get_source_segment(text, fn)
    assert "has_available_key" in seg
    assert "get_active_model" in seg
    assert "M07b_LANAC" in seg


def test_lanac_ima_oba_providera_i_hvata_odbijanje():
    fn, text = _fn()
    seg = ast.get_source_segment(text, fn)
    assert '"GROQ"' in seg and '"MISTRAL"' in seg
    assert seg.index('"GROQ"') < seg.index('"MISTRAL"')
    assert "except ContentFilterError:\n                            continue" in seg
