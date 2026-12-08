import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

import pytest

from app import create_app


@pytest.fixture(scope="module")
def client():
    app = create_app()
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


def test_names_i_tts_filter_rute_uklonjene(client):
    pravila = {r.rule for r in client.application.url_map.iter_rules()}
    assert not [x for x in pravila if x.startswith(("/api/names", "/api/tts"))]


def test_nema_duplikata(client):
    vidjeno, dup = set(), []
    for r in client.application.url_map.iter_rules():
        for m in r.methods - {"HEAD", "OPTIONS"}:
            if (r.rule, m) in vidjeno:
                dup.append((r.rule, m))
            vidjeno.add((r.rule, m))
    assert not dup, dup
