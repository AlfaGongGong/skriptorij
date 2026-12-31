"""Rute za ocjene kvalitete."""
import json

from flask import jsonify

from core.quality import _QUALITY_EXCELLENT_THRESHOLD as _PRAG_ODLICAN
from core.quality import _QUALITY_RESCUE_THRESHOLD as _PRAG_LOS
from utils.file_utils import atomic_write_text


def rute(app, izvor):
    """izvor je modul app: stanje i pomocne funkcije citaju se iz njega pri svakom pozivu."""
    @app.route("/api/quality")
    def api_quality():
        scores_raw = dict(izvor.SHARED_STATS.get("quality_scores") or {})

        if not scores_raw:
            try:
                _d = izvor._chk_dir(izvor._aktivna_knjiga())
                if _d and (_d / "quality_scores.json").exists():
                    scores_raw = json.loads((_d / "quality_scores.json").read_text("utf-8"))
            except Exception:
                izvor.logger.exception("[P04] /api/quality")

        scores: dict[str, float] = {}
        for k, v in scores_raw.items():
            if isinstance(v, (int, float)):
                scores[k] = float(v)
            elif isinstance(v, dict) and "score" in v:
                scores[k] = float(v["score"])

        vals = list(scores.values())
        prosjek = round(sum(vals) / len(vals), 2) if vals else None
        losi = {k: v for k, v in scores.items() if v < _PRAG_LOS}

        return jsonify(
            {
                "scores": scores,
                "loši_blokovi": losi,
                "statistike": {
                    "prosječan": prosjek,
                    "ukupno": len(scores),
                    "loših": len(losi),
                },
                "glosar_problemi": dict(izvor.SHARED_STATS.get("glosar_problemi") or {}),
            }
        )

    @app.route("/api/quality_scores")
    def api_quality_scores():
        try:
            # ?book= param — ako je dat, vrati podatke za tu knjigu
            from flask import request as _req_qs

            _book_req = _req_qs.args.get("book", "").strip()
            _qs_dir = izvor._chk_dir(_book_req or izvor._aktivna_knjiga())
            scores_raw = {} if _book_req else dict(izvor.SHARED_STATS.get("quality_scores") or {})
            if not scores_raw and _qs_dir and (_qs_dir / "quality_scores.json").exists():
                try:
                    scores_raw = json.loads(
                        (_qs_dir / "quality_scores.json").read_text("utf-8")
                    )
                except Exception:
                    izvor.logger.exception("[P04] quality_scores")

            scores: dict[str, float] = {}
            for k, v in scores_raw.items():
                if isinstance(v, (int, float)):
                    scores[k] = float(v)
                elif isinstance(v, dict) and "score" in v:
                    scores[k] = float(v["score"])

            if not scores:
                return jsonify(
                    {
                        "scores": {},
                        "by_file": {},
                        "has_data": False,
                        "summary": {},
                        "message": "Nema quality scores podataka. Pokreni obradu prvo.",
                    }
                )

            vals = list(scores.values())
            n = len(vals)
            excellent = sum(1 for v in vals if v >= _PRAG_ODLICAN)
            good = sum(1 for v in vals if _PRAG_LOS <= v < _PRAG_ODLICAN)
            poor = sum(1 for v in vals if 4.0 <= v < _PRAG_LOS)
            critical = sum(1 for v in vals if v < 4.0)
            avg = round(sum(vals) / n, 2)

            by_file: dict = {}
            for stem, score in sorted(scores.items()):
                parts = stem.split("_blok_")
                fn = parts[0] if len(parts) == 2 else stem
                if fn not in by_file:
                    by_file[fn] = {"blocks": [], "total": 0.0, "count": 0}
                by_file[fn]["blocks"].append({"stem": stem, "score": round(score, 1)})
                by_file[fn]["total"] += score
                by_file[fn]["count"] += 1

            for fn in by_file:
                cnt = by_file[fn]["count"]
                by_file[fn]["avg"] = (
                    round(by_file[fn]["total"] / cnt, 2) if cnt else 0.0
                )
                del by_file[fn]["total"]

            # F3c: metrike iz quality_metrics.json (deterministicki brojaci)
            metrics_data = {}
            metrics_summary = {"OK": 0, "REVIEW": 0, "REJECT": 0, "TRUNCATED": 0}
            try:
                _mp = None
                if _qs_dir and (_qs_dir / "quality_metrics.json").exists():
                    _mp = _qs_dir / "quality_metrics.json"
                if _mp:
                    metrics_data = json.loads(_mp.read_text("utf-8"))
                    for _m in metrics_data.values():
                        _cls = _m.get("quality_class", "?")
                        if _cls in metrics_summary:
                            metrics_summary[_cls] += 1
            except Exception:
                metrics_data = {}

            return jsonify(
                {
                    "scores": scores,
                    "by_file": by_file,
                    "has_data": True,
                    "summary": {
                        "avg": avg,
                        "min": round(min(vals), 1),
                        "max": round(max(vals), 1),
                        "total": n,
                        "excellent": excellent,
                        "good": good,
                        "poor": poor,
                        "critical": critical,
                        "pct_print_ready": round((excellent / n) * 100, 1),
                    },
                    "losi_blokovi": {k: v for k, v in scores.items() if v < _PRAG_LOS},
                    "metrics": metrics_data,
                    "metrics_summary": metrics_summary,
                }
            )
        except Exception as e:
            return jsonify({"error": str(e), "has_data": False}), 500

    # ═════════════════════════════════════════════════════════════════════════
    # SAVE SCORES
    # ═════════════════════════════════════════════════════════════════════════

    @app.route("/api/save_scores", methods=["POST"])
    def api_save_scores():
        try:
            qs = izvor.SHARED_STATS.get("quality_scores", {})
            if not qs:
                return jsonify(
                    {"ok": False, "error": "Nema quality scores u memoriji."}
                ), 400

            qs_dir = izvor._chk_dir(izvor._aktivna_knjiga())
            if qs_dir is None:
                return jsonify(
                    {"ok": False, "error": "Nema mape aktivne knjige; ocjene nisu spremljene."}
                ), 409

            qs_dir.mkdir(parents=True, exist_ok=True)
            qs_path = qs_dir / "quality_scores.json"

            normalized = {}
            for k, v in qs.items():
                if isinstance(v, (int, float)):
                    normalized[k] = float(v)
                elif isinstance(v, dict) and "score" in v:
                    normalized[k] = float(v["score"])

            atomic_write_text(qs_path, 
                json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            return jsonify({"ok": True, "saved": len(normalized), "path": str(qs_path)})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 500
