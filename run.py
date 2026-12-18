from utils.file_utils import atomic_write_text
import logging
logger = logging.getLogger(__name__)
#!/usr/bin/env python3
# run.py — Booklyfi V10.2  PATCH v4
# Auto-detekcija moda: PREVOD | LEKTURA | AUTO-RETRO
# Checkpoint putanja: CHECKPOINT_BASE_DIR/_skr_X (nova centralna lokacija)
#
#      unutar async konteksta — bez nested asyncio.run()

import asyncio
import contextlib
import json
import shutil
import zipfile
from pathlib import Path

from bs4 import BeautifulSoup

from core.engine import SkriptorijAllInOne
from epub.parser import (
    _ocisti_epub_html,
    _strip_json_artifacts_from_html,
    _ukloni_inline_stilove,
    _zamijeni_epub_css,
)
from utils.checkpoint_cleaner import _no_cisti_chk_fajlove

try:
    import mobi

    HAS_MOBI = True
except ImportError:
    HAS_MOBI = False


def _ucitaj_quality_scores(engine, sharedstats):
    """Učitaj quality_scores.json u shared_stats pri startu sesije."""
    try:
        qs_path = engine.checkpoint_dir / "quality_scores.json"
        if qs_path.exists():
            qs = json.loads(qs_path.read_text("utf-8"))
            if "quality_scores" not in sharedstats:
                sharedstats["quality_scores"] = {}
            sharedstats["quality_scores"].update(qs)
            engine.log(
                f"📊 Učitani quality scores: {len(qs)} blokova iz prethodne sesije",
                "system",
            )
            return qs
    except Exception as e:
        engine.log(f"⚠️ Quality scores učitavanje palo: {e}", "warning")
    return {}


def _save_book_analysis(engine, mode: str) -> None:
    """2026-10-23: upisi knjiga_mode u book_analysis.json za sledeci restart."""
    try:
        import json

        ba_path = engine.checkpoint_dir / "book_analysis.json"
        existing = {}
        if ba_path.exists():
            try:
                existing = json.loads(ba_path.read_text("utf-8"))
            except Exception:
                existing = {}
        existing["knjiga_mode"] = mode
        atomic_write_text(ba_path, json.dumps(existing, ensure_ascii=False, indent=2), "utf-8")
    except Exception:
        logger.exception("[C1_kriticno] run.py:69 Exception")


def _ocjena_broj(v, zadano=0.0):
    """P29: ocjena bloka kao broj; podrzava float (AI) i dict (ljudski ispravak)."""
    try:
        if isinstance(v, dict):
            v = v.get("score")
        return float(v)
    except (TypeError, ValueError):
        return float(zadano)


def _only_files_skup() -> set:
    """P29: BOOKLYFI_ONLY_FILES kao skup imena (prazno = obradi sve)."""
    import os as _os_of2

    return {
        x.strip()
        for x in _os_of2.environ.get("BOOKLYFI_ONLY_FILES", "").split(",")
        if x.strip()
    }


async def _obradi_poglavlje(engine, hf, i, ukupno):
    """P29: jedno poglavlje za obje petlje (normalna i AUTO-RETRO).

    Pad poglavlja se logira i ne prekida knjigu. Vraca True ako je poglavlje uspjelo.
    """
    engine.log(f"📄 Poglavlje {i}/{ukupno}: {hf.name}", "system")
    try:
        await engine.process_single_file_worker(hf)
        engine.buildlive_epub()
        engine._chapters_processed += 1
    except Exception as e:
        logger.exception("[P29] poglavlje %s palo", hf.name)
        engine.log(
            f"⚠️ Poglavlje {hf.name} palo: {type(e).__name__}: {e} — nastavljam sa sljedećim",
            "warning",
        )
        return False
    interval = max(1, int(getattr(engine, "GLOSAR_UPDATE_INTERVAL", 1) or 1))
    if engine._chapters_processed % interval == 0:
        try:
            tekst_pog = hf.read_text("utf-8", errors="ignore")
            await engine._inkrementalna_analiza_glosara(tekst_pog, hf.name)
        except Exception as e:
            engine.log(f"⚠️ Glosar update pao: {e}", "warning")
    return True


def _javi_neuspjela(engine, sharedstats, imena):
    """P29: ako su poglavlja pala, zavrsno oblikovanje se preskace (EPUB bi imao neprevedena poglavlja)."""
    prvih = ", ".join(imena[:10]) + ("..." if len(imena) > 10 else "")
    engine.log(
        f"❌ {len(imena)} poglavlja nisu obrađena: {prvih}. Završno oblikovanje preskočeno; "
        "pokreni knjigu ponovo (checkpointi su sačuvani).",
        "error",
    )
    sharedstats["status"] = f"GREŠKA: {len(imena)} poglavlja nisu obrađena"


def _odredi_strategiju(engine, html_files, scores: dict) -> str:
    """
    Određuje strategiju obrade na osnovu:
      1. Je li knjiga EN ili HR/BS → PREVOD ili LEKTURA
      2. Koliko loših blokova postoji u cache-u → AUTO-RETRO

    Vraća: "PREVOD" | "LEKTURA" | "AUTO-RETRO"
    """
    from core.quality import _QUALITY_RESCUE_THRESHOLD

    if scores:
        # FIX: podrška za oba formata — float (AI) i dict (human edit)
        def _get_score(v):
            if isinstance(v, (int, float)):
                return float(v)
            if isinstance(v, dict):
                return _ocjena_broj(v)
            return 0.0

        losi = [v for v in scores.values() if _get_score(v) < _QUALITY_RESCUE_THRESHOLD]
        pct_losi = len(losi) / len(scores) if scores else 0

        if pct_losi > 0.30 and __import__("os").environ.get("BOOKLYFI_AUTO_RETRO") == "1":
            engine.log(
                f"🔁 AUTO-RETRO detekcija: {len(losi)}/{len(scores)} blokova "
                f"lošeg kvaliteta ({pct_losi:.0%}) → pokrecemo retro re-lekturu",
                "system",
            )
            return "AUTO-RETRO"

    # BUG #2 FIX: Ne pozivati _detect_knjiga_mode() kad postoji dovoljan broj
    # checkpointa koji pokrivaju sesiju. HTML je tada već preveden/lektoriran —
    # detekcija na njemu vraća POGRIJEŠAN rezultat (EN tekst je bio prepisan
    # ekstrakcijom, ili checkpointi pokazuju da je knjiga već u naprednoj fazi).
    chk_count = len(list(engine.checkpoint_dir.glob("*.chk")))
    n_html = len(html_files)
    # Prag: ako checkpointi pokrivaju ≥ 20% blokova, jezik je već poznat iz
    # prethodne sesije → koristimo mode koji je engine možda sačuvao, ili
    # defaultujemo na PREVOD (konzervativnija opcija — main_loop će skipovati
    # već obrađene blokove bez obzira na mode).
    if chk_count > 0 and n_html > 0 and chk_count >= max(1, int(n_html * 0.20)):
        # Pokušaj učitati sačuvani mode iz book_analysis.json
        saved_mode = None
        try:
            import json as _json

            ba_path = engine.checkpoint_dir / "book_analysis.json"
            if ba_path.exists():
                ba = _json.loads(ba_path.read_text("utf-8"))
                saved_mode = ba.get("knjiga_mode") or ba.get("mode")
        except Exception:
            logger.exception("[C1_kriticno] run.py:123 Exception")

        # _L22_: EN izvor (checkpoints/izvor_en) ima prednost nad spremljenim modom
        try:
            from core.mode_detekcija import mode_iz_izvora_en as _m_en_f

            _m_en = _m_en_f(engine.checkpoint_dir)
        except Exception:
            _m_en = None
        if _m_en in ("PREVOD", "LEKTURA") and _m_en != saved_mode:
            engine.log(
                f"💾 Nastavak sesije: spremljeni mod '{saved_mode}' ne odgovara EN izvoru "
                f"→ '{_m_en}'",
                "warning",
            )
            _save_book_analysis(engine, _m_en)
            saved_mode = _m_en

        if saved_mode in ("PREVOD", "LEKTURA"):
            # 2026-10-23 FIX: override PREVOD ako filename sadrzi PREVEDENO
            book_name = (
                engine.book_path.name.upper() if hasattr(engine, "book_path") else ""
            )
            if saved_mode == "PREVOD" and "PREVEDENO" in book_name:
                engine.log(
                    "💾 Nastavak sesije: saved_mode='PREVOD' ali filename "
                    "sadrzi 'PREVEDENO' → override na LEKTURA",
                    "warning",
                )
                _save_book_analysis(engine, "LEKTURA")
                return "LEKTURA"
            engine.log(
                f"💾 Nastavak sesije: {chk_count} checkpointa pronađeno — "
                f"koristim sačuvani mode '{saved_mode}' (preskačem detekciju).",
                "system",
            )
            return saved_mode
        # 2026-10-23 FIX: filename heuristika umesto default PREVOD
        book_name = (
            engine.book_path.name.upper() if hasattr(engine, "book_path") else ""
        )
        if "PREVEDENO" in book_name:
            engine.log(
                f"💾 Nastavak sesije: {chk_count} checkpointa — "
                f"filename sadrzi 'PREVEDENO' → LEKTURA",
                "system",
            )
            _save_book_analysis(engine, "LEKTURA")
            return "LEKTURA"
        # Probaj detekciju iz html_files
        try:
            try:
                from core.mode_detekcija import mode_iz_izvora_en as _m_en_f2

                detected = _m_en_f2(engine.checkpoint_dir)
            except Exception:
                detected = None
            if detected is None:
                detected = engine._detect_knjiga_mode(html_files, n_files=5)
            engine.log(
                f"💾 Nastavak sesije: {chk_count} checkpointa — "
                f"detektovano '{detected}' iz html_files",
                "system",
            )
            if detected not in ("PREVOD", "LEKTURA"):
                engine.log(f"⚠️ Detekcija vratila '{detected}' — default PREVOD", "warning")
                detected = "PREVOD"
            _save_book_analysis(engine, detected)
            return detected
        except Exception as e:
            engine.log(
                f"⚠️  Detekcija pala ({e}) — default PREVOD",
                "warning",
            )
            return "PREVOD"

    # Svježa sesija (nema checkpointa) — detektuj jezik knjige
    try:
        knjiga_mode = engine._detect_knjiga_mode(html_files, n_files=5)
    except Exception as e:
        logger.exception("[P29] detekcija nacina pala")
        engine.log(f"⚠️ Detekcija pala ({e}) — default PREVOD", "warning")
        return "PREVOD"
    if knjiga_mode not in ("PREVOD", "LEKTURA"):
        engine.log(f"⚠️ Detekcija vratila '{knjiga_mode}' — default PREVOD", "warning")
        return "PREVOD"
    return knjiga_mode  # "PREVOD" ili "LEKTURA"


def _pametni_reset_cachea(engine, scores: dict, sharedstats):
    """
    Reset ne briše SVE — briše SAMO blokove s lošim scoreom.
    Blokovi dobrog kvaliteta ostaju u cache-u.
    """
    from core.quality import _QUALITY_RESCUE_THRESHOLD

    if not scores:
        return 0

    chk_dir = engine.checkpoint_dir
    losi = [
        chk
        for chk in chk_dir.glob("*.chk")
        if _ocjena_broj(scores.get(chk.stem), 10.0) < _QUALITY_RESCUE_THRESHOLD
    ]

    if not losi:
        engine.log(
            "✅ Svi cache blokovi dobrog kvaliteta — zadržavamo cache.", "system"
        )
        return 0

    for chk in losi:
        with contextlib.suppress(Exception):
            chk.unlink()

    for chk in losi:
        sharedstats.get("quality_scores", {}).pop(chk.stem, None)

    # FIX: writeback quality_scores na disk odmah nakon brisanja loših blokova.
    # Bez ovoga: disk JSON i dalje ima stare ocjene → sljedeća sesija ih učita
    # → _pametni_reset_cachea ih opet pobriše iz memorije → blokovi bez ocjene.
    try:
        import json as _json

        qs_path = engine.checkpoint_dir / "quality_scores.json"
        trenutni_qs = sharedstats.get("quality_scores", {})
        if qs_path.exists():
            tmp = qs_path.with_suffix(".tmp")
            tmp.write_text(
                _json.dumps(trenutni_qs, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            tmp.replace(qs_path)
            engine.log(
                f"💾 Quality scores ažurirani na disku: {len(trenutni_qs)} blokova ostalo",
                "tech",
            )
    except Exception as _e:
        engine.log(f"⚠️ Quality scores writeback pao: {_e}", "warning")

    engine.log(
        f"🧹 Pametni reset: obrisano {len(losi)} loših blokova "
        f"(dobri ostaju u cache-u)",
        "system",
    )
    return len(losi)


def _verifier_ponovni_prolaz(engine):
    """R9-20: jedan ponovni prolaz neprovjerenih blokova prije zavrsnog oblikovanja."""
    try:
        from processing.verifier_hook import ponovni_prolaz
        asyncio.run(ponovni_prolaz(engine))
    except Exception:
        logger.exception("[R9-20] ponovni prolaz")


def _obrada_karantene_kraj_knjige(engine) -> None:
    """
    Poziva se na kraju obrade svake knjige.
    1. DinamickiValidator: provjerava sve kandidate i promovira/odbija
    2. DinamickiPromoter: upisuje potvrđene u dinamicki_lista.py
    3. Ako su novi kalkovi promovirani, hot-reload kalkovi_engine

    P22: automatska promocija je UGAŠENA po zadanom. Detektor ne zna zamjenu, a nitko ne
    postavlja status 'potvrden', pa lanac ne može ništa promovirati. Ručno održavana
    dinamicki_lista.py i dalje radi. Uključuje se s BOOKLYFI_DINAMICKI_PROMOCIJA=1.
    """
    import os as _os_dk

    if _os_dk.environ.get("BOOKLYFI_DINAMICKI_PROMOCIJA", "0") != "1":
        engine.log(
            "📊 Kalkovi karantena: automatska promocija ugašena (BOOKLYFI_DINAMICKI_PROMOCIJA=1 je pali)",
            "tech",
        )
        return
    try:
        from core.kalkovi.dinamicki_promoter import DinamickiPromoter
        from core.kalkovi.dinamicki_validator import DinamickiValidator

        validator = DinamickiValidator()
        rez_val = validator.provjeri_sve_kandidate(dry_run=False)

        promoter = DinamickiPromoter()
        rez_prom = promoter.promoviraj(dry_run=False)

        n_prom = len(rez_prom.get("promoviran", []))
        n_val_cekanje = len(rez_val.get("promovirati", []))
        n_val_odbiti = len(rez_val.get("odbiti", []))

        if n_prom:
            # Hot-reload kalkovi_engine s novim patternima
            try:
                from core.kalkovi import reload_dinamicki_kalkove

                n_ukupno = reload_dinamicki_kalkove()
                engine.log(
                    f"🔄 Kalkovi karantena: {n_prom} novih patterna promovirano — "
                    f"engine reloadovan ({n_ukupno} aktivnih patterna)",
                    "system",
                )
            except Exception as e_rel:
                engine.log(f"⚠️ Kalkovi reload pao: {e_rel}", "warning")
        else:
            engine.log(
                f"📊 Kalkovi karantena: {n_val_cekanje} na čekanju, "
                f"{n_val_odbiti} odbijeno — nema novih promocija",
                "tech",
            )

    except Exception as e:
        engine.log(f"⚠️ Karantena obrada pala: {e}", "warning")


def _qa_mjerac_kraj_knjige(engine) -> None:
    """
    M18 (R11c-1): mjerač kvalitete bez AI-a, jednom na kraju knjige.
    Piše qa_baseline_* i qa_trend_* u INPUT_DIR/_logs. Nikad ne smije srušiti obradu.
    Isključuje se s BOOKLYFI_QA=0.
    """
    import os as _os_qa

    if _os_qa.environ.get("BOOKLYFI_QA", "1") == "0":
        return
    try:
        from core.qa_benchmark import qa_benchmark

        rez = qa_benchmark.analiziraj_fajl(
            file_name=Path(engine.book_path).name,
            chk_dir=engine.checkpoint_dir,
        )
        sz = rez.get("summary") or {}
        if sz:
            engine.log(
                f"📏 QA mjerač: {sz['avg_benchmark_score']}/10 na {sz['ukupno_uzoraka']} blokova "
                f"(ekavizmi {sz['pct_ekavizmi']}%, kalkovi {sz['pct_kalkovi']}%, "
                f"tipografija {sz['pct_tipografija']}%, engleski {sz['pct_engleski']}%)",
                "tech",
            )
        else:
            engine.log(f"📏 QA mjerač: {rez.get('greska', 'nema rezultata')}", "tech")
    except Exception as e:
        logger.exception("[M18] QA mjerač pao")
        engine.log(f"⚠️ QA mjerač pao: {e}", "warning")


def _zavrsi_knjigu(engine, sharedstats, auto_retro=False):
    """P28: zajednicki zavrsni koraci za normalni tok i AUTO-RETRO.

    Svaki korak je zasebno zasticen: pad jednog koraka ide u log i ne preskace ostale.
    Ako pukne slaganje EPUB-a (finalize), metapodaci i stilizacija se preskacu jer bi
    radili nad starim ili nepostojecim fajlom. Vraca popis koraka koji su pali.
    """
    sharedstats["status"] = "Završno oblikovanje..."
    greske: list = []

    def _korak(naziv, fn):
        try:
            return fn()
        except Exception as e:
            logger.exception("[P28] završni korak pao: %s", naziv)
            engine.log(f"⚠️ Završni korak '{naziv}' pao: {type(e).__name__}: {e}", "warning")
            greske.append(naziv)
            return None

    def _html_oblikovanje():
        _strip_json_artifacts_from_html(engine.html_files, log_fn=engine.log)
        for hf in engine.html_files:
            try:
                soup = BeautifulSoup(hf.read_text("utf-8"), "html.parser")
                engine.apply_dropcap_and_toc(soup, hf)
                atomic_write_text(hf, str(soup), encoding="utf-8")
            except Exception:
                logger.exception("[C1_kriticno] run.py: oblikovanje poglavlja pao")

    def _ocjene():
        qs = engine.shared_stats.get("quality_scores", {})
        if not qs and hasattr(engine, "_quality_scores"):
            for k, v in engine._quality_scores.items():
                if isinstance(v, (int, float)):
                    qs[k] = float(v)
                elif isinstance(v, dict) and "score" in v:
                    qs[k] = float(v["score"])
        if qs:
            qs_path = engine.checkpoint_dir / "quality_scores.json"
            atomic_write_text(
                qs_path, json.dumps(qs, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            engine.log(f"💾 Quality scores sačuvani: {len(qs)} blokova", "system")

    def _metadata():
        from datetime import datetime as _dt_m
        from zipfile import ZipFile as _ZipM

        from core.metadata import standardizuj_metapodatke

        _of = engine.shared_stats.get("output_file", "")
        if not _of:
            return
        _out = Path(_of)
        if not _out.is_file():
            return
        with _ZipM(_out) as _z:
            _files = {n: _z.read(n) for n in _z.namelist() if not n.endswith("/")}
        _opf = next((n for n in _files if n.endswith(".opf")), None)
        if not _opf:
            return
        _qs = engine.shared_stats.get("quality_scores", {})
        _vals = [v for v in _qs.values() if isinstance(v, (int, float))]
        _avg = sum(_vals) / len(_vals) if _vals else None
        _stats = standardizuj_metapodatke(
            files=_files, opf_path=_opf, epub_path=str(_out),
            translated_at=_dt_m.now().isoformat(timespec="seconds"),
            quality_score=_avg,
            pipeline_version=getattr(engine, "model_name", "V10_TURBO"),
        )
        if _stats.get("ok"):
            import shutil as _sh_m

            _tmp = str(_out) + ".meta.tmp"
            with _ZipM(_tmp, "w") as _z2:
                if "mimetype" in _files:
                    _z2.writestr("mimetype", _files["mimetype"], compress_type=0)
                for _n, _d in _files.items():
                    if _n != "mimetype":
                        _z2.writestr(_n, _d)
            _sh_m.move(_tmp, str(_out))
            engine.log(f"📋 Metadata standardizovani ({_stats['booklyfi_meta_added']} polja)", "tech")

    def _knjiga_mode():
        ba_path = engine.checkpoint_dir / "book_analysis.json"
        ba_data = {}
        if ba_path.exists():
            ba_data = json.loads(ba_path.read_text("utf-8"))
        ba_data["knjiga_mode"] = getattr(engine, "knjiga_mode", None)
        atomic_write_text(
            ba_path, json.dumps(ba_data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        engine.log(f"💾 knjiga_mode '{ba_data['knjiga_mode']}' sačuvan u book_analysis.json", "tech")

    _korak("html", _html_oblikovanje)
    _korak("ncx", engine.generate_ncx)
    _korak("ocjene", _ocjene)
    _korak("finalize", engine.finalize)
    if "finalize" not in greske:
        _korak("metadata", _metadata)
    _korak("karantena", lambda: _obrada_karantene_kraj_knjige(engine))
    _korak("qa", lambda: _qa_mjerac_kraj_knjige(engine))
    if "finalize" not in greske:
        rez = _korak("stilizacija", lambda: _auto_stilizuj(engine.out_path, sharedstats))
        if isinstance(rez, dict) and not rez.get("ok"):
            greske.append("stilizacija")
            engine.log(f"⚠️ Stilizacija nije uspjela: {rez.get('error')}", "warning")
    _korak("knjiga_mode", _knjiga_mode)

    if "finalize" in greske:
        sharedstats["status"] = "GREŠKA: završno slaganje EPUB-a nije uspjelo"
        return greske
    if auto_retro:
        sharedstats["status"] = "ZAVRŠENO (AUTO-RETRO)" + (
            f" — greške u koracima: {', '.join(greske)}" if greske else ""
        )
        sharedstats["pct"] = 100
    elif greske:
        engine.log(f"⚠️ Knjiga gotova, ali koraci s greškom: {', '.join(greske)}", "warning")
    return greske


def start_skriptorij_from_master(bookpathstr, modelname, sharedstats, shared_controls):
    """
    Glavna entry točka. Poziva je app.py u zasebnom threadu.
    Mode se NE prima kao parametar — engine ga sam detektuje UVIJEK na početku:
      - Ako postoje checkpointi → nastavlja od mjesta prekida
      - Ako nema checkpointa → počinje od nule
      - Automatski bira: PREVOD | LEKTURA | AUTO-RETRO
    """
    if str(bookpathstr).lower().endswith(".pdf"):
        try:
            from epub.pdf_ulaz import pdf_u_epub

            sharedstats["status"] = "PDF → EPUB..."
            bookpathstr = str(pdf_u_epub(bookpathstr))
        except Exception:
            logger.exception("[C1_kriticno] run.py: PDF ulaz pao")
            sharedstats["status"] = "ZAUSTAVLJENO"
            return
    engine = SkriptorijAllInOne(bookpathstr, modelname, sharedstats, shared_controls)
    engine.log("🚀 V10.2 Booklyfi pokrenut — auto-mode detekcija aktiva", "system")
    engine.log(f"📁 Checkpoint putanja: {engine.checkpoint_dir}", "tech")
    sharedstats["skr_dir"] = str(engine.work_dir)  # L3: tocna mapa knjige za reviziju/verifikator

    engine.work_dir.mkdir(parents=True, exist_ok=True)
    engine.checkpoint_dir.mkdir(parents=True, exist_ok=True)

    # R7-11/R7-26: kanon se priprema izricito (ranije u konstruktoru), s napretkom u sucelju
    sharedstats["status"] = "PRIPREMA KANONA..."
    engine.pripremi_kanon()

    _no_cisti_chk_fajlove(engine.checkpoint_dir, log_fn=engine.log)

    # ── Učitaj quality scores odmah pri startu ─────────────────────────────
    scores = _ucitaj_quality_scores(engine, sharedstats)

    engine._load_chapter_summaries()

    # ── Provjeri jesu li HTML fajlovi već prisutni (nastavak sesije) ────────
    # Čitamo PRIJE ekstrakcije da znamo je li work_dir svjež ili ne.
    existing_html = sorted(
        [
            f
            for f in engine.work_dir.rglob("*")
            if f.suffix.lower() in [".html", ".htm", ".xhtml"]
        ],
        key=lambda x: x.name,
    )

    # ── MOBI ekstrakcija ──────────────────────────────────────────────────
    if engine.book_path.suffix.lower() == ".mobi":
        if not HAS_MOBI:
            engine.log("Greška! pip install mobi", "error")
            sharedstats["status"] = "ZAUSTAVLJENO"
            return
        engine.log(f"Razbijam MOBI: {engine.book_path.name}...", "system")
        sharedstats["status"] = "RASPAKOVANJE MOBI-ja..."
        try:
            tempdir, filepath = mobi.extract(str(engine.book_path))
            extracted_path = Path(filepath)
            if extracted_path.suffix.lower() == ".epub":
                with zipfile.ZipFile(extracted_path, "r") as z:
                    z.extractall(engine.work_dir)
            elif extracted_path.is_dir():
                for item in extracted_path.rglob("*"):
                    if item.is_file():
                        rel_path = item.relative_to(extracted_path)
                        target = engine.work_dir / rel_path
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy(item, target)
            else:
                shutil.copy(extracted_path, engine.work_dir / extracted_path.name)
            with contextlib.suppress(Exception):
                shutil.rmtree(tempdir, ignore_errors=True)
            engine.log("MOBI konvertovan. Nastavljam.", "system")
        except Exception as e:
            engine.log(f"MOBI ekstrakcija neuspješna: {e}", "error")
            sharedstats["status"] = "ZAUSTAVLJENO"
            return
    else:
        # BUG #1 FIX: Ne ekstraktovati EPUB ako work_dir već ima HTML fajlove.
        # existing_html je već detektovan gore (prije if/else), koristimo ga.
        if existing_html:
            engine.log(
                f"📂 work_dir već sadrži {len(existing_html)} HTML fajlova — "
                f"preskačem ekstrakciju EPUB-a (nastavak sesije).",
                "system",
            )
        else:
            try:
                with zipfile.ZipFile(engine.book_path, "r") as z:
                    z.extractall(engine.work_dir)
            except Exception as e:
                logger.exception("[P29] EPUB raspakiranje palo")
                engine.log(f"Raspakiranje EPUB-a neuspješno: {type(e).__name__}: {e}", "error")
                sharedstats["status"] = "ZAUSTAVLJENO"
                return

    # ── Pronađi HTML fajlove ──────────────────────────────────────────────
    from core.natural_sort import natural_sort_key

    # Tehnicke stranice se NE obradjuju (ne prevode se, ne lektiraju)
    TEHNICKE = (
        "container.xml",
        "toc.ncx",
        "content.opf",
        "mimetype",
        "cover",
        "titlepage",
        "copyright",
        "colophon",
        "toc",
        "sadrzaj",
        "nav",
        "abouttheauthor",
        "about-author",
        "ad-card",
        "adcard",
        "acknowledgements",
        "acknowledgments",
        "appendix",
        "newsletter",
        "praise",
        "teaser",
        "dedication",
        "posveta",
        "welcome",
        "dobrodosli",
        "preface",
        "predgovor",
        "intro",
        "uvod",
    )

    def _je_tehnicka_stranica(f):
        # XML fajlovi NISU XHTML sadrzaj
        if f.suffix.lower() == ".xml":
            return True
        if f.suffix.lower() not in (".html", ".htm", ".xhtml"):
            return True
        # META-INF i slicno
        rel = str(f).lower()
        if "meta-inf" in rel or "meta_inf" in rel:
            return True
        # Tehnicke stranice po imenu
        stem = f.stem.lower()
        for t in TEHNICKE:
            if stem == t or stem.startswith((t + "_", t + "-")):
                return True
        return False

    engine.html_files = sorted(
        [f for f in engine.work_dir.rglob("*") if not _je_tehnicka_stranica(f)],
        key=natural_sort_key,
    )

    # ── Pre-processing HTML-a (samo za svježe ekstrakcije) ────────────────
    # BUG #1 FIX (nastavak): pre-processing se vrši SAMO ako smo upravo ekstraktovali.
    # Za nastavak sesije HTML je već obrađen u prethodnoj sesiji — ne smijemo
    # ga prepisati svježim EN tekstom iz EPUB-a.
    # Za MOBI uvijek radimo svježu ekstrakciju (nema inkrementalnog nastavka).
    # Za EPUB/ostalo: svježe samo ako existing_html bio prazan prije ekstrakcije.
    epub_svjeze_ekstraktovan = engine.book_path.suffix.lower() == ".mobi" or not bool(
        existing_html
    )
    if epub_svjeze_ekstraktovan:
        _ukloni_inline_stilove(engine.html_files, engine.log)
        _zamijeni_epub_css(engine.html_files, engine.work_dir, engine.log)

        ocisceno_html = 0
        for hf in engine.html_files:
            try:
                original = hf.read_text("utf-8", errors="ignore")
                cleaned = _ocisti_epub_html(original)
                if cleaned != original:
                    atomic_write_text(hf, cleaned, encoding="utf-8")
                    ocisceno_html += 1
            except Exception:
                logger.exception("[C1_kriticno] run.py:438 Exception")
        if ocisceno_html:
            engine.log(f"🧹 HTML pre-processing: {ocisceno_html} fajlova.", "tech")
    else:
        engine.log("⏭️ Pre-processing preskočen — HTML iz prethodne sesije.", "tech")

    # ── Prebrojavanje chunkova za ETA ─────────────────────────────────────
    for f in engine.html_files:
        with contextlib.suppress(Exception):
            engine.global_total_chunks += len(
                engine.chunk_html(f.read_text("utf-8", errors="ignore"))
            )

    # ── Auto-detekcija strategije (_detect_knjiga_mode UVIJEK na početku) ─
    sharedstats["status"] = "ANALIZA KNJIGE..."

    # Provjeri postoje li checkpointi — auto-detekcija nastavlja ili počinje od nule
    chk_count = len(list(engine.checkpoint_dir.glob("*.chk")))
    if chk_count > 0:
        engine.log(
            f"💾 Pronađeno {chk_count} checkpointa — nastavljam od mjesta prekida.",
            "system",
        )

    strategija = _odredi_strategiju(engine, engine.html_files, scores)

    if strategija == "AUTO-RETRO":
        # C FIX: Pokreni retro DIREKTNO samo na lošim blokovima
        # Stara logika: briši loše .chk pa idi u normalni tok → obrađivalo SVE
        # Nova logika: retroaktivna_relektura_v10(only_bad=True) → samo loši
        engine._detect_knjiga_mode(engine.html_files, n_files=5)
        engine.log(
            "🔁 AUTO-RETRO: pokrecemo retroaktivnu re-lekturu samo lošich blokova",
            "system",
        )
        from core.quality import _QUALITY_RESCUE_THRESHOLD
        from processing.retro import retroaktivna_relektura_v10

        async def _retro_pa_nastavi():
            neuspjela_r: list = []
            await retroaktivna_relektura_v10(
                engine,
                force=False,
                only_bad=True,
                bad_threshold=_QUALITY_RESCUE_THRESHOLD,
            )
            # Nakon retro — nastavi obradom preostalih blokova
            # (main_loop() je lokalna fn definisana nize, ne moze se pozvati odavde)
            sharedstats["status"] = (
                "LEKTURA U TOKU..."
                if engine.knjiga_mode == "LEKTURA"
                else "PREVOD U TOKU..."
            )
            for _i, _hf in enumerate(engine.html_files, 1):
                if shared_controls.get("stop") or shared_controls.get("reset"):
                    break
                _of = _only_files_skup()
                if _of and _hf.name not in _of:
                    continue
                if not await _obradi_poglavlje(engine, _hf, _i, len(engine.html_files)):
                    neuspjela_r.append(_hf.name)
            return neuspjela_r

        neuspjela_r = asyncio.run(_retro_pa_nastavi())
        if neuspjela_r:
            _javi_neuspjela(engine, sharedstats, neuspjela_r)
            return
        if not shared_controls.get("stop") and not shared_controls.get("reset"):
            _verifier_ponovni_prolaz(engine)

        # Finalizacija (P28: isti zajednicki koraci kao na kraju normalnog toka)
        if not shared_controls.get("stop") and not shared_controls.get("reset"):
            _zavrsi_knjigu(engine, sharedstats, auto_retro=True)
        return  # Izlaz — ne ulazi u main_loop() ispod

    engine.knjiga_mode = strategija

    sharedstats["knjiga_mode"] = engine.knjiga_mode
    engine.log(
        f"📖 Knjiga: <b>{engine.book_path.name}</b> → <b>{engine.knjiga_mode}</b>",
        "system",
    )

    # ── Glavna asyncio petlja ─────────────────────────────────────────────
    async def main_loop():
        neuspjela: list = []
        if engine.html_files and not engine.knjiga_analizirana:
            try:
                intro = engine.html_files[0].read_text("utf-8", errors="ignore")
                await engine.analiziraj_knjigu(intro)
            except Exception as e:
                engine.log(f"Analiza pala: {e}. Nastavljam s defaultima.", "warning")

        sharedstats["status"] = (
            "LEKTURA U TOKU..."
            if engine.knjiga_mode == "LEKTURA"
            else "PREVOD U TOKU..."
        )

        for i, hf in enumerate(engine.html_files, 1):
            if shared_controls.get("stop") or shared_controls.get("reset"):
                break

            # ── BOOKLYFI_ONLY_FILES filter (2026-11-02) ──────────────────
            # Zarez-odvojena lista imena, npr. "part0170.html,part0246.html".
            # Prazno/nepostavljeno = obrađuje se sve (staro ponašanje).
            # Filtrira SAMO petlju obrade; engine.html_files ostaje cijeli,
            # pa finalizacija i EPUB i dalje sadrže sve fajlove.
            import os as _os_of
            _only_files = {
                _x.strip()
                for _x in _os_of.environ.get("BOOKLYFI_ONLY_FILES", "").split(",")
                if _x.strip()
            }
            if _only_files:
                if i == 1:
                    _nepoznati = sorted(
                        _only_files - {_f.name for _f in engine.html_files}
                    )
                    engine.log(
                        f"🎯 BOOKLYFI_ONLY_FILES aktivan: {len(_only_files)} fajl(a)",
                        "system",
                    )
                    if _nepoznati:
                        engine.log(
                            f"⚠️ BOOKLYFI_ONLY_FILES nepoznati: {_nepoznati}",
                            "warning",
                        )
                if hf.name not in _only_files:
                    continue

            if not await _obradi_poglavlje(engine, hf, i, len(engine.html_files)):
                neuspjela.append(hf.name)
        return neuspjela

    neuspjela = asyncio.run(main_loop())
    if neuspjela:
        _javi_neuspjela(engine, sharedstats, neuspjela)
        return
    if not shared_controls.get("stop") and not shared_controls.get("reset"):
        _verifier_ponovni_prolaz(engine)

    # ── Finalizacija (P28: zajednicki koraci) ─────────────────────────────
    if not shared_controls.get("stop") and not shared_controls.get("reset"):
        _zavrsi_knjigu(engine, sharedstats)


def _javi_styled_izlaz(result, epub_path, shared_stats, log, t0):
    # Nakon stilizacije upisi pravu putanju styled EPUB-a u shared_stats,
    # inace app i dalje gleda (praznu) booklyfi mapu.
    if shared_stats is None or not isinstance(result, dict) or not result.get("ok"):
        return
    try:
        from config import settings as _st
        sd = Path(str(getattr(_st, "STYLED_DIR", "") or "."))
        cands = []
        for k in ("epub_path", "output_path", "output"):
            v = result.get(k)
            if v and Path(str(v)).is_file():
                cands.append(Path(str(v)))
        if sd.is_dir():
            e = sd / (Path(epub_path).stem + "_STYLED.epub")
            if e.is_file():
                cands.append(e)
            cands += [f for f in sd.glob("*_STYLED.epub") if f.stat().st_mtime >= t0]
        cands = [x for x in cands if x.suffix.lower() == ".epub"]
        if not cands:
            log("Styled EPUB nije pronadjen, output_file ostaje: " + str(shared_stats.get("output_file")), "warning")
            return
        best = max(cands, key=lambda x: (x.name.endswith("_STYLED.epub"), x.stat().st_mtime))
        shared_stats["output_file"] = str(best)
        shared_stats["output_dir"] = str(best.parent)
        log("output_file postavljen na styled: " + str(best), "system")
    except Exception as _e:
        log("javi_styled_izlaz pao: " + repr(_e), "warning")


import threading as _threading_p28

_STIL_BRAVA = _threading_p28.Lock()
_STIL_U_TOKU: set = set()


def _auto_stilizuj(epub_path, shared_stats=None):
    """Automatsko stilizovanje.

    P28: ne stilizira vec stiliziran EPUB (_STYLED), ne pokrece dvije stilizacije istog
    fajla istodobno i uvijek vraca rjecnik ({"ok": ..., "error"/"preskoceno": ...}).
    """

    def log(msg, atype="info"):
        print(f"[{atype.upper()}] {msg}")

    if not epub_path:
        log("Auto-stilizacija preskocena: nema putanje EPUB-a", "warning")
        return {"ok": False, "error": "nema putanje EPUB-a"}
    if isinstance(epub_path, str):
        epub_path = Path(epub_path)
    if epub_path.stem.upper().endswith("_STYLED"):
        log(f"Auto-stilizacija preskocena: {epub_path.name} je vec stiliziran", "system")
        return {"ok": True, "preskoceno": "vec stiliziran"}
    if not epub_path.is_file():
        log(f"Auto-stilizacija preskocena: nema fajla {epub_path}", "warning")
        return {"ok": False, "error": f"nema fajla {epub_path.name}"}
    kljuc = str(epub_path.resolve())
    with _STIL_BRAVA:
        if kljuc in _STIL_U_TOKU:
            log(f"Auto-stilizacija preskocena: {epub_path.name} se vec stilizira", "system")
            return {"ok": True, "preskoceno": "stilizacija vec u toku"}
        _STIL_U_TOKU.add(kljuc)
    try:
        log(f"Pokrećem automatsko stilizovanje za: {epub_path.name}", "system")
        from epub.manager import EpubStylerManager

        manager = EpubStylerManager(epub_path=epub_path, log_callback=log)
        import time as _tm_s

        _t0 = _tm_s.time() - 2
        result = manager.stilizuj()
        if not isinstance(result, dict):
            result = {"ok": False, "error": "stilizator nije vratio rezultat"}
        _javi_styled_izlaz(result, epub_path, shared_stats, log, _t0)
        if result.get("ok"):
            log(f"Auto-stilizacija uspješno završena. Obrađeno poglavlja: {result.get('chapters')}", "success")
        else:
            log(f"Auto-stilizacija nije uspjela: {result.get('error')}", "warning")
        return result
    except Exception as e:
        log(f"Auto-stilizacija izuzetak: {type(e).__name__}: {e}", "warning")
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    finally:
        with _STIL_BRAVA:
            _STIL_U_TOKU.discard(kljuc)
