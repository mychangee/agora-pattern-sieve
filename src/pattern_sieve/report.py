from __future__ import annotations

import base64
import csv
import html
import io
import json
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from . import __version__
from .config import config_hash
from .model import ImageRecord
from .models import manifest_hash
from .dimensions.duplicates import build_duplicate_clusters

SCHEMA_VERSION = 1
SHEET_FULL_LIMIT = 2000


def _clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if isinstance(value, np.floating):
        return float(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, Path):
        return str(value)
    return value


def flag_to_dict(flag) -> dict[str, Any]:
    return {
        "dimension": flag.dimension,
        "code": flag.code,
        "level": flag.level,
        "reason": flag.reason,
        "evidence": _clean(flag.evidence),
    }


def record_to_dict(record: ImageRecord) -> dict[str, Any]:
    meta = None
    if record.meta is not None:
        meta = {
            "prompt_base": record.meta.prompt_base,
            "prompt_full": record.meta.prompt_full,
            "prompt_source": record.meta.prompt_source,
            "seed": record.meta.seed,
            "style": record.meta.style,
            "timestamp": record.meta.timestamp,
            "content_sha256": record.meta.content_sha256,
            "fields": asdict(record.meta.fields),
        }
    results = []
    flat_flags = []
    for result in record.results:
        flags = [flag_to_dict(f) for f in result.flags]
        flat_flags.extend(flags)
        results.append(
            {
                "dimension": result.dimension,
                "measures": {k: float(v) for k, v in result.measures.items()},
                "flags": flags,
            }
        )
    return {
        "path": str(record.path.resolve()),
        "rel_path": record.rel_path.as_posix(),
        "sha256": record.sha256,
        "width": record.width,
        "height": record.height,
        "decode_ok": record.decode_ok,
        "verdict": record.verdict,
        "meta": meta,
        "results": results,
        "flags": flat_flags,
    }


def build_report(records: list[ImageRecord], root: Path, config: dict[str, Any]) -> dict[str, Any]:
    ordered = sorted(records, key=lambda r: r.rel_path.as_posix())
    return {
        "schema_version": SCHEMA_VERSION,
        "tool_version": __version__,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "root": str(Path(root).resolve()),
        "config_hash": config_hash(config),
        "model_manifest_hash": manifest_hash(),
        "config": config,
        "duplicate_clusters": (
            list(ordered[0].duplicate_clusters)
            if ordered and getattr(ordered[0], "duplicate_clusters_ready", False)
            else build_duplicate_clusters(ordered, config.get("duplicates"))
        ),
        "images": [record_to_dict(r) for r in ordered],
    }


def summary_counts(records: list[ImageRecord]) -> tuple[Counter, Counter]:
    verdicts: Counter = Counter()
    dims: Counter = Counter()
    for record in records:
        verdicts[record.verdict] += 1
        for result in record.results:
            for flag in result.flags:
                dims[(flag.dimension, flag.code, flag.level)] += 1
    return verdicts, dims


def _tsv_value(value: Any) -> str:
    if value is None:
        return ""
    return str(value).replace("\t", " ").replace("\n", " ").replace("\r", " ")


def write_tsv(path: Path, records: list[ImageRecord]) -> None:
    headers = [
        "rel_path",
        "verdict",
        "dimensions",
        "codes",
        "prompt_base",
        "motif",
        "luma_std",
        "laplacian_var",
        "content_coverage",
        "frame_strength",
        "saturation_mean",
        "top_share",
    ]
    rows = []
    for record in sorted(records, key=lambda r: r.rel_path.as_posix()):
        flags = [f for result in record.results for f in result.flags]
        dims = sorted({f.dimension for f in flags})
        codes = sorted({f.code for f in flags})
        measures: dict[str, float] = {}
        for result in record.results:
            measures.update(result.measures)
        meta = record.meta
        rows.append(
            [
                record.rel_path.as_posix(),
                record.verdict,
                ",".join(dims),
                ",".join(codes),
                _tsv_value(meta.fields.base if meta else ""),
                _tsv_value("; ".join(meta.fields.motif) if meta else ""),
                f"{measures['luma_std']:.3f}" if "luma_std" in measures else "",
                f"{measures['laplacian_var']:.3f}" if "laplacian_var" in measures else "",
                f"{measures['content_coverage']:.3f}" if "content_coverage" in measures else "",
                f"{measures['frame_strength']:.3f}" if "frame_strength" in measures else "",
                f"{measures['saturation_mean']:.3f}" if "saturation_mean" in measures else "",
                f"{measures['top_share']:.3f}" if "top_share" in measures else "",
            ]
        )
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(headers)
        writer.writerows(rows)


def _thumbnail_data_uri(path: Path) -> str | None:
    try:
        with Image.open(path) as image:
            rgb = image.convert("RGB")
            rgb.thumbnail((160, 160), Image.Resampling.LANCZOS)
            buffer = io.BytesIO()
            rgb.save(buffer, "JPEG", quality=70)
        return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
    except Exception:  # noqa: BLE001 - broken image still shown as card without thumb
        return None


def write_html(path: Path, records: list[ImageRecord], duplicate_clusters: list[dict[str, Any]] | None = None) -> None:
    order = {"reject": 0, "review": 1, "keep": 2}
    embed_all = len(records) <= SHEET_FULL_LIMIT
    ordered = sorted(
        records,
        key=lambda r: (
            order.get(r.verdict, 9),
            -sum(len(result.flags) for result in r.results),
            r.rel_path.as_posix(),
        ),
    )
    dimensions = sorted({f.dimension for r in records for result in r.results for f in result.flags})
    cluster_by_member: dict[str, str] = {}
    for cluster in (duplicate_clusters or []):
        for member in cluster.get("members", []):
            cluster_by_member[str(member)] = str(cluster.get("cluster_id", ""))
    cards = []
    for record in ordered:
        flags = [f for result in record.results for f in result.flags]
        dims = sorted({f.dimension for f in flags})
        uri = _thumbnail_data_uri(record.path) if (embed_all or record.verdict != "keep") else None
        img_html = (
            f'<img loading="lazy" src="{uri}" alt="{html.escape(record.rel_path.as_posix())}">'
            if uri
            else '<div class="noimg">无缩略图</div>'
        )
        flag_items = "".join(
            f'<li><span class="level {f.level}">{f.level}</span>'
            f'<b>{html.escape(f.dimension)}.{html.escape(f.code)}</b> {html.escape(f.reason)}</li>'
            for f in flags
        )
        cluster_id = cluster_by_member.get(record.rel_path.as_posix(), "")
        cluster_badge = f'<div class="cluster">{html.escape(cluster_id)}</div>' if cluster_id else ""
        cards.append(
            f'<article class="card" data-verdict="{record.verdict}" data-dims="{";".join(dims)}" data-cluster="{html.escape(cluster_id)}">'
            f'<div class="thumb">{img_html}</div>'
            f'<div class="meta"><div class="name" title="{html.escape(record.rel_path.as_posix())}">'
            f'{html.escape(record.rel_path.as_posix())}</div>'
            f'<div class="verdict {record.verdict}">{record.verdict}</div>{cluster_badge}'
            f'<ul class="flags">{flag_items}</ul></div></article>'
        )
    dim_options = "".join(f'<option value="{d}">{d}</option>' for d in dimensions)
    verdict_counts = Counter(r.verdict for r in records)
    document = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>pattern-sieve · {len(records)} 张</title>
<style>
body {{ font-family: system-ui, -apple-system, "Segoe UI", sans-serif; margin: 0; background: #f5f3ee; color: #24211c; }}
header {{ position: sticky; top: 0; z-index: 5; background: #fffdf8; border-bottom: 1px solid #ddd6c8; padding: 10px 16px; display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }}
h1 {{ font-size: 16px; margin: 0; }}
.counts {{ font-size: 13px; color: #655f55; }}
select {{ font-size: 13px; padding: 3px 6px; }}
.grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 12px; padding: 14px; }}
.card {{ background: #fffdf8; border: 1px solid #ddd6c8; border-radius: 8px; overflow: hidden; display: flex; flex-direction: column; }}
.thumb {{ background: #e8e3d8; aspect-ratio: 1; display: flex; align-items: center; justify-content: center; }}
.thumb img {{ max-width: 100%; max-height: 100%; display: block; }}
.noimg {{ color: #8a8377; font-size: 12px; }}
.meta {{ padding: 8px; display: flex; flex-direction: column; gap: 4px; }}
.name {{ font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.verdict {{ font-size: 12px; font-weight: 700; text-transform: uppercase; }}
.verdict.reject {{ color: #a32a1f; }}
.verdict.review {{ color: #9a6a12; }}
.verdict.keep {{ color: #3f6b3a; }}
.flags {{ list-style: none; margin: 0; padding: 0; font-size: 11px; line-height: 1.4; }}
.flags li {{ margin: 2px 0; }}
.level {{ font-size: 10px; border-radius: 3px; padding: 0 4px; margin-right: 4px; color: white; }}
.level.fail {{ background: #a32a1f; }}
.level.warn {{ background: #b07a18; }}
.level.info {{ background: #5c6b7a; }}
</style>
</head>
<body>
<header>
<h1>pattern-sieve · 缩略图总览</h1>
<span class="counts">共 {len(records)} 张 · reject {verdict_counts.get('reject', 0)} · review {verdict_counts.get('review', 0)} · keep {verdict_counts.get('keep', 0)}</span>
<select id="verdict-filter"><option value="all">全部 verdict</option><option value="reject">reject</option><option value="review">review</option><option value="keep">keep</option></select>
<select id="dim-filter"><option value="all">全部维度</option>{dim_options}</select>
</header>
<main class="grid" id="grid">
{''.join(cards)}
</main>
<script>
const apply = () => {{
  const v = document.getElementById('verdict-filter').value;
  const d = document.getElementById('dim-filter').value;
  document.querySelectorAll('.card').forEach(card => {{
    const okV = v === 'all' || card.dataset.verdict === v;
    const okD = d === 'all' || card.dataset.dims.split(';').includes(d);
    card.style.display = (okV && okD) ? '' : 'none';
  }});
}};
document.getElementById('verdict-filter').addEventListener('change', apply);
document.getElementById('dim-filter').addEventListener('change', apply);
</script>
</body>
</html>
"""
    path.write_text(document, encoding="utf-8")


def write_report(
    output_dir: Path,
    records: list[ImageRecord],
    root: Path,
    config: dict[str, Any],
) -> dict[str, Path]:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "report.json"
    tsv_path = output_dir / "report.tsv"
    html_path = output_dir / "review.html"
    report = build_report(records, root, config)
    duplicates_path = output_dir / "duplicates.tsv"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    write_tsv(tsv_path, records)
    write_html(html_path, records, report.get("duplicate_clusters") or [])
    with duplicates_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(["cluster_id", "exact", "representative", "members", "edges_json"])
        for cluster in report.get("duplicate_clusters") or []:
            writer.writerow([
                cluster["cluster_id"],
                "1" if cluster.get("exact") else "0",
                cluster.get("representative", ""),
                ",".join(cluster.get("members") or []),
                json.dumps(cluster.get("edges") or [], ensure_ascii=False, separators=(",", ":")),
            ])
    return {"json": report_path, "tsv": tsv_path, "html": html_path, "duplicates": duplicates_path}
