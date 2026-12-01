"""R10a-2: JEDAN parser glosarskih redaka ("- EN -> HR (spoji sa: X) [kategorija]").
Koriste ga strukturna_kapija i oov_kapija."""
import re

_RX = re.compile(r"^-?\s*(.+?)\s*->\s*(.+?)(?:\s+\(spoji sa:[^)]*\))?(?:\s*(\[[^\]]*\]))?\s*$")


def parsiraj(linija, trazi_kategoriju=False):
    """-> (en, hr) ili None. Nastavak "(spoji sa: ...)" i "[kategorija]" se skidaju.
    trazi_kategoriju=True: redak mora imati i "[kategorija]"."""
    m = _RX.match(str(linija or "").strip())
    if not m:
        return None
    if trazi_kategoriju and not m.group(3):
        return None
    en, hr = m.group(1).strip(), m.group(2).strip()
    if not en or not hr:
        return None
    return en, hr
