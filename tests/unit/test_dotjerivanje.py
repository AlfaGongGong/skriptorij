import asyncio

import core.dotjerivanje as d


class E:
    def log(self, *a):
        pass

    async def _call_ai_engine(self, *a, **k):
        return '```json\n{"nabolčio": "nažvrljao"}\n```', "x"


def test_rijec(monkeypatch):
    monkeypatch.setattr(d, "_nepoznate", lambda u: {x for x in u if x == "nabolčio"})
    r = asyncio.run(d.dotjeraj(E(), "He scratched a note.", '<p class="nabolčio">Zatim je nabolčio bilješku.</p>', "", "f", 1))
    assert r == '<p class="nabolčio">Zatim je nažvrljao bilješku.</p>'


def test_greska_ai_ne_rusi(monkeypatch):
    monkeypatch.setattr(d, "_nepoznate", lambda u: set(u))

    class Los(E):
        async def _call_ai_engine(self, *a, **k):
            raise RuntimeError("x")

    assert asyncio.run(d.dotjeraj(Los(), "a", "<p>nabolčio</p>", "", "f", 1)) == "<p>nabolčio</p>"
