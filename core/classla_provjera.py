"""P2.15: classla (tokenize,pos) provjera stranog teksta u HR bloku. Lazy ucitavanje, thread-safe.
Strani/engleski tekst dobiva UPOS 'X'. Iskljuci s BOOKLYFI_CLASSLA=0."""
import logging
import os
import re
import threading
import time

logger = logging.getLogger(__name__)
_COOLDOWN_S = 300  # R10a-6: privremena greska (npr. memorija) se ponavlja nakon 5 min
_PAO_DO = 0.0

_BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_NLP = None
_LOCK = threading.Lock()
_PAO = False


def _nlp():
    global _NLP, _PAO, _PAO_DO
    if _NLP is not None or _PAO:
        return _NLP
    if _PAO_DO and time.monotonic() < _PAO_DO:
        return None
    with _LOCK:
        if _NLP is None and not _PAO:
            try:
                import classla
                mapa = os.path.join(_BASE, "data", "classla_resources")
                # modeli nisu u gitu: na novom uredjaju skini ih jednom
                if not os.path.isdir(os.path.join(mapa, "hr")):
                    logger.warning("classla: modela nema, skidam u %s", mapa)
                    classla.download("hr", dir=mapa)
                _NLP = classla.Pipeline(
                    "hr", processors="tokenize,pos", use_gpu=False, dir=mapa, logging_level="ERROR")
            except Exception as e:
                # trajno samo kad nema paketa ili resursa; inace ponovni pokusaj nakon cooldowna
                if isinstance(e, (ImportError, FileNotFoundError)):
                    _PAO = True
                    logger.warning("classla kapija ugasena trajno: %s: %s", type(e).__name__, e)
                else:
                    _PAO_DO = time.monotonic() + _COOLDOWN_S
                    logger.warning("classla se nije ucitala (ponovni pokusaj za %ds): %s: %s",
                                   _COOLDOWN_S, type(e).__name__, e)
    return _NLP


def analiza(html, max_znakova=6000):
    """-> {"rijeci","x","udio_x","sumnjive_rec","primjeri"} ili None ako classla nije dostupna."""
    nlp = _nlp()
    if nlp is None:
        return None
    t = re.sub(r"<!--.*?-->", " ", html or "", flags=re.S)
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)).strip()
    if len(t) < 20:
        return {"rijeci": 0, "x": 0, "udio_x": 0.0, "sumnjive_rec": 0, "primjeri": []}
    # R10a-7: cijeli blok u dijelovima po max_znakova (najvise 4), rez na razmaku
    dijelovi, ostatak = [], t
    while ostatak and len(dijelovi) < 4:
        if len(ostatak) <= max_znakova:
            dijelovi.append(ostatak)
            ostatak = ""
            break
        rez = ostatak.rfind(" ", 0, max_znakova)
        rez = rez if rez > max_znakova // 2 else max_znakova
        dijelovi.append(ostatak[:rez])
        ostatak = ostatak[rez:].lstrip()
    if ostatak:
        logger.warning("classla: blok skracen, %d znakova nije provjereno", len(ostatak))
    sentences = []
    for dio in dijelovi:
        with _LOCK:
            sentences.extend(nlp(dio).sentences)
    ukupno = x = x_mala = sumnjivih = 0
    primjeri = []
    for s in sentences:
        w = [a for a in s.words if re.search(r"[A-Za-zČĆŽŠĐčćžšđ]", a.text)]
        if not w:
            continue
        nx = sum(1 for a in w if a.upos == "X")
        ukupno += len(w)
        x += nx
        x_mala += sum(1 for t_ in w if t_.upos == "X" and t_.text[:1].islower())
        if len(w) >= 4 and nx / len(w) >= 0.3:
            sumnjivih += 1
            if len(primjeri) < 2:
                primjeri.append(" ".join(a.text for a in s.words)[:80])
    return {"rijeci": ukupno, "x": x, "udio_x": round(x / max(ukupno, 1), 3),
            "udio_x_mala": round(x_mala / max(ukupno, 1), 3),
            "sumnjive_rec": sumnjivih, "primjeri": primjeri}
