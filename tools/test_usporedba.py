"""Testovi s prikazom napretka i usporedba po imenima (junitxml).

pokreni IZLAZ.json [argumenti za pytest]   (puni ispis: IZLAZ.log)
usporedi PRIJE.json POSLIJE.json           (izlaz 1 ako ima novih padova)
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path


def vrijeme(s):
    return f"{int(s) // 60}:{int(s) % 60:02d}"


class Napredak:
    def __init__(self, izlaz):
        self.izlaz = izlaz
        self.ukupno = self.gotovo = self.palo = self.prag = 0
        self.test, self.od = "", time.time()
        self.start = self.zadnji = time.time()
        self.lock = threading.Lock()
        threading.Thread(target=self.puls, daemon=True).start()

    def ispis(self):
        with self.lock:
            sad = time.time()
            self.zadnji = sad
            proslo = sad - self.start
            if not self.ukupno:
                red = f"... skupljam testove, proslo {vrijeme(proslo)}"
            else:
                red = (f"{100 * self.gotovo // self.ukupno:3d}%  {self.gotovo}/{self.ukupno}"
                       f"  palo {self.palo}  proslo {vrijeme(proslo)}")
                if self.gotovo:
                    ostalo = proslo / self.gotovo * (self.ukupno - self.gotovo)
                    red += f"  jos oko {vrijeme(ostalo)}"
                if self.test and sad - self.od > 30:
                    red += f"\n     radi: {self.test} ({vrijeme(sad - self.od)})"
                    if sad - self.od > 120:
                        red += "  <- mozda zaglavio"
            print(red, file=self.izlaz, flush=True)

    def puls(self):
        while True:
            time.sleep(1)
            if time.time() - self.zadnji >= 15:
                self.ispis()

    def pytest_collection_finish(self, session):
        self.ukupno = len(session.items)
        self.ispis()

    def pytest_runtest_logstart(self, nodeid, location):
        self.test, self.od = nodeid, time.time()

    def pytest_runtest_logreport(self, report):
        if report.failed:
            self.palo += 1

    def pytest_runtest_logfinish(self, nodeid, location):
        self.gotovo += 1
        self.test = ""
        posto = 100 * self.gotovo // max(self.ukupno, 1)
        if posto >= self.prag + 5 or self.gotovo == self.ukupno:
            self.prag = posto
            self.ispis()


def unutra(args):
    import pytest

    sys.path[0] = os.getcwd()
    izlaz = os.fdopen(os.dup(2), "w")
    return int(pytest.main(args, plugins=[Napredak(izlaz)]))


def pokreni(izlaz, args):
    dnevnik = Path(izlaz).with_suffix(".log")
    with tempfile.TemporaryDirectory() as d:
        xml = Path(d) / "r.xml"
        cmd = [sys.executable, __file__, "_pytest", "-p", "no:cacheprovider", f"--junitxml={xml}", *args]
        with open(dnevnik, "w") as f:
            try:
                kod = subprocess.run(cmd, stdout=f, timeout=1800).returncode
            except subprocess.TimeoutExpired:
                print("prekinuto nakon 30 minuta")
                return 2
        if kod not in (0, 1) or not xml.exists():
            print(f"pytest nije zavrsio (kod {kod}), vidi {dnevnik}")
            return 2
        svi, pali = set(), set()
        for tc in ET.parse(xml).iter("testcase"):
            ime = f"{tc.get('classname')}::{tc.get('name')}"
            svi.add(ime)
            if tc.find("failure") is not None or tc.find("error") is not None:
                pali.add(ime)
    if not svi:
        print("nema nijednog testa")
        return 2
    Path(izlaz).write_text(json.dumps({"svi": sorted(svi), "pali": sorted(pali)}), "utf-8")
    print(f"UKUPNO {len(svi)}, PALO {len(pali)}")
    return 0


def usporedi(prije, poslije):
    a, b = (json.loads(Path(p).read_text("utf-8")) for p in (prije, poslije))
    novi = sorted(set(b["pali"]) - set(a["pali"]))
    print(f"prije palo {len(a['pali'])}/{len(a['svi'])}, poslije {len(b['pali'])}/{len(b['svi'])}")
    for ime in novi:
        print("NOVI PAD:", ime)
    return 1 if novi else 0


if __name__ == "__main__":
    if sys.argv[1] == "_pytest":
        sys.exit(unutra(sys.argv[2:]))
    if sys.argv[1] == "pokreni":
        sys.exit(pokreni(sys.argv[2], sys.argv[3:]))
    sys.exit(usporedi(sys.argv[2], sys.argv[3]))
