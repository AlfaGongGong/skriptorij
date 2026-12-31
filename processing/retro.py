import asyncio
import logging

from utils.file_utils import atomic_write_text

logger = logging.getLogger(__name__)
# processing/retro.py
# BUGFIX:
#   B10: Retro ne smije čitati .prevod.chk i .lektura.chk međukorak fajlove —
#        sada iterira SAMO finalne .chk fajlove (bez tačke u stem-u iza _blok_N).
#   B11: old_text se čistio raw HTML direktno u prompt — sada BeautifulSoup strip.
#   B12: GUARDIAN + POLISH pozivi bili bezuvjetni — sada samo ako lektor poboljšao.
#   B13: checkpoint_dir se nalazio u work_dir — sada koristi CHECKPOINT_BASE_DIR.
#   B14: mark_for_review iterirala sve *.chk uključujući međukorak fajlove.

import contextlib
import json
import re
from pathlib import Path

from bs4 import BeautifulSoup

from core.quality import (
    _QUALITY_RESCUE_THRESHOLD,
    _izracunaj_heuristicki_score,
    _scoruj_kvalitetu,
)
from core.text_utils import (
    _HTML_TAG_RE,
    _agresivno_cisti,
    _detektuj_en_ostatke,
    _detektuj_halucinaciju,
    _post_process_tipografija,
    _smart_extract,
)

_RETRO_QA_THRESHOLD = _QUALITY_RESCUE_THRESHOLD  # P2.x prag: vezano uz jedinstveni prag  # FIX: QA retry prag za retro

_RETRO_INLINE_TAGS = frozenset(
    {"p", "br", "em", "i", "strong", "b", "blockquote",
     "h1", "h2", "h3", "h4", "h5", "h6"}
)


def _inline_html_za_prompt(html, fallback):
    """T4: čuva p/br/em/i/strong/b (bez atributa), ostalo skida."""
    try:
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup.find_all(True):
            if tag.name in _RETRO_INLINE_TAGS or tag.name in ("div", "section"):
                tag.attrs = {k: v for k, v in tag.attrs.items() if k in ("class", "id")}
            else:
                tag.unwrap()
        out = str(soup).replace("</p>", "</p>\n").strip()
        return out if out else fallback
    except Exception:
        return fallback

# Lazy import — rod_detektor i kalkovi_engine (fail-safe)
try:
    from core.kalkovi.rod_detektor import rod_detektor as _rod_detektor_singleton

    _ROD_DETEKTOR_OK = True
except Exception:
    _rod_detektor_singleton = None
    _ROD_DETEKTOR_OK = False

try:
    from core.kalkovi.engine import kalkovi_engine as _kalkovi_engine_retro

    _KALKOVI_RETRO_OK = True
except Exception:
    _kalkovi_engine_retro = None
    _KALKOVI_RETRO_OK = False


def _izvuci_glosar_rod(engine_self) -> dict[str, str]:
    """
    Helper: izvlači {ime: rod} iz engine.book_context._glosar.
    Vraća samo likove s eksplicitnim rodom 'M' ili 'Ž'.
    """
    bc = getattr(engine_self, "book_context", None)
    if not bc:
        return {}
    raw_g = getattr(bc, "_glosar", {})
    return {
        ime: entry.get("rod")
        for ime, entry in raw_g.items()
        if isinstance(entry, dict) and entry.get("rod") in ("M", "Ž")
    }


def _je_finalni_chk(chk_path: Path) -> bool:
    """
    B10 FIX: Razlikuje finalne .chk od međukorak fajlova.

    Finalni:    chapter001.html_blok_0.chk       → stem = chapter001.html_blok_0
    Međukorak:  chapter001.html_blok_0.prevod.chk → stem = chapter001.html_blok_0.prevod
                chapter001.html_blok_0.lektura.chk
    """
    # Ako stem (bez .chk) sadrži ".prevod" ili ".lektura" → međukorak
    stem = (
        chk_path.stem
    )  # npr. "chapter001.html_blok_0" ili "chapter001.html_blok_0.prevod"
    return not (stem.endswith((".prevod", ".lektura")))


def _ocisti_stem(chk_path) -> str:
    """P07: stem bloka bez .prevod/.lektura."""
    s = chk_path.stem
    for suf in (".prevod", ".lektura"):
        if s.endswith(suf):
            s = s[: -len(suf)]
    return s


def _jedinstveni_chk(lista) -> list:
    """P07: jedan blok = jedan fajl. Pravi .chk ima prednost pred .prevod.chk."""
    po_stemu = {}
    for f in lista:
        k = _ocisti_stem(f)
        trenutni = po_stemu.get(k)
        if trenutni is None or (_je_finalni_chk(f) and not _je_finalni_chk(trenutni)):
            po_stemu[k] = f
    return [po_stemu[k] for k in sorted(po_stemu)]


def _tekst_len(s) -> int:
    return len(re.sub(r"<[^>]+>", "", s or "").strip())


def _ima_omot(t) -> bool:
    """Ostatak JSON omota u tekstu bloka (i s dvostrukim escapeom)."""
    from epub.chk_omotac import ULOMAK_RX, izvuci_iz_omotaca

    t = t or ""
    return bool(
        ULOMAK_RX.search(t)
        or izvuci_iz_omotaca(t)[1] == "pokvaren"
        or re.search(r"finalno_polirano|\\+n|\\<", t)
    )


def _vrati_slike(stari, novi) -> str:
    """AI ne vidi slike pa ih izgubi: vrati ih na isto mjesto (po rednom broju odlomka)."""
    img = re.compile(r"(?i)<img\b[^>]*>")

    def src(tag):
        m = re.search(r"""src\s*=\s*["']([^"']*)""", tag)
        return m.group(1) if m else tag

    ima = [src(x) for x in img.findall(novi)]
    fale = []
    for m in img.finditer(stari):
        if src(m.group(0)) in ima:
            ima.remove(src(m.group(0)))
        else:
            fale.append(m)
    n_old = stari.count("</p>")
    for m in reversed(fale):
        krajevi = [x.end() for x in re.finditer(r"</p>", novi)]
        k = stari[: m.start()].count("</p>")
        poz = round(k * len(krajevi) / n_old) if n_old else len(krajevi)
        poz = min(poz, len(krajevi))
        mjesto = krajevi[poz - 1] if poz else 0
        novi = novi[:mjesto] + "\n<p>" + m.group(0) + "</p>\n" + novi[mjesto:]
    return novi


def _cuvar_upisa(stari, novi):
    """Zadnja provjera prije upisa .chk. Vraca (tekst, poruka ili None)."""
    if _ima_omot(novi) and not _ima_omot(stari):
        return stari, "RETRO_OMOT: rezultat ima ostatke JSON omota, ostaje stari tekst"
    nakon = _vrati_slike(stari, novi)
    if nakon != novi:
        return nakon, "RETRO_SLIKE: vracene izgubljene slike"
    return novi, None


def _novi_tekst_je_siguran(stari, novi) -> bool:
    """P07: prazan ili jako skracen blok nikad ne smije pregaziti stari."""
    t_old = _tekst_len(stari)
    t_new = _tekst_len(novi)
    if t_new == 0:
        return t_old == 0
    return t_old == 0 or t_new >= t_old * 0.7


def _get_checkpoint_dir(self) -> Path:
    """
    B13 FIX: Uvijek koristi centralni CHECKPOINT_BASE_DIR, ne work_dir/checkpoints.
    """
    # Ako engine već ima checkpoint_dir (normalni tok), koristi ga
    if hasattr(self, "checkpoint_dir") and self.checkpoint_dir.exists():
        return self.checkpoint_dir
    # Fallback: izgradi iz CHECKPOINT_BASE_DIR
    from config.settings import CHECKPOINT_BASE_DIR

    clean_name = getattr(self, "clean_book_name", "knjiga")
    return CHECKPOINT_BASE_DIR / f"_skr_{clean_name}" / "checkpoints"


async def retroaktivna_relektura_v10(
    self,
    target_work_dir=None,
    force=False,
    only_bad=False,
    bad_threshold=_QUALITY_RESCUE_THRESHOLD,
    stems_whitelist=None,
):
    """
    B10 FIX: Iterira samo finalne .chk fajlove (ne međukorak fajlove).
    B11 FIX: Čisti HTML iz old_text prije slanja u AI prompt.
    B12 FIX: GUARDIAN i POLISH se pozivaju samo ako lektor stvarno poboljšao tekst.
    B13 FIX: checkpoint_dir dolazi iz _get_checkpoint_dir() (centralni).
    """
    if target_work_dir:
        self.work_dir = Path(target_work_dir)

    chk_dir = _get_checkpoint_dir(self)
    self.checkpoint_dir = chk_dir  # ažuriraj engine atribut

    # B10 FIX: prihvati i .prevod.chk kao validan ulaz za re-lekturu
    svi_chk = _jedinstveni_chk([
        f for f in chk_dir.glob("*.chk") 
        if _je_finalni_chk(f) or f.name.endswith(".prevod.chk")
    ])

    if not svi_chk:
        self.log("❌ Nema finalnih .chk fajlova.", "error")
        return

    # ── Selektivni mod ───────────────────────────────────────────────────────
    if stems_whitelist is not None:
        whiteset = set(stems_whitelist)
        # Očisti .prevod i .lektura iz imena pre poređenja
        ciljani = [chk for chk in svi_chk if _clean_stem(chk) in whiteset]
        nedostaju = whiteset - {_clean_stem(chk) for chk in ciljani}
        if nedostaju:
            self.log(
                f"⚠️ Neki označeni blokovi nemaju .chk fajl: {sorted(nedostaju)}",
                "warning",
            )
        # N-FIX: Ako nijedno od označenih .chk fajlova ne postoji, ne smijemo
        # pozivati finalize() jer bismo pregazili dobar EPUB s broken NCX-om.
        if not ciljani:
            self.log(
                "⚠️ Selektivna relektura: nema .chk fajlova za označene blokove "
                "— finalizacija preskočena (dobar EPUB sačuvan).",
                "warning",
            )
            self.log("🎉 Retro obrada završena!", "system")
            return
    elif force:
        ciljani = svi_chk
    elif only_bad:
        qs_cache = chk_dir / "quality_scores.json"
        prev_scores = {}
        if qs_cache.exists():
            with contextlib.suppress(Exception):
                prev_scores = json.loads(qs_cache.read_text("utf-8"))
        ciljani = [
            chk for chk in svi_chk if prev_scores.get(_ocisti_stem(chk), 10.0) < bad_threshold
        ]
    else:
        ciljani = svi_chk

    self.log(
        f"🔄 Retro re-lektura: {len(ciljani)}/{len(svi_chk)} blokova",
        "system",
    )

    if not hasattr(self, "_quality_scores"):
        self._quality_scores = {}

    for chk in ciljani:
        if self.shared_controls.get("stop"):
            break

        old_text_raw = chk.read_text("utf-8", errors="ignore")

        # B11 FIX: Čisti HTML za AI prompt, ali čuva originalni HTML za upis
        try:
            old_text_cist = BeautifulSoup(old_text_raw, "html.parser").get_text(
                separator="\n", strip=True
            )
        except Exception:
            old_text_cist = re.sub(r"<[^>]+>", " ", old_text_raw).strip()

        # T4 FIX: prompt nosi inline formatiranje (em/strong/br), ne plain tekst
        old_text_prompt = _inline_html_za_prompt(old_text_raw, old_text_cist)

        file_name = chk.stem.split("_blok_")[0] if "_blok_" in chk.stem else "retro"
        chunk_idx_str = chk.stem.split("_blok_")[-1] if "_blok_" in chk.stem else "0"
        try:
            chunk_idx = int(chunk_idx_str)
        except ValueError:
            chunk_idx = 0

        rel_glosar = self._extract_relevant_glossary(old_text_cist)
        chapter_summary = self._get_chapter_summary_for_lektor(file_name)
        tip_bloka = (
            "naracija"  # retro uvijek naracija (sigurno, nema HTML za detekciju)
        )

        lek_sys = self._get_lektor_prompt(
            prev_kraj="",
            glosar_injekcija=rel_glosar,
            chapter_summary=chapter_summary,
            tip_bloka=tip_bloka,
        )
        # B11/T4 FIX: šalje očišćeni HTML (samo p/br/em/i/strong/b), ne sirovi
        p_lek = f"Lektoriraj tekst:\n{old_text_prompt}"
        raw_l, _ = await self._call_ai_engine(
            p_lek,
            chunk_idx,
            uloga="LEKTOR",
            filename=file_name,
            sys_override=lek_sys,
            tip_bloka=tip_bloka,
        )
        # B-retro FIX: _smart_extract pravilno parsira JSON {"finalno_polirano": "..."}
        # _agresivno_cisti nije parsiralo JSON → pisalo je raw JSON u .chk
        finalno = _smart_extract(raw_l) if raw_l else old_text_raw

        # T4 VALIDATOR (A1.2): HTML struktura ne smije biti izgubljena.
        # Gubitak = <p> < 80% ili class= < 50% u odnosu na original → čuvaj original.
        _h_p_old = len(re.findall(r"<p[\s>]", old_text_raw))
        _h_p_new = len(re.findall(r"<p[\s>]", finalno))
        _h_cls_old = old_text_raw.count("class=")
        _h_cls_new = finalno.count("class=")
        _html_loss = (
            (_h_p_old > 0 and _h_p_new < _h_p_old * 0.8)
            or (_h_cls_old > 0 and _h_cls_new < _h_cls_old * 0.5)
        )
        if _html_loss:
            self.log(
                f"[{file_name}] Blok {chunk_idx}: ⚠️ RETRO_HTML_LOSS "
                f"(<p>: {_h_p_old}→{_h_p_new}, class=: {_h_cls_old}→{_h_cls_new}) "
                f"— čuvam original.",
                "warning",
            )
            finalno = old_text_raw
        elif _HTML_TAG_RE.search(old_text_raw) and not _HTML_TAG_RE.search(finalno):
            paras = [p.strip() for p in re.split(r"\n{2,}", finalno) if p.strip()]
            finalno = (
                "\n".join(f"<p>{p}</p>" for p in paras)
                if paras
                else f"<p>{finalno}</p>"
            )

        # B12 FIX: GUARDIAN i POLISH samo ako lektor zaista nešto promijenio
        # i ako tekst nije haluciniran
        lektor_promjenio = raw_l and (finalno.strip() != old_text_prompt.strip())
        lektor_halucinacija = _detektuj_halucinaciju(old_text_cist, finalno, "RETRO")

        if lektor_promjenio and not lektor_halucinacija:
            guard_raw, _ = await self._call_ai_engine(
                finalno, chunk_idx, uloga="GUARDIAN", filename=file_name
            )
            if guard_raw:
                g_cist = _agresivno_cisti(guard_raw)
                # Prihvati guardian samo ako nije halucinacija
                if not _detektuj_halucinaciju(finalno, g_cist, "RETRO"):
                    finalno = g_cist

            # POLISH samo ako je lektor + guardian prošao validaciju
            polish_raw, _ = await self._call_ai_engine(
                finalno, chunk_idx, uloga="POLISH", filename=file_name
            )
            if polish_raw:
                p_cist = _agresivno_cisti(polish_raw)
                if not _detektuj_halucinaciju(finalno, p_cist, "RETRO"):
                    finalno = p_cist
        elif not lektor_promjenio:
            self.log(
                f"[{file_name}] Blok {chunk_idx}: ℹ️ Lektor nije promijenio tekst — "
                f"GUARDIAN/POLISH preskočeni.",
                "tech",
            )
        elif lektor_halucinacija:
            self.log(
                f"[{file_name}] Blok {chunk_idx}: ⚠️ Halucinacija detekovana — "
                f"čuvam originalni tekst.",
                "warning",
            )
            finalno = old_text_raw  # vrati original ako halucinacija

        # T4 VALIDATOR (A1.2b): GUARDIAN/POLISH ne smiju izgubiti HTML strukturu.
        _g_p_new = len(re.findall(r"<p[\s>]", finalno))
        _g_cls_new = finalno.count("class=")
        if (
            (_h_p_old > 0 and _g_p_new < _h_p_old * 0.8)
            or (_h_cls_old > 0 and _g_cls_new < _h_cls_old * 0.5)
        ):
            self.log(
                f"[{file_name}] Blok {chunk_idx}: ⚠️ RETRO_HTML_LOSS_POST "
                f"(<p>: {_h_p_old}→{_g_p_new}, class=: {_h_cls_old}→{_g_cls_new}) "
                f"— čuvam original.",
                "warning",
            )
            finalno = old_text_raw

        # P07: prazan ili jako skracen rezultat ne smije pregaziti stari blok
        if not _novi_tekst_je_siguran(old_text_raw, finalno):
            self.log(
                f"[{file_name}] Blok {chunk_idx}: ⚠️ RETRO_PRAZAN_ILI_SKRACEN "
                f"— ostaje stari tekst.",
                "warning",
            )
            continue

        # RETRO_OCJENE: prethodna ocjena bloka (retro je ne smije pogorsati)
        _stem_ro = chk.stem
        for _suf_ro in (".prevod", ".lektura"):
            if _stem_ro.endswith(_suf_ro):
                _stem_ro = _stem_ro[: -len(_suf_ro)]
        _prev_ro = None
        try:
            _qs_ro = chk_dir / "quality_scores.json"
            if _qs_ro.exists():
                _v_ro = json.loads(_qs_ro.read_text("utf-8")).get(_stem_ro)
                if isinstance(_v_ro, dict):
                    _v_ro = _v_ro.get("score")
                if isinstance(_v_ro, (int, float)):
                    _prev_ro = float(_v_ro)
        except Exception:
            _prev_ro = None
        _meta_ro = {}
        _qa_ok_ro = False

        ocjena = await _scoruj_kvalitetu(
            finalno,
            self._call_ai_engine,
            chunk_idx,
            file_name,
            self_obj=self,
            stari_tekst=old_text_raw,
            tip_ocjenjivanja="relektura",
            meta_out=_meta_ro,
        )

        if ocjena is None or not isinstance(ocjena, (int, float)):
            from core.quality import _izracunaj_heuristicki_score

            ocjena, _ = _izracunaj_heuristicki_score(finalno)

        ocjena = round(float(max(1.0, min(10.0, ocjena))), 1)

        # FIX: QA retry — ako je ocjena ispod _RETRO_QA_THRESHOLD (= _QUALITY_RESCUE_THRESHOLD), pokušaj sa feedbackom (isto kao regular)
        if ocjena < _RETRO_QA_THRESHOLD:
            try:
                from processing.workers import _retry_s_feedbackom

                _qa_dict = {
                    "ukupno": ocjena,
                    "razlog": "; ".join(_izracunaj_heuristicki_score(finalno)[1]),
                }
                res_novi, qa_novi, uspjeh = await asyncio.to_thread(
                    _retry_s_feedbackom,
                    self, finalno, old_text_cist, _qa_dict, self.fleet, chunk_idx,
                )
                if isinstance(qa_novi, dict):
                    novi_score = float(qa_novi.get("ukupno", 0))
                else:
                    novi_score = float(qa_novi) if qa_novi else 0.0
                _t_old = len(re.sub(r"<[^>]+>", "", finalno).strip())
                _t_new = len(re.sub(r"<[^>]+>", "", res_novi or "").strip())
                _rp_old = len(re.findall(r"<p[\s>]", finalno))
                _rp_new = len(re.findall(r"<p[\s>]", res_novi or ""))
                _retry_ok = (
                    _t_old > 0
                    and _t_new >= _t_old * 0.9
                    and (_rp_old == 0 or _rp_new >= _rp_old * 0.8)
                )
                if res_novi and _retry_ok and (uspjeh or novi_score > ocjena):
                    finalno = res_novi
                    _qa_ok_ro = True
                    ocjena = round(float(max(1.0, min(10.0, novi_score))), 1)
                    self.log(
                        f"[{file_name}] Blok {chunk_idx}: 🔁 QA retry poboljšao "
                        f"{_qa_dict['ukupno']:.1f} → {ocjena:.1f}",
                        "info",
                    )
                else:
                    self.log(
                        f"[{file_name}] Blok {chunk_idx}: ⚠️ QA retry bez poboljšanja "
                        f"(ostaje {ocjena:.1f}/10)",
                        "warning",
                    )
            except Exception as _e:
                self.log(f"⚠️ QA retry greška: {_e}", "warning")

        # RETRO_OCJENE: bez AI ocjene ili s losijom ocjenom ostaje stari tekst i stara ocjena
        if _prev_ro is not None and (
            (_meta_ro.get("status") == "heur_only" and not _qa_ok_ro)
            or ocjena < _prev_ro
        ):
            self.log(
                f"[{file_name}] Blok {chunk_idx}: ↩️ Retro nije poboljšao "
                f"({ocjena:.1f} prema {_prev_ro:.1f}) — ostaje stari tekst",
                "info",
            )
            self._quality_scores[_stem_ro] = _prev_ro
            if "quality_scores" not in self.shared_stats:
                self.shared_stats["quality_scores"] = {}
            self.shared_stats["quality_scores"][_stem_ro] = _prev_ro
            if stems_whitelist is not None and "refix_scores" in self.shared_stats:
                self.shared_stats["refix_scores"][chk.stem] = _prev_ro
            continue

        # F0.31: skini .prevod/.lektura iz imena pre upisa ocene
        _clean_name = _clean_stem(chk)
        
        self._quality_scores[_clean_name] = ocjena
        if "quality_scores" not in self.shared_stats:
            self.shared_stats["quality_scores"] = {}
        self.shared_stats["quality_scores"][_clean_name] = ocjena
        # Ako smo u selektivnom modu (stems_whitelist), pratimo ocjene relekture zasebno
        if stems_whitelist is not None and "refix_scores" in self.shared_stats:
            self.shared_stats["refix_scores"][chk.stem] = ocjena

        # B2 FIX: per-blok flush — zaštita od pada u sredini retro obrade
        try:
            _qs_cache_now = chk_dir / "quality_scores.json"
            _existing_now = {}
            if _qs_cache_now.exists():
                with contextlib.suppress(Exception):
                    _existing_now = json.loads(_qs_cache_now.read_text("utf-8"))
            # Normalizuj sve na float prije upisa (B1 compat)
            for _k, _v in list(_existing_now.items()):
                if isinstance(_v, dict) and "score" in _v:
                    _existing_now[_k] = float(_v["score"])
                elif isinstance(_v, (int, float)):
                    _existing_now[_k] = float(_v)
            _existing_now.update({k: float(v) for k, v in self._quality_scores.items()})
            _tmp_qs = _qs_cache_now.with_suffix(".tmp")
            _tmp_qs.write_text(
                json.dumps(_existing_now, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            _tmp_qs.replace(_qs_cache_now)
        except Exception as _flush_err:
            self.log(f"⚠️ Per-blok QS flush greška: {_flush_err}", "warning")

        finalno = _post_process_tipografija(finalno)

        # Primijeni kalkovi + rod korekcije i na retro rezultatu
        if _KALKOVI_RETRO_OK and _kalkovi_engine_retro is not None:
            try:
                glosar_r = {}
                if hasattr(self, "book_context") and self.book_context:
                    glosar_r = getattr(self.book_context, "glosar", {})
                finalno_k, _ = _kalkovi_engine_retro.primijeni(
                    finalno, glosar=glosar_r, blok_id=chk.stem
                )
                if finalno_k and len(finalno_k.strip()) > 10:
                    finalno = finalno_k
            except Exception:
                logger.exception("[C1_http] retro: greška (vidi traceback)")

        if _ROD_DETEKTOR_OK and _rod_detektor_singleton is not None:
            try:
                knjiga_id_r = (
                    getattr(self, "clean_book_name", "") or chk.stem.split("_blok_")[0]
                )
                glosar_rod_r = _izvuci_glosar_rod(self)
                finalno_r, n_rod = _rod_detektor_singleton.primijeni(
                    finalno, knjiga_id=knjiga_id_r, glosar_rod=glosar_rod_r
                )
                if n_rod and finalno_r and len(finalno_r.strip()) > 10:
                    finalno = finalno_r
            except Exception:
                logger.exception("[C1_http] retro: greška (vidi traceback)")

        # P07: zadnja provjera prije upisa (retry, tipografija i kalkovi)
        if not _novi_tekst_je_siguran(old_text_raw, finalno):
            self.log(
                f"[{file_name}] Blok {chunk_idx}: ⚠️ RETRO_PRAZAN_PRIJE_UPISA "
                f"— upisujem stari tekst.",
                "warning",
            )
            finalno = old_text_raw

        finalno, _poruka_c = _cuvar_upisa(old_text_raw, finalno)
        if _poruka_c:
            self.log(f"[{file_name}] Blok {chunk_idx}: {_poruka_c}", "warning")

        # F0.31b: upisi finalni tekst u pravi .chk, ne u .prevod.chk
        _final_chk = chk.with_name(_clean_name + ".chk")
        self._atomic_write(_final_chk, finalno)
        self.log(
            f"[{file_name}] Blok {chunk_idx}: ✅ Retro | score: {ocjena:.1f}/10",
            "info",
        )

    # ── Spremi scores na disk ────────────────────────────────────────────────
    qs_cache = chk_dir / "quality_scores.json"
    existing_scores = {}
    if qs_cache.exists():
        with contextlib.suppress(Exception):
            existing_scores = json.loads(qs_cache.read_text("utf-8"))
    existing_scores.update(self._quality_scores)

    cleaned_scores = {}
    for k, v in existing_scores.items():
        if isinstance(v, dict) and "score" in v:
            cleaned_scores[k] = float(v["score"])
        elif isinstance(v, (int, float)) and v is not None:
            cleaned_scores[k] = float(v)

    self._atomic_write(
        qs_cache,
        json.dumps(cleaned_scores, ensure_ascii=False, indent=2),
    )

    # Finalizacija
    # N-FIX: U RETRO/REFIX modu engine se inicijalizira svježe — html_files = [].
    # Bez popunjavanja html_files, toc_entries ostaje prazan → NCX dobija 0 poglavlja.
    # Popuni html_files iz work_dir i resetiraj toc_entries prije dropcap/toc petlje.
    if not self.html_files and self.work_dir.exists():
        from core.natural_sort import natural_sort_key

        self.html_files = sorted(
            [
                f
                for f in self.work_dir.rglob("*")
                if f.suffix.lower() in {".html", ".htm", ".xhtml"}
                and "checkpoints" not in f.parts
            ],
            key=natural_sort_key,
        )
    self.toc_entries = []
    html_files = getattr(self, "html_files", [])
    for hf in html_files:
        try:
            soup = BeautifulSoup(hf.read_text("utf-8"), "html.parser")
            self.apply_dropcap_and_toc(soup, hf)
            atomic_write_text(hf, str(soup), encoding="utf-8")
        except Exception:
            logger.exception("[C1_kriticno] retro: greška (vidi traceback)")

    self.generate_ncx()
    self.finalize()
    self.log("🎉 Retro obrada završena!", "system")


# R1 FIX: Whitelist fajlova koji legitimno sadrže engleski
# (naslovnica, bibliografija, sadržaj, copyright, kolofon)
_WHITELIST_STEMS_PREFIXES = (
    "01_halftitle",
    "02_titlepage",
    "03_otherbyauthor",
    "04_copyright",
    "05_dedication",
    "06_contents",
    "07_",  # intro/predgovor obično ok
    "halftitle",
    "titlepage",
    "otherbyauthor",
    "copyright",
    "dedication",
    "contents",
    "toc",
    "colophon",
    "abouttheauthor",
    "otherrecommendations",
)


def _je_whitelisted(stem: str) -> bool:
    """R1 FIX: Vraća True za fajlove koji legitimno sadrže engleski."""
    low = stem.lower()
    return any(low.startswith(pfx) for pfx in _WHITELIST_STEMS_PREFIXES)


async def mark_for_review(self, score_threshold: float = _QUALITY_RESCUE_THRESHOLD):
    """
    B14 FIX: Iterira samo finalne .chk fajlove (ne .prevod.chk, .lektura.chk).
    R1 FIX: Whitelist za naslovnicu/bibliografiju/sadržaj — ne flaguj EN ostatak.
    R2 FIX: EN threshold 0.05→0.10, severity razlikovanje score vs heuristic.
    REVIZIJA: spaja s postojecim human_review.json po stemu (zapisi koje je pipeline
    upisao preko _hr_oznaci ostaju); dijalog se provjerava na golom tekstu, ne na sirovom HTML-u.
    """
    from utils.chk_pregled import (
        finalni_chk,
        ocjene_iz,
        plain_iz_html,
        spoji_review,
        tekst_iz_chk,
        ucitaj_review,
    )

    chk_dir = _get_checkpoint_dir(self)
    review_list = []
    scores = ocjene_iz(chk_dir)
    finalni = finalni_chk(chk_dir)
    _navodnici = ('"', "„", "“", "”", "»", "«")
    _crtice = ("—", "–", "―")
    _glagoli = ("reče", "rekla", "rekao", "upita", "odgovori", "viknu")

    for chk_file in finalni:
        try:
            raw = chk_file.read_text("utf-8", errors="replace")
            try:
                text = tekst_iz_chk(raw)
            except Exception:
                text = raw
            text = re.sub(r"<!--\s*chunk_sha[^>]*-->\s*\n?", "", text or "")
            plain = plain_iz_html(text)
            needs_review = False
            reason = []
            whitelisted = _je_whitelisted(chk_file.stem)

            qs = scores.get(chk_file.stem, None)
            # Score ispod threshold — uvijek flaguj bez obzira na whitelist
            if qs is not None and qs < score_threshold:
                needs_review = True
                reason.append(f"Score: {qs:.1f}/10")

            # R1+R2 FIX: EN ostatak — preskoci whitelistane, threshold 0.10
            if not whitelisted:
                en_score = _detektuj_en_ostatke(text)
                if en_score > 0.10:
                    needs_review = True
                    reason.append(f"Engleski ostatak: {en_score:.0%}")

            if len(plain) < 50:
                needs_review = True
                reason.append("Prekratak tekst")

            # Dijalog: navodnici u golom tekstu, bez crtice, uz glagol govorenja
            if not whitelisted:
                n_nav = sum(plain.count(q) for q in _navodnici)
                if n_nav >= 2 and not any(c in plain for c in _crtice):
                    low = plain.lower()
                    if any(g in low for g in _glagoli):
                        needs_review = True
                        reason.append("Dijalog bez em-crtice")

            if needs_review:
                review_list.append(
                    {
                        "file": chk_file.name,
                        "stem": chk_file.stem,
                        "score": qs,
                        "reason": "; ".join(reason),
                        "severity": "score"
                        if (qs is not None and qs < score_threshold)
                        else "heuristic",
                        "preview": plain[:120].replace("\n", " ") + "...",
                        "izvor": "retro",
                    }
                )
        except Exception:
            logger.exception("[C1_http] retro.py mark_for_review blok")

    try:
        from processing.pipeline import _QS_LOCK as _hr_lock
    except Exception:
        _hr_lock = contextlib.nullcontext()
    review_path = chk_dir / "human_review.json"
    with _hr_lock:
        spojeno = spoji_review(ucitaj_review(chk_dir), review_list)
        self._atomic_write(
            review_path,
            json.dumps(spojeno, ensure_ascii=False, indent=2),
        )
    self.log(
        f"📋 {len(review_list)} chunkova označeno za reviziju "
        f"(od {len(finalni)} finalnih .chk fajlova; ukupno u popisu {len(spojeno)})",
        "system",
    )
    return spojeno


def retroaktivna_rod_korekcija(
    self,
    samo_loše: bool = False,
    bad_threshold: float = _QUALITY_RESCUE_THRESHOLD,
) -> dict:
    """
    Deterministička retroaktivna korekcija miješanja roda nad svim .chk fajlovima.
    Ne koristi AI — samo rod_detektor + kalkovi engine.
    Brza alternativa punom retro pipelinu za rod probleme.

    Args:
        samo_loše:     Ako True, obrađuje samo blokove s lošim quality scoreom.
        bad_threshold: Threshold ispod kojeg je blok 'loš' (default: _QUALITY_RESCUE_THRESHOLD iz core.quality).

    Returns:
        {
            "obradjeno": int,
            "korigovano": int,
            "korekcija_ukupno": int,
            "po_fajlu": {stem: int}
        }
    """
    if not _ROD_DETEKTOR_OK or _rod_detektor_singleton is None:
        self.log("⚠️ [retro_rod] RodDetektor nije dostupan — preskačem", "warning")
        return {"obradjeno": 0, "korigovano": 0, "korekcija_ukupno": 0, "po_fajlu": {}}

    chk_dir = _get_checkpoint_dir(self)
    svi_chk = sorted(f for f in chk_dir.glob("*.chk") if _je_finalni_chk(f))

    if not svi_chk:
        self.log("❌ [retro_rod] Nema finalnih .chk fajlova", "error")
        return {"obradjeno": 0, "korigovano": 0, "korekcija_ukupno": 0, "po_fajlu": {}}

    # Filtriranje po quality scoreu (opcionalno)
    if samo_loše:
        qs_cache = chk_dir / "quality_scores.json"
        scores = {}
        if qs_cache.exists():
            try:
                raw = json.loads(qs_cache.read_text("utf-8"))
                for k, v in raw.items():
                    scores[k] = float(v["score"]) if isinstance(v, dict) else float(v)
            except Exception:
                logger.warning("[C2_parse] retro: blok nije moguće pročitati")
        ciljani = [c for c in svi_chk if scores.get(c.stem, 10.0) < bad_threshold]
        self.log(
            f"[retro_rod] Selektivni mod: {len(ciljani)}/{len(svi_chk)} blokova "
            f"(score < {bad_threshold})",
            "system",
        )
    else:
        ciljani = svi_chk

    if not ciljani:
        self.log("✅ [retro_rod] Nema blokova za rod korekciju", "system")
        return {"obradjeno": 0, "korigovano": 0, "korekcija_ukupno": 0, "po_fajlu": {}}

    # Izvuci glosar rod info iz book_context (ako postoji)
    glosar_rod: dict[str, str] = _izvuci_glosar_rod(self)

    knjiga_id = getattr(self, "clean_book_name", "") or "knjiga"

    # Delegiraj batch_primijeni rod_detektoru
    self.log(
        f"🔄 [retro_rod] Pokretanje deterministike rod korekcije: "
        f"{len(ciljani)} blokova, knjiga='{knjiga_id}'",
        "system",
    )
    statistika = _rod_detektor_singleton.batch_primijeni(
        chk_fajlovi=ciljani,
        knjiga_id=knjiga_id,
        glosar_rod=glosar_rod,
        log_fn=self.log,
    )

    # Primijeni i kalkovi engine retroaktivno (uz rod korekciju)
    if _KALKOVI_RETRO_OK and _kalkovi_engine_retro is not None:
        bc = getattr(self, "book_context", None)
        glosar_k = getattr(bc, "glosar", {}) if bc else {}
        n_kalkovi = 0
        for chk in ciljani:
            try:
                tekst_orig = chk.read_text("utf-8", errors="ignore")
                tekst_kor, n = _kalkovi_engine_retro.primijeni(
                    tekst_orig, glosar=glosar_k, blok_id=chk.stem
                )
                if n and tekst_kor and tekst_kor != tekst_orig and len(tekst_kor.strip()) > 10:
                    tmp = chk.with_suffix(".kal_tmp")
                    tmp.write_text(tekst_kor, encoding="utf-8")
                    tmp.replace(chk)
                    n_kalkovi += n
            except Exception:
                logger.exception("[C1_kriticno] retro: greška (vidi traceback)")
        if n_kalkovi:
            self.log(
                f"[retro_rod] Kalkovi engine: {n_kalkovi} dodatnih zamjena", "tech"
            )

    return statistika


async def send_to_fix(self, score_threshold: float = _QUALITY_RESCUE_THRESHOLD):
    """
    Automatski ispravlja blokove s lošim scoreom.
    """
    chk_dir = _get_checkpoint_dir(self)

    qs_cache = chk_dir / "quality_scores.json"
    scores = {}
    if qs_cache.exists():
        try:
            raw = json.loads(qs_cache.read_text("utf-8"))
            for k, v in raw.items():
                if isinstance(v, (int, float)):
                    scores[k] = float(v)
                elif isinstance(v, dict) and "score" in v:
                    scores[k] = float(v["score"])
        except Exception:
            logger.warning("[C2_parse] retro: blok nije moguće pročitati")

    # B14 FIX: samo finalni fajlovi
    losi = [
        chk
        for chk in sorted(chk_dir.glob("*.chk"))
        if _je_finalni_chk(chk) and scores.get(chk.stem, 10.0) < score_threshold
    ]

    if not losi:
        self.log(
            f"✅ Nema blokova s scoreom < {score_threshold} — ništa za ispraviti.",
            "info",
        )
        return 0

    self.log(
        f"🔧 send_to_fix: {len(losi)} blokova s lošim scoreom → retro obrada (stari tekst ostaje dok novi nije siguran)",
        "system",
    )

    # P07: .chk se NE brise prije obrade (pad usred obrade je gubio blokove);
    # retro ga prepisuje tek kad je novi tekst siguran i nije losiji.
    await retroaktivna_relektura_v10(
        self,
        stems_whitelist=[_ocisti_stem(chk) for chk in losi],
        bad_threshold=score_threshold,
    )

    return len(losi)


def _clean_stem(chk_path):
    """Ime bloka bez nastavka .prevod ili .lektura."""
    s = chk_path.stem
    if s.endswith(".prevod"):
        s = s[:-7]
    if s.endswith(".lektura"):
        s = s[:-8]
    return s
