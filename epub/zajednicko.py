"""P35 (R13-13, R15a-20): jedna kopija ukrasnih slika i CSS-a za cijeli EPUB."""

import base64
import hashlib
import html
import posixpath
import re

_SLIKA_RX = re.compile(r"""src=(["'])data:image/(png|jpeg|jpg|gif);base64,([A-Za-z0-9+/=\s]+)\1""")
_STIL_RX = re.compile(r"<style\b[^>]*>(.*?)</style>", re.S | re.I)
_MANIFEST_RX = re.compile(r"</((?:[\w-]+:)?)manifest\s*>")
_HTML = (".xhtml", ".html", ".htm")


def _css(sadrzaj):
    return html.unescape(sadrzaj).strip()


def objedini(files, opf_path):
    """Mijenja files na mjestu; vraca (broj_slika, broj_css). Bez manifesta ne dira nista."""
    opf = files[opf_path].decode("utf-8")
    if not _MANIFEST_RX.search(opf):
        return 0, 0
    mapa = posixpath.dirname(opf_path)

    stranice = {}
    for ime, podaci in files.items():
        if ime.lower().endswith(_HTML):
            try:
                stranice[ime] = podaci.decode("utf-8")
            except UnicodeDecodeError:
                continue

    brojac = {}
    for tekst in stranice.values():
        for css in {_css(m) for m in _STIL_RX.findall(tekst)}:
            brojac[css] = brojac.get(css, 0) + 1
    zajednicki = {c for c, n in brojac.items() if n > 1 and c and "url(" not in c}

    novi = {}  # puna putanja -> (podaci, media-type)
    promjene = {}
    for ime, tekst in stranice.items():
        baza = posixpath.dirname(ime) or "."

        def slika(m):
            vrsta = "jpeg" if m.group(2) == "jpg" else m.group(2)
            podaci = base64.b64decode(m.group(3))
            naziv = "booklyfi-slika-%s.%s" % (hashlib.sha1(podaci).hexdigest()[:12],
                                              "jpg" if vrsta == "jpeg" else vrsta)
            put = posixpath.join(mapa, naziv)
            novi[put] = (podaci, "image/" + vrsta)
            return 'src="%s"' % posixpath.relpath(put, baza)

        izlaz = _SLIKA_RX.sub(slika, tekst)
        kraj = izlaz.find("</head>")

        def stil(m):
            css = _css(m.group(1))
            if css not in zajednicki or m.start() > kraj:
                return m.group(0)
            naziv = "booklyfi-%s.css" % hashlib.sha1(css.encode("utf-8")).hexdigest()[:12]
            put = posixpath.join(mapa, naziv)
            novi[put] = ((css + "\n").encode("utf-8"), "text/css")
            return '<link rel="stylesheet" type="text/css" href="%s"/>' % posixpath.relpath(put, baza)

        izlaz = _STIL_RX.sub(stil, izlaz)
        if izlaz != tekst:
            promjene[ime] = izlaz.encode("utf-8")

    stavke = []
    for put, (_, vrsta) in sorted(novi.items()):
        href = posixpath.relpath(put, mapa or ".")
        if 'href="%s"' % href not in opf:
            stavke.append((posixpath.splitext(href)[0].replace("booklyfi-", "booklyfi-z-"), href, vrsta))
    if stavke:
        m = _MANIFEST_RX.search(opf)
        dodatak = "".join(
            '<%sitem id="%s" href="%s" media-type="%s"/>\n' % (m.group(1), i, h, v) for i, h, v in stavke
        )
        opf = opf[: m.start()] + dodatak + opf[m.start():]

    files.update(promjene)
    for put, (podaci, _) in novi.items():
        files[put] = podaci
    files[opf_path] = opf.encode("utf-8")
    css_n = sum(1 for _, v in novi.values() if v == "text/css")
    return len(novi) - css_n, css_n
