"""
core/engine.py — SkriptorijAllInOne V12.0

IZMJENE (knjiga_mode patch + checkpoint putanja):
  - __init__(): self.work_dir i self.checkpoint_dir sada koriste
    CHECKPOINT_BASE_DIR/_skr_X umjesto book_path.parent/_skr_X.
    self.out_path ostaje u OUTPUT_DIR.
  - _detect_knjiga_mode() — analizira cijelu knjigu i vraća "PREVOD" / "LEKTURA".
  - _detect_language() zadržan kao interni helper.
"""

import logging
logger = logging.getLogger(__name__)
import contextlib
import json
import re
from pathlib import Path

from analysis.book_context import BookContextManager
from api_fleet import FleetManager  # noqa: F401  (ostaje zbog testova koji ga zamjenjuju)
from config.settings import CHECKPOINT_BASE_DIR, OUTPUT_DIR
from utils.logging import add_audit


def _f10_skr_po_imenu(name, base_dir):
    """F10/R7-1: _skr_ folder iste knjige po SKUPU rijeci imena (autor i naslov mogu biti
    zamijenjeni) ili jedini folder ciji su svi tokeni u imenu (>=3 tokena, >=60% imena).
    Prefiks imena (isti autor) vise ne vrijedi. Vise kandidata = nijedan."""
    tok_n = {t for t in str(name).lower().split("_") if t}
    if not tok_n:
        return None
    kand = []
    for k in Path(base_dir).glob("_skr_*"):
        tok_k = {t for t in k.name[len("_skr_"):].lower().split("_") if t}
        if len(tok_k) < 3:
            continue
        if not (tok_k == tok_n or (tok_k <= tok_n and len(tok_k) >= 0.6 * len(tok_n))):
            continue
        ckpt, txt = k / "checkpoints", k / "text"
        if (ckpt.exists() and any(ckpt.glob("*.chk"))
                and ((txt.exists() and any(txt.glob("*.*html"))) or any(k.glob("*.*html")))):
            kand.append(k)
    return kand[0] if len(kand) == 1 else None


def _f10_kanon_ids(book_path, clean=None):
    """F10/R7-12: jedan id knjige (clean_book_name) na prvom mjestu; stara imena (bez
    PREVEDENO/STYLED, sirovo ime) samo za citanje starih kanona."""
    raw = Path(book_path).stem
    bez = re.sub(r"^(?:PREVEDENO_)+", "", raw, flags=re.IGNORECASE)
    bez = re.sub(r"(?:_PREVEDENO|_STYLED)+$", "", bez, flags=re.IGNORECASE)
    if not clean:
        clean = re.sub(r"[^a-zA-Z0-9_\-]", "", bez)
    out = []
    for x in (clean, bez, raw):
        if x and x not in out:
            out.append(x)
    return out


class SkriptorijAllInOne:
    GLOSAR_UPDATE_INTERVAL = 5
    BATCH_SIZE = 1

    def __init__(self, book_path, model_name, shared_stats, shared_controls):
        self.book_path = Path(book_path)
        self.model_name = model_name
        self.shared_stats = shared_stats
        self.shared_controls = shared_controls
        try:
            from config.settings import CONFIG_PATH as _cfg
        except ImportError:
            _cfg = "dev_api.json"
        from api_fleet import get_shared_fleet  # S03/R18e-2: jedan zajednicki objekt flote

        self.fleet = get_shared_fleet(_cfg)
        try:
            from api_fleet import register_active_fleet

            register_active_fleet(self.fleet)
        except Exception as _e_rf:
            self._upozori("Flota nije registrirana kao aktivna", _e_rf)

        # ── Provjera i auto-discovery modela pri startu ──────────────────────
        # startup_key_check: validira sve ključeve (401/429 → disable/cooldown)
        #   i cachira modele kao sporedni efekat (GET /v1/models za svaki ključ).
        # prime_cache_sync: popunjava model cache za provajdere koji ga nemaju
        #   (nakon key_check-a većina će već biti cachirana, ovo popunjava ostatak).
        # start_background_refresh: osvježava cache svakih sat vremena.
        try:
            from network.model_discovery import start_background_discovery

            # start_background_discovery ocekuje dict {provider: [KeyState, ...]}
            start_background_discovery(self.fleet.fleet)
        except Exception as _e_bd:
            self._upozori("Pozadinsko otkrivanje modela nije pokrenuto", _e_bd)

        # ── Strip PREVEDENO_ prefiks i _STYLED sufiks (BUG: dupli PREVEDENO) ──
        _stem = self.book_path.stem
        # Skini SVE PREVEDENO_ prefikse (može biti dupli PREVEDENO_PREVEDENO_)
        _stem = re.sub(r"^(?:PREVEDENO_)+", "", _stem, flags=re.IGNORECASE)
        # Skini SVE _PREVEDENO i _STYLED sufikse (može biti _PREVEDENO_STYLED)
        _stem = re.sub(r"(?:_PREVEDENO|_STYLED)+$", "", _stem, flags=re.IGNORECASE)
        self.clean_book_name = re.sub(r"[^a-zA-Z0-9_\-]", "", _stem)

        # ── work_dir i checkpoint_dir u CHECKPOINT_BASE_DIR ──
        # Bez PREVEDENO_ prefiksa: lektura prevedene knjige koristi ISTI
        # work_dir kao prevod (ne pravi novi _skr_PREVEDENO_ folder)
        _default_work_dir = CHECKPOINT_BASE_DIR / f"_skr_{self.clean_book_name}"

        # FIX 2026-10-26: Ako trenutni _skr_ nema .chk+text/ (npr. output je
        # renamed u Joe_Abercrombie_..._PREVEDENO.epub, ali .chk su u
        # _skr_The_Trouble_With_Peace), traži pravi _skr_ folder.
        def _nadji_pravi_skr():
            # 1. Trenutni — mora imati .chk I text/ HTML
            ckpt = _default_work_dir / "checkpoints"
            txt = _default_work_dir / "text"
            if (
                ckpt.exists() and any(ckpt.glob("*.chk"))
                and ((txt.exists() and any(txt.glob("*.*html"))) or any(_default_work_dir.glob("*.*html")) or any("checkpoints" not in _p.parts for _p in _default_work_dir.rglob("*.*html")))  # P2.2 html u korijenu; X03 bilo gdje
            ):
                return _default_work_dir

            name = self.clean_book_name
            # 2. (F10/R7-1) isti skup rijeci imena; prefiks (isti autor) vise ne vrijedi
            _f10 = _f10_skr_po_imenu(name, CHECKPOINT_BASE_DIR)
            if _f10 is not None:
                return _f10

            # 3. md5 iz imena (suffix fuzzy ukinut: zajednicki "Anna_s_Archive"
            #    spajao razlicite knjige u isti _skr_)
            _m5 = re.search(r"[0-9a-f]{32}", name)
            if _m5:
                _m5_kand = []  # P03-D1: vise kandidata = nijedan
                for k in CHECKPOINT_BASE_DIR.glob(f"_skr_*{_m5.group(0)}*"):
                    ckpt_k = k / "checkpoints"
                    txt_k = k / "text"
                    if (
                        ckpt_k.exists() and any(ckpt_k.glob("*.chk"))
                        and ((txt_k.exists() and any(txt_k.glob("*.*html"))) or any(k.glob("*.*html")))
                    ):
                        _m5_kand.append(k)
                if len(_m5_kand) == 1:
                    return _m5_kand[0]

            return _default_work_dir

        self.work_dir = _nadji_pravi_skr()
        self.checkpoint_dir = self.work_dir / "checkpoints"

        # ── out_path: čitaj pisac+naslov iz OPF, fallback na clean_book_name ──
        try:
            import zipfile as _zf
            with _zf.ZipFile(self.book_path) as _z:
                _opf = next((n for n in _z.namelist() if n.endswith(".opf")), None)
                _creator, _title = "", self.clean_book_name
                if _opf:
                    from bs4 import BeautifulSoup as _BS
                    _soup = _BS(_z.read(_opf), "xml")
                    _c = _soup.find("dc:creator")
                    _t = _soup.find("dc:title")
                    if _c: _creator = _c.get_text(strip=True)
                    if _t: _title = _t.get_text(strip=True)
                if _creator and _title:
                    _safe_creator = re.sub(r"[^\w\-]+", "_", _creator)[:40]
                    _safe_title = re.sub(r"[^\w\-]+", "_", _title)[:60]
                    _base = f"{_safe_creator}_{_safe_title}"
                else:
                    _base = self.clean_book_name
        except Exception:
            _base = self.clean_book_name
        self.out_path = OUTPUT_DIR / f"{_base}_PREVEDENO.epub"

        self.context_mgr = BookContextManager(self.checkpoint_dir, self.log)
        self.book_context = self.context_mgr.book_context
        # Povežuj book_context s engine-om da koristi fleet za AI summary pozive
        try:
            if self.book_context and hasattr(self.book_context, "set_engine"):
                self.book_context.set_engine(self)
        except Exception as _e_se:
            self._upozori("Kontekst knjige nije povezan s engineom (sazeci poglavlja nece raditi)", _e_se)
        self.knjiga_analizirana = False
        self.glosar_tekst = ""
        # R7-11/R7-26: konstruktor VISE NE generira kanon (AI pozivi do 30 min); to radi
        # izricit korak pripremi_kanon() koji zove run.py. Ovdje se kanon samo cita ako postoji.
        # R7-17: prisilna obrada se ukljucuje s BOOKLYFI_FORCE_REPROCESS=1 (zadano ugasena)
        import os as _os_fr

        self._force_reprocess = _os_fr.environ.get("BOOKLYFI_FORCE_REPROCESS", "") == "1"
        # F0.20: popuni glosar_tekst iz postojeceg kanona
        with contextlib.suppress(Exception):
            try:
                self.glosar_tekst = self._build_glosar_tekst()
            except Exception as _e_gl:
                self._upozori("Glosar nije sastavljen", _e_gl)
            if self.glosar_tekst:
                self.log(
                    f"📖 Glosar: {len(self.glosar_tekst.splitlines())} linija u promptu",
                    "tech",
                )

        self._chapter_summaries = {}
        self._chapter_order = []
        self._last_live_epub_time = 0.0
        self._chapters_processed = 0

        self.toc_entries, self.chapter_counter = [], 0
        self.global_total_chunks = self.global_done_chunks = 0
        self.stvarno_prevedeno_u_sesiji = self.spaseno_iz_checkpointa = 0
        self.chunk_skips = 0
        self.html_files = []

        self._quality_scores = {}
        self.pipeline_mode = "STANDARD"

        # ── knjiga_mode: "PREVOD" | "LEKTURA" | None ─────────────────────────
        # Postavljeno od _detect_knjiga_mode() u run.py PRIJE main_loop.
        # None znači "nije još određeno" (pipeline čita self.knjiga_mode).
        self.knjiga_mode: str | None = None

        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)
        self._load_chapter_summaries()  # [S04] spremljeni sazeci poglavlja prezive restart

        # ── FIX: učitaj quality_scores odmah u shared_stats ──────────────────
        # Bez ovoga, shared_stats["quality_scores"] je {} na startu pa svaki
        # cached blok bez prethodno učitane ocjene prolazi kroz AI scorer
        # (_quality_scoring s "DATABASE") trošeći API kvotu na svakom restartu.
        qs_path = self.checkpoint_dir / "quality_scores.json"
        if qs_path.exists():
            try:
                loaded_qs = json.loads(qs_path.read_text("utf-8"))
                if isinstance(loaded_qs, dict):
                    self.shared_stats.setdefault("quality_scores", {}).update(loaded_qs)
                    self.log(
                        f"📊 Učitani quality scores: {len(loaded_qs)} blokova iz prethodne sesije",
                        "info",
                    )
            except Exception as _e:
                self.log(
                    f"⚠️ Greška pri učitavanju quality_scores.json: {_e}", "warning"
                )
        self.log(
            f"V10.2 Engine inicijaliziran: {self.book_path.name} [STANDARD mod] "
            f"| checkpoint: {self.checkpoint_dir}",
            "tech",
        )

    # =========================================================================
    # LOGGING
    # =========================================================================

    def log(self, msg, ltype="info", en_text=""):
        add_audit(msg, ltype, en_text, self.shared_stats)

    def _upozori(self, poruka, greska=None):
        """[S04] Tiha greska postaje vidljiva (logger + UI log); sama nikad ne baca."""
        ei = False
        if greska is not None:
            poruka = poruka + " (" + type(greska).__name__ + ": " + str(greska)[:200] + ")"
            ei = (type(greska), greska, greska.__traceback__)
        logger.warning("[S04] %s", poruka, exc_info=ei)
        with contextlib.suppress(Exception):
            self.log("\u26a0 " + poruka, "warning")

    # =========================================================================
    # I/O UTIL
    # =========================================================================

    def _atomic_write(self, path: Path, content: str) -> None:
        """Atomicno pisanje fajla — piše u .tmp pa zamjenjuje originalni."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        try:
            tmp.write_text(content, encoding="utf-8")
            tmp.replace(path)
        except Exception as e:
            with contextlib.suppress(Exception):
                tmp.unlink(missing_ok=True)
            path.write_text(content, encoding="utf-8")
            self.log(f"[atomic_write] Fallback pisanje za {path.name}: {e}", "warning")

    # =========================================================================
    # DETEKCIJA JEZIKA — per-chunk (zadržan kao interni helper)
    # =========================================================================

    def _detect_language(self, text: str) -> str:
        """
        2026-10-23: vraca "LEKTURA" ili "PREVOD" (ne "HR"/"EN").
        Per-chunk detekcija jezika za fallback kad self.knjiga_mode nije postavljen.
        NAPOMENA: Za glavni pipeline koristi self.knjiga_mode (postavljeno jednom
                  za cijelu knjigu), ne ovaj metod.
        """
        from core.text_utils import _HR_DIACRITICALS, _detektuj_en_ostatke

        cist = re.sub(r"<[^>]+>", "", text)
        _hr_n = sum(1 for c in cist if c in _HR_DIACRITICALS)
        if _hr_n >= 3 and _hr_n / max(1, len(cist)) > 0.005:
            return "LEKTURA"
        return "PREVOD" if _detektuj_en_ostatke(text) > 0.08 else "LEKTURA"

    # =========================================================================
    # DETEKCIJA MODA KNJIGE — jednom za cijelu knjigu
    # =========================================================================

    def _detect_knjiga_mode(self, html_files: list, n_files: int = 5) -> str:
        """
        Analizira prvih N HTML fajlova knjige i određuje globalni mod obrade:

          "LEKTURA" — knjiga je već na bosanskom/hrvatskom (lektoriraj, ne prevodi)
          "PREVOD"  — knjiga je na engleskom (prevedi + lektoriraj)

        Algoritam:
          1. Konkatenira tekst prvih N fajlova (max 5000 znakova po fajlu)
          2. Računa % HR dijakritičkih znakova i EN stop-word postotak
          3. Odluka: HR dijakritici > 0.3% ili EN ostaci < 5% → "LEKTURA", inače → "PREVOD"

        Rezultat se sprema u self.knjiga_mode.
        """
        from bs4 import BeautifulSoup

        from core.text_utils import _HR_DIACRITICALS, _detektuj_en_ostatke

        # FIX F0.22: uzmi uzorak iz razlicitih dijelova knjige (ne samo prvih 5)
        # Prvih 5 fajlova su frontmatter (copyright, naslovna, posveta) na HR,
        # sto lazno detektuje LEKTURA za knjigu koja je na EN.
        if len(html_files) <= n_files:
            uzorak_fajlova = html_files
        else:
            # Preskoci prvih 10% (frontmatter), uzmi n_files ravnomjerno
            start_idx = max(0, int(len(html_files) * 0.10))
            korak = max(1, (len(html_files) - start_idx) // n_files)
            uzorak_fajlova = html_files[start_idx::korak][:n_files]
        if not uzorak_fajlova:
            self.knjiga_mode = "PREVOD"
            return self.knjiga_mode

        ukupno_znakova = 0
        hr_znakova = 0
        svi_tekstovi = []

        for hf in uzorak_fajlova:
            try:
                sirovi = hf.read_text("utf-8", errors="ignore")
                tekst = BeautifulSoup(sirovi, "html.parser").get_text()[:5000]
                svi_tekstovi.append(tekst)
                ukupno_znakova += len(tekst)
                hr_znakova += sum(1 for c in tekst if c in _HR_DIACRITICALS)
            except Exception as _e:
                logger.debug("[M17] %s:%d ignorirana iznimka %s", "engine.py", 330, type(_e).__name__)
                continue

        if ukupno_znakova == 0:
            self.knjiga_mode = "PREVOD"
            return self.knjiga_mode

        kombinovano = "\n".join(svi_tekstovi)

        # Kriterij 1: HR dijakritika — jak signal
        hr_dijakritika_ratio = hr_znakova / max(1, ukupno_znakova)

        # Kriterij 2: EN stop-word postotak (iz text_utils)
        en_ratio = _detektuj_en_ostatke(kombinovano)

        # Odluka:
        # - Ako ima ikakve HR dijakritike (>0.3%) → LEKTURA
        # - Ili ako je EN stop-word ratio nizak (<8%) → LEKTURA
        # - Inače → PREVOD
        if hr_dijakritika_ratio > 0.003:
            mode = "LEKTURA"
        elif en_ratio < 0.05:  # _L22_: bilo 0.08 (engleska proza ~0.12 pa je 0.08 premalo rezerve)
            mode = "LEKTURA"
        else:
            mode = "PREVOD"

        self.knjiga_mode = mode

        # Informiraj korisnika
        self.log(
            f"🔍 Detekcija knjige: mod=<b>{mode}</b> "
            f"(HR dijakritika={hr_dijakritika_ratio:.2%}, EN ratio={en_ratio:.2%}, "
            f"fajlova analizirano={len(uzorak_fajlova)})",
            "system",
        )
        # Spremi u shared_stats za UI prikaz
        self.shared_stats["knjiga_mode"] = mode
        self.shared_stats["knjiga_mode_info"] = (
            f"{mode} — {len(uzorak_fajlova)} fajl(ov)a analizirano "
            f"(HR={hr_dijakritika_ratio:.1%}, EN={en_ratio:.1%})"
        )

        return mode

    # =========================================================================
    # GLOSAR & KONTEKST
    # =========================================================================

    def pripremi_kanon(self):
        """R7-11/R7-26: izricit korak prije prijevoda: generira kanon i dopunjuje uloge (AI pozivi),
        pa osvjezi glosar_tekst. Greska jednog koraka ne zaustavlja ostale."""
        for _korak_k in (self._auto_generiraj_kanon, self._dopuni_uloge_kanon):
            try:
                _korak_k()
            except Exception as _e_k:
                logger.warning("[F10] %s: %s: %s", _korak_k.__name__, type(_e_k).__name__, _e_k)
                self.log("⚠ Kanon: " + _korak_k.__name__ + " nije uspio (" + type(_e_k).__name__ + ")", "warning")
        with contextlib.suppress(Exception):
            try:
                self.glosar_tekst = self._build_glosar_tekst()
            except Exception as _e_gl:
                self._upozori("Glosar nije sastavljen", _e_gl)
            if self.glosar_tekst:
                self.log(
                    f"📖 Glosar: {len(self.glosar_tekst.splitlines())} linija u promptu",
                    "tech",
                )

    def _kanon_ids(self):
        return _f10_kanon_ids(self.book_path, getattr(self, "clean_book_name", None))

    def _ucitaj_kanon_glosar(self):
        """Ucitaj glosar iz data/kanon/knjige/<knjiga_id>.json.

        Vraća SVE potvrđene termine, uključujući one gdje je hr == en
        (za njih piše: "ostavi kako jest").

        Ako postoji data/kanon/rucna_imena/<knjiga_id>.json (flat {en: hr}),
        njegova imena POBJEDJUJU za likove; kanon ostaje za ostale termine.
        """
        try:
            import json as _json
            from pathlib import Path as _P

            knjiga_id = _P(self.book_path).stem
            _kanon_dirs = [
                _P(_kanon_dir_cfg()),
                _P(_kanon_zrcalo_cfg()),
            ]
            kanon_path = None
            for _kid in _f10_kanon_ids(self.book_path, getattr(self, "clean_book_name", None)):
                for _kd in _kanon_dirs:
                    _kp = _kd / (_kid + ".json")
                    if _kp.exists():
                        kanon_path = _kp
                        break
                if kanon_path is not None:
                    break

            # Skupi termine: auto-generisani kanon + rucna_imena (po knjizi)
            termini = {}
            if kanon_path:
                try:
                    data = _json.loads(kanon_path.read_text(encoding="utf-8"))
                    termini = dict(data.get("termini", {}) or {})
                except Exception as _e_kj:
                    termini = {}
                    self._upozori("Kanon se ne moze procitati: " + kanon_path.name, _e_kj)

            # Rucno kurirana imena (flat {en: hr}) po knjizi, za SVAKU knjigu:
            # data/kanon/rucna_imena/<id>.json; pobjedjuju auto-kanon za likove.
            try:
                _rucna_dir = _P(_kanon_dir_cfg()).parent / "rucna_imena"
                for _kid in _f10_kanon_ids(self.book_path, getattr(self, "clean_book_name", None)):
                    _rp = _rucna_dir / (_kid + ".json")
                    if _rp.exists():
                        flat = _json.loads(_rp.read_text(encoding="utf-8"))
                        for en, hr in flat.items():
                            termini[en] = {"hr": hr, "kategorija": "lik", "potvrdjeno": True}
                        break
            except Exception as _e:
                self._upozori("Rucna imena se ne mogu procitati", _e)

            if not termini:
                return ""

            linije = []
            for en, info in sorted(termini.items()):
                if not info.get("potvrdjeno"):
                    continue
                hr = info.get("hr", en)
                kat = info.get("kategorija", "?")
                spoji = info.get("spoji_sa", "")
                if hr and hr != en:
                    linija = "- " + en + " -> " + hr
                    if spoji and spoji != en:
                        linija += " (spoji sa: " + spoji + ")"
                    linija += " [" + kat + "]"
                    linije.append(linija)
                else:
                    linija = "- " + en + " (OSTAVI KAKO JEST, ne prevodi) [" + kat + "]"
                    linije.append(linija)
            return "\n".join(linije)
        except Exception as _e_ug:
            self._upozori("Glosar iz kanona nije sastavljen", _e_ug)
            return ""

    def _auto_generiraj_kanon(self):
        """Auto-generiraj kanon ako ne postoji."""
        try:
            import json as _json
            import re as _re
            import shutil as _sh
            import zipfile as _zip
            from collections import Counter as _Counter
            from pathlib import Path as _P

            from bs4 import BeautifulSoup as _BS
        except ImportError:
            return False

        _ids_f10 = _f10_kanon_ids(self.book_path, getattr(self, "clean_book_name", None))
        knjiga_id = _ids_f10[0]
        kanon_path = _P(_kanon_dir_cfg()) / (knjiga_id + ".json")

        if any((_P(_kanon_dir_cfg()) / (_k + ".json")).exists() for _k in _ids_f10):
            return True

        self.log("Kanon ne postoji — generiram automatski...", "system")

        imena = _Counter()
        from core.glosar_ekstrakcija import autori_iz_teksta, je_pozadinski_fajl, opf_autori
        autori_tok = set()
        try:
            with _zip.ZipFile(self.book_path) as z:
                for n in z.namelist():
                    if not n.endswith((".xhtml", ".html", ".htm")):
                        continue
                    try:
                        html = z.read(n).decode("utf-8", errors="replace")
                    except Exception as _e:
                        logger.debug("[M17] %s:%d ignorirana iznimka %s", "engine.py", 505, type(_e).__name__)
                        continue
                    soup = _BS(html, "html.parser")
                    tekst = soup.get_text(" ", strip=True)
                    autori_tok |= autori_iz_teksta(tekst)
                    if je_pozadinski_fajl(n):
                        continue
                    for m in _re.finditer(r"\b([A-ZČĆŠĐŽ][a-zčćšđž]{2,})\b", tekst):
                        imena[m.group(1)] += 1
        except Exception as e:
            self.log("Ekstrakcija pala: " + str(e), "warning")
            return False

        from core.glosar_ekstrakcija import (
            detektuj_jezik,
            mehanicka_cistka,
            posalji_ai_batch,
        )

        jezik = detektuj_jezik(self.book_path)
        self.log("Jezik knjige: " + jezik, "system")

        cisto = mehanicka_cistka(imena, min_pojava=3)
        autori_tok |= opf_autori(self.book_path)
        _izbaceni = [k for k in cisto if k in autori_tok]
        if _izbaceni:
            cisto = {k: v for k, v in cisto.items() if k not in autori_tok}
            self.log("Glosar: izbačena imena autora/urednika: " + ", ".join(sorted(_izbaceni)), "tech")
        if len(cisto) > 500:
            cisto = dict(sorted(cisto.items(), key=lambda x: x[1], reverse=True)[:500])
        self.log("Kandidata za glosar: " + str(len(cisto)), "tech")

        fleet = getattr(self, "fleet", None)
        if fleet is None:
            try:
                from api_fleet import get_shared_fleet
                from config.settings import CONFIG_PATH

                fleet = get_shared_fleet(CONFIG_PATH)
            except Exception:
                return False

        # ─── AI obrada s timeoutom i progress logom ───
        import time as _time

        rezultati = {}
        termini = list(cisto.keys())
        ukupno_b = (len(termini) + 24) // 25
        t_start = _time.time()
        TIMEOUT_S = 1800.0  # 30 min max za glosar
        neuspjesi_uzastopni = 0

        for i in range(0, len(termini), 25):
            # Timeout
            if _time.time() - t_start > TIMEOUT_S:
                self.log(
                    "Glosar timeout ("
                    + str(TIMEOUT_S)
                    + "s) — prekidam, nastavljam bez",
                    "warning",
                )
                break

            # Ako 3 batcha zaredom vrate 0, odustani
            if neuspjesi_uzastopni >= 3:
                self.log(
                    "Glosar: 3 neuspjesna batcha — odustajem od AI obrade", "warning"
                )
                break

            batch = termini[i : i + 25]
            broj = i // 25 + 1
            self.log(
                "Glosar: batch "
                + str(broj)
                + "/"
                + str(ukupno_b)
                + " ("
                + str(len(batch))
                + " termina)",
                "tech",
            )

            try:
                r = posalji_ai_batch(jezik, batch, fleet)
            except Exception as e:
                self.log("Glosar batch greska: " + str(e), "warning")
                r = {}

            if r and not all(v.get("fallback") for v in r.values()):
                rezultati.update(r)
                neuspjesi_uzastopni = 0
                self.log(
                    "Glosar: batch "
                    + str(broj)
                    + " OK ("
                    + str(len(r))
                    + " rezultata)",
                    "tech",
                )
            else:
                if r:
                    rezultati.update(r)  # R10a-22: fallback (nepotvrdeno)
                neuspjesi_uzastopni += 1
                self.log(
                    "Glosar: batch "
                    + str(broj)
                    + " prazan ili fallback (neuspjeh "
                    + str(neuspjesi_uzastopni)
                    + "/3)",
                    "warning",
                )

        self.log(
            "Glosar: "
            + str(len(rezultati))
            + " od "
            + str(len(termini))
            + " termina obrađeno",
            "system",
        )

        # Safety net: lokalna lista EN funkcijskih reči koje NIKAD nisu imena
        _EN_LAZNA_IMENA = {
            "the", "and", "of", "is", "are", "was", "were", "have", "has",
            "had", "being", "been", "seems", "seemed", "seem", "said",
            "says", "change", "changed", "great", "well", "never", "always",
            "then", "now", "here", "there", "when", "where", "what", "who",
            "which", "this", "that", "these", "those", "some", "any",
            "all", "each", "every", "no", "yes", "not", "but", "for",
            "with", "without", "from", "into", "onto", "upon", "about",
            "above", "below", "over", "under", "between", "through",
            "before", "after", "since", "until", "while", "yet", "nor",
            "or", "because", "though", "although", "whereas", "than",
        }

        if rezultati and all(v.get("fallback") for v in rezultati.values()):
            self.log("Kanon: AI nije odgovorio (samo fallback), kanon se ne sprema (pokusat cu ponovo idući put)", "warning")
            return False

        glosar = {"knjiga": knjiga_id, "jezik": jezik, "termini": {}}
        for ime, broj in cisto.items():
            r = rezultati.get(ime, {})
            if r.get("izbaci"):
                continue
            if ime.lower() in _EN_LAZNA_IMENA:
                self.log(f"Glosar: preskočeno '{ime}' (EN stop reč)", "tech")
                continue
            if len(ime) < 3:
                continue
            glosar["termini"][ime] = {
                "hr": r.get("hr", ime),
                "kategorija": r.get("kategorija") or "?",
                "odbacene_varijante": r.get("forbidden_variants", []),
                "broj_pojava": broj,
                "spoji_sa": r.get("spoji_sa", ""),
                "potvrdjeno": bool(r.get("kategorija")) and not r.get("fallback"),
            }

        if not glosar["termini"]:
            self.log("Kanon: 0 termina, prazan kanon se ne sprema (pokusat cu ponovo idući put)", "warning")
            return False

        kanon_path.parent.mkdir(parents=True, exist_ok=True)
        from utils.file_utils import atomic_write_text as _awt

        _awt(kanon_path, _json.dumps(glosar, ensure_ascii=False, indent=2))
        self.log(
            "Kanon sacuvan: "
            + kanon_path.name
            + " ("
            + str(len(glosar["termini"]))
            + ")",
            "system",
        )

        try:
            dst = _P(_kanon_zrcalo_cfg()) / kanon_path.name
            dst.parent.mkdir(parents=True, exist_ok=True)
            _sh.copy2(kanon_path, dst)
        except Exception as _e_zr:
            self._upozori("Zrcalo kanona nije kopirano", _e_zr)

        return True

    def _dopuni_uloge_kanon(self):
        """P2.25: dopuni kanon obicnim imenicama-ulogama (valet, butler...) s JEDNIM odabranim prijevodom,
        da se kroz blokove ne prevode raznoliko (sobar/Batler/Lakaj). Jednom po knjizi (marker uloge_provjerene)."""
        import os as _os
        import shutil as _sh
        import zipfile as _zip
        from pathlib import Path as _P

        if _os.environ.get("BOOKLYFI_ULOGE", "1") == "0":
            return False
        kd = _P(_os.environ.get("BOOKLYFI_KANON_DIR", str(_kanon_dir_cfg())))
        _ids_u = _f10_kanon_ids(self.book_path, getattr(self, "clean_book_name", None))
        kp = next(
            (kd / (_k + ".json") for _k in _ids_u if (kd / (_k + ".json")).exists()),
            kd / (_ids_u[0] + ".json"),
        )
        if not kp.exists():
            return False
        data = json.loads(kp.read_text(encoding="utf-8"))
        if data.get("uloge_provjerene"):
            return True
        from bs4 import BeautifulSoup as _BS

        from core import glosar_ekstrakcija as _ge

        if _ge.detektuj_jezik(self.book_path) == "HR":
            return False
        try:
            from core.glosar_ekstrakcija import je_pozadinski_fajl as _poz
        except ImportError:
            def _poz(_n):
                return False
        brojac = {}
        with _zip.ZipFile(self.book_path) as z:
            for n in z.namelist():
                if not n.endswith((".xhtml", ".html", ".htm")) or _poz(n):
                    continue
                try:
                    tekst = _BS(z.read(n).decode("utf-8", "replace"), "html.parser").get_text(" ", strip=True)
                except Exception as _e:
                    logger.debug("[M17] %s:%d ignorirana iznimka %s", "engine.py", 729, type(_e).__name__)
                    continue
                _ge.prebroji_uloge(tekst, brojac)
        termini = data.setdefault("termini", {})
        postojeci = {k.lower() for k in termini}
        kandidati = sorted(k for k, v in brojac.items() if v >= 3 and k not in postojeci)
        dodano = 0
        if kandidati:
            fleet = getattr(self, "fleet", None)
            if fleet is None:
                return False
            rez = _ge.posalji_ai_batch("EN", kandidati, fleet, sistem=_ge.SYSTEM_ULOGE)
            rez_l = {str(k).lower(): v for k, v in (rez or {}).items() if not (v or {}).get("fallback")}
            if not rez_l:
                self.log("Uloge: AI nije vratio odgovor, pokušat ću ponovo idući put", "warning")
                return False
            for k in kandidati:
                r = rez_l.get(k) or {}
                hr = str(r.get("hr") or "").strip().lower()
                if not hr or r.get("izbaci") or hr == k:
                    continue
                termini[k] = {
                    "hr": hr, "kategorija": "termin", "odbacene_varijante": [],
                    "broj_pojava": brojac[k], "spoji_sa": "", "potvrdjeno": True,
                }
                dodano += 1
        data["uloge_provjerene"] = True
        from utils.file_utils import atomic_write_text as _awt2

        _awt2(kp, json.dumps(data, ensure_ascii=False, indent=2))
        self.log("Uloge u kanonu: dodano " + str(dodano) + " (kandidata " + str(len(kandidati)) + ")", "system")
        try:
            dst = _P(_kanon_zrcalo_cfg()) / kp.name
            dst.parent.mkdir(parents=True, exist_ok=True)
            _sh.copy2(kp, dst)
        except Exception as _e_zu:
            self._upozori("Zrcalo kanona (uloge) nije kopirano", _e_zu)
        return True

    def _build_glosar_tekst(self):
        kanon = self._ucitaj_kanon_glosar()
        if kanon:
            return kanon
        return self.context_mgr.build_glosar_tekst()

    def _extract_relevant_glossary(self, chunk_text):
        return self.context_mgr.extract_relevant_glossary(chunk_text, self.glosar_tekst)

    def _get_chapter_summary_for_lektor(self, current_file_name):
        try:
            if current_file_name not in self._chapter_order:
                return ""
            idx = self._chapter_order.index(current_file_name)
            if idx > 0:
                prev_name = self._chapter_order[idx - 1]
                summary = self._chapter_summaries.get(prev_name, "")
                if summary:
                    return f"Prethodno poglavlje ({prev_name}): {summary}"
        except (ValueError, IndexError):
            logger.exception("[C1_http] engine.py:565 Exception")
        return "Pocetak knjige ili kontekst nije dostupan."

    def _save_chapter_summaries(self):
        cache = self.checkpoint_dir / "chapter_summaries.json"
        data = {"summaries": self._chapter_summaries, "order": self._chapter_order}
        self._atomic_write(cache, json.dumps(data, ensure_ascii=False, indent=2))

    def _load_chapter_summaries(self):
        cache = self.checkpoint_dir / "chapter_summaries.json"
        if cache.exists():
            try:
                data = json.loads(cache.read_text("utf-8"))
                _sz = data.get("summaries", {})
                _ord = data.get("order", [])
                if isinstance(_sz, dict):
                    self._chapter_summaries = _sz
                if isinstance(_ord, list):
                    self._chapter_order = _ord
            except Exception as _e_cs:
                self._upozori("Spremljeni sazeci poglavlja se ne mogu procitati", _e_cs)

    # =========================================================================
    # PROMPT DELEGACIJA
    # =========================================================================

    def _get_prevodilac_prompt(
        self, glosar_chunk="", prev_kraj="", tip_bloka="naracija"
    ):
        from core.prompts import get_prevodilac_prompt

        return get_prevodilac_prompt(
            self.book_context,
            glosar_chunk,
            prev_kraj,
            tip_bloka=tip_bloka,
        )

    def _get_lektor_prompt(
        self,
        prev_kraj="",
        glosar_injekcija="",
        chapter_summary="",
        tip_bloka="naracija",
    ):
        from core.prompts import get_lektor_prompt

        return get_lektor_prompt(
            self.book_context,
            prev_kraj,
            glosar_injekcija,
            chapter_summary,
            tip_bloka=tip_bloka,
        )

    def _get_korektor_prompt(self):
        from core.prompts import KOREKTOR_TEMPLATE

        return KOREKTOR_TEMPLATE

    def _get_guardian_prompt(self):
        from core.prompts import GUARDIAN_SYS

        return GUARDIAN_SYS

    def _get_polish_prompt(self, tip_bloka="naracija"):
        from core.prompts import get_polish_prompt

        return get_polish_prompt(self.book_context, tip_bloka)

    # =========================================================================
    # CHUNKING
    # =========================================================================

    def chunk_html(self, html_content: str, max_words=500) -> list:
        from core.chunking import chunk_html

        return chunk_html(html_content, max_words)

    def get_context_window(self, chunks, idx, file_name):
        from core.chunking import get_context_window

        return get_context_window(self.checkpoint_dir, chunks, idx, file_name)

    # =========================================================================
    # EPUB
    # =========================================================================

    def buildlive_epub(self):
        from epub.packager import buildlive_epub

        buildlive_epub(self)

    def apply_dropcap_and_toc(self, soup, html_file, samo_dropcap=False):
        from epub.packager import apply_dropcap_and_toc

        apply_dropcap_and_toc(self, soup, html_file, samo_dropcap)

    def generate_ncx(self):
        from epub.packager import generate_ncx

        generate_ncx(self)

    def finalize(self):
        from epub.packager import finalize

        finalize(self)

    # =========================================================================
    # NETWORK
    # =========================================================================

    async def _async_http_post(self, *args, **kwargs):
        from network.http_client import _async_http_post

        return await _async_http_post(self, *args, **kwargs)

    async def _call_single_provider(self, *args, **kwargs):
        from network.provider_router import _call_single_provider

        return await _call_single_provider(self, *args, **kwargs)

    async def _call_ai_engine(self, *args, **kwargs):
        from network.provider_router import _call_ai_engine

        return await _call_ai_engine(self, *args, **kwargs)

    # =========================================================================
    # PIPELINE
    # =========================================================================

    async def process_chunk_with_ai(self, *args, **kwargs):
        from processing.pipeline import process_chunk_with_ai

        return await process_chunk_with_ai(self, *args, **kwargs)

    async def process_single_file_worker(self, *args, **kwargs):
        from processing.workers import process_single_file_worker

        return await process_single_file_worker(self, *args, **kwargs)

    # =========================================================================
    # ANALIZA KNJIGE
    # =========================================================================

    async def analiziraj_knjigu(self, intro_text):
        from analysis.book_context import analiziraj_knjigu

        await analiziraj_knjigu(self, intro_text)

    async def _inkrementalna_analiza_glosara(self, poglavlje_tekst, poglavlje_ime):
        from analysis.book_context import _inkrementalna_analiza_glosara

        try:
            await _inkrementalna_analiza_glosara(self, poglavlje_tekst, poglavlje_ime)
        except Exception as e:
            self._upozori("Glosar analiza preskocena za " + str(poglavlje_ime), e)

    async def _generiraj_chapter_summary(self, file_name, file_content):
        from analysis.book_context import _generiraj_chapter_summary

        try:
            await _generiraj_chapter_summary(self, file_name, file_content)
        except Exception as e:
            self._upozori("Sazetak poglavlja preskocen za " + str(file_name), e)

    # =========================================================================
    # RETRO RE-LEKTURA
    # =========================================================================

    # =========================================================================
    # CACHE MANAGEMENT — PATCH v1.0
    # =========================================================================

    def obrisi_cache(self, samo_losi: bool = False, threshold: float = None) -> int:
        """
        Briše .chk fajlove iz checkpoint_dir.

        samo_losi=False → briše sve .chk fajlove (potpuni reset)
        samo_losi=True  → briše samo fajlove čiji je score ispod threshold-a
        """
        from core.quality import _QUALITY_RESCUE_THRESHOLD

        threshold = threshold or _QUALITY_RESCUE_THRESHOLD
        chk_fajlovi = list(self.checkpoint_dir.glob("*.chk"))

        if not chk_fajlovi:
            self.log("ℹ️ Cache je prazan — nema .chk fajlova.", "info")
            return 0

        obrisano = 0

        if samo_losi:
            qs_cache = self.checkpoint_dir / "quality_scores.json"
            scores = {}
            if qs_cache.exists():
                with contextlib.suppress(Exception):
                    scores = json.loads(qs_cache.read_text("utf-8"))

            for chk in chk_fajlovi:
                score = scores.get(chk.stem, None)
                if score is not None and score < threshold:
                    try:
                        chk.unlink()
                        obrisano += 1
                    except Exception as _e:
                        logger.debug("[M17] %s:%d ignorirana iznimka %s", "engine.py", 993, type(_e).__name__)

            self.log(
                f"🧹 Obrisano {obrisano}/{len(chk_fajlovi)} loših .chk fajlova "
                f"(score < {threshold}).",
                "system",
            )
        else:
            for chk in chk_fajlovi:
                try:
                    chk.unlink()
                    obrisano += 1
                except Exception as _e:
                    logger.debug("[M17] %s:%d ignorirana iznimka %s", "engine.py", 1006, type(_e).__name__)
            self.log(f"🗑️ Kompletan cache obrisan: {obrisano} .chk fajlova.", "system")

        return obrisano

    def obrisi_cache_fajla(self, file_name: str) -> int:
        """Briše sve .chk fajlove koji pripadaju jednom HTML fajlu (poglavlju)."""
        pattern = f"{file_name}_blok_*.chk"
        chk_fajlovi = list(self.checkpoint_dir.glob(pattern))
        for chk in chk_fajlovi:
            with contextlib.suppress(Exception):
                chk.unlink()
        self.log(
            f"🗑️ Cache fajla '{file_name}': {len(chk_fajlovi)} blokova obrisano.",
            "system",
        )
        return len(chk_fajlovi)

    def postavi_force_reprocess(self, aktivan: bool = True):
        """Postavi flag da pipeline ignorira cache za sve sljedeće blokove."""
        self._force_reprocess = aktivan
        if aktivan:
            self.log(
                "⚡ force_reprocess=True — cache se ignorira za sve blokove.", "system"
            )
        else:
            self.log("💾 force_reprocess=False — cache se koristi normalno.", "system")

    # ── RETRO / REVIZIJA delegacija ───────────────────────────────────────────

    async def send_to_fix(self, score_threshold: float = None):
        from core.quality import _QUALITY_RESCUE_THRESHOLD
        from processing.retro import send_to_fix

        if score_threshold is None:  # [S04b] R15b-16: jedinstveni prag kvalitete
            score_threshold = _QUALITY_RESCUE_THRESHOLD
        return await send_to_fix(self, score_threshold)

    async def retroaktivna_relektura_v10(self, *args, **kwargs):
        from processing.retro import retroaktivna_relektura_v10

        await retroaktivna_relektura_v10(self, *args, **kwargs)

    def retroaktivna_rod_korekcija(
        self, samo_loše: bool = False, bad_threshold: float = None
    ) -> dict:
        """
        Deterministička retroaktivna korekcija miješanja roda nad .chk fajlovima.
        Ne troši AI — brza, pokretljiva u bilo kom trenutku.

        Args:
            samo_loše:     Obradi samo blokove s quality scoreom < bad_threshold.
            bad_threshold: Threshold za 'loš' blok (default: 6.5).

        Returns:
            dict s statistikom: obradjeno, korigovano, korekcija_ukupno, po_fajlu
        """
        from core.quality import _QUALITY_RESCUE_THRESHOLD
        from processing.retro import retroaktivna_rod_korekcija

        if bad_threshold is None:  # [S04b] R15b-16: jedinstveni prag kvalitete
            bad_threshold = _QUALITY_RESCUE_THRESHOLD
        return retroaktivna_rod_korekcija(
            self, samo_loše=samo_loše, bad_threshold=bad_threshold
        )


def _kanon_dir_cfg():
    """G18: direktorij kanona iz config.settings (nadjacivo BOOKLYFI_KANON_DIR)."""
    from config.settings import KANON_DIR

    return KANON_DIR


def _kanon_zrcalo_cfg():
    """G18: zrcalo kanona iz config.settings (Android zrcalo ili lokalni fallback)."""
    from config.settings import KANON_ZRCALO_DIR

    return KANON_ZRCALO_DIR
