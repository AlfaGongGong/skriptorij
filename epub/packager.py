from utils.file_utils import atomic_write_text
import logging
import os
logger = logging.getLogger(__name__)
import contextlib
import re

# epub/packager.py
import shutil
import zipfile
from pathlib import Path

# S14 (R14-2, R14a-1): zastita container.xml radi na disku (stara funkcija u styler.py ne postoji)
_CONTAINER_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
    "  <rootfiles>\n"
    '    <rootfile full-path="{opf}" media-type="application/oebps-package+xml"/>\n'
    "  </rootfiles>\n"
    "</container>\n"
)


def _osiguraj_container_xml(work_dir) -> bool:
    """True ako je container.xml bio nevaljan/nedostajao pa je regeneriran iz prvog .opf."""
    from html import escape as _esc

    work_dir = Path(work_dir)
    cont = work_dir / "META-INF" / "container.xml"
    if cont.exists():
        try:
            if "full-path" in cont.read_text(encoding="utf-8", errors="ignore"):
                return False
        except OSError:
            pass
    opfs = sorted(p for p in work_dir.rglob("*.opf") if "checkpoints" not in p.parts)
    if not opfs:
        logger.warning("[S14] container.xml nedostaje, a nema .opf fajla")
        return False
    rel = opfs[0].relative_to(work_dir).as_posix()
    cont.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(cont, _CONTAINER_XML.format(opf=_esc(rel, quote=True)), encoding="utf-8")
    return True

# ─────────────────────────────────────────────────────────────────────────────
# Pomoćna: efektivni OUTPUT_DIR (s fallbackom)
# ─────────────────────────────────────────────────────────────────────────────


_STARE_KLASE = ("dc1_", "galley", "drop_capital", "toc-", "chapter", "page-", "bt1_", "bt2_")


def _get_output_dir() -> Path:
    """
    Vraća OUTPUT_DIR iz settings-a.
    Ako Android putanja nije dostupna, vraća INPUT_DIR kao fallback.
    """
    try:
        from config.settings import OUTPUT_DIR

        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        return OUTPUT_DIR
    except Exception:
        try:
            from config.settings import INPUT_DIR

            return INPUT_DIR
        except Exception:
            return Path("data")


# ─────────────────────────────────────────────────────────────────────────────
# Live EPUB (u toku obrade)
# ─────────────────────────────────────────────────────────────────────────────


def buildlive_epub(self):
    """Gradi privremeni live EPUB u INPUT_DIR za pregled u toku obrade."""
    try:
        from config.settings import INPUT_DIR

        live_dir = Path(INPUT_DIR)
    except Exception:
        live_dir = self.book_path.parent

    live_epub = live_dir / f"(LIVE)_{self.clean_book_name}.epub"
    tmp = Path(str(live_epub) + ".tmp")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            mimetype = self.work_dir / "mimetype"
            if mimetype.is_file():
                z.write(mimetype, "mimetype", compress_type=zipfile.ZIP_STORED)
            for f in self.work_dir.rglob("*"):
                if f.is_file() and "checkpoints" not in f.parts and f.name != "mimetype":
                    z.write(f, f.relative_to(self.work_dir))
        os.replace(tmp, live_epub)
    except Exception as e:
        self.log(f"⚠️ Live EPUB greška: {e}", "warning")
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)


# ─────────────────────────────────────────────────────────────────────────────
# Osnovni CSS & TOC
# ─────────────────────────────────────────────────────────────────────────────


def apply_dropcap_and_toc(self, soup, html_file, samo_dropcap=False):
    """
    Injectira osnovni CSS i puni TOC listu za NCX navigaciju.

    FIX 2026-09-27 v2: Deterministički TOC bez AI.
    Prioritet naslova:
      1. <h1> / <h2> / <h3> iz HTML-a (originalni naslov poglavlja)
      2. Prva rečenica iz prvog <p> s >= 20 znakova
      3. Filename (zadnji fallback)

    Parametar samo_dropcap se ignoriše (dropcap radi Stil tab).
    """
    from epub.styling import _inject_epub_global_css

    _inject_epub_global_css(soup)

    rel_path = html_file.relative_to(self.work_dir)
    title = None

    # ── 1. Traži <h1>/<h2>/<h3> ──────────────────────────────────────────
    for tag in ["h1", "h2", "h3"]:
        h = soup.find(tag)
        if h and h.get_text(strip=True):
            title = h.get_text(strip=True)[:60]
            break

    # ── 2. Prva rečenica iz prvog <p> ─────────────────────────────────────
    if not title:
        first_p = next(
            (_x for _x in soup.find_all("p", limit=8) if len(_x.get_text(strip=True)) >= 20),
            None,
        )
        if first_p:
            para = first_p.get_text(strip=True)
            if len(para) >= 20:
                # Prva rečenica (do . ! ?)
                m_sent = re.match(r"^([^.!?]{10,90})[.!?]", para)
                if m_sent:
                    candidate = m_sent.group(1).strip()
                    # Očisti vodeće navodnike/crtice
                    candidate = candidate.lstrip('"\u201e\u201c\u2018\u2019\u2014-– ')
                    if len(candidate) >= 5:
                        title = candidate + "\u2026"
                if not title:
                    # Nema točke — uzmi prvih 60 znakova
                    title = para[:60].strip()
                    if len(para) > 60:
                        title += "\u2026"

    # ── 3. Fallback na filename ──────────────────────────────────────────
    if not title:
        title = (
            html_file.stem.replace("chapter", "Poglavlje ").replace("_", " ").title()
        )

    href = str(rel_path).replace("\\", "/")
    if not any(e[1] == href for e in self.toc_entries):
        self.toc_entries.append((title, href))


def _esc_x(v) -> str:
    """S14 (R14a-12): XML escape za tekst i atribute."""
    from html import escape as _e

    return _e(str(v), quote=True)


def _ncx_href(href) -> str:
    """S14 (R14a-12): putanja u NCX src: URL-kodirana (vec kodirano ostaje), pa XML-escapeana."""
    from urllib.parse import quote as _q

    return _esc_x(_q(str(href), safe="/#%:@!$&'()*+,;=~-._"))


def generate_ncx(self):
    """Minimalni NCX generator za EPUB navigaciju."""
    ncx_path = self.work_dir / "toc.ncx"

    nav_points = ""
    for i, (title, href) in enumerate(self.toc_entries, 1):
        safe_title = (
            title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        )
        nav_points += (
            f'    <navPoint id="nav{i}" playOrder="{i}">\n'
            f"      <navLabel><text>{safe_title}</text></navLabel>\n"
            f'      <content src="{_ncx_href(href)}"/>\n'
            f"    </navPoint>\n"
        )

    book_title = self.book_context.get("title", self.clean_book_name)

    ncx_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE ncx PUBLIC "-//NISO//DTD ncx 2005-1//EN" "http://www.daisy.org/z3986/2005/ncx-2005-1.dtd">
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <head>
    <meta name="dtb:uid" content="{_esc_x(self.clean_book_name)}"/>
    <meta name="dtb:depth" content="1"/>
    <meta name="dtb:totalPageCount" content="0"/>
    <meta name="dtb:maxPageNumber" content="0"/>
  </head>
  <docTitle><text>{_esc_x(book_title)}</text></docTitle>
  <navMap>
{nav_points}  </navMap>
</ncx>"""

    atomic_write_text(ncx_path, ncx_content, encoding="utf-8")
    self.log(
        f"📑 NCX navigacija generirana ({len(self.toc_entries)} poglavlja)",
        "tech",
    )


# ─────────────────────────────────────────────────────────────────────────────
# FINALIZE — pakuje EPUB i kopira u MoonReader
# ─────────────────────────────────────────────────────────────────────────────


# ═══════════════════════════════════════════════════════════════════════
# FINALNI FIXEVI — dropcap, ornament, CSS, TOC, atributi
# ═══════════════════════════════════════════════════════════════════════


def _dodaj_css_u_manifest(work_dir, css_path) -> bool:
    """S14 (R14a-11): styles.css mora biti u OPF manifestu (epubcheck). True ako je dodan."""
    import os as _os
    from html import escape as _e
    from urllib.parse import quote as _q

    opfs = sorted(p for p in Path(work_dir).rglob("*.opf") if "checkpoints" not in p.parts)
    if not opfs:
        return False
    opf = opfs[0]
    txt = opf.read_text(encoding="utf-8")
    rel = _os.path.relpath(str(css_path), str(opf.parent)).replace(_os.sep, "/")
    if 'id="booklyfi-styles-css"' in txt or "</manifest>" not in txt or ('href="' + rel + '"') in txt:
        return False
    stavka = '    <item id="booklyfi-styles-css" href="%s" media-type="text/css"/>\n  ' % _e(_q(rel, safe="/"), quote=True)
    atomic_write_text(opf, txt.replace("</manifest>", stavka + "</manifest>", 1), encoding="utf-8")
    return True


def _ocisti_jednoslovne_spanove(soup):
    """P12: span bez stila s JEDNIM slovom se brise samo ako je to duplikat (isto slovo
    odmah iza, ostatak starog dropcapa); inace se samo odmota i slovo ostaje u tekstu
    (npr. rijeci 'I', 'a', 'u'). Vraca (obrisano_duplikata, odmotano)."""
    from bs4 import NavigableString as _NSj

    n_dup = n_unwrap = 0
    for span in list(soup.find_all("span")):
        if span.get("style"):
            continue
        t = span.get_text(strip=True)
        if not (len(t) == 1 and t.isalpha()):
            continue
        sl = span.next_sibling
        iza = str(sl)[:1] if isinstance(sl, _NSj) else ""
        if iza and iza.lower() == t.lower():
            span.decompose()
            n_dup += 1
        else:
            span.unwrap()
            n_unwrap += 1
    return n_dup, n_unwrap


def _finaliziraj_fix_epub(self):
    """
    Primijeni sve fixeve na EPUB prije finalnog pakovanja:
      - Dropcap (dodaj ako fali)
      - Ornament (dodaj ako fali)
      - CSS spajanje u styles.css
      - TOC NCX regeneracija s HR naslovima
      - Obrisi root toc.ncx
      - Ocisti stare spanove
      - Popravi pokvarene atribute
    """
    import re as _re

    from bs4 import BeautifulSoup as _BS

    work_dir = self.work_dir
    if not work_dir.exists():
        return

    # Nadji OPF i images dir
    opf = next(work_dir.rglob("*.opf"), None)
    base_dir = opf.parent if opf else work_dir

    # 1. Ocisti atribute + stari spanovi + dropcap + ornament
    for ext in ("*.xhtml", "*.html", "*.htm"):
        for f in work_dir.rglob(ext):
            try:
                html = f.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue

            # Ocisti „ iz HTML atributa
            def _clean_tag(m):
                tag = m.group(0)
                if "„" in tag or "“" in tag or "”" in tag:
                    tag = tag.replace("„", "").replace("“", "").replace("”", "")
                return tag

            html = _re.sub(r"<[^>]+>", _clean_tag, html)

            soup = _BS(html, "html.parser")

            # Stari spanovi bez stila: duplikat slova se brise, pravo slovo ostaje (P12)
            _ocisti_jednoslovne_spanove(soup)

            # Fix pokvareni src
            for el in soup.find_all(True):
                if "src" in el.attrs:
                    src = el.attrs["src"]
                    if isinstance(src, str):
                        novi = src.rstrip("/\"'")
                        m = _re.search(
                            r"\.(png|jpg|jpeg|gif|webp|svg)", novi, _re.IGNORECASE
                        )
                        if m:
                            novi = novi[: m.end()]
                        if novi != src and novi:
                            el.attrs["src"] = novi

            out = str(soup)
            if not out.startswith("<?xml"):
                out = '<?xml version="1.0" encoding="utf-8"?>\n' + out
            atomic_write_text(f, out, encoding="utf-8")

    # 2. CSS spajanje
    css_blokovi = []  # S14 (R14a-11): redoslijed pojavljivanja, bez duplikata
    for ext in ("*.xhtml", "*.html", "*.htm"):
        for f in sorted(work_dir.rglob(ext)):
            try:
                html = f.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            soup = _BS(html, "html.parser")
            for style in soup.find_all("style"):
                if style.string:
                    _b = style.string.strip()
                    if _b and _b not in css_blokovi:
                        css_blokovi.append(_b)

    if css_blokovi:
        css_path = base_dir / "styles.css"
        atomic_write_text(css_path, "\n\n".join(css_blokovi), encoding="utf-8")
        try:
            _dodaj_css_u_manifest(work_dir, css_path)
        except Exception:
            logger.exception("[S14] manifest styles.css")

        for f in work_dir.rglob("*"):
            if f.suffix.lower() not in (".xhtml", ".html", ".htm"):
                continue
            try:
                html = f.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            soup = _BS(html, "html.parser")
            head = soup.find("head")
            if head is None:
                continue
            ima_stil = False
            for style in head.find_all("style"):
                style.decompose()
                ima_stil = True
            if not ima_stil:
                continue
            try:
                rel = f.relative_to(base_dir)
                depth = len(rel.parts) - 1
                rel_href = ("../" * depth) + "styles.css"
            except Exception:
                rel_href = "styles.css"
            link = soup.new_tag(
                "link", rel="stylesheet", type="text/css", href=rel_href
            )
            head.append(link)
            out = str(soup)
            if not out.startswith("<?xml"):
                out = '<?xml version="1.0" encoding="utf-8"?>\n' + out
            atomic_write_text(f, out, encoding="utf-8")

    # 3. TOC NCX regeneracija
    ncx_path = None
    for f in work_dir.rglob("*.ncx"):
        if "OEBPS" in str(f):
            ncx_path = f
            break
    if ncx_path is None:
        for f in work_dir.rglob("*.ncx"):
            ncx_path = f
            break

    toc_xhtml = next(work_dir.rglob("toc.xhtml"), None)
    if ncx_path and toc_xhtml:
        try:
            href_map = {}
            soup = _BS(toc_xhtml.read_text(encoding="utf-8"), "html.parser")
            for a in soup.find_all("a"):
                h = (a.get("href") or "").strip().lstrip("./")
                t = a.get_text(strip=True)
                if h and t:
                    href_map[h] = t

            ncx_text = ncx_path.read_text(encoding="utf-8")
            text_iter = list(_re.finditer(r"<text>([^<]*)</text>", ncx_text))
            content_iter = list(_re.finditer(r'<content[^>]*src="([^"]+)"', ncx_text))
            zamjene = []
            for tm in text_iter:
                if ncx_text[: tm.start()].rstrip().endswith("<docTitle>"):
                    continue
                stari = tm.group(1)
                src = None
                for cm in content_iter:
                    if cm.start() > tm.start():
                        src = cm.group(1).strip().lstrip("./").split("/")[-1]
                        break
                if src and src in href_map:
                    novi = href_map[src]
                    if stari != novi:
                        zamjene.append((tm.start(1), tm.end(1), novi))

            if zamjene:
                novi_ncx = ncx_text
                for start, end, novi in reversed(zamjene):
                    novi_ncx = novi_ncx[:start] + novi + novi_ncx[end:]
                atomic_write_text(ncx_path, novi_ncx, encoding="utf-8")
        except Exception:
            logger.exception("[C1_kriticno] packager.py:336 Exception")

    # 4. Obrisi root toc.ncx
    oebps_ncx = work_dir / "OEBPS" / "toc.ncx"
    root_ncx = work_dir / "toc.ncx"
    if oebps_ncx.exists() and root_ncx.exists():
        root_ncx.unlink()

    # Tipografija na tekstualnim čvorovima (ne regex na HTML-u)
    try:
        from core.tipografija import normaliziraj_soup as _tip_n
        from bs4 import BeautifulSoup as _BS_typo
        n_typo = 0
        for _f in list(work_dir.rglob("*.xhtml")) + list(work_dir.rglob("*.html")):
            try:
                _raw = _f.read_text(encoding="utf-8")
                _soup = _BS_typo(_raw, "html.parser")
                _changed = _tip_n(_soup, razdvoji=True) > 0
                if _changed:
                    atomic_write_text(_f, str(_soup), encoding="utf-8")
                    n_typo += 1
            except Exception as _e:
                logger.debug("[M17] %s:%d ignorirana iznimka %s", "packager.py", 364, type(_e).__name__)
        if n_typo:
            self.log(f"Tipografija: {n_typo} fajlova", "tech")
    except Exception as _e:
        self.log(f"Tipografija greška: {_e}", "warning")

    self.log("Finalni fixevi primijenjeni", "tech")


def _spoji_chk_u_html(engine):
    """
    FIX 2026-10-26: Spoji .chk blokove u HTML fajlove u work_dir PRE
    pakovanja EPUB-a.

    Uzrok problema: process_single_file_worker ažurira HTML iz final_parts,
    ali kad su svi blokovi cache hit, može se desiti da se HTML ne ažurira
    sinhrono sa .chk → finalize() pakuje HTML od PREVOD-a (837k) umesto
    lekturiranog (.chk, 918k). Gubitak 81k.

    Rešenje: pre pakovanja, za svaki HTML koji ima .chk u checkpoint_dir,
    spoji sve .chk blokove (sortirano po blok_idx) i prepiši <body>.

    Idempotentno — ne menja ništa ako su .chk već spojeni u HTML.
    """
    import re as _re_sk
    from pathlib import Path as _P

    from bs4 import BeautifulSoup as _BS

    work_dir = _P(engine.work_dir)
    checkpoint_dir = _P(engine.checkpoint_dir)

    def _ima_html_bilo_gdje(d):
        # X03: HTML moze biti u OEBPS/... a ne samo u text/ ili korijenu
        try:
            return any("checkpoints" not in _x.parts for _x in d.rglob("*.*html"))
        except Exception:
            return False

    # P06: samo mapa koju je engine odredio za OVU knjigu. "Slicna" mapa je tudja
    # knjiga, a prijevod upisan u nju ionako ne bi usao u EPUB (pakuje se work_dir).
    if not (
        checkpoint_dir.exists()
        and any(checkpoint_dir.glob("*.chk"))
        and _ima_html_bilo_gdje(work_dir)
    ):
        try:
            _n_chk = len(list(checkpoint_dir.glob("*.chk"))) if checkpoint_dir.exists() else "nema mape"
            _n_html = sum(1 for _ in work_dir.rglob("*.*html")) if work_dir.exists() else "nema mape"
        except Exception:
            _n_chk = _n_html = "?"
        engine.log(
            f"⚠ _spoji_chk_u_html: nema _skr_ sa .chk + text/ [X03 work_dir={work_dir} "
            f"chk={_n_chk} html={_n_html}]",
            "warning",
        )
        engine._spoji_bez_skr = True  # G37: finalize odlucuje je li to greska
        return 0

    # Skupi .chk po HTML fajlu
    chks = {}
    for f in checkpoint_dir.glob("*.chk"):
        if f.stem.endswith((".prevod", ".lektura")):
            continue
        m = _re_sk.match(r"(.+?)_blok_(\d+)$", f.stem)
        if not m:
            continue
        chks.setdefault(m.group(1), {})[int(m.group(2))] = f

    if not chks:
        return 0

    def _ocisti_chk(t):
        t = _re_sk.sub(r"<!--\s*chunk_sha[^>]*-->\s*\n?", "", t)
        # P13: jedan popis kljuceva i jedno ciscenje omotaca (epub/chk_omotac.py)
        from epub.chk_omotac import izvuci_iz_omotaca as _iz_om, spasi_pokvareni as _spasi
        _v, _st = _iz_om(t)
        if _st == "ok":
            return _v
        if _st == "prazan":
            return ""
        if _st == "pokvaren":
            logger.warning("[P13] pokvaren JSON omotac u .chk, skinut prefiks")
            return _spasi(t)
        return t

    # P06: dokumenti po imenu; isto ime u dvije mape = ne zna se koje je poglavlje
    po_imenu = {}
    for x in work_dir.rglob("*"):
        if x.is_file() and "checkpoints" not in x.parts:
            po_imenu.setdefault(x.name, []).append(x)

    zamenjeno = 0
    for html_name, blokovi in chks.items():
        # G41: indeksi blokova moraju biti uzastopni 0..n-1; inace bi se tijelo
        # poglavlja prepisalo nepotpunim prijevodom (rupa = izgubljen tekst).
        _idx = sorted(blokovi.keys())
        _rupe = sorted(set(range(_idx[-1] + 1)) - set(_idx)) if _idx else []
        if _rupe:
            engine.log(
                f"❌ G41: {html_name}: nedostaju .chk blokovi {_rupe[:10]}"
                f"{'...' if len(_rupe) > 10 else ''} (ima {len(_idx)}, zadnji {_idx[-1]}); "
                "poglavlje se NE prepisuje",
                "error",
            )
            engine._spoji_rupe = list(getattr(engine, "_spoji_rupe", [])) + [html_name]
            continue
        nadjeni = po_imenu.get(html_name, [])
        if len(nadjeni) > 1:
            engine.log(
                f"❌ {html_name}: {len(nadjeni)} dokumenta istog imena; poglavlje se NE prepisuje",
                "error",
            )
            engine._spoji_rupe = list(getattr(engine, "_spoji_rupe", [])) + [html_name]
            continue
        if not nadjeni:
            engine.log(f"⚠ {html_name}: ima .chk, ali nema dokumenta", "warning")
            continue
        src = nadjeni[0]

        try:
            soup = _BS(src.read_text("utf-8", errors="ignore"), "html.parser")
        except Exception as _e:
            logger.debug("[M17] %s:%d ignorirana iznimka %s", "packager.py", 651, type(_e).__name__)
            continue

        body = soup.body
        if not body:
            continue

        delovi = []
        for i in sorted(blokovi.keys()):
            raw = _ocisti_chk(blokovi[i].read_text("utf-8", errors="ignore")).strip()
            if not raw:
                continue

            # FIX 2026-10-26: Očisti .chk pre ubacivanja u HTML.
            # .chk može imati sirovi HTML iz lekture:
            #   - <div class="galley-rw">, <span class="dc1_drop_capital_">
            #   - <a> tagove, <section> tagove
            #   - ASCII navodnike "..." u dijalogu (treba → —)
            # Redosled: strip → normalizuj → dijalog
            try:
                from bs4 import BeautifulSoup as _BS_C
                _tmp_soup = _BS_C(raw, "html.parser")

                # 1. Skini stare klase (dc1_drop_capital_, galley-rw, itd.)
                for el in _tmp_soup.find_all(True):
                    if el.get("class"):
                        klase = el.get("class") or []
                        if isinstance(klase, str):
                            klase = klase.split()
                        nove = [
                            k for k in klase
                            if not any(x in k.lower() for x in _STARE_KLASE)
                        ]
                        if nove:
                            el["class"] = nove
                        else:
                            del el["class"]
                    # Skini id koji je Calibre-ov anchor
                    if el.get("id") and el.name in ("h1", "h2", "h3", "a", "section"):
                        if any(x in str(el.get("id")).lower() for x in (
                            "chapter", "toc-", "page-", "1737",
                        )):
                            del el["id"]

                # 2. Skini <a> tagove koji su samo navigacioni (bez href ili href u istoj knjizi)
                for a in _tmp_soup.find_all("a"):
                    href = a.get("href", "")
                    if not href or href.startswith("#") or "part0" in href or "toc-" in href:
                        a.unwrap()

                # 3. Skini <section> (unwrap)
                for sec in _tmp_soup.find_all("section"):
                    sec.unwrap()

                # div sa tekstom (bez blok-djece) -> <p>, da odlomci ne ostanu goli
                for _d in _tmp_soup.find_all("div"):
                    if _d.get_text(strip=True) and not _d.find(["p", "div", "ul", "ol", "table", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6"]):
                        _d.name = "p"

                # 4. Skini <div> sa tekstom → unwrap, sa decom → unwrap
                for div in _tmp_soup.find_all("div"):
                    div.unwrap()

                # 5. Skini <span> sa decom → unwrap (dc1_drop_capital)
                for span in _tmp_soup.find_all("span"):
                    span.unwrap()

                # 6. Dijalog: ASCII "..." → —
                try:
                    from core.tipografija import normaliziraj_soup as _tip_n
                    _tip_n(_tmp_soup, razdvoji=True)
                except Exception:
                    logger.exception("[tipografija] packager")

                # 7. Skini <h1>/<h2>/<h3> iz .chk sadržaja (naslov je već u originalnom HTML-u)
                for h in _tmp_soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
                    h.decompose()

                raw = str(_tmp_soup.body) if _tmp_soup.body else str(_tmp_soup)
                # Skini <body> wrapper ako postoji
                if raw.startswith("<body>"):
                    raw = raw[6:]
                if raw.endswith("</body>"):
                    raw = raw[:-7]
                raw = raw.strip()
            except Exception as _ce:
                engine.log(f"⚠ čišćenje .chk palo: {_ce}", "warning")
                # Fallback: koristi original
                pass

            if raw:
                delovi.append(_obmotaj_goli_tekst(raw))

        if not delovi:
            # P12: .chk fajlovi postoje, ali su svi prazni: ostaje stari tekst, ali se glasno javlja
            engine.log(f"⚠ {html_name}: svi .chk blokovi prazni — ostaje stari tekst", "warning")
            # Nema .chk za ovaj fajl (paratekst) — samo ocisti HTML
            try:
                for el in soup.find_all(True):
                    if el.get("class"):
                        klase = el.get("class") or []
                        if isinstance(klase, str):
                            klase = klase.split()
                        nove = [
                            k for k in klase
                            if not any(x in k.lower() for x in _STARE_KLASE)
                        ]
                        if nove:
                            el["class"] = nove
                        else:
                            del el["class"]
                for a in soup.find_all("a"):
                    href = a.get("href", "")
                    if not href or href.startswith("#") or "part0" in href or "toc-" in href:
                        a.unwrap()
                for sec in soup.find_all("section"):
                    sec.unwrap()
                for div in soup.find_all("div"):
                    div.unwrap()
                for span in soup.find_all("span"):
                    span.unwrap()
                # Dijalog i na fajlovima bez .chk
                try:
                    from core.tipografija import normaliziraj_soup as _tip_n
                    _tip_n(soup, razdvoji=True)
                except Exception:
                    logger.exception("[tipografija] packager")
                atomic_write_text(src, str(soup), encoding="utf-8")
                zamenjeno += 1
            except Exception:
                logger.exception("[C1_kriticno] packager.py:762 Exception")
            continue

        body.clear()
        ns = _BS("".join(delovi), "html.parser")
        src_soup = ns.body or ns
        for c in list(src_soup.children):
            body.append(c.extract())

        # FINALNO CISCENJE — posle ubacivanja .chk u body
        # Ukloni sve sto je ostalo (galley-rw, dc1_, navodnike)
        try:
            for el in soup.find_all(True):
                if el.get("class"):
                    klase = el.get("class") or []
                    if isinstance(klase, str):
                        klase = klase.split()
                    nove = [
                        k for k in klase
                        if not any(x in k.lower() for x in _STARE_KLASE)
                    ]
                    if nove:
                        el["class"] = nove
                    else:
                        del el["class"]
            for div in soup.find_all("div"):
                div.unwrap()
            for span in soup.find_all("span"):
                # Očuvaj dropcap span (font-size:1px) i sliku
                style = str(span.get("style", ""))
                if "font-size:1px" in style or "color:transparent" in style:
                    continue
                span.unwrap()
            # Dijalog posle ubacivanja (finalni prolaz)
            try:
                from core.tipografija import normaliziraj_soup as _tip_n
                _tip_n(soup, razdvoji=True)
            except Exception:
                logger.exception("[tipografija] packager")
        except Exception:
            logger.exception("[C1_http] packager.py:814 Exception")

        atomic_write_text(src, str(soup), encoding="utf-8")
        zamenjeno += 1

    return zamenjeno


def finalize(self):
    """
    1. Pakuje finalni EPUB u INPUT_DIR (kao i dosad).
    2. Kopira ga u OUTPUT_DIR (/storage/emulated/0/Books/MoonReader/booklyfi).
    3. Upisuje stvarnu putanju u shared_stats["output_file"].
    4. Briše (LIVE) privremeni fajl.
    """
    output_dir = _get_output_dir()

    # ── 1. Pakuj EPUB ────────────────────────────────────────────────────────
    # Zaštita: provjeri container.xml prije pakovanja (S14: na disku, bez čitanja cijele knjige u memoriju)
    try:
        if _osiguraj_container_xml(self.work_dir):
            self.log("🔧 container.xml regeneriran", "warning")
    except Exception as _ce:
        self.log(f"⚠ container.xml provjera pala: {_ce}", "warning")

    # Finalni fixevi (dropcap, ornament, CSS, TOC)
    try:
        _finaliziraj_fix_epub(self)
    except Exception as _e:
        self.log("Finalni fixevi greska: " + str(_e), "warning")

    try:
        # FIX 2026-10-26: Spoji .chk u HTML pre pakovanja.
        # Garantuje da EPUB sadrži lekturirani tekst, ne HTML od PREVOD-a.
        try:
            _spojeno = _spoji_chk_u_html(self)
            if _spojeno > 0:
                self.log(
                    f"🔗 Spojeno {_spojeno} HTML fajlova iz .chk prije pakovanja",
                    "tech",
                )
        except Exception as _e:
            # G37: fail-closed. Bez spojenog prijevoda EPUB bi sadrzavao
            # izvorni (engleski) tekst, a status bi ipak bio ZAVRSENO.
            self.log(f"❌ Spajanje .chk u HTML palo: {_e}", "error")
            if os.environ.get("BOOKLYFI_FINALIZE_OTVORENO") != "1":
                raise RuntimeError(f"G37: spajanje .chk palo: {_e}") from _e
        else:
            if (
                getattr(self, "_spoji_bez_skr", False)
                and (getattr(self, "shared_stats", None) or {}).get("knjiga_mode")
                and os.environ.get("BOOKLYFI_FINALIZE_OTVORENO") != "1"
            ):
                raise RuntimeError("G37: prijevod u tijeku, a nema _skr_ s .chk (EPUB bi bio engleski)")
            if (
                getattr(self, "_spoji_rupe", None)
                and (getattr(self, "shared_stats", None) or {}).get("knjiga_mode")
                and os.environ.get("BOOKLYFI_FINALIZE_OTVORENO") != "1"
            ):
                raise RuntimeError(
                    "G41: poglavlja s rupom u .chk blokovima ili dvoznacnim imenom: " + ", ".join(self._spoji_rupe[:10])
                )

        # FIX 2026-10-26: Streaming pakovanje sa minimalnom memorijom.
        # compresslevel=1 (3x manje memorije), mimetype prvi bez kompresije.
        # G38 zip: pakuje se u .tmp pa os.replace (pad usred pakovanja ne kvari stari EPUB)
        try:
            with zipfile.ZipFile(
                str(self.out_path) + ".tmp", "w", zipfile.ZIP_DEFLATED, compresslevel=1
            ) as z:
                mimetype = self.work_dir / "mimetype"
                if mimetype.exists():
                    z.write(mimetype, "mimetype", compress_type=zipfile.ZIP_STORED)
                for f in self.work_dir.rglob("*"):
                    if not f.is_file():
                        continue
                    if "checkpoints" in f.parts:
                        continue
                    if f.name == "mimetype":
                        continue
                    z.write(f, f.relative_to(self.work_dir))
            os.replace(str(self.out_path) + ".tmp", str(self.out_path))
        finally:
            with contextlib.suppress(OSError):
                Path(str(self.out_path) + ".tmp").unlink(missing_ok=True)
        self.log(f"📦 EPUB spakovan: {self.out_path.name}", "tech")
        # S14 (R14-1, R14a-2): standardizacija metapodataka tek nad spakiranim EPUB-om
        # ─── BooklyFi Metadata Standardizacija ───

        try:
            import shutil as _sh
            from datetime import datetime as _dt
            from zipfile import ZipFile as _ZipF

            from core.metadata import standardizuj_metapodatke

            # Učitaj sve fajlove iz upravo snimljenog EPUB-a

            with _ZipF(self.out_path) as _z:
                _files = {n: _z.read(n) for n in _z.namelist() if not n.endswith("/")}

            # Nađi OPF

            _opf = next((n for n in _files if n.endswith(".opf")), None)

            if _opf:
                # Prikupi kontekst

                _translated_at = None

                _stylized_at = _dt.now().isoformat(timespec="seconds")

                _quality_score = None

                _glossary_id = None

                # Iz shared_stats — quality score

                try:
                    _ss = getattr(self, "shared_stats", None)

                    if _ss:
                        _qs = _ss.get("quality_scores", {})

                        if _qs:
                            _vals = [
                                v for v in _qs.values() if isinstance(v, (int, float))
                            ]

                            if _vals:
                                _quality_score = sum(_vals) / len(_vals)

                        _mode = _ss.get("knjiga_mode")

                        if _mode:
                            # Ako je prevođeno — postavi translated_at

                            _translated_at = _dt.now().isoformat(timespec="seconds")

                except Exception:
                    logger.exception("[C1_http] packager.py:907 Exception")

                # Glossary ID

                try:
                    from config.settings import KANON_DIR as _glosar_path

                    _knjiga_id = getattr(self, "clean_book_name", "")

                    if _knjiga_id and (_glosar_path / f"{_knjiga_id}.json").exists():
                        _glossary_id = _knjiga_id

                except Exception:
                    logger.exception("[C1_kriticno] packager.py:922 Exception")

                # Standardizuj

                _stats = standardizuj_metapodatke(
                    files=_files,
                    opf_path=_opf,
                    epub_path=str(self.out_path),
                    translated_at=_translated_at,
                    stylized_at=_stylized_at,
                    glossary_id=_glossary_id,
                    quality_score=_quality_score,
                    pipeline_version=getattr(self, "model_name", "V10_TURBO"),
                )

                if _stats.get("ok"):
                    # Ponovo snimi EPUB sa ažuriranim OPF-om

                    _tmp = str(self.out_path) + ".meta.tmp"

                    with _ZipF(_tmp, "w", compression=zipfile.ZIP_DEFLATED) as _z:
                        if "mimetype" in _files:
                            _z.writestr(
                                "mimetype", _files["mimetype"], compress_type=0
                            )  # ZIP_STORED

                        for _n, _d in _files.items():
                            if _n == "mimetype":
                                continue

                            _z.writestr(_n, _d)

                    _sh.move(_tmp, str(self.out_path))

                    self.log(
                        f"📋 Metadata standardizovani ({_stats['booklyfi_meta_added']} booklyfi polja)",
                        "tech",
                    )

        except Exception as _me:
            with contextlib.suppress(OSError):
                Path(str(self.out_path) + ".meta.tmp").unlink(missing_ok=True)
            with contextlib.suppress(Exception):
                self.log(f"⚠ Metadata greška: {_me}", "tech" if isinstance(_me, FileNotFoundError) else "warning")

    except Exception as e:
        self.log(f"❌ Pakovanje EPUB-a palo: {e}", "error")
        raise

    # P34 (R14a-17): provjera gotove knjige prije predaje; samo upozorava
    try:
        from epub.provjera import provjeri_gotov_epub

        _poruke = provjeri_gotov_epub(self.out_path, Path(self.checkpoint_dir))
        for _p in _poruke[:30]:
            self.log(f"⚠ Provjera knjige: {_p}", "warning")
        if not _poruke:
            self.log("✔ Provjera knjige: bez primjedbi", "system")
    except Exception as _e:
        self.log(f"⚠ Provjera knjige nije uspjela: {_e}", "warning")

    # ── 2. Kopiraj u MoonReader direktorij ──────────────────────────────────
    moon_path = output_dir / self.out_path.name
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        if self.out_path.resolve() == moon_path.resolve():
            final_path = moon_path
            self.log(
                f"📱 EPUB već u MoonReader: {moon_path}",
                "system",
            )
        else:
            shutil.copy2(str(self.out_path), str(moon_path))
            final_path = moon_path
            self.log(
                f"📱 EPUB kopiran u MoonReader: {moon_path}",
                "system",
            )
    except Exception as e:
        self.log(
            f"⚠️ Kopiranje u MoonReader nije uspjelo ({e}). "
            f"EPUB dostupan na: {self.out_path}",
            "warning",
        )
        final_path = self.out_path

    # ── 3. Upisi putanju u shared_stats ─────────────────────────────────────
    self.shared_stats["output_file"] = str(final_path)
    self.shared_stats["output_dir"] = str(output_dir)
    self.shared_stats["status"] = "ZAVRŠENO"

    self.log(
        f"✅ Knjiga završena! Putanja: {final_path}",
        "system",
    )

    # ── 4. Obriši (LIVE) privremeni fajl ────────────────────────────────────
    try:
        from config.settings import INPUT_DIR

        live_epub = Path(INPUT_DIR) / f"(LIVE)_{self.clean_book_name}.epub"
    except Exception:
        live_epub = self.book_path.parent / f"(LIVE)_{self.clean_book_name}.epub"

    try:
        if live_epub.exists():
            live_epub.unlink()
            self.log("🗑️ Live preview fajl obrisan.", "tech")
    except Exception as _e:
        logger.debug("[M17] %s:%d ignorirana iznimka %s", "packager.py", 1081, type(_e).__name__)


def _obmotaj_goli_tekst(raw):
    """Goli tekst na vrhu bloka (bez <p>) obmotaj u <p>, po novim redovima.
    Inline tagovi (i, em, b, span...) ostaju uz svoj tekst. Za ElevenReader."""
    try:
        import re as _re
        from bs4 import BeautifulSoup, NavigableString, Tag
        inline = {"i", "em", "b", "strong", "span", "a", "sup", "sub", "u", "small", "br"}
        s = BeautifulSoup(raw, "html.parser")
        runs, cur = [], []
        for node in list(s.contents):
            je_inline = (type(node) is NavigableString) or (isinstance(node, Tag) and node.name in inline)
            if je_inline:
                cur.append(node)
            elif cur:
                runs.append(cur)
                cur = []
        if cur:
            runs.append(cur)
        promjena = False
        for run in runs:
            tekst = "".join(x.get_text() if isinstance(x, Tag) else str(x) for x in run)
            if not tekst.strip():
                continue
            html = "".join(x.decode() if isinstance(x, Tag) else x.output_ready() for x in run)
            for d in [d.strip() for d in _re.split(r"\n+", html) if d.strip()]:
                p = BeautifulSoup("<p>" + d + "</p>", "html.parser").p
                run[0].insert_before(p)
            for x in run:
                x.extract()
            promjena = True
        return str(s) if promjena else raw
    except Exception:
        return raw

# S14 (R14a-12): oznaka primjene
