#!/usr/bin/env bash
# popravi_carstvo_vampira.sh -- završnica
# Ne dira original: pravi NOVI EPUB pored njega (*_POPRAVLJENO.epub) + izvještaj.
# Upotreba:
#   bash popravi_carstvo_vampira.sh [putanja/do/EPUB-a]
# Opcije (env):  REFLOW=0  (isključi spajanje redova)   PLATES=0  (ne vraćaj p20/p497)
#                DROPCAP_FONT=/putanja/font.ttf
set -u

NAME="Carstvo_vampira_Džej_Kristof_PREVEDENO_STYLED.epub"
IN="${1:-}"

if [ -z "$IN" ]; then
  for d in "$HOME/storage/shared/MoonReader/STYLED" "/sdcard/MoonReader/STYLED" \
           "/storage/emulated/0/MoonReader/STYLED" "/mnt/sdcard/MoonReader/STYLED" "$PWD"; do
    if [ -f "$d/$NAME" ]; then IN="$d/$NAME"; break; fi
  done
fi
if [ -z "$IN" ] || [ ! -f "$IN" ]; then
  echo "!!! Ne nalazim EPUB. Pokreni: bash $0 /putanja/do/$NAME" >&2
  exit 1
fi

OUTDIR="$(dirname "$IN")"
BASE="$(basename "$IN" .epub)"
OUT="$OUTDIR/${BASE}_POPRAVLJENO.epub"
TS="$(date +%Y%m%d_%H%M%S)"
mkdir -p "$HOME/skriptorij/.logs"
REPORT="$HOME/skriptorij/.logs/epub_izvjestaj_$TS.txt"

# --- ovisnosti
command -v python3 >/dev/null 2>&1 || { echo "!!! Treba python3 (apt install python3 python3-pip)" >&2; exit 1; }
if ! python3 -c "import PIL" >/dev/null 2>&1; then
  echo ">> Instaliram Pillow..."
  pip install pillow >/dev/null 2>&1 || pip install --break-system-packages pillow >/dev/null 2>&1 \
    || { echo "!!! Pillow se nije instalirao (pip install pillow)" >&2; exit 1; }
fi

# --- font za dropcap (ako nije zadan)
if [ -z "${DROPCAP_FONT:-}" ]; then
  F="$(find /usr/share/fonts /system/fonts "${PREFIX:-/nonexistent}/share/fonts" 2>/dev/null \
        \( -iname '*Serif*Bold.ttf' -o -iname '*Serif-Bold.ttf' \) | head -n1)"
  [ -n "$F" ] && export DROPCAP_FONT="$F"
fi
[ -z "${DROPCAP_FONT:-}" ] && echo ">> UPOZORENJE: nema TTF fonta -> dropcap PNG se neće generirati (apt install fonts-freefont-ttf)"

# --- backup prethodnog izlaza (original se nikad ne mijenja)
if [ -f "$OUT" ]; then
  mv -f "$OUT" "$OUT.bak"
  echo ">> Stari izlaz sačuvan: $OUT.bak"
fi

PY="$(mktemp /tmp/fix_epub.XXXXXX.py)"
trap 'rm -f "$PY"' EXIT

cat > "$PY" <<'PYEOF'
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fix_epub.py  --  Carstvo vampira (Džej Kristof) STYLED EPUB popravak.

Ne dira original: cita ga, gradi NOVI EPUB pored njega.

Sto radi:
  1. naslov/autor (OPF, naslovna, impresum): "Carstvo vampira" / "Džej Kristof"
  2. spaja polovice slika (gornja+donja) u jednu sliku; dvostrane karte (p4|p5, p620|p621)
     u jednu siroku kartu
  3. pravi stvarni sadrzaj: 6 knjiga + poglavlja (iz "✦ N ✦" + naslov) + Zalazak/Zora/Zahvalnica
  4. dropcap na pocetku svakog stvarnog poglavlja (nova PNG slova u istom stilu)
  5. razbija 9 "PDF" dijelova na zasebne XHTML datoteke po poglavlju
  6. vraca slike koje su bile u EPUB-u ali nisu bile referencirane (p20, p239/240, p497)
  7. (REFLOW=1, default) spaja tvrde PDF prelome redova u prave odlomke

Heuristike su oznacene s "HEURISTIKA" i ispisuju se u izvjestaju.
"""
import sys, os, re, io, zipfile, base64, html, random, collections, statistics, shutil
import xml.etree.ElementTree as ET
from PIL import Image, ImageDraw, ImageFont, ImageChops

IN_PATH = sys.argv[1]
OUT_PATH = sys.argv[2]
REPORT_PATH = sys.argv[3]
REFLOW = os.environ.get('REFLOW', '1') == '1'          # HEURISTIKA: spajanje redova u odlomke
PLATES = os.environ.get('PLATES', '1') == '1'          # HEURISTIKA: vracanje neupucenih ilustracija (p20, p497)

NEW_TITLE = 'Carstvo vampira'
NEW_AUTHOR = 'Džej Kristof'
NEW_AUTHOR_SORT = 'Kristof, Džej'

# Nazivi knjiga (iz slika-naslovnica dijelova: p16, p89, p151, p239, p348, p466).
# TOC oznake pisane ijekavski ("Svjetlost"), slika na p239 ima ekavsko "Svetlost".
PARTS = {
    16: ('Knjiga prva', 'Smrt dana'),
    89: ('Knjiga druga', 'Ova beskrajna noć'),
    151: ('Knjiga treća', 'Krv i srebro'),
    239: ('Knjiga četvrta', 'Svjetlost crnog sunca'),
    348: ('Knjiga peta', 'Put do pakla'),
    466: ('Knjiga šesta', 'Pravo kako đavli lete'),
}
EPIGRAPH = {17: 16, 90: 89, 152: 151, 240: 239, 349: 348, 467: 466}   # stranica epigrafa -> stranica naslovnice dijela
SPREADS = {4: 5, 620: 621}                                           # lijeva -> desna stranica dvostrane karte
SPREAD_NAMES = {4: ('karta_elidaen', 'Karta: Carstvo Elidaena'), 620: ('karta_putovanje', 'Karta: Gabrijelovo putovanje')}
SPECIAL = {8: ('ZALAZAK', 'Zalazak'), 618: ('ZORA', 'Zora'), 622: ('ZAHVALNICA', 'Zahvalnica')}
DROP_PAGES = {1}                      # p1 = duplikat naslovnice (cover.jpg)
UNREF_EXPECTED = {20, 239, 240, 497}  # slike u EPUB-u koje nijedan HTML ne referencira
PLATE_BEFORE_PAGE = {20: 22, 497: 500}  # HEURISTIKA: ilustracija ide na kraj "chunka" prije sljedeceg sidra stranice
STRAY_TEXT = ('KRV I SREBRO', 151)    # zalutali tekstualni naslov dijela odmah iza slike p151-1

log = []
def say(msg=''):
    print(msg)
    log.append(msg)

def die(msg):
    print('\n!!! GRESKA: ' + msg, file=sys.stderr)
    sys.exit(2)

def must_once(hay, needle, what):
    c = hay.count(needle)
    if c != 1:
        die('anchor "%s" ocekivan 1x, nadjen %dx' % (what, c))

# ------------------------------------------------------------------ ulaz
zin = zipfile.ZipFile(IN_PATH)
names = zin.namelist()
def rd(n):
    return zin.read(n)
def rt(n):
    return zin.read(n).decode('utf-8')

split_names = sorted(n for n in names if re.fullmatch(r'index_split_\d{3}\.html', n))
if not split_names:
    die('nema index_split_*.html u EPUB-u')
say('Ulaz: %s  (%d dijelova, %d datoteka)' % (os.path.basename(IN_PATH), len(split_names), len(names)))

HEADER_RE = re.compile(
    r'^\s*<div style="text-align:center;"><img alt="" class="booklyfi-vijenac" '
    r'src="data:image/png;base64,([A-Za-z0-9+/=\s]+)" style="[^"]*"/></div>'
    r'<h1 class="booklyfi-naslov">PDF</h1>', re.S)

bodies = []
vijenac_png = None
for n in split_names:
    s = rt(n)
    must_once(s, '<body>', n + ' <body>')
    must_once(s, '</body>', n + ' </body>')
    b = s[s.index('<body>') + 6: s.index('</body>')]
    m = HEADER_RE.match(b)
    if not m:
        die(n + ': zaglavlje (vijenac + h1 PDF) nije ocekivanog oblika')
    if vijenac_png is None:
        vijenac_png = base64.b64decode(m.group(1))
    bodies.append(b[m.end():])
stream = ''.join(bodies)

# popravi pokvareno sidro <id="p454"> -> normalno sidro (count==1)
bad_anchor = '<id="p454">'
stream = stream.replace(bad_anchor, '<a id="p454"></a>')

# normalizacija tagova: <br>, <br /> -> <br/>; <i> -> <em>
n_br = len(re.findall(r'<br\s*>|<br\s+/>', stream))
stream = re.sub(r'<br\s*>|<br\s+/>', '<br/>', stream)
n_closebr = len(re.findall(r'</br\s*>', stream))
stream = re.sub(r'</br\s*>', '', stream)          # zalutali zatvarajuci </br> (bez teksta) -> ukloni
n_idfix = len(re.findall(r'</?id="p\d+"[^>]*>', stream))
stream = re.sub(r'</?id="(p\d+)"[^>]*>', r'<a id="\1"></a>', stream)   # pokvarena sidra <id="pN">
n_i = len(re.findall(r'</?i>', stream))
stream = stream.replace('<i>', '<em>').replace('</i>', '</em>')
# popis svih tagova u izvoru (da se sve neocekivano vidi odjednom)
_tags = collections.Counter(t.lower() for t in re.findall(r'</?([A-Za-z][A-Za-z0-9]*)', stream))
_known = {'a', 'p', 'br', 'em', 'img', 'span'}
_unexp = {t: c for t, c in _tags.items() if t not in _known}
say('Normalizirano: %d x <br> -> <br/>, %d x </br> uklonjeno, %d x <id=> sidro popravljeno, %d x <i> -> <em>' % (n_br, n_closebr, n_idfix, n_i))
if _unexp:
    say('UPOZORENJE neocekivani tagovi u izvoru: ' + ', '.join('%s x%d' % kv for kv in sorted(_unexp.items())))
    for _t in sorted(_unexp):
        _m = re.search(r'</?%s\b[^>]*>' % re.escape(_t), stream, re.I)
        if _m:
            say('   kontekst <%s>: %r' % (_t, stream[max(0, _m.start() - 70):_m.end() + 70]))

# ------------------------------------------------------------------ tokenizacija
TOKEN_RE = re.compile(r'<a id="(p\d+)"></a>|<p(?: class="([^"]*)")?>(.*?)</p>', re.S)
DC_RE = re.compile(r'<img alt="" class="booklyfi-dropcap" src="data:image/png;base64,([A-Za-z0-9+/=\s]+)" style="[^"]*"/>'
                   r'<span style="[^"]*">([^<]*)</span>', re.S)
IMG_RE = re.compile(r'^<img alt="" class="calibre2" src="(img-(\d+)-(\d)\.(jpg|png))"/>$')

events = []
old_dropcaps = []
pos = 0
cur_page = 0
stray_dash = ''
stray_dash_n = 0
stray_junk_n = 0
bad_gaps = []
for m in TOKEN_RE.finditer(stream):
    gap = stream[pos:m.start()]
    g2 = gap.replace('\\', '').strip()
    if gap.strip() and not g2:
        stray_junk_n += 1                 # samo zalutale obrnute kose crte -> odbaci
    elif g2 in ('—', '–'):
        # tvrdi prijelom PDF-a: crtica dijaloga ispala izmedju </p> i <p> -> pripada pocetku sljedeceg odlomka
        stray_dash = g2
        stray_dash_n += 1
    elif g2:
        bad_gaps.append((pos, gap[:60], stream[max(0, pos - 70):m.start() + 70]))
    pos = m.end()
    if m.group(1):
        cur_page = int(m.group(1)[1:])
        continue
    inner = m.group(3)
    im = IMG_RE.match(inner.strip())
    if im:
        events.append({'t': 'img', 'src': im.group(1), 'n': int(im.group(2)), 'k': int(im.group(3)), 'page': cur_page})
        continue
    # stari dropcap: izvuci slovo natrag u tekst
    dcs = DC_RE.findall(inner)
    if dcs:
        if len(dcs) != 1 or not inner.startswith('<img alt="" class="booklyfi-dropcap"'):
            die('dropcap nije na pocetku odlomka (p%d)' % cur_page)
        old_dropcaps.append(base64.b64decode(dcs[0][0]))
        inner = DC_RE.sub(lambda mm: mm.group(2), inner, count=1)
    if stream[pos:pos] == '' and inner.startswith('I✦  ✦<br/>'):
        # p153: dropcap je pojeo rimski broj "I" iz "✦ I ✦"
        inner = inner.replace('I✦  ✦<br/>', '✦ I ✦<br/>', 1)
    if stray_dash:
        inner = stray_dash + ' ' + inner.lstrip()
        stray_dash = ''
    inner = inner.replace('<em>', '\x01').replace('</em>', '\x02')
    if re.search(r'<(?!br/>)', inner):
        die('neocekivani tag u tekstu na p%d: %r' % (cur_page, re.search(r'<(?!br/>).{0,40}', inner).group(0)))
    toks = re.split(r'(<br/>|\\n|\n)', inner)
    lines = []
    hard = False
    had_sep = False
    for i, tok in enumerate(toks):
        if i % 2 == 1:
            had_sep = True
            if tok != '<br/>':
                hard = True
            continue
        t = re.sub(r'\s+', ' ', tok).strip()
        if not t:
            continue
        t = html.escape(html.unescape(t), quote=False)
        sep = 'hard' if hard else ('br' if had_sep else 'start')
        lines.append([sep, t])
        hard = False
        had_sep = False
    if lines:
        events.append({'t': 'txt', 'lines': lines, 'page': cur_page})
_tail = stream[pos:].replace('\\', '').strip()
if _tail:
    bad_gaps.append((pos, _tail[:60], stream[max(0, pos - 70):pos + 70]))
if bad_gaps:
    say('=== NEOCEKIVAN SADRZAJ IZVAN <p>/<a>: %d mjesta (prikaz prvih 25) ===' % len(bad_gaps))
    for _pos, _g, _ctx in bad_gaps[:25]:
        say('  @%d %r  kontekst: %r' % (_pos, _g, _ctx))
    die('%d neocekivanih mjesta izvan <p>/<a> (sva su ispisana gore)' % len(bad_gaps))
say('Tokenizirano: %d dogadaja, %d starih dropcapa, %d zalutalih crtica vraceno u odlomke, %d zalutalih \\ odbaceno' % (len(events), len(old_dropcaps), stray_dash_n, stray_junk_n))

pages_present = sorted({e['page'] for e in events})

# ------------------------------------------------------------------ slike: spajanje polovica
images_out = {}      # naziv u EPUB-u -> bytes
media = {}           # naziv -> media-type

def load_img(name):
    return Image.open(io.BytesIO(rd(name)))

def to_rgb_or_l(im):
    if im.mode == 'RGBA':
        bg = Image.new('RGB', im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[3])
        return bg
    if im.mode in ('L', 'RGB'):
        return im
    return im.convert('RGB')

def stack_v(top, bottom):
    top, bottom = to_rgb_or_l(top), to_rgb_or_l(bottom)
    if top.mode != bottom.mode:
        top, bottom = top.convert('RGB'), bottom.convert('RGB')
    if abs(top.width - bottom.width) > 3:
        die('polovice slike razlicite sirine: %s vs %s' % (top.size, bottom.size))
    if bottom.width != top.width:
        bottom = bottom.resize((top.width, round(bottom.height * top.width / bottom.width)), Image.LANCZOS)
    out = Image.new(top.mode, (top.width, top.height + bottom.height), 255)
    out.paste(top, (0, 0))
    out.paste(bottom, (0, top.height))
    return out

def side_by_side(left, right):
    if left.mode != right.mode:
        left, right = left.convert('RGB'), right.convert('RGB')
    if right.height != left.height:
        right = right.resize((round(right.width * left.height / right.height), left.height), Image.LANCZOS)
    out = Image.new(left.mode, (left.width + right.width, left.height), 255)
    out.paste(left, (0, 0))
    out.paste(right, (left.width, 0))
    return out

def save_jpg(im, quality=92):
    b = io.BytesIO()
    im.save(b, 'JPEG', quality=quality, optimize=True)
    return b.getvalue()

def page_image(n, files):
    """Vrati PIL sliku jedne stranice iz 1-2 datoteke (gornja pa donja polovica)."""
    ims = [load_img(f) for f in files]
    if len(ims) == 1:
        return to_rgb_or_l(ims[0])
    if len(ims) == 2:
        return stack_v(ims[0], ims[1])
    die('stranica %d ima %d slika' % (n, len(ims)))

# grupiraj slikovne dogadaje po stranici (zadrzi poredak)
merged_events = []
i = 0
pg_files = {}
while i < len(events):
    e = events[i]
    if e['t'] != 'img':
        merged_events.append(e)
        i += 1
        continue
    group = [e]
    j = i + 1
    while j < len(events) and events[j]['t'] == 'img' and events[j]['n'] == e['n'] and events[j]['k'] == len(group):
        group.append(events[j])
        j += 1
    ks = [g['k'] for g in group]
    if ks not in ([0], [0, 1]):
        die('neocekivane polovice slike na stranici %d: %s' % (e['n'], ks))
    pg_files[e['n']] = [g['src'] for g in group]
    merged_events.append({'t': 'img', 'n': e['n'], 'page': e['page'], 'files': [g['src'] for g in group]})
    i = j
events = merged_events

# neupucene slike
referenced = set()
for fl in pg_files.values():
    referenced.update(fl)
unref = sorted(n for n in names if re.fullmatch(r'img-\d+-\d\.(jpg|png)', n) and n not in referenced)
unref_pages = collections.OrderedDict()
for n in unref:
    mm = re.fullmatch(r'img-(\d+)-(\d)\.(jpg|png)', n)
    unref_pages.setdefault(int(mm.group(1)), []).append(n)
if set(unref_pages) != UNREF_EXPECTED:
    die('neupucene slike nisu ocekivane: %s (ocekivano %s)' % (sorted(unref_pages), sorted(UNREF_EXPECTED)))
say('Neupucene slike vracene u tijek: stranice %s' % sorted(unref_pages))

def ev_img(n, files, page):
    return {'t': 'img', 'n': n, 'page': page, 'files': sorted(files)}

# ------------------------------------------------------------------ umetanje neupucenih slika
def find_first_idx(pred, what):
    idx = [k for k, e in enumerate(events) if pred(e)]
    if len(idx) != 1:
        die('%s: ocekivano 1 podudaranje, nadjeno %d' % (what, len(idx)))
    return idx[0]

# opener Knjige cetvrte (239 + epigraf 240) ide ispred "✦ I ✦ DUBOKO I DUBLJE"
k = find_first_idx(lambda e: e['t'] == 'txt' and len(e['lines']) >= 2 and e['lines'][0][1] == '✦ I ✦'
                   and e['lines'][1][1] == 'DUBOKO I DUBLJE', 'poglavlje DUBOKO I DUBLJE')
events[k:k] = [ev_img(239, unref_pages[239], 0), ev_img(240, unref_pages[240], 0)]

if PLATES:
    for n, nxt in PLATE_BEFORE_PAGE.items():
        later = [p for p in pages_present if p > n]
        if not later or min(later) != nxt:
            die('ocekivano sljedece sidro nakon p%d je p%d, nadjeno %s' % (n, nxt, min(later) if later else None))
        k = next(idx for idx, e in enumerate(events) if e['page'] == nxt)
        events[k:k] = [ev_img(n, unref_pages[n], 0)]
        events[k]['plate'] = True

# ------------------------------------------------------------------ zalutali naslov dijela
stray = [k for k, e in enumerate(events) if e['t'] == 'txt' and e['page'] == STRAY_TEXT[1]
         and len(e['lines']) == 1 and e['lines'][0][1] == STRAY_TEXT[0]]
if len(stray) != 1:
    die('zalutali tekst "%s" ocekivan 1x, nadjen %dx' % (STRAY_TEXT[0], len(stray)))
stray_text = events[stray[0]]['lines'][0][1]
del events[stray[0]]

# ------------------------------------------------------------------ slike -> datoteke
img_name = {}  # n -> naziv datoteke u novom EPUB-u (za stranice koje se koriste)
def build_page_image(n, files):
    ims = page_image(n, files)
    is_png = files[0].endswith('.png')
    name = 'slika_%03d.%s' % (n, 'png' if is_png else 'jpg')
    if is_png:
        b = io.BytesIO(); ims.save(b, 'PNG', optimize=True); data = b.getvalue()
    else:
        data = save_jpg(ims)
    return name, data, ims

merged_count = 0
spread_pending = {}
final_events = []
# prvo prikupi sve stranice
page_pil = {}
for e in events:
    if e['t'] == 'img':
        if e['n'] in page_pil:
            die('stranica %d dvaput u tijeku' % e['n'])
        name, data, pil = build_page_image(e['n'], e['files'])
        page_pil[e['n']] = pil
        if len(e['files']) == 2:
            merged_count += 1
        e['file'] = name
        images_out[name] = data
        media[name] = 'image/png' if name.endswith('.png') else 'image/jpeg'
        e['w'], e['h'] = pil.size

# dvostrane karte
for left, right in SPREADS.items():
    if left not in page_pil or right not in page_pil:
        die('nema stranica za kartu %d|%d' % (left, right))
    sp = side_by_side(page_pil[left].convert('RGB'), page_pil[right].convert('RGB'))
    nm = SPREAD_NAMES[left][0] + '.jpg'
    images_out[nm] = save_jpg(sp)
    media[nm] = 'image/jpeg'
    SPREAD_NAMES[left] = (SPREAD_NAMES[left][0], SPREAD_NAMES[left][1], nm, sp.size)
    for n in (left, right):          # pojedinacne stranice vise nisu potrebne
        del images_out[next(e['file'] for e in events if e['t'] == 'img' and e['n'] == n)]
        media.pop(next(e['file'] for e in events if e['t'] == 'img' and e['n'] == n), None)
say('Spojene polovice slika: %d stranica; dvostrane karte: %d' % (merged_count, len(SPREADS)))

# ------------------------------------------------------------------ cover (obrezi bijele rubove)
cov = Image.open(io.BytesIO(rd('cover.jpg'))).convert('RGB')
inv = ImageChops.invert(cov.convert('L')).point(lambda x: 255 if x > 14 else 0)
bb = inv.getbbox()
if bb and (bb[2] - bb[0]) > 0.6 * cov.width and (bb[3] - bb[1]) > 0.6 * cov.height:
    cov = cov.crop(bb)
images_out['cover.jpg'] = save_jpg(cov, 93)
media['cover.jpg'] = 'image/jpeg'
say('Naslovnica: %dx%d' % cov.size)

# ------------------------------------------------------------------ sekcije
LINE_MARK = re.compile(r'^✦\s*([IVXLC]*)\s*✦$')

def is_title_line(s):
    letters = [c for c in s if c.isalpha()]
    return (len(letters) >= 3 and all(c.isupper() for c in letters) and len(s) <= 48
            and not s.startswith(('—', '–', '„', '”', '"')))

def roman_to_int(r):
    v = {'I': 1, 'V': 5, 'X': 10, 'L': 50, 'C': 100}
    t = 0
    for i, c in enumerate(r):
        if i + 1 < len(r) and v[c] < v[r[i + 1]]:
            t -= v[c]
        else:
            t += v[c]
    return t

sections = []     # {'file','kind','title','level','blocks', 'part'}
def new_section(file, kind, title, level, part=None, **kw):
    s = {'file': file, 'kind': kind, 'title': title, 'level': level, 'blocks': [], 'part': part}
    s.update(kw)
    sections.append(s)
    return s

# prednji dio (stranice 1..5)
front = {}
k0 = None
for idx, e in enumerate(events):
    if e['t'] == 'img' and e['n'] == 6:
        k0 = idx
        break
if k0 is None:
    die('nema slike p6 (epigraf prologa)')
for e in events[:k0]:
    if e['t'] != 'img' or e['n'] not in (1, 2, 3, 4, 5):
        die('neocekivano prije p6: %r' % (e.get('n') or e.get('page')))
    front[e['n']] = e
body_events = events[k0:]

# prolog
cur = new_section('prolog.xhtml', 'prolog', 'Zalazak', 1)
pending_dc = True
cur_part = 0
chap_idx = 0
chapters_found = collections.defaultdict(list)     # part -> [(roman, title_lines)]
special_seen = set()

def heading_block(kind, num, title_lines, anchor):
    return {'b': 'heading', 'kind': kind, 'num': num, 'title': title_lines, 'id': anchor}

for e in body_events:
    if e['t'] == 'img':
        n = e['n']
        if n in PARTS:
            cur_part += 1
            chap_idx = 0
            lab, ttl = PARTS[n]
            cur = new_section('knjiga%d.xhtml' % cur_part, 'part', '%s: %s' % (lab, ttl), 1, part=cur_part)
            cur['blocks'].append({'b': 'img', 'e': e, 'cls': 'opener'})
            pending_dc = False
            continue
        if n in EPIGRAPH:
            if cur['kind'] != 'part' or cur['part'] != cur_part or PARTS[EPIGRAPH[n]] != PARTS[list(PARTS)[cur_part - 1]]:
                die('epigraf p%d nije odmah iza naslovnice dijela' % n)
            cur['blocks'].append({'b': 'img', 'e': e, 'cls': 'epigraf'})
            continue
        if n in SPREADS:
            cur = new_section(SPREAD_NAMES[n][0] + '.xhtml', 'spread', SPREAD_NAMES[n][1], 1, spread=n)
            cur['blocks'].append({'b': 'spread', 'n': n})
            continue
        if n in SPREADS.values():
            continue            # desna stranica je vec u karti
        cur['blocks'].append({'b': 'img', 'e': e, 'cls': 'tabla' if e.get('plate') or n in (619,) else 'img'})
        continue
    # tekst
    lines = e['lines']
    first = lines[0][1]
    # posebni naslovi (ZALAZAK, ZORA, ZAHVALNICA)
    if e['page'] in SPECIAL and first == SPECIAL[e['page']][0] and e['page'] not in special_seen:
        special_seen.add(e['page'])
        code, label = SPECIAL[e['page']]
        if code == 'ZALAZAK':
            cur['blocks'].append(heading_block('special', None, [code], 'zalazak'))
        elif code == 'ZORA':
            cur = new_section('zora.xhtml', 'special', 'Zora', 1)
            cur['blocks'].append(heading_block('special', None, [code], 'zora'))
        else:
            cur = new_section('zahvalnica.xhtml', 'special', 'Zahvalnica', 1)
            cur['blocks'].append(heading_block('special', None, [code], 'zahvalnica'))
        pending_dc = code != 'ZAHVALNICA'
        rest = lines[1:]
        if rest:
            cur['blocks'].append({'b': 'lines', 'lines': rest, 'dc': pending_dc})
            pending_dc = False
        continue
    mm = LINE_MARK.match(first)
    if mm:
        roman = mm.group(1)
        if not roman:
            die('marker poglavlja bez rimskog broja na p%d' % e['page'])
        tl = []
        j = 1
        if j < len(lines) and is_title_line(lines[j][1]):
            tl.append(lines[j][1]); j += 1
            if j < len(lines) and is_title_line(lines[j][1]) and len(lines[j][1]) <= 40 and lines[j][0] != 'start':
                tl.append(lines[j][1]); j += 1
        if not tl:
            die('poglavlje %s na p%d nema naslov' % (roman, e['page']))
        chap_idx += 1
        fn = 'knjiga%d_%02d.xhtml' % (cur_part, chap_idx)
        cur = new_section(fn, 'chapter', None, 2, part=cur_part, roman=roman, title_lines=tl)
        cur['blocks'].append(heading_block('chapter', roman, tl, 'k%d_%02d' % (cur_part, chap_idx)))
        chapters_found[cur_part].append((roman, tl))
        pending_dc = True
        rest = lines[j:]
        if rest:
            cur['blocks'].append({'b': 'lines', 'lines': rest, 'dc': True})
            pending_dc = False
        continue
    # obican tekst; provjeri da marker nije usred bloka
    for ln in lines[1:]:
        if LINE_MARK.match(ln[1]):
            die('marker poglavlja usred bloka na p%d' % e['page'])
    if lines[0][1].startswith('[[NEPREVEDENO'):
        cur['blocks'].append({'b': 'nepr', 'text': lines[0][1]})
        lines = lines[1:]
        if not lines:
            continue
    # pomoci: ostali redovi u istom <p> iza NEPREVEDENO ostaju tekst
    dc = pending_dc
    pending_dc = False
    cur['blocks'].append({'b': 'lines', 'lines': lines, 'dc': dc})

if special_seen != set(SPECIAL):
    die('nisu nadjeni svi posebni naslovi: %s' % sorted(set(SPECIAL) - special_seen))
if cur_part != len(PARTS):
    die('nadjeno %d knjiga, ocekivano %d' % (cur_part, len(PARTS)))

n_chapters = sum(len(v) for v in chapters_found.values())
say('Knjiga: %d, poglavlja: %d' % (cur_part, n_chapters))

# ------------------------------------------------------------------ pametna velika/mala slova za TOC
all_text = ' '.join(ln[1] for e in body_events if e['t'] == 'txt' for ln in e['lines'])
all_text = all_text.replace('\x01', '').replace('\x02', '')
WORD_RE = re.compile(r"[^\W\d_]+(?:[’'\-][^\W\d_]+)*")
low_cnt = collections.Counter()
cap_cnt = collections.Counter()
for w in WORD_RE.findall(all_text):
    if w.islower():
        low_cnt[w] += 1
    elif w[0].isupper() and w[1:].islower():
        cap_cnt[w] += 1

def smart_case(title):
    out, first = [], True
    for w in re.split(r'(\s+)', title):
        if not w or w.isspace():
            out.append(w)
            continue
        lw = w.lower()
        key = lw.strip(',.;:!?„”"')
        if first:
            out.append(lw[:1].upper() + lw[1:])
            first = False
        elif low_cnt[key] > 0:
            out.append(lw)
        elif cap_cnt[key.capitalize()] >= 2:
            out.append(lw[:1].upper() + lw[1:])
        else:
            out.append(lw)
    return ''.join(out)

for s in sections:
    if s['kind'] == 'chapter':
        s['title'] = '%s. %s' % (s['roman'], smart_case(' '.join(s['title_lines'])))

# ------------------------------------------------------------------ stil i dropcap pločice
if len(old_dropcaps) >= 2:
    tiles = [Image.open(io.BytesIO(b)).convert('RGBA') for b in old_dropcaps]
    base_a = tiles[0].split()[3]
    for t in tiles[1:]:
        base_a = ImageChops.lighter(base_a, t.split()[3])      # slovo SNIZAVA alpha -> max = cista pozadina
    TILE_RGB = (139, 0, 0)
else:
    base_a = Image.new('L', (100, 100), 235)
    TILE_RGB = (139, 0, 0)
TILE = base_a.size

FONT_CANDIDATES = [
    '/usr/share/fonts/truetype/freefont/FreeSerifBold.ttf',
    '/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf',
    '/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf',
    '/usr/share/fonts/TTF/DejaVuSerif-Bold.ttf',
    '/usr/share/fonts/noto/NotoSerif-Bold.ttf',
    '/usr/share/fonts/truetype/noto/NotoSerif-Bold.ttf',
    '/system/fonts/NotoSerif-Bold.ttf',
    '/system/fonts/DroidSerif-Bold.ttf',
    '/data/data/com.termux/files/usr/share/fonts/TTF/DejaVuSerif-Bold.ttf',
]
FONT_PATH = os.environ.get('DROPCAP_FONT') or next((p for p in FONT_CANDIDATES if os.path.exists(p)), None)
dropcap_files = {}   # slovo -> naziv

def dropcap_png(letter):
    if letter in dropcap_files:
        return dropcap_files[letter]
    f = ImageFont.truetype(FONT_PATH, 72)
    mask = Image.new('L', TILE, 0)
    d = ImageDraw.Draw(mask)
    bbx = d.textbbox((0, 0), letter, font=f)
    w, h = bbx[2] - bbx[0], bbx[3] - bbx[1]
    d.text(((TILE[0] - w) / 2 - bbx[0], (TILE[1] - h) / 2 - bbx[1]), letter, font=f, fill=255)
    alpha = Image.composite(Image.new('L', TILE, 70), base_a, mask)
    tile = Image.new('RGBA', TILE, TILE_RGB + (255,))
    tile.putalpha(alpha)
    b = io.BytesIO()
    tile.save(b, 'PNG', optimize=True)
    name = 'dropcap_%04X.png' % ord(letter)
    images_out[name] = b.getvalue()
    media[name] = 'image/png'
    dropcap_files[letter] = name
    return name

images_out['vijenac.png'] = vijenac_png
media['vijenac.png'] = 'image/png'

CSS = '''body { background:#FDF6E3; color:#3E2723; font-family:Georgia,serif; font-size:1em; line-height:1.6; margin:0 5%; padding:0; }
p { margin:0; padding:0; text-indent:1.8em; font-size:1em; line-height:1.6; }
p.booklyfi-prvi { text-indent:0; margin-top:0.5em; margin-bottom:0.3em; }
p.booklyfi-dijalog { margin:0.3em 0; padding-left:1.5em; text-indent:-1em; }
p.neprevedeno { color:#8B0000; font-style:italic; text-indent:0; text-align:center; margin:1em 0; }
h1.booklyfi-naslov, h2.booklyfi-naslov { color:#5D4037; text-align:center; font-weight:600; letter-spacing:0.05em;
    margin:0.5em 0 0.8em 0; line-height:1.3; text-indent:0; page-break-before:always; }
h1.booklyfi-naslov { font-size:2em; }
h2.booklyfi-naslov { font-size:1.6em; }
span.booklyfi-rbr { font-size:0.6em; letter-spacing:0.3em; color:#8B6914; font-weight:normal; }
img.booklyfi-vijenac { display:block; width:70%; height:auto; margin:0.5em auto 0.8em auto; }
img.booklyfi-dropcap { float:left; display:block; width:4em; height:auto; max-width:none; margin:0.1em 0.15em 0 0; padding:0; vertical-align:top; }
div.slika { text-align:center; margin:0; padding:0; }
div.slika img { display:block; margin:0 auto; padding:0; max-width:100%; height:auto; }
div.tabla { text-align:center; margin:0; padding:0; page-break-before:always; page-break-after:always; }
div.tabla img { display:block; margin:0 auto; max-width:100%; height:auto; }
em, i { font-style:italic; }
strong, b { font-weight:700; }
'''

# ------------------------------------------------------------------ reflow
TERM = set('.!?…”“"»’)')
DASHES = '—–'
OPENERS = '—–„”"“«'

def plain(s):
    return html.unescape(s.replace('\x01', '').replace('\x02', ''))

def lens(ln):
    return len(plain(ln))

all_event_max = [max(lens(l[1]) for l in e['lines']) for e in body_events if e['t'] == 'txt' and len(e['lines']) >= 8]
G = statistics.median(all_event_max) if all_event_max else 80
reflow_stats = {'lines': 0, 'paras': 0, 'break_hard': 0, 'break_dash': 0, 'break_short': 0, 'joined': 0}

def break_between(prev, cur, W):
    if cur['sep'] == 'hard':
        reflow_stats['break_hard'] += 1
        return True
    p = prev['t'].rstrip()
    c = cur['t'].lstrip()
    if p.endswith(('—', '–')):
        if c[:1] in DASHES:
            reflow_stats['break_dash'] += 1
            return True
        return False
    if not p or p[-1] not in TERM:
        return False
    if c[:1] in OPENERS:
        reflow_stats['break_dash'] += 1
        return True
    if c[:1].islower():
        return False
    if lens(p) < 0.88 * W:
        reflow_stats['break_short'] += 1
        return True
    return False

def lines_to_paras(blocks_lines):
    """blocks_lines: lista (sep, text, W) -> lista odlomaka (string)."""
    if not REFLOW:
        return [t for (_s, t, _w) in blocks_lines]
    paras, cur = [], []
    prev = None
    for sep, t, W in blocks_lines:
        reflow_stats['lines'] += 1
        ln = {'sep': sep, 't': t}
        if prev is None:
            cur = [t]
        elif break_between(prev, ln, W):
            paras.append(' '.join(cur))
            cur = [t]
        else:
            cur.append(t)
            reflow_stats['joined'] += 1
        prev = ln
    if cur:
        paras.append(' '.join(cur))
    reflow_stats['paras'] += len(paras)
    return paras

# ------------------------------------------------------------------ renderiranje
def esc_attr(s):
    return html.escape(s, quote=True)

def fix_em(s):
    return s.replace('\x01', '<em>').replace('\x02', '</em>')

def xhtml(title, body):
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">\n'
            '<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="hr" lang="hr"><head>'
            '<meta http-equiv="Content-Type" content="text/html; charset=utf-8"/>'
            '<title>%s</title><link rel="stylesheet" type="text/css" href="styles.css"/></head><body>%s</body></html>\n'
            % (html.escape(title, quote=False), body))

DC_STYLE = 'float:left;display:block;width:4em;height:auto;max-width:none;margin:0.1em 0.15em 0 0;padding:0;vertical-align:top;'
dc_made, dc_skipped = [], []

def render_para(text, first=False, dc=False, where=''):
    cls = ''
    raw = plain(text).lstrip()
    if first:
        cls = 'booklyfi-prvi'
    elif raw[:1] in DASHES:
        cls = 'booklyfi-dijalog'
    if raw[:1] in DASHES and not first:
        cls = 'booklyfi-dijalog'
    if first and dc:
        t0 = text.lstrip()
        ch = t0[:1]
        if ch.isalpha() and FONT_PATH:
            # ch moze biti dio entiteta? escapiran tekst ne pocinje s '&' osim ako je znak '&'
            nm = dropcap_png(ch.upper())
            dc_made.append((where, ch))
            rest = t0[1:]
            return ('<p class="%s"><img alt="" class="booklyfi-dropcap" src="%s" style="%s"/>'
                    '<span style="font-size:1px;color:transparent;line-height:0;">%s</span>%s</p>'
                    % (cls, nm, DC_STYLE, html.escape(ch, quote=False), fix_em(rest)))
        dc_skipped.append((where, t0[:30]))
    return '<p%s>%s</p>' % (' class="%s"' % cls if cls else '', fix_em(text))

def render_heading(h):
    ornament = '<div style="text-align:center;"><img alt="" class="booklyfi-vijenac" src="vijenac.png" style="display:block;width:70%;height:auto;margin:0.5em auto 0.8em auto;"/></div>'
    title = '<br/>'.join(html.escape(t, quote=False) for t in h['title'])
    if h['kind'] == 'chapter':
        inner = '<span class="booklyfi-rbr">✦ %s ✦</span><br/>%s' % (h['num'], title)
    else:
        inner = title
    return ornament + '<h2 class="booklyfi-naslov" id="%s">%s</h2>' % (h['id'], inner)

def render_img(file, cls='img', w=None):
    if cls == 'tabla':
        return '<div class="tabla"><img alt="" src="%s" style="display:block;margin:0 auto;max-width:100%%;height:auto;"/></div>' % file
    return '<div class="slika"><img alt="" src="%s" style="display:block;margin:0 auto;width:100%%;height:auto;"/></div>' % file

def render_section(sec):
    out = []
    blocks = sec['blocks']
    i = 0
    where = sec['file']
    while i < len(blocks):
        b = blocks[i]
        if b['b'] == 'heading':
            out.append(render_heading(b)); i += 1
        elif b['b'] == 'img':
            out.append(render_img(b['e']['file'], b['cls'])); i += 1
        elif b['b'] == 'spread':
            out.append(render_img(SPREAD_NAMES[b['n']][2])); i += 1
        elif b['b'] == 'nepr':
            out.append('<p class="neprevedeno">%s</p>' % b['text']); i += 1
        elif b['b'] == 'lines':
            run = []
            dc = blocks[i]['dc']
            while i < len(blocks) and blocks[i]['b'] == 'lines':
                bl = blocks[i]
                Wb = max(max(lens(l[1]) for l in bl['lines']), 0.9 * G)
                run.extend((l[0], l[1], Wb) for l in bl['lines'])
                i += 1
            paras = lines_to_paras(run)
            for pi, ptxt in enumerate(paras):
                out.append(render_para(ptxt, first=(pi == 0), dc=(dc and pi == 0), where=where))
    return ''.join(out)

xhtml_out = {}
for sec in sections:
    if sec['kind'] == 'part':
        body = render_section(sec)
    else:
        body = render_section(sec)
    xhtml_out[sec['file']] = xhtml(sec['title'] or 'Poglavlje', body)

# ------------------------------------------------------------------ prednji dio
def front_page(file, title, img, extra_style='width:100%;height:auto;'):
    return xhtml(title, '<div class="slika"><img alt="" src="%s" style="display:block;margin:0 auto;%s"/></div>' % (img, extra_style))

xhtml_out['cover.xhtml'] = ('<?xml version="1.0" encoding="utf-8"?>\n'
    '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">\n'
    '<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="hr" lang="hr"><head><meta http-equiv="Content-Type" content="text/html; charset=utf-8"/>'
    '<title>Naslovnica</title><link rel="stylesheet" type="text/css" href="styles.css"/></head><body>'
    '<div class="slika"><img alt="Naslovnica" src="cover.jpg" style="display:block;margin:0 auto;max-width:100%;height:auto;"/></div></body></html>\n')
xhtml_out['izvornik_naslovnica.xhtml'] = front_page('izvornik_naslovnica.xhtml', 'Naslovnica izvornika', front[2]['file'])
xhtml_out['izvornik_impresum.xhtml'] = front_page('izvornik_impresum.xhtml', 'Impresum izvornika', front[3]['file'])
# slike p1 (duplikat naslovnice), p4, p5 (u karti) se ne koriste pojedinacno
for n in (1,):
    images_out.pop(front[n]['file'], None); media.pop(front[n]['file'], None)

# naslovna + impresum (booklyfi): anchor-zamjene count==1
OLD_TITLE = 'LAGANI Carstvo vampira -- Džej Kristof -- 2023 -- d85520c7a139dd14ea427c3bee499466 -- Anna’s Archive'
nas = rt('booklyfi_001_naslovna.xhtml')
must_once(nas, OLD_TITLE, 'naslovna: naslov')
must_once(nas, '<p style="font-size:1.3em;margin-top:3em;">Unknown</p>', 'naslovna: autor')
nas = nas.replace(OLD_TITLE, NEW_TITLE).replace('<p style="font-size:1.3em;margin-top:3em;">Unknown</p>',
                                                '<p style="font-size:1.3em;margin-top:3em;">%s</p>' % NEW_AUTHOR)
imp = rt('booklyfi_002_impresum.xhtml')
must_once(imp, '<p><b>Naslov:</b> ' + OLD_TITLE + '</p>', 'impresum: naslov')
must_once(imp, '<p><b>Autor:</b> Unknown</p>', 'impresum: autor')
imp = imp.replace('<p><b>Naslov:</b> ' + OLD_TITLE + '</p>', '<p><b>Naslov:</b> %s</p>' % NEW_TITLE)
imp = imp.replace('<p><b>Autor:</b> Unknown</p>', '<p><b>Autor:</b> %s</p>' % NEW_AUTHOR)
xhtml_out['booklyfi_001_naslovna.xhtml'] = nas
xhtml_out['booklyfi_002_impresum.xhtml'] = imp

# ------------------------------------------------------------------ OPF / NCX
opf = rt('content.opf')
must_once(opf, '<dc:title>' + OLD_TITLE + '</dc:title>', 'opf: dc:title')
must_once(opf, '<dc:creator opf:role="aut">Unknown</dc:creator>', 'opf: dc:creator')
opf = opf.replace('<dc:title>' + OLD_TITLE + '</dc:title>', '<dc:title>%s</dc:title>' % NEW_TITLE)
opf = opf.replace('<dc:creator opf:role="aut">Unknown</dc:creator>',
                  '<dc:creator opf:role="aut" opf:file-as="%s">%s</dc:creator>' % (NEW_AUTHOR_SORT, NEW_AUTHOR))

spine_files = ['cover.xhtml', 'booklyfi_001_naslovna.xhtml', 'booklyfi_002_impresum.xhtml',
               'izvornik_naslovnica.xhtml', 'izvornik_impresum.xhtml']
# karta Elidaena ide odmah iza impresuma izvornika, prije prologa
spine_files.append(SPREAD_NAMES[4][0] + '.xhtml')
for sec in sections:
    if sec['kind'] == 'spread' and sec['spread'] == 4:
        continue
    spine_files.append(sec['file'])
# karta p4|p5 je u sections tek ako je naisla u body_events; ona je u front -> dodaj sekciju rucno
xhtml_out[SPREAD_NAMES[4][0] + '.xhtml'] = xhtml(SPREAD_NAMES[4][1], render_img(SPREAD_NAMES[4][2]))

def mime_for(n):
    return media.get(n) or 'application/octet-stream'

def mid(n):
    return 'id_' + re.sub(r'[^A-Za-z0-9]', '_', n)

manifest = ['<manifest>', '<item href="cover.jpg" id="cover" media-type="image/jpeg"/>']
for n in sorted(images_out):
    if n == 'cover.jpg':
        continue
    manifest.append('<item href="%s" id="%s" media-type="%s"/>' % (n, mid(n), mime_for(n)))
manifest.append('<item href="styles.css" id="booklyfi-css-1" media-type="text/css"/>')
for n in spine_files:
    manifest.append('<item href="%s" id="%s" media-type="application/xhtml+xml"/>' % (n, mid(n)))
manifest.append('<item href="toc.ncx" id="ncx" media-type="application/x-dtbncx+xml"/>')
manifest.append('</manifest>')
spine = '<spine toc="ncx">' + ''.join('<itemref idref="%s"/>' % mid(n) for n in spine_files) + '</spine>'
guide = ('<guide><reference type="cover" title="Naslovnica" href="cover.xhtml"/>'
         '<reference type="text" title="Početak" href="prolog.xhtml"/></guide>')

for tag_re, repl, nm in ((r'<manifest>.*?</manifest>', '\n'.join(manifest), 'manifest'),
                         (r'<spine toc="ncx">.*?</spine>', spine, 'spine'),
                         (r'<guide>.*?</guide>', guide, 'guide')):
    opf, c = re.subn(tag_re, lambda _m: repl, opf, flags=re.S)
    if c != 1:
        die('opf %s: ocekivano 1 zamjena, bilo %d' % (nm, c))

# NCX
uid_m = re.search(r'<meta name="dtb:uid" content="([^"]+)"', rt('toc.ncx'))
if not uid_m:
    die('nema dtb:uid u toc.ncx')
nav = []
order = [0]
def navpoint(label, src, depth_open=True):
    order[0] += 1
    return '<navPoint id="np-%d" playOrder="%d"><navLabel><text>%s</text></navLabel><content src="%s"/>' % (
        order[0], order[0], html.escape(label, quote=False), src)

nav.append(navpoint('Naslovna', 'cover.xhtml') + '</navPoint>')
nav.append(navpoint('Impresum', 'booklyfi_002_impresum.xhtml') + '</navPoint>')
nav.append(navpoint(SPREAD_NAMES[4][1], SPREAD_NAMES[4][0] + '.xhtml') + '</navPoint>')
open_part = False
toc_count = 3
for sec in sections:
    if sec['kind'] == 'spread' and sec['spread'] == 4:
        continue
    if sec['level'] == 1:
        if open_part:
            nav.append('</navPoint>')
            open_part = False
        nav.append(navpoint(sec['title'], sec['file']))
        toc_count += 1
        if sec['kind'] == 'part':
            open_part = True
        else:
            nav.append('</navPoint>')
    else:
        nav.append(navpoint(sec['title'], sec['file']) + '</navPoint>')
        toc_count += 1
if open_part:
    nav.append('</navPoint>')
ncx = ('<?xml version="1.0" encoding="UTF-8"?>\n<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><head>'
       '<meta name="dtb:uid" content="%s"/><meta name="dtb:depth" content="2"/></head><docTitle><text>%s</text></docTitle>'
       '<navMap>%s</navMap></ncx>\n' % (uid_m.group(1), NEW_TITLE, ''.join(nav)))

# ------------------------------------------------------------------ pisanje EPUB-a
tmp_out = os.path.join('/tmp', 'fix_epub_%d.tmp' % os.getpid())   # privremeno lokalno, ne na sdcardu
with zipfile.ZipFile(tmp_out, 'w') as zo:
    zi = zipfile.ZipInfo('mimetype'); zi.compress_type = zipfile.ZIP_STORED
    zo.writestr(zi, 'application/epub+zip')
    zo.writestr('META-INF/container.xml', zin.read('META-INF/container.xml'), zipfile.ZIP_DEFLATED)
    zo.writestr('content.opf', opf, zipfile.ZIP_DEFLATED)
    zo.writestr('toc.ncx', ncx, zipfile.ZIP_DEFLATED)
    zo.writestr('styles.css', CSS, zipfile.ZIP_DEFLATED)
    for n in spine_files:
        zo.writestr(n, xhtml_out[n], zipfile.ZIP_DEFLATED)
    for n in sorted(images_out):
        zo.writestr(n, images_out[n], zipfile.ZIP_DEFLATED)
say('Pisano: %s  (%.1f MB)' % (os.path.basename(OUT_PATH), os.path.getsize(tmp_out) / 1048576))

# ------------------------------------------------------------------ SMOKE TESTOVI
fails = []
def check(cond, msg):
    if not cond:
        fails.append(msg)

zo = zipfile.ZipFile(tmp_out)
zn = zo.namelist()
check(zn[0] == 'mimetype' and zo.getinfo('mimetype').compress_type == zipfile.ZIP_STORED, 'mimetype nije prvi/stored')
check(zo.read('mimetype') == b'application/epub+zip', 'mimetype sadrzaj')
zset = set(zn)

# OPF
opf_new = zo.read('content.opf').decode('utf-8')
try:
    root = ET.fromstring(opf_new.encode('utf-8'))
except Exception as ex:
    fails.append('OPF nije well-formed: %s' % ex)
    root = None
check('Unknown' not in opf_new, 'OPF jos sadrzi "Unknown"')
check('Anna' not in opf_new and 'LAGANI' not in opf_new, 'OPF jos sadrzi stari naslov')
check('<dc:title>%s</dc:title>' % NEW_TITLE in opf_new, 'OPF title')
hrefs = re.findall(r'<item href="([^"]+)"', opf_new)
for h in hrefs:
    check(h in zset, 'manifest href ne postoji: ' + h)
ids = re.findall(r'<item [^>]*id="([^"]+)"', opf_new)
check(len(ids) == len(set(ids)), 'duplikati manifest ID')
for ir in re.findall(r'<itemref idref="([^"]+)"', opf_new):
    check(ir in ids, 'spine idref ne postoji: ' + ir)

# XHTML well-formed + linkovi + slike
img_refs = set()
text_out = []
ch_h2 = 0
for n in spine_files:
    data = zo.read(n)
    try:
        r = ET.fromstring(data)
    except Exception as ex:
        fails.append('%s nije well-formed: %s' % (n, ex))
        continue
    for el in r.iter():
        tag = el.tag.split('}')[-1]
        if tag == 'img':
            src = el.get('src')
            img_refs.add(src)
            check(src in zset, '%s: slika ne postoji %s' % (n, src))
            check(not re.fullmatch(r'img-\d+-\d\.(jpg|png)', src or ''), '%s: jos upuceno na staru polovicu %s' % (n, src))
        if tag == 'h2' and 'booklyfi-naslov' == (el.get('class') or ''):
            ch_h2 += 1
check(any(h.startswith('cover') for h in hrefs), 'nema cover')

# NCX
try:
    nroot = ET.fromstring(zo.read('toc.ncx'))
    ns = {'n': 'http://www.daisy.org/z3986/2005/ncx/'}
    srcs = [c.get('src') for c in nroot.iter('{http://www.daisy.org/z3986/2005/ncx/}content')]
    labels = [t.text for t in nroot.iter('{http://www.daisy.org/z3986/2005/ncx/}text')]
    for s_ in srcs:
        check(s_.split('#')[0] in zset, 'NCX cilj ne postoji: ' + s_)
    check('PDF' not in labels, 'NCX jos ima "PDF" oznake')
    po = [int(x.get('playOrder')) for x in nroot.iter('{http://www.daisy.org/z3986/2005/ncx/}navPoint')]
    check(po == list(range(1, len(po) + 1)), 'playOrder nije uzastopan')
except Exception as ex:
    fails.append('NCX greska: %s' % ex)
    labels, srcs = [], []

# poglavlja: ocekivani broj (nezavisno iz izvora)
expected_markers = len(re.findall(r'✦\s*[IVXLC]*\s*✦', stream.replace('I✦  ✦', '✦ I ✦')))
check(n_chapters == expected_markers, 'broj poglavlja %d != oznaka u izvoru %d' % (n_chapters, expected_markers))
check(ch_h2 == n_chapters + len(SPECIAL), 'broj h2 naslova %d != %d' % (ch_h2, n_chapters + len(SPECIAL)))

# ocuvanje teksta: izvor vs izlaz (samo slova/brojke, redoslijed)
def norm(s):
    return re.sub(r'[\W_]+', '', html.unescape(s).lower())
src_txt = []
for m in TOKEN_RE.finditer(stream):
    if m.group(1):
        continue
    inner = m.group(3)
    if IMG_RE.match(inner.strip()):
        continue
    inner = DC_RE.sub(lambda mm: mm.group(2), inner)
    inner = inner.replace('I✦  ✦<br/>', '✦ I ✦<br/>', 1) if inner.startswith('I✦  ✦<br/>') else inner
    inner = re.sub(r'<[^>]+>', ' ', inner).replace('\\n', ' ')
    src_txt.append(inner)
src_norm = norm(''.join(src_txt))
stray_norm = norm(stray_text)
idx_s = src_norm.find(stray_norm)
# ukloni zalutali naslov (prvu pojavu na mjestu iza p151) - usporedba je tolerantna: brisemo tocno jednu pojavu u okolini
out_txt = []
for n in spine_files:
    if n in ('cover.xhtml', 'booklyfi_001_naslovna.xhtml', 'booklyfi_002_impresum.xhtml', 'izvornik_naslovnica.xhtml',
             'izvornik_impresum.xhtml') or n.startswith('karta_'):
        continue
    r = ET.fromstring(zo.read(n))
    _b = r.find('{http://www.w3.org/1999/xhtml}body')      # samo tijelo, bez <title>
    out_txt.append(''.join(_b.itertext()))
out_norm = norm(''.join(out_txt))
# izvor minus zalutali naslov: pronadji poziciju preko konteksta (p151) -> jednostavno: izbaci jednu pojavu koja daje jednakost
ok_text = False
if src_norm == out_norm:
    ok_text = True
else:
    cand = 0
    while True:
        cand = src_norm.find(stray_norm, cand)
        if cand < 0:
            break
        if src_norm[:cand] + src_norm[cand + len(stray_norm):] == out_norm:
            ok_text = True
            break
        cand += 1
if not ok_text:
    # prva razlika
    a, b = src_norm, out_norm
    k = next((i for i in range(min(len(a), len(b))) if a[i] != b[i]), min(len(a), len(b)))
    fails.append('TEKST NIJE OCUVAN: izvor %d znakova, izlaz %d; prva razlika na %d: izvor=%r izlaz=%r' %
                 (len(a), len(b), k, a[max(0, k - 30):k + 30], b[max(0, k - 30):k + 30]))

# dropcapi
for (where, ch) in dc_made:
    check(('dropcap_%04X.png' % ord(ch.upper())) in zset, 'nema dropcap png za ' + ch)
check(not any(re.search(r'class="booklyfi-dropcap" src="data:', xhtml_out[n]) for n in xhtml_out), 'jos ima data: dropcap')

# nijedna stara datoteka
for bad in ('index_split_000.html', 'page_styles.css', 'stylesheet.css', 'img-2-0.jpg', 'img-4-1.jpg'):
    check(bad not in zset, 'stara datoteka ostala: ' + bad)

# sve slike u arhivi su referencirane
for n in zn:
    if re.fullmatch(r'(slika_\d+\.(jpg|png)|karta_\w+\.jpg|dropcap_[0-9A-F]+\.png|vijenac\.png)', n):
        check(n in img_refs, 'neupucena slika u novom EPUB-u: ' + n)

if fails:
    zo.close()
    try:
        os.remove(tmp_out)
    except OSError:
        pass
    print('\n=== SMOKE TESTOVI: %d NEUSPJEHA ===' % len(fails), file=sys.stderr)
    for f_ in fails:
        print(' - ' + f_, file=sys.stderr)
    sys.exit(3)

zo.close()
shutil.copyfile(tmp_out, OUT_PATH)
os.remove(tmp_out)
say('SMOKE TESTOVI: OK (well-formed XHTML/OPF/NCX, linkovi, slike, tekst ocuvan, %d poglavlja)' % n_chapters)

# ------------------------------------------------------------------ izvjestaj
say('')
say('=== IZVJESTAJ ===')
say('Naslov/autor: "%s" / "%s"' % (NEW_TITLE, NEW_AUTHOR))
say('Reflow: %s' % ('UKLJUCEN' if REFLOW else 'ISKLJUCEN'))
if REFLOW:
    say('  redova: %(lines)d -> odlomaka: %(paras)d  (tvrdi prijelom %(break_hard)d, dijalog/navodnik %(break_dash)d, kratki red %(break_short)d, spojeno %(joined)d)' % reflow_stats)
say('Dropcap: %d poglavlja/dijelova s dropcapom (%d slova), bez dropcapa (pocinje dijalogom/ne-slovom): %d' %
    (len(dc_made), len(dropcap_files), len(dc_skipped)))
if dc_skipped:
    say('  bez dropcapa: ' + ', '.join('%s "%s"' % (w, t) for w, t in dc_skipped[:30]))
if not FONT_PATH:
    say('  UPOZORENJE: nije nadjen TTF font -> dropcap PNG nije generiran')
say('')
say('Poglavlja po knjigama (rimski brojevi nadjeni u tekstu; rupe = poglavlja cije je zaglavlje u [[NEPREVEDENO]] bloku):')
for kpart in sorted(chapters_found):
    nums = [roman_to_int(r) for r, _t in chapters_found[kpart]]
    mx = max(nums)
    gaps = [x for x in range(1, mx + 1) if x not in nums]
    lab, ttl = PARTS[list(PARTS)[kpart - 1]]
    say('  %s: %s -- %d poglavlja, najveci broj %d%s' % (lab, ttl, len(nums), mx,
        (', nedostaju: ' + ', '.join(str(x) for x in gaps)) if gaps else ''))
nepr = sum(1 for sec in sections for b in sec['blocks'] if b['b'] == 'nepr')
say('Neprevedeni blokovi [[NEPREVEDENO ...]] (ostavljeni vidljivo, crveno-kurzivno): %d' % nepr)
say('Vracene slike: p239/p240 (naslovnica Knjige cetvrte)%s' % (', p20, p497 (ilustracije, HEURISTIKA: na kraj chunka)' if PLATES else ''))
say('')
say('Uzorak reflowa (prvi odlomci 5 poglavlja):')
random.seed(7)
chs = [s for s in sections if s['kind'] == 'chapter']
for s in random.sample(chs, min(5, len(chs))):
    r = ET.fromstring(zo.read(s['file']) if False else xhtml_out[s['file']].encode('utf-8'))
    ps = [''.join(p.itertext()) for p in r.iter('{http://www.w3.org/1999/xhtml}p')]
    say('  [%s] %s' % (s['file'], s['title']))
    for ptxt in ps[:2]:
        say('     ' + (ptxt[:150] + ('…' if len(ptxt) > 150 else '')))

with open(REPORT_PATH, 'w', encoding='utf-8') as fh:
    fh.write('\n'.join(log) + '\n')
print('\nIzvjestaj: ' + REPORT_PATH)
print('GOTOVO: ' + OUT_PATH)
PYEOF

PKG="/storage/emulated/0/Download/CLAUDE_HANDOFF_PACKAGE"
DIJ="$PKG/DIJAGNOZA.txt"
mkdir -p "$PKG" || { echo "!!! FAIL: ne mogu napraviti $PKG" >&2; exit 4; }

echo ">> Ulaz:  $IN"
echo ">> Izlaz: $OUT"
python3 "$PY" "$IN" "$OUT" "$REPORT" 2>&1 | tee "$DIJ"
RC=${PIPESTATUS[0]}

STAT=DONE; [ "$RC" -ne 0 ] && STAT=FAILED
if [ "$RC" -eq 0 ]; then OSTALO="pregledati izvještaj i otvoriti EPUB u Moon Readeru"; else OSTALO="ispraviti uzrok iz ispisa"; fi
LIVE="$PKG/03_LIVE_LOG.md"
printf '\n## [%s] [Claude] — popravak EPUB-a Carstvo vampira\n**Status:** %s (kod %s)\n**Commits:** nema (alat izvan repoa)\n**Što je učinjeno:** pokrenut popravi_carstvo_vampira.sh; puni ispis u DIJAGNOZA.txt\n**Što je ostalo:** %s\n**Sljedeći korak:** korisnik šalje DIJAGNOZA.txt\n' \
  "$(date '+%Y-%m-%d %H:%M')" "$STAT" "$RC" "$OSTALO" >> "$LIVE" \
  || { echo "!!! FAIL: ne mogu upisati $LIVE" >&2; exit 4; }

if [ "$RC" -ne 0 ]; then
  echo "!!! Skripta je stala (kod $RC). Original je netaknut. Pošalji: $DIJ" >&2
  exit "$RC"
fi
echo ">> Gotovo. Novi EPUB: $OUT"
echo ">> Pošalji: $DIJ"
