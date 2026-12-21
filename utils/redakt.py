"""L61/S17: redaktor tajni (API kljuceva) za logove, tracebackove i poruke gresaka."""
import logging
import re

_RX = (
    (re.compile(r"(\b(?:api[_-]?)?key=)[^&\s'\"]+", re.I), r"\1***"),
    (re.compile(r"(x-goog-api-key['\"]?\s*[:=]\s*['\"]?)[^\s'\",}]+", re.I), r"\1***"),
    (re.compile(r"(Authorization['\"]?\s*[:=]\s*['\"]?(?:Bearer\s+|Basic\s+|Token\s+)?)[A-Za-z0-9._~+/=\-]{8,}", re.I), r"\1***"),
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=\-]{8,}"), r"\1***"),
    (re.compile(r"((?:api[_-]?key|secret|access[_-]?token|auth[_-]?token)['\"]?\s*[:=]\s*['\"]?)[^\s'\",}&]{6,}", re.I), r"\1***"),
    (re.compile(r"AIza[0-9A-Za-z_\-]{20,}"), "AIza***"),
    (re.compile(r"\bgsk_[0-9A-Za-z]{16,}"), "gsk_***"),
    (re.compile(r"\b(?:sk|csk|nvapi)-[0-9A-Za-z_\-]{16,}"), "sk-***"),
)


def redaktiraj(tekst) -> str:
    s = str(tekst)
    for rx, zamjena in _RX:
        s = rx.sub(zamjena, s)
    return s


def _patch_formatter() -> None:
    """Tracebackovi i stack info se redaktiraju u Formatteru (poruka je vec redaktirana u tvornici)."""
    F = logging.Formatter
    if getattr(F.formatException, "_redakt", False):
        return
    orig_e, orig_s = F.formatException, F.formatStack

    def fe(self, ei):
        return redaktiraj(orig_e(self, ei))

    def fs(self, si):
        return redaktiraj(orig_s(self, si))

    fe._redakt = True
    fs._redakt = True
    F.formatException = fe
    F.formatStack = fs


def instaliraj_redaktor() -> None:
    """Omota LogRecord tvornicu: svaka log poruka (i traceback) prolazi kroz redaktiraj()."""
    _patch_formatter()
    stara = logging.getLogRecordFactory()
    if getattr(stara, "_redakt", False):
        return

    def tvornica(*a, **k):
        r = stara(*a, **k)
        try:
            r.msg = redaktiraj(r.getMessage())
        except Exception:
            try:
                r.msg = redaktiraj(r.msg) + " | " + redaktiraj(r.args)
            except Exception:
                r.msg = "[poruka nije mogla biti sigurno ispisana]"
        r.args = ()
        return r

    tvornica._redakt = True
    logging.setLogRecordFactory(tvornica)
