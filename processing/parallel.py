import logging
logger = logging.getLogger(__name__)
# processing/parallel.py
import asyncio
import random
import re
from pathlib import Path


def _uklonjeni_dio(stari, novi):
    """R10a-30: tekst koji je skini_preklop uklonio (preklop je na pocetku bloka)."""
    if not novi:
        return stari
    if stari.endswith(novi):
        return stari[: len(stari) - len(novi)]
    import difflib

    sm = difflib.SequenceMatcher(None, stari, novi, autojunk=False)
    return "".join(stari[i1:i2] for op, i1, i2, _j1, _j2 in sm.get_opcodes() if op in ("delete", "replace"))


def _spremi_uklonjeno(engine, file_name, idx, tekst):
    """R10a-30: uklonjeni preklop u checkpoints/preklop_uklonjeno/<file>_blok_<i>.txt (radi provjere)."""
    try:
        d = Path(engine.checkpoint_dir) / "preklop_uklonjeno"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{Path(str(file_name)).name}_blok_{idx}.txt").write_text(tekst, encoding="utf-8")
    except Exception:
        logging.getLogger(__name__).exception("[R10a-30] spremanje uklonjenog preklopa")

# Veličina sliding window-a — max N paralelnih chunkova (svaki = 4 AI poziva).
# 3 chunka × 4 faze = 12 paralelnih poziva — sigurno za free tier.
_SLIDING_WINDOW_SIZE = 3  # PROBLEM #1 fix: bio 1 (ubijao dinamički algoritam); sada = gornja granica prozora (najvise 3)


# P2.9: ponovni pokusaji kad blok padne (429 oluja); .prevod.chk cache cini ponovni pokusaj jeftinim
def _env_int(ime, zadano):
    import os
    try:
        v = int(os.environ.get(ime, "") or zadano)
    except ValueError:
        v = zadano
    return v if v >= 0 else zadano


# 503 "high demand" oluje traju minutama: do 6 ponovnih pokusaja, pauza raste do _RETRY_PAUZA_MAX
_MAX_PONOVNIH = _env_int("BOOKLYFI_PONOVNIH", 6)
_RETRY_PAUZA = _env_int("BOOKLYFI_PONOVNIH_PAUZA", 20)
_RETRY_PAUZA_MAX = 120
# X01b: drugi prolaz poglavlja za blokove koji su pali nakon svih ponovnih pokusaja
_DRUGI_PROLAZ = _env_int("BOOKLYFI_DRUGI_PROLAZ", 2)
_DRUGI_PROLAZ_PAUZA = _env_int("BOOKLYFI_DRUGI_PROLAZ_PAUZA", 180)


class AdaptiveParallelism:
    """
    Upravlja paralelnom obradom chunkova uz poštovanje rate limita.

    IZMJENA: Umjesto scheduliranja SVIH chunka odjednom (što na 80 chunka i
    8 ključeva kreira 80 taskova koji se svi bore za isti semaphore),
    sada koristimo sliding window od _SLIDING_WINDOW_SIZE aktivnih chunka.
    To znači da je u svakom trenutku aktivno max N konkurentnih AI poziva,
    naredni čeka dok se jedan ne završi — prirodno backpressure.
    """

    def __init__(self, engine):
        self.engine = engine
        self.provider_semaphores = {}
        self._last_batch_time = 0
        self._human_delay = (2.0, 5.0)  # pauza između batcha (sekunde)

    def _get_window_size(self) -> int:
        """
        Dinamički izračunava veličinu sliding window-a na osnovu
        broja ključeva u floti.
        """
        fleet = self.engine.fleet
        brojac = getattr(fleet, "get_translation_key_count", None)
        total_active = brojac() if brojac else None
        if total_active is None:  # P02: flota bez brojaca za prijevod
            total_active = fleet.get_total_active_keys()

        if total_active == 0:
            return 1

        # G40: s jednim aktivnim kljucem samo 1 slot (prije je max(2, ...) davao 2)
        if total_active == 1:
            return 1

        # Konzervativno: 1 slot per 2 ključa, min 2, najvise _SLIDING_WINDOW_SIZE
        dynamic = max(2, min(total_active // 2, 6))

        return min(dynamic, _SLIDING_WINDOW_SIZE)

    async def drugi_prolaz(self, chunks, file_name, results, p_ctx_func, n_ctx_func):
        """X01b: blokovi bez prijevoda (None) dobivaju jos jedan krug nakon pauze,
        prije nego worker upise NEPREVEDENO marker. Mijenja results na mjestu."""
        for _krug in range(_DRUGI_PROLAZ):
            _fale = [i for i, (_r, _e) in enumerate(results) if _r is None and _e != "QUOTA_STOP"]
            if not _fale or getattr(self.engine, "kvota_stop", False):
                break
            _pauza = _DRUGI_PROLAZ_PAUZA * (_krug + 1)
            self.engine.log(
                f"🔁 [{file_name}] Drugi prolaz {_krug + 1}/{_DRUGI_PROLAZ}: "
                f"{len(_fale)} blok(ova) bez prijevoda {_fale}, cekam {_pauza}s",
                "warning",
            )
            _t_rest, _stop = _pauza, False
            while _t_rest > 0 and not _stop:
                _sc = getattr(self.engine, "shared_controls", None)
                _stop = isinstance(_sc, dict) and bool(_sc.get("stop"))
                if not _stop:
                    await asyncio.sleep(min(5, _t_rest))
                    _t_rest -= 5
            if _stop:
                return results
            for idx in _fale:
                _sc = getattr(self.engine, "shared_controls", None)
                if isinstance(_sc, dict) and _sc.get("stop"):
                    return results
                try:
                    res, eng = await self.engine.process_chunk_with_ai(
                        chunks[idx], p_ctx_func(chunks, idx), n_ctx_func(chunks, idx), idx, file_name
                    )
                except Exception as e:
                    self.engine.log(f"❌ Drugi prolaz, blok {idx}: {e}", "error")
                    continue
                if res is not None:
                    results[idx] = (res, eng)
                    self.engine.log(f"✅ [{file_name}] Blok {idx} spasen u drugom prolazu ({eng})", "warning")
                elif eng == "QUOTA_STOP":
                    results[idx] = (None, eng)
                    return results
        return results

    async def process_chunks_parallel(self, chunks, file_name, p_ctx_func, n_ctx_func):
        """
        Obrađuje listu chunkova uz sliding window paralelizam.

        Umjesto da schedulira sve taskove odjednom i pusti semaphore da ih
        reguliše, ovaj pristup eksplicitno kontroliše koji su chunkovi
        u letu u svakom trenutku — efikasnije za scheduler i nema
        thundering herd problema.
        """
        results = [(None, "PENDING")] * len(chunks)
        window_size = self._get_window_size()

        self.engine.log(
            f"🔀 Parallel: {len(chunks)} chunka, window={window_size} "
            f"(aktivnih ključeva: {self.engine.fleet.get_total_active_keys()})",
            "tech",
        )

        # Semaphore koji osigurava max window_size istovremenih poziva
        semaphore = asyncio.Semaphore(window_size)

        na_mrezu = [False]  # R3-14

        async def process_one(idx, chunk):
            async with semaphore:
                try:
                    # L30: dnevna kvota iscrpljena -> bez API poziva za preostale blokove
                    if getattr(self.engine, "kvota_stop", False):
                        return idx, None, "QUOTA_STOP"
                    # ── Stagger — samo za blokove koji idu na API ─────────────
                    # Cache hit (.chk postoji + score ≥ threshold) ne ide na
                    # mrežu pa nema smisla čekati API throttle interval.
                    _is_cache_hit = False
                    try:
                        from core.quality import _QUALITY_RESCUE_THRESHOLD

                        _chk = (
                            self.engine.checkpoint_dir / f"{file_name}_blok_{idx}.chk"
                        )
                        if _chk.exists():
                            _qs = self.engine.shared_stats.get("quality_scores", {})
                            _raw = _qs.get(f"{file_name}_blok_{idx}")
                            _sc = float(_raw) if _raw is not None else None
                            # cache hit ako: score nepoznat (bit će scorovan)
                            # ILI score iznad threshold-a
                            _is_cache_hit = (
                                _sc is None or _sc >= _QUALITY_RESCUE_THRESHOLD
                            )
                    except Exception:
                        logger.exception("[C1_kriticno] parallel.py Exception")

                    if not _is_cache_hit:
                        na_mrezu[0] = True
                        # Stagger proporcionalan min_gap-u provajdera — ne fiksan 0.1-0.8s.
                        # S window_size=1 i min_gap=7.5s (Gemini 3.5-flash): stagger je 0s
                        # (već serijski). S window_size=2: idx 0 → 0s, idx 1 → 3.75s.
                        # Ovo sprečava thundering herd gdje svi krenu u 0.7s prozoru.
                        try:
                            from config.ai_config import get_min_gap

                            _prov = getattr(self.engine, "_primary_provider", "GEMINI")
                            _gap = get_min_gap(_prov)
                        except Exception:
                            _gap = 7.5
                        stagger = (idx % max(window_size, 1)) * (
                            _gap / max(window_size, 1)
                        )
                        stagger += random.uniform(0.1, 0.5)  # mali jitter
                        await asyncio.sleep(stagger)

                    p_ctx = p_ctx_func(chunks, idx)
                    n_ctx = n_ctx_func(chunks, idx)
                    res, eng = None, "N/A"
                    for _pokusaj in range(1 + _MAX_PONOVNIH):
                        try:
                            res, eng = await self.engine.process_chunk_with_ai(
                                chunk, p_ctx, n_ctx, idx, file_name
                            )
                        except Exception as _e_pk:  # R3-3: iznimka je jedan neuspjeli pokusaj, ne kraj petlje
                            res, eng = None, "ERROR"
                            self.engine.log(
                                f"❌ Blok {idx}: iznimka u pokušaju {_pokusaj + 1}/{1 + _MAX_PONOVNIH}: "
                                f"{type(_e_pk).__name__}: {_e_pk}",
                                "error",
                            )
                        if res is not None:
                            break
                        if eng == "QUOTA_STOP":
                            break
                        if _pokusaj < _MAX_PONOVNIH:
                            _pauza = min(_RETRY_PAUZA * (_pokusaj + 1), _RETRY_PAUZA_MAX)
                            self.engine.log(
                                f"🔄 Blok {idx} nije obrađen ({eng}) — ponovni pokušaj "
                                f"{_pokusaj + 1}/{_MAX_PONOVNIH} za {_pauza}s",
                                "warning",
                            )
                            # R3-13: slot se NAMJERNO drzi tijekom pauze (koci navalu kod 429/503)
                            _t_rest, _stop = _pauza, False
                            while _t_rest > 0 and not _stop:
                                _sc = getattr(self.engine, "shared_controls", None)
                                _stop = isinstance(_sc, dict) and bool(_sc.get("stop"))
                                if not _stop:
                                    await asyncio.sleep(min(5, _t_rest))
                                    _t_rest -= 5
                            if _stop:
                                break
                    return idx, res, eng
                except Exception as e:
                    self.engine.log(f"❌ Task greška za blok {idx}: {e}", "error")
                    return idx, None, "ERROR"

        # Kreiraj sve taskove odjednom — semaphore ih prirodno kontroliše
        # (ovo je ispravno za sliding window: taskovi čekaju na acquire,
        #  ne čekaju da prethodni task završi pa tek onda bude kreiran)
        tasks = [
            asyncio.create_task(process_one(i, chunk)) for i, chunk in enumerate(chunks)
        ]

        # Procesuj rezultate čim stignu (ne čekaj na redosljed)
        for completed_task in asyncio.as_completed(tasks):
            try:
                idx, res, eng = await completed_task
                results[idx] = (res, eng)
                self.engine.log(f"📦 Blok {idx} završen ({eng})", "tech")
            except Exception as e:
                self.engine.log(f"❌ Nezabilježena task greška: {e}", "error")

        # X01b: drugi prolaz za blokove koji su ostali bez prijevoda
        try:
            await self.drugi_prolaz(chunks, file_name, results, p_ctx_func, n_ctx_func)
        except Exception as e:
            self.engine.log(f"❌ Drugi prolaz greska: {e}", "error")

        # Humanizovana pauza nakon cijelog batcha (između poglavlja)
        # R3-14: bez pauze kad je cijelo poglavlje doslo iz cachea
        if na_mrezu[0]:
            await asyncio.sleep(random.uniform(*self._human_delay))

        # P2.17: ukloni echo konteksta (blok N pocinje kopijom kraja bloka N-1)
        try:
            from core.preklop import skini_preklop

            for _i in range(1, len(results)):
                _pt, _ct = results[_i - 1][0], results[_i][0]
                if isinstance(_pt, str) and isinstance(_ct, str):
                    _novo, _n = skini_preklop(_pt, _ct)
                    if _n:
                        results[_i] = (_novo, results[_i][1])
                        _ukl = _uklonjeni_dio(_ct, _novo)
                        _poc = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", _ukl)).strip()[:80]
                        self.engine.log(
                            f"preklop: {file_name} blok {_i}: uklonjeno {_n} ponovljenih odlomaka: \"{_poc}\"",
                            "warning",
                        )
                        _spremi_uklonjeno(self.engine, file_name, _i, _ukl)
        except Exception:
            logger.exception("[P2.17] preklop guard")

        return results