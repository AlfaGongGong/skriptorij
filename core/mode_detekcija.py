"""L22: odredjivanje moda knjige (PREVOD / LEKTURA) iz EN izvora (checkpoints/izvor_en/*.en).

Zasto: pri nastavku sesije HTML u work_dir je vec preveden pa detekcija na njemu daje LEKTURA
za englesku knjigu (King of Thorns, Prince of Thorns spremljeni kao LEKTURA). Kopija EN izvora
(P2.20) je jedini pouzdan uzorak.
"""
import logging
import re
from pathlib import Path

logger = logging.getLogger(__name__)

HR_DIJAKRITIKA_PRAG = 0.003
EN_PRAG_LEKTURA = 0.05   # EN stop-word udio ispod kojeg je tekst vjerojatno vec HR (engleska proza ~0.09-0.15)


def odluci_mode(hr_ratio: float, en_ratio: float) -> str:
    if hr_ratio > HR_DIJAKRITIKA_PRAG:
        mode = "LEKTURA"
    elif en_ratio < EN_PRAG_LEKTURA:
        mode = "LEKTURA"
    else:
        mode = "PREVOD"
    # R10a-32: omjeri se uvijek logiraju; blizina praga je upozorenje (odluka se ne mijenja)
    blizu = (0.5 * HR_DIJAKRITIKA_PRAG <= hr_ratio <= 1.5 * HR_DIJAKRITIKA_PRAG
             or 0.8 * EN_PRAG_LEKTURA <= en_ratio <= 1.2 * EN_PRAG_LEKTURA)
    (logger.warning if blizu else logger.info)(
        "odluci_mode: %s (HR dijakritika=%.4f, EN udio=%.4f)%s", mode, hr_ratio, en_ratio,
        " — BLIZU PRAGA, provjeri mod rucno" if blizu else "")
    return mode


def mode_iz_izvora_en(checkpoint_dir, n_files: int = 8):
    """'PREVOD' | 'LEKTURA' iz EN izvora, ili None ako izvora nema / nije citljiv."""
    try:
        from core.text_utils import _HR_DIACRITICALS, _detektuj_en_ostatke

        fajlovi = sorted((Path(checkpoint_dir) / "izvor_en").glob("*.en"))
        if not fajlovi:
            return None
        start = int(len(fajlovi) * 0.10) if len(fajlovi) > n_files else 0
        korak = max(1, (len(fajlovi) - start) // n_files)
        uzorak = fajlovi[start::korak][:n_files] or fajlovi[:n_files]
        tekst = ""
        for f in uzorak:
            sirovi = f.read_text("utf-8", errors="ignore")
            tekst += re.sub(r"<[^>]+>", " ", sirovi)[:5000] + "\n"
        if len(tekst.strip()) < 500:
            return None
        hr = sum(1 for c in tekst if c in _HR_DIACRITICALS) / max(1, len(tekst))
        return odluci_mode(hr, _detektuj_en_ostatke(tekst))
    except Exception:
        return None
