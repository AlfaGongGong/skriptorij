# -*- coding: utf-8 -*-
"""epub/ocisti.py: P2.10/P2.11 - u gotovom EPUB-u uklanja <img> bez datoteke u paketu
(npr. indent.jpg iz Calibre izvora) i razvezuje <a href> kojima cilj (datoteka ili #id) ne postoji.
nav/toc dokument se ne dira. Piše atomarno; bez promjene ako nema nalaza.
API: ocisti_epub(putanja, dry=False) -> {"img": n, "link": m, "datoteka": k}"""
from __future__ import annotations

import os
import posixpath
import tempfile
import zipfile
from urllib.parse import unquote, urldefrag

from bs4 import BeautifulSoup

_HTML = (".xhtml", ".html", ".htm")
_VANJSKI = ("http:", "https:", "mailto:", "tel:", "data:", "javascript:", "ftp:")


def _cilj(naziv, ref):
    p = unquote(ref)
    return posixpath.normpath(posixpath.join(posixpath.dirname(naziv), p)) if p else naziv


_BLOK = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "dl", "table",
         "blockquote", "pre", "hr", "address", "noscript", "ins", "del", "script", "style"}


def _blockquote_tekst_u_p(s):
    """XHTML 1.1: blockquote smije imati samo blokove. Goli tekst/inline se omota u <p>, br dijeli odlomke."""
    from bs4 import NavigableString
    n = 0
    for bq in s.find_all("blockquote"):
        djeca = list(bq.children)
        if not any((isinstance(c, NavigableString) and str(c).strip())
                   or (getattr(c, "name", None) and c.name not in _BLOK) for c in djeca):
            continue

        def flush(run, prije, bq=bq):
            nonlocal n
            if not any((isinstance(x, NavigableString) and str(x).strip()) or getattr(x, "name", None) for x in run):
                return
            p = s.new_tag("p")
            if prije is None:
                bq.append(p)
            else:
                prije.insert_before(p)
            for x in run:
                p.append(x.extract())
            n += 1

        run = []
        for c in djeca:
            ime = getattr(c, "name", None)
            if ime == "br":
                flush(run, c); run = []
                c.decompose()
            elif ime in _BLOK:
                flush(run, c); run = []
            else:
                run.append(c)
        flush(run, None)
    return n


_SVG_ATRIBUTI = {a.lower(): a for a in (
    "viewBox", "preserveAspectRatio", "gradientUnits", "gradientTransform", "patternUnits",
    "patternContentUnits", "patternTransform", "clipPathUnits", "maskUnits", "maskContentUnits",
    "primitiveUnits", "filterUnits", "markerHeight", "markerWidth", "markerUnits", "refX", "refY",
    "startOffset", "stdDeviation", "baseFrequency", "numOctaves", "tableValues", "textLength",
    "lengthAdjust", "spreadMethod", "pathLength", "calcMode", "keyPoints", "keySplines", "keyTimes",
    "repeatCount", "repeatDur", "attributeName", "attributeType", "xChannelSelector",
    "yChannelSelector", "zoomAndPan", "stitchTiles", "surfaceScale", "specularConstant",
    "specularExponent", "limitingConeAngle", "pointsAtX", "pointsAtY", "pointsAtZ",
    "diffuseConstant", "edgeMode", "kernelMatrix", "kernelUnitLength", "preserveAlpha",
    "targetX", "targetY", "viewTarget", "requiredExtensions", "requiredFeatures",
    "systemLanguage", "contentScriptType", "contentStyleType",
)}
_SVG_ELEMENTI = {e.lower(): e for e in (
    "linearGradient", "radialGradient", "clipPath", "textPath", "foreignObject", "animateMotion",
    "animateTransform", "feBlend", "feColorMatrix", "feComponentTransfer", "feComposite",
    "feConvolveMatrix", "feDiffuseLighting", "feDisplacementMap", "feDistantLight", "feDropShadow",
    "feFlood", "feFuncA", "feFuncB", "feFuncG", "feFuncR", "feGaussianBlur", "feImage", "feMerge",
    "feMergeNode", "feMorphology", "feOffset", "fePointLight", "feSpecularLighting", "feSpotLight",
    "feTile", "feTurbulence", "altGlyph", "glyphRef",
)}


def _vrati_svg_imena(s):
    """R15a-16: html.parser spusta imena SVG elemenata i atributa u mala slova (viewBox -> viewbox,
    linearGradient -> lineargradient), pa izmijenjena stranica s SVG omotom ostane neispravna.
    Unutar svakog <svg> vraca standardna imena."""
    for svg in s.find_all("svg"):
        for el in [svg] + svg.find_all(True):
            if el.name in _SVG_ELEMENTI:
                el.name = _SVG_ELEMENTI[el.name]
            if el.attrs:
                el.attrs = {_SVG_ATRIBUTI.get(k, k): v for k, v in el.attrs.items()}


def ocisti_epub(putanja, dry=False):
    putanja = str(putanja)
    rez = {"img": 0, "link": 0, "datoteka": 0}
    with zipfile.ZipFile(putanja) as z:
        info = z.infolist()
        # R15a-15: u memoriji su samo HTML stranice; slike i ostalo se citaju tek pri pisanju
        stranice = {i.filename: z.read(i.filename) for i in info if i.filename.lower().endswith(_HTML)}
    donji = {i.filename.lower(): i.filename for i in info}
    ids = {}
    for n, b in stranice.items():
        s = BeautifulSoup(b.decode("utf-8", "replace"), "html.parser")
        ids[n] = {str(e.get(a)) for e in s.find_all(True) for a in ("id", "name") if e.get(a)}
    nova = {}
    for n, b in stranice.items():
        s = BeautifulSoup(b.decode("utf-8", "replace"), "html.parser")
        nav = posixpath.basename(n).lower() in ("nav.xhtml", "toc.xhtml") or s.find(attrs={"epub:type": "toc"}) is not None
        ch = False
        # EPUB 2 / XHTML 1.1: br ne smije biti izravno u body (RSC-005); izvor ga ima izmedju <p>
        for _b in list(s.find_all("br")):
            if _b.parent is not None and _b.parent.name in ("body", "html"):
                _b.decompose()
                ch = True
        if _blockquote_tekst_u_p(s):
            ch = True
        for im in list(s.find_all("img")):
            src = (im.get("src") or "").strip()
            if not src or src.lower().startswith(_VANJSKI):
                continue
            if _cilj(n, src.split("?")[0].split("#")[0]).lower() not in donji:
                roditelj = im.parent
                im.decompose()
                if (roditelj is not None and roditelj.name in ("p", "div") and not roditelj.get("id")
                        and not roditelj.find(True) and not roditelj.get_text(strip=True)):
                    roditelj.decompose()
                rez["img"] += 1
                ch = True
        if not nav:
            for a in list(s.find_all("a", href=True)):
                href = a["href"].strip()
                if not href or href.lower().startswith(_VANJSKI):
                    continue
                p, frag = urldefrag(href)
                st = donji.get(_cilj(n, p).lower())
                mrtav = st is None
                if not mrtav and frag and st in ids and unquote(frag) not in ids[st]:
                    mrtav = True
                if mrtav:
                    a.unwrap()
                    rez["link"] += 1
                    ch = True
        if ch:
            _vrati_svg_imena(s)
            orig = b.decode("utf-8", "replace")
            t = str(s)
            if orig.lstrip().startswith("<?xml") and not t.lstrip().startswith("<?xml"):
                t = orig[: orig.find("?>") + 2] + "\n" + t
            nova[n] = t.encode("utf-8")
    rez["datoteka"] = len(nova)
    if dry or not nova:
        return rez
    fd, tmp = tempfile.mkstemp(suffix=".epub", dir=os.path.dirname(putanja) or ".")
    os.close(fd)
    try:
        with zipfile.ZipFile(putanja) as zi, zipfile.ZipFile(tmp, "w") as zo:
            for i in info:
                zo.writestr(i, nova[i.filename] if i.filename in nova else zi.read(i), compress_type=i.compress_type)
        os.replace(tmp, putanja)
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return rez
