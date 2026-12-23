"""Usporedba testova po imenima (junitxml), neovisno o razini ispisa pytesta.

pokreni IZLAZ.json [argumenti za pytest]
usporedi PRIJE.json POSLIJE.json   (izlaz 1 ako ima novih padova)
"""

import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path


def pokreni(izlaz, args):
    with tempfile.TemporaryDirectory() as d:
        xml = Path(d) / "r.xml"
        cmd = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", f"--junitxml={xml}", *args]
        kod = subprocess.run(cmd, timeout=3600).returncode
        if kod not in (0, 1) or not xml.exists():
            print(f"pytest nije zavrsio (kod {kod})")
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
    if sys.argv[1] == "pokreni":
        sys.exit(pokreni(sys.argv[2], sys.argv[3:]))
    sys.exit(usporedi(sys.argv[2], sys.argv[3]))
