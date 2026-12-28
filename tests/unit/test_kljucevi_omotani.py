# -*- coding: utf-8 -*-
"""Omotani oblik datoteke s kljucevima mora se ucitati."""
import json

from api_fleet import FleetManager


def test_omotani_oblik(tmp_path):
    cfg = tmp_path / "dev_api.json"
    cfg.write_text(json.dumps({"GEMINI": {"keys": ["A" * 39, "B" * 39]}, "GROQ": {"keys": [{"key": "C" * 40}]}}), "utf-8")
    f = FleetManager(config_path=cfg, state_path=tmp_path / "st.json")
    assert {p: len(v) for p, v in f.fleet.items()} == {"GEMINI": 2, "GROQ": 1, "GEMMA": 2}
