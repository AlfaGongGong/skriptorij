# -*- coding: utf-8 -*-
import ast
import os

KORIJEN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CETIRI = ["processing/pipeline.py", "core/engine.py", "network/provider_router.py", "epub/packager.py"]
SVI = CETIRI + ["processing/workers.py"]


def _tree(rel):
    with open(os.path.join(KORIJEN, rel), encoding="utf-8") as f:
        return ast.parse(f.read())


def test_logger_na_razini_modula():
    for rel in SVI:
        imena = [t.id for n in _tree(rel).body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)]
        assert "logger" in imena, rel


def test_logger_pozivi_bez_tech_argumenta():
    for rel in ["processing/workers.py"]:
        for n in ast.walk(_tree(rel)):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                    and isinstance(n.func.value, ast.Name) and n.func.value.id == "logger"):
                for a in n.args[1:]:
                    assert not (isinstance(a, ast.Constant) and a.value == "tech"), (rel, n.lineno)


def test_oznake_m17_prisutne():
    ukupno = 0
    for rel in CETIRI:
        with open(os.path.join(KORIJEN, rel), encoding="utf-8") as f:
            ukupno += f.read().count("[M17]")
    assert ukupno > 0
