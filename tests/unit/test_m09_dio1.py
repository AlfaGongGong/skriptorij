import ast
import pathlib

SRC = pathlib.Path(__file__).resolve().parents[2] / "processing" / "pipeline.py"


def test_few_shot_par_ima_500_znakova():
    s = SRC.read_text(encoding="utf-8")
    assert 'en_tekst = BeautifulSoup(chunk, "html.parser").get_text()[:500]' in s
    assert 'hr_tekst = BeautifulSoup(finalno, "html.parser").get_text()[:500]' in s
    assert 'get_text()[:200]\n                self.book_context.dodaj_few_shot_par' not in s


def test_lint_flags_pod_lockom():
    s = SRC.read_text(encoding="utf-8")
    tree = ast.parse(s)
    assert "_LINT_LOCK = " in s
    assert "with _LINT_LOCK, open(_lint_dir" in s
    assert any(
        isinstance(n, ast.Assign) and any(getattr(t, "id", None) == "_LINT_LOCK" for t in n.targets)
        for n in tree.body
    )
