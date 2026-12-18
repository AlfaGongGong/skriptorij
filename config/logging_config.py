"""Konfiguracija logginga za Skriptorij.

P30: razina konzole i razina datoteke su odvojene. Konzola moze biti na ERROR
(main.py), a logs/sistem_DD-MM-YYYY.log i dalje dobiva INFO i vise.
Varijable okoline: BOOKLYFI_LOG_LEVEL (konzola), BOOKLYFI_LOG_FILE_LEVEL (datoteka).
"""

import logging
import os
import sys

_ZNAK_KONZOLE = "_skriptorij_konzola"


def _razina(vrijednost, zadano: int) -> int:
    if isinstance(vrijednost, int) and not isinstance(vrijednost, bool):
        return vrijednost
    r = logging.getLevelName(str(vrijednost or "").strip().upper())
    return r if isinstance(r, int) else zadano


class _BezGresaka(logging.Filter):
    """ERROR i CRITICAL ispisuje samo _CriticalTerminalHandler (inace bi svaka greska bila dvaput)."""

    def filter(self, record: logging.LogRecord) -> bool:
        return record.levelno < logging.ERROR


class _CriticalTerminalHandler(logging.StreamHandler):
    """Ispisuje ERROR/CRITICAL poruke direktno u terminal (stdout), obojeno."""

    COLORS = {
        logging.CRITICAL: "\x1b[1;97;41m",  # bijelo na crvenom
        logging.ERROR: "\x1b[1;91m",  # svijetlocrveno
    }
    RESET = "\x1b[0m"

    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno >= logging.ERROR:
            color = self.COLORS.get(record.levelno, self.COLORS[logging.ERROR])
            msg = self.format(record)
            try:
                sys.stdout.write(f"{color}[KRITIČNO] {msg}{self.RESET}\n")
                sys.stdout.flush()
            except Exception:
                self.handleError(record)


def configure_logging(level=None, file_level=None) -> None:
    """Postavi logging.

    level      - razina konzole (int ili ime, zadano INFO)
    file_level - razina datoteke logs/sistem_*.log (zadano INFO ili BOOKLYFI_LOG_FILE_LEVEL)
    Root logger dobiva nizu od dvije razine, da datoteka ne ostane bez poruka
    kad je konzola utisana. Funkcija je idempotentna (ponovni poziv ne dupla handlere).
    """
    konzola = _razina(level, logging.INFO)
    datoteka = _razina(
        file_level if file_level is not None else os.environ.get("BOOKLYFI_LOG_FILE_LEVEL"),
        logging.INFO,
    )

    # Werkzeug request log — ograniči na WARNING da ne zatrpa konzolu
    logging.getLogger("werkzeug").setLevel(logging.WARNING)

    root = logging.getLogger()
    root.setLevel(min(konzola, datoteka))
    fmt = logging.Formatter(
        "[%(asctime)s] %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    konzolni = next((h for h in root.handlers if getattr(h, _ZNAK_KONZOLE, False)), None)
    if konzolni is None:
        konzolni = logging.StreamHandler(sys.stdout)
        setattr(konzolni, _ZNAK_KONZOLE, True)
        konzolni.addFilter(_BezGresaka())
        konzolni.setFormatter(fmt)
        root.addHandler(konzolni)
    konzolni.setLevel(konzola)

    if not any(isinstance(h, _CriticalTerminalHandler) for h in root.handlers):
        crit = _CriticalTerminalHandler(sys.stdout)
        crit.setLevel(logging.ERROR)
        crit.setFormatter(fmt)
        root.addHandler(crit)

    try:
        from utils.redakt import instaliraj_redaktor

        instaliraj_redaktor()
    except Exception:
        logging.getLogger(__name__).error(
            "[logging_config] redaktor logova NIJE aktivan: tajne se mogu pojaviti u logu"
        )

    # ── Inicijalizuj file logger (sistem.log po datumu) ───────────────────────
    # Uvoz pokretanjem side-effecta u system_logger.py — automatski dodaje
    # DailyFileHandler na root logger koji hvata SVE module.
    try:
        from config.system_logger import syslog  # noqa: F401 — inicijalizacija

        syslog.info(
            "[logging_config] File logging aktivan → logs/sistem_DD-MM-YYYY.log"
        )
    except Exception as exc:
        logging.getLogger(__name__).warning(
            "[logging_config] Nije moguće inicijalizirati file logger: %s", exc
        )
