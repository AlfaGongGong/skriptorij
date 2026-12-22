"""File Browser endpointi za BOOKLYFI

B01-D2 (R18b-10): upload ne prepisuje postojecu knjigu istog imena (isti sadrzaj se ponovo koristi,
razlicit dobiva sufiks _2, _3...), provjera dozvoljenih mapa ide nad realpath (simbolicka veza ne
izlazi iz dozvoljenih mapa), tijelo koje nije JSON objekt daje 400, a pocetna mapa vise nije tvrdo
upisana."""

import filecmp
import os
import shutil
from pathlib import Path

from flask import Blueprint, jsonify, request

from config.settings import INPUT_DIR

bp = Blueprint("file_browser", __name__)

_EKSTENZIJE = {".epub", ".mobi", ".pdf"}


def _dozvoljeni_korijeni():
    """L57: browse/upload samo unutar /storage, /sdcard, INPUT_DIR i OUTPUT_DIR
    (ili BOOKLYFI_BROWSE_ROOTS, odvojeno s ':')."""
    ev = os.environ.get("BOOKLYFI_BROWSE_ROOTS", "").strip()
    if ev:
        return [os.path.normpath(x) for x in ev.split(os.pathsep) if x.strip()]
    korijeni = ["/storage", "/sdcard", str(INPUT_DIR)]
    try:
        from config.settings import OUTPUT_DIR

        korijeni.append(str(OUTPUT_DIR))
    except Exception:
        pass
    return [os.path.normpath(x) for x in korijeni]


def _dozvoljena(putanja) -> bool:
    """Putanja je dozvoljena ako se NJEN realpath nalazi u nekom dozvoljenom korijenu
    (realpath razrjesava i '..' i simbolicke veze)."""
    try:
        p = os.path.realpath(str(putanja))
    except (OSError, ValueError):
        return False
    for r in _dozvoljeni_korijeni():
        for rr in {os.path.normpath(r), os.path.realpath(r)}:
            if p == rr or p.startswith(rr.rstrip(os.sep) + os.sep):
                return True
    return False


def _pocetna_mapa() -> str:
    """Prva postojeca dozvoljena mapa: BOOKLYFI_BROWSE_START, /storage/emulated/0, /sdcard,
    dozvoljeni korijeni, INPUT_DIR."""
    kand = [os.environ.get("BOOKLYFI_BROWSE_START", "").strip(), "/storage/emulated/0", "/sdcard"]
    kand += _dozvoljeni_korijeni() + [str(INPUT_DIR)]
    for k in kand:
        if k and os.path.isdir(k) and _dozvoljena(k):
            return k
    return str(INPUT_DIR)


def _tijelo():
    """JSON objekt iz zahtjeva ili None (neispravan JSON, 'null', lista...)."""
    data = request.get_json(force=True, silent=True)
    return data if isinstance(data, dict) else None


def _odrediste(mapa: Path, ime: str, izvor: Path):
    """(odrediste, treba_kopirati): isto ime ako je slobodno; ako postoji isti sadrzaj, ono se
    ponovo koristi; inace prvo slobodno ime s sufiksom _2, _3..."""
    stem, ext = os.path.splitext(ime)
    for i in range(1, 1000):
        dest = mapa / (ime if i == 1 else "%s_%d%s" % (stem, i, ext))
        if not dest.exists():
            return dest, True
        try:
            if dest.resolve() == izvor.resolve() or filecmp.cmp(str(izvor), str(dest), shallow=False):
                return dest, False
        except OSError:
            pass
    raise OSError("nema slobodnog imena za " + ime)


@bp.route("/api/upload_from_path", methods=["POST"])
def api_upload_from_path():
    try:
        data = _tijelo()
        if data is None:
            return jsonify({"error": "Tijelo zahtjeva mora biti JSON objekt"}), 400
        source_path = str(data.get("path") or "").strip()
        if not source_path:
            return jsonify({"error": "Nedostaje putanja"}), 400
        if not _dozvoljena(source_path):
            return jsonify({"error": "Putanja izvan dozvoljenih mapa"}), 403
        ime = Path(source_path).name
        source = Path(os.path.realpath(source_path))
        if not source.exists():
            return jsonify({"error": f"Fajl ne postoji: {source_path}"}), 404
        if not source.is_file() or os.path.splitext(ime)[1].lower() not in _EKSTENZIJE:
            return jsonify({"error": "Samo EPUB, MOBI i PDF"}), 400
        mapa = Path(INPUT_DIR)
        mapa.mkdir(parents=True, exist_ok=True)
        dest, kopiraj = _odrediste(mapa, ime, source)
        if kopiraj:
            privremeno = dest.with_name(dest.name + ".part")
            try:
                shutil.copy2(str(source), str(privremeno))
                os.replace(str(privremeno), str(dest))
            finally:
                if privremeno.exists():
                    privremeno.unlink()
        return jsonify(
            {
                "ok": True,
                "name": dest.name,
                "path": str(dest),
                "preimenovano": dest.name != ime,
                "vec_postojalo": not kopiraj,
            }
        )
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@bp.route("/api/browse_files", methods=["POST"])
def api_browse_files():
    try:
        data = _tijelo()
        if data is None:
            return jsonify({"error": "Tijelo zahtjeva mora biti JSON objekt", "files": []}), 400
        browse_path = str(data.get("path") or "").strip() or _pocetna_mapa()
        if not _dozvoljena(browse_path):
            return jsonify({"error": "Putanja izvan dozvoljenih mapa", "files": []}), 403
        path = Path(browse_path)
        if not path.exists():
            path = Path(_pocetna_mapa())
        files = []
        try:
            for item in sorted(path.iterdir()):
                if item.name.startswith("."):
                    continue
                info = {
                    "name": item.name,
                    "path": str(item),
                    "type": "folder" if item.is_dir() else "file",
                }
                if item.is_file():
                    info["epub"] = item.suffix.lower() in _EKSTENZIJE
                files.append(info)
        except PermissionError:
            return jsonify({"error": "Nemate pristup", "files": []}), 403
        return jsonify(
            {
                "path": str(path),
                "parent": str(path.parent) if path.parent != path else None,
                "files": files,
            }
        )
    except Exception as e:
        return jsonify({"error": str(e)}), 500
