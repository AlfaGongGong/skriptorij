# -*- coding: utf-8 -*-
"""processing/verifier_hook.py — P2.1 hook: shadow verifikator EN vs HR po bloku.

Ukljucen samo uz BOOKLYFI_VERIFIER=1. NE mijenja ocjenu bloka; rezultat ide u
quality_verifier.json ({"verifier": "ok"} | {"verifier": "flags", ...} |
{"verifier": "skip", ...}). Greska ovdje nikad ne smije srusiti pipeline.
"""
from __future__ import annotations

import json
import logging
import os
import threading

logger = logging.getLogger(__name__)
_LOCK = threading.Lock()


def ukljucen() -> bool:
    return os.environ.get("BOOKLYFI_VERIFIER", "") == "1"


_BROJAC = 0


def _dozvoljen() -> bool:
    """BOOKLYFI_VERIFIER_MAX=N: najvise N verifikacija po procesu (probni run). 0/prazno = bez limita."""
    global _BROJAC
    try:
        mx = int(os.environ.get("BOOKLYFI_VERIFIER_MAX", "0") or 0)
    except ValueError:
        mx = 0
    if mx <= 0:
        return True
    with _LOCK:
        if _BROJAC >= mx:
            return False
        _BROJAC += 1
        return True


_POPRAVAKA = 0


def _popravak_dozvoljen() -> bool:
    """R9-19: BOOKLYFI_VERIFIER_FIX_MAX=N: najvise N popravaka (cijeli blok + tockasti se broje kao jedan)
    po procesu. 0/prazno = bez limita."""
    global _POPRAVAKA
    try:
        mx = int(os.environ.get("BOOKLYFI_VERIFIER_FIX_MAX", "0") or 0)
    except ValueError:
        mx = 0
    if mx <= 0:
        return True
    with _LOCK:
        if _POPRAVAKA >= mx:
            return False
        _POPRAVAKA += 1
        return True


def sazetak(res: dict) -> dict:
    status = res.get("status", "")
    odb = res.get("odbaceno") or 0
    if status == "ok":
        return {"verifier": "ok", "odbaceno": odb} if odb else {"verifier": "ok"}
    if status == "greske":
        g = res.get("greske") or []
        out = {"verifier": "flags", "n": len(g), "score": res.get("score"), "greske": g}
        if odb:
            out["odbaceno"] = odb
        return out
    return {"verifier": "skip", "status": status, "error": res.get("error", "")}


async def _verifikuj_osnovni(self, finalno, original_chunk, stem_key, chunk_idx,
                             file_name, tip_bloka, glosar=None):
    if not ukljucen():
        return None
    if not isinstance(original_chunk, str) or not original_chunk.strip():
        return None
    if not isinstance(finalno, str) or not finalno.strip():
        return None
    if not _dozvoljen():
        return None
    try:
        from core.verifier import oznaka_bloka, provjeri_blok_async

        _zadnji = {}

        async def _fleet(prompt, sys_p):
            _r = await self._call_ai_engine(
                prompt, chunk_idx, uloga="VERIFIER", filename=file_name,
                sys_override=sys_p, tip_bloka=tip_bloka,
            )
            _zadnji["r"] = _r
            return _r

        res = await provjeri_blok_async(original_chunk, finalno, glosar or {}, fleet=_fleet)
        out = sazetak(res)
        if out.get("verifier") == "skip":
            _rr = _zadnji.get("r")
            _raw = _rr[0] if isinstance(_rr, (tuple, list)) and _rr else _rr
            _raw = _raw if isinstance(_raw, str) else ""
            out["raw_len"] = len(_raw)
            out["raw_tail"] = _raw[-160:]
            _spremi_izvor(self, stem_key, original_chunk, glosar)  # R9-20
        _upisi_zapis(self, stem_key, dict(out, oznaka=oznaka_bloka(res)))
        if res.get("odbaceno"):
            self.log(f"[{file_name}] Blok {chunk_idx}: verifikator: {res['odbaceno']} prijava "
                     f"odbačeno (fragment nije u tekstu)", "tech")
        if out["verifier"] == "flags":
            self.log(
                f"[{file_name}] Blok {chunk_idx}: 🔎 verifikator: {out['n']} sumnji "
                f"(score={out.get('score')})",
                "warning",
            )
        return out
    except Exception:
        logger.exception("[P2.1] verifier hook")
        return None


# R9-20: ponovni prolaz neprovjerenih (verifier=skip) blokova na kraju knjige


def _spremi_izvor(self, stem_key, original_chunk, glosar):
    """EN izvornik + glosar bloka sa skipom, da ga se na kraju knjige moze ponovo provjeriti."""
    try:
        d = self.checkpoint_dir / "verifier_en"
        d.mkdir(parents=True, exist_ok=True)
        g = {str(k): str(v) for k, v in (glosar or {}).items()}
        self._atomic_write(d / (stem_key + ".json"),
                           json.dumps({"en": original_chunk, "glosar": g}, ensure_ascii=False))
    except Exception:
        logger.exception("[R9-20] spremanje izvora za ponovni prolaz")


async def ponovni_prolaz(self) -> dict:
    """Jedan ponovni prolaz blokova sa skipom (bez popravka .chk; HTML je vec sastavljen).
    Svaki blok se ponavlja najvise jednom. Vraca brojace; greska nikad ne ruši pipeline."""
    rez = {"kandidata": 0, "provjereno": 0, "jos_skip": 0, "bez_izvora": 0}
    if not ukljucen():
        return rez
    try:
        import re as _re
        p = self.checkpoint_dir / "quality_verifier.json"
        with _LOCK:
            zapisi = _ucitaj_zapise(p)
        for stem_key, z in sorted(zapisi.items()):
            if not isinstance(z, dict) or z.get("verifier") != "skip" or z.get("ponovljeno"):
                continue
            rez["kandidata"] += 1
            file_name, _, idx = stem_key.rpartition("_blok_")
            sc = self.checkpoint_dir / "verifier_en" / (stem_key + ".json")
            chk = self.checkpoint_dir / (stem_key + ".chk")
            if not (file_name and idx.isdigit() and sc.exists() and chk.exists()):
                rez["bez_izvora"] += 1
                continue
            try:
                src = json.loads(sc.read_text("utf-8"))
                hr = _re.sub(r"^<!--\s*chunk_sha[^>]*-->\s*\n", "", chk.read_text("utf-8", errors="ignore"))
                out = await _verifikuj_osnovni(self, hr, src.get("en"), stem_key, int(idx),
                                               file_name, "naracija", src.get("glosar") or {})
            except Exception:
                logger.exception("[R9-20] ponovni prolaz bloka %s", stem_key)
                out = None
            if out is None:
                continue  # limit ili greska: zapis ostaje, moze u sljedecem runu
            _upisi_zapis(self, stem_key, None, ponovljeno=True)
            if out.get("verifier") == "skip":
                rez["jos_skip"] += 1
            else:
                rez["provjereno"] += 1
                with _LOCK:
                    try:
                        sc.unlink()
                    except OSError:
                        pass
        if rez["kandidata"]:
            self.log("[R9-20] verifikator ponovni prolaz: %(kandidata)d kandidata, %(provjereno)d provjereno, "
                     "%(jos_skip)d opet skip, %(bez_izvora)d bez izvora" % rez, "tech")
    except Exception:
        logger.exception("[R9-20] ponovni prolaz")
    return rez


# P2.1 popravak: ponovni prijevod flagiranog bloka (BOOKLYFI_VERIFIER_FIX=1)


def _fix_ukljucen() -> bool:
    return os.environ.get("BOOKLYFI_VERIFIER_FIX", "") == "1"


def _greske_u_tekst(greske) -> str:
    red = []
    for g in greske or []:
        if g.get("tip") == "izostavljeno" or not g.get("hr_fragment"):
            red.append('- OBAVEZNO PREVEDI I UBACI (u prijevodu je nedostajalo): "%s" | problem: %s' % (
                g.get("en_fragment", ""), g.get("objasnjenje", "")))
        elif g.get("tip") == "dodano" or not g.get("en_fragment"):
            red.append('- UKLONI (u izvorniku ne postoji): "%s" | problem: %s' % (
                g.get("hr_fragment", ""), g.get("objasnjenje", "")))
        else:
            red.append('- izvornik: "%s" | tvoj raniji prijevod: "%s" | problem: %s' % (
                g.get("en_fragment", ""), g.get("hr_fragment", ""), g.get("objasnjenje", "")))
    return "\n".join(red)


def _ucitaj_zapise(p) -> dict:
    """quality_verifier.json -> dict. Nečitljiv fajl se NE gubi (R9-14): ide u .corrupt_<vrijeme>."""
    if not p.exists():
        return {}
    try:
        d = json.loads(p.read_text("utf-8"))
        if isinstance(d, dict):
            return d
        raise ValueError("korijen nije objekt")
    except Exception:
        logger.exception("[R9-14] quality_verifier.json nečitljiv, sprema se sa strane")
        try:
            import time as _t
            p.replace(p.with_name(p.name + ".corrupt_" + _t.strftime("%Y%m%d_%H%M%S")))
        except Exception:
            logger.exception("[R9-14] pokvareni fajl nije premješten")
        return {}


def _upisi_zapis(self, stem_key, zapis=None, **dopuna):
    """Jedino mjesto za read-modify-write quality_verifier.json (R9-18).
    zapis=None: dopuna se spaja u postojeći zapis; inače zapis zamjenjuje stari (+ dopuna)."""
    p = self.checkpoint_dir / "quality_verifier.json"
    with _LOCK:
        ex = _ucitaj_zapise(p)
        baza = dict(zapis) if zapis is not None else dict(ex.get(stem_key, {}))
        baza.update(dopuna)
        ex[stem_key] = baza
        self._atomic_write(p, json.dumps(ex, ensure_ascii=False, indent=2))


async def _verifikuj_s_popravkom(self, finalno, original_chunk, stem_key, chunk_idx,
                                 file_name, tip_bloka, glosar=None):
    out = await _verifikuj_osnovni(self, finalno, original_chunk, stem_key,
                                     chunk_idx, file_name, tip_bloka, glosar)
    if not _fix_ukljucen() or not out or out.get("verifier") != "flags":
        return out
    if not _popravak_dozvoljen():  # R9-19
        _upisi_zapis(self, stem_key, None, popravak="preskocen_limit")
        self.log(f"[{file_name}] Blok {chunk_idx}: verifikator: popravak preskočen (limit BOOKLYFI_VERIFIER_FIX_MAX)", "tech")
        return dict(out, limit_popravaka=True)
    try:
        import re as _re
        from core.text_utils import _smart_extract
        from core.verifier import _plain, oznaka_bloka, provjeri_blok_async

        p_chk = self.checkpoint_dir / (file_name + "_blok_" + str(chunk_idx) + ".chk")
        if not p_chk.exists():
            return out
        ozn_old = oznaka_bloka({"provjeren": True, "greske": out.get("greske"), "score": out.get("score")})
        score_old = out.get("score") or 0
        zapis = dict(out, oznaka=ozn_old)

        prompt = ("Engleski tekst za prevod:\n" + original_chunk +
                  "\n\nPrethodni prijevod ovog teksta imao je ove greske smisla. Prevedi CIJELI tekst ponovo "
                  "i ispravi ih (zadrzi HTML oznake i ostalo kao prije):\n" + _greske_u_tekst(out.get("greske")))
        r = await self._call_ai_engine(prompt, chunk_idx, uloga="PREVODILAC",
                                       filename=file_name, tip_bloka=tip_bloka)
        raw = r[0] if isinstance(r, (tuple, list)) and r else r
        if not isinstance(raw, str) or not raw.strip():
            _upisi_zapis(self, stem_key, dict(zapis, popravljen=False, razlog="nema_odgovora"))
            return out
        novo = _smart_extract(raw)
        lo, ln = len(_plain(original_chunk)), len(_plain(novo))
        if not novo.strip() or "NEPREVEDENO" in novo or not (0.75 * lo <= ln <= 1.6 * lo):
            _upisi_zapis(self, stem_key, dict(zapis, popravljen=False, razlog="sumnjiva_duljina %d/%d" % (ln, lo),
                                              raw_pocetak=raw[:200], raw_kraj=raw[-200:], raw_duljina=len(raw),
                                              curenje=bool(__import__("re").search(r"Let's|\" ->|\(Wait|\bwe need to\b", raw))))
            return out

        async def _fleet2(prompt2, sys_p):
            return await self._call_ai_engine(prompt2, chunk_idx, uloga="VERIFIER", filename=file_name,
                                              sys_override=sys_p, tip_bloka=tip_bloka)

        res2 = await provjeri_blok_async(original_chunk, novo, glosar or {}, fleet=_fleet2)
        out2 = sazetak(res2)
        ozn2 = oznaka_bloka(res2)
        score_new = res2.get("score") if isinstance(res2, dict) else None
        from processing.verifier_tocka import je_bolji as _je_bolji  # S07 (R9-15)
        bolji, _razlog_bolji = _je_bolji(out.get("greske"), res2, ozn_old, ozn2)
        if not bolji:
            _upisi_zapis(self, stem_key, dict(zapis, popravljen=False, razlog="nije_bolji", detalj=_razlog_bolji, pokusaj_score=score_new))
            return out

        stari = p_chk.read_text("utf-8", errors="ignore")
        from core.popravak_kapija import prihvatljiv as _prih_kapija  # G34
        _ok_g, _raz_g = _prih_kapija(original_chunk, novo, stari, glosar)
        if not _ok_g:
            self.log("[" + file_name + "] Blok " + str(chunk_idx) + ": verifikator-popravak odbijen kapijom: "
                     + "; ".join(_raz_g)[:200], "warning")
            _upisi_zapis(self, stem_key, dict(zapis, popravljen=False, razlog="kapija: " + "; ".join(_raz_g)[:200]))
            return out
        m = _re.match(r"<!--\s*chunk_sha[^>]*-->\s*\n", stari)
        zaglavlje = m.group(0) if m else ""
        bk = self.checkpoint_dir / "verifier_prije"
        bk.mkdir(parents=True, exist_ok=True)
        (bk / (p_chk.name + ".txt")).write_text(stari, "utf-8")
        self._atomic_write(p_chk, zaglavlje + novo)
        _upisi_zapis(self, stem_key, dict(out2, oznaka=ozn2, oznaka_prije=ozn_old, score_prije=score_old,
                                          popravljen=True, novi_pocetak=_plain(novo)[:40]))
        self.log("[" + file_name + "] Blok " + str(chunk_idx) + ": verifikator popravio blok (" +
                 str(score_old) + " -> " + str(score_new) + ")", "tech")
        return out2
    except Exception:
        logger.exception("[P2.1] verifier fix")
        return out


# L49b: tockasti popravak (BOOKLYFI_VERIFIER_TOCKA=1, ili automatski uz BOOKLYFI_VERIFIER_FIX=1)


async def _verifikuj_blok_unutra(self, finalno, original_chunk, stem_key, chunk_idx,
                                 file_name, tip_bloka, glosar=None):
    out = await _verifikuj_s_popravkom(self, finalno, original_chunk, stem_key,
                                       chunk_idx, file_name, tip_bloka, glosar)
    try:
        from processing import verifier_tocka as _vt
        if not _vt.ukljucena() or not out or out.get("verifier") != "flags" or out.get("limit_popravaka"):
            return out
        return await _vt.tocka_popravak(self, out, original_chunk, stem_key,
                                        chunk_idx, file_name, tip_bloka, glosar)
    except Exception:
        logger.exception("[L49b] tocka hook")
        return out


# S07: ishod verifikacije ostaje dostupan pipelineu (ispravljeni tekst, oznaka "flags")


def _zabiljezi_ishod(self, out, stem_key, file_name, chunk_idx):
    """self._verifier_ishod[<file>_blok_<n>] = ("popravljen", tekst iz .chk) | ("flags", None)."""
    try:
        if not isinstance(out, dict):
            return
        st = getattr(self, "_verifier_ishod", None)
        if not isinstance(st, dict):
            st = {}
            self._verifier_ishod = st
        kljuc = file_name + "_blok_" + str(chunk_idx)
        with _LOCK:
            z = _ucitaj_zapise(self.checkpoint_dir / "quality_verifier.json").get(stem_key) or {}
        tocka = z.get("tocka") if isinstance(z.get("tocka"), dict) else {}
        try:
            n_t = int(tocka.get("popravljeno") or 0)
        except (TypeError, ValueError):
            n_t = 0
        if z.get("popravljen") is True or n_t > 0:
            from processing.verifier_tocka import podijeli
            p_chk = self.checkpoint_dir / (kljuc + ".chk")
            tijelo = podijeli(p_chk.read_text("utf-8", errors="ignore"))[1]
            if tijelo.strip():
                st[kljuc] = ("popravljen", tijelo)
                return
        if out.get("verifier") == "flags":
            st[kljuc] = ("flags", None)
    except Exception:
        logger.exception("[S07] zabiljezi ishod")


async def verifikuj_blok(self, finalno, original_chunk, stem_key, chunk_idx,
                         file_name, tip_bloka, glosar=None):
    out = await _verifikuj_blok_unutra(self, finalno, original_chunk, stem_key, chunk_idx,
                                       file_name, tip_bloka, glosar)
    _zabiljezi_ishod(self, out, stem_key, file_name, chunk_idx)
    return out
