from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from pattern_sieve.dimensions import register
from pattern_sieve.imgutil import ensure_rgb
from pattern_sieve.model import DimensionResult, Flag, ImageRecord, PromptMeta


@register("duplicates")
class DuplicatesDimension:
    DEFAULT_CONFIG: dict[str, Any] = {
        "enabled": True,
        "dhash_max": 10,
        "color_delta_max": 10.0,
        "zmad_max": 0.15,
    }

    def measure(
        self,
        path: Path,
        image: Image.Image | None,
        meta: PromptMeta | None,
        config: dict[str, Any],
    ) -> DimensionResult:
        result = DimensionResult(dimension="duplicates")
        if image is None:
            return result
        rgb = ensure_rgb(image)
        gray = rgb.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
        arr = np.asarray(gray, dtype=np.int16)
        bits = int("".join("1" if a > b else "0" for a, b in zip(arr[:, :-1].ravel(), arr[:, 1:].ravel(), strict=True)), 2)
        result.artifacts["dhash_bits"] = bits
        result.artifacts["dhash_hex"] = f"{bits:016x}"

        smoothed = np.asarray(rgb.resize((32, 32), Image.Resampling.BILINEAR), dtype=np.float32)
        luma = 0.299 * smoothed[..., 0] + 0.587 * smoothed[..., 1] + 0.114 * smoothed[..., 2]
        std = float(luma.std()) or 1.0
        zsig = ((luma - float(luma.mean())) / std).ravel()
        result.artifacts["zsig"] = zsig
        result.artifacts["mean_rgb"] = smoothed.reshape(-1, 3).mean(axis=0)
        result.measures["dhash_value"] = 0.0
        return result

    def finish_batch(
        self,
        records: list[ImageRecord],
        config: dict[str, Any],
    ) -> dict[Path, list[Flag]]:
        usable: list[tuple[ImageRecord, dict[str, Any]]] = []
        for record in records:
            for result in record.results:
                if result.dimension == "duplicates" and "dhash_bits" in result.artifacts:
                    usable.append((record, result.artifacts))
                    break
        if not usable:
            return {}

        parent = list(range(len(usable)))

        def find(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a: int, b: int) -> None:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra

        edges: list[dict[str, Any]] = []
        exact_seen: dict[str, int] = {}
        for idx, (record, art) in enumerate(usable):
            key = record.sha256
            if key in exact_seen:
                union(idx, exact_seen[key])
                edges.append({"i": idx, "j": exact_seen[key], "kind": "exact", "dhash": 0, "color_delta": 0.0, "zmad": 0.0})
            else:
                exact_seen[key] = idx

        for i in range(len(usable)):
            rec_i, art_i = usable[i]
            for j in range(i + 1, len(usable)):
                rec_j, art_j = usable[j]
                if rec_i.sha256 == rec_j.sha256:
                    continue
                dist = int((art_i["dhash_bits"] ^ art_j["dhash_bits"]).bit_count())
                if dist > config["dhash_max"]:
                    continue
                color_delta = float(np.linalg.norm(art_i["mean_rgb"] - art_j["mean_rgb"]))
                zmad = float(np.mean(np.abs(art_i["zsig"] - art_j["zsig"])))
                if color_delta <= config["color_delta_max"] and zmad <= config["zmad_max"]:
                    union(i, j)
                    edges.append(
                        {
                            "i": i,
                            "j": j,
                            "kind": "near",
                            "dhash": dist,
                            "color_delta": color_delta,
                            "zmad": zmad,
                        }
                    )

        components: dict[int, list[int]] = {}
        for idx in range(len(usable)):
            components.setdefault(find(idx), []).append(idx)

        flags: dict[Path, list[Flag]] = {}
        for members in components.values():
            if len(members) < 2:
                continue
            member_set = set(members)
            member_edges = [e for e in edges if e["i"] in member_set and e["j"] in member_set]
            exact = all(usable[i][0].sha256 == usable[members[0]][0].sha256 for i in members)
            representative_idx = max(members, key=lambda i: self._tech_score(usable[i]))
            names = sorted(usable[i][0].rel_path.as_posix() for i in members)
            for idx in members:
                record = usable[idx][0]
                others = [n for n in names if n != record.rel_path.as_posix()]
                code = "exact_duplicate" if exact else "near_duplicate"
                evidence: dict[str, Any] = {
                    "cluster": names,
                    "representative": usable[representative_idx][0].rel_path.as_posix(),
                }
                if member_edges:
                    evidence["min_dhash"] = min(e["dhash"] for e in member_edges)
                    evidence["min_color_delta"] = min(e["color_delta"] for e in member_edges)
                    evidence["min_zmad"] = min(e["zmad"] for e in member_edges)
                reason = (
                    f"与 {len(others)} 张图构成{'精确' if exact else '近'}重复簇"
                    f"（代表：{evidence['representative']}）"
                )
                flags.setdefault(record.path, []).append(
                    Flag(
                        dimension="duplicates",
                        code=code,
                        level="warn",
                        reason=reason,
                        evidence=evidence,
                    )
                )
        return flags

    @staticmethod
    def _tech_score(item: tuple[ImageRecord, dict[str, Any]]) -> tuple[float, float, str]:
        record = item[0]
        lap = 0.0
        std = 0.0
        for result in record.results:
            if result.dimension == "technical":
                lap = result.measures.get("laplacian_var", 0.0)
                std = result.measures.get("luma_std", 0.0)
        return (lap, std, record.rel_path.as_posix())

def build_duplicate_clusters(records, config: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Build deterministic duplicate cluster metadata from already-measured records."""
    import hashlib

    cfg = {"dhash_max": 10, "color_delta_max": 10.0, "zmad_max": 0.15}
    if config:
        cfg.update({k: config[k] for k in cfg if k in config})
    usable = []
    for record in records:
        for result in getattr(record, "results", []):
            if result.dimension == "duplicates" and "dhash_bits" in result.artifacts:
                usable.append((record, result.artifacts))
                break
    if not usable:
        return []
    parent = list(range(len(usable)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    edges = []
    exact_seen = {}
    for idx, (record, art) in enumerate(usable):
        key = record.sha256
        if key in exact_seen:
            union(idx, exact_seen[key])
            edges.append({"i": idx, "j": exact_seen[key], "kind": "exact", "dhash": 0, "color_delta": 0.0, "zmad": 0.0})
        else:
            exact_seen[key] = idx
    for i in range(len(usable)):
        rec_i, art_i = usable[i]
        for j in range(i + 1, len(usable)):
            rec_j, art_j = usable[j]
            if rec_i.sha256 == rec_j.sha256:
                continue
            dist = int((art_i["dhash_bits"] ^ art_j["dhash_bits"]).bit_count())
            if dist > cfg["dhash_max"]:
                continue
            color_delta = float(np.linalg.norm(art_i["mean_rgb"] - art_j["mean_rgb"]))
            zmad = float(np.mean(np.abs(art_i["zsig"] - art_j["zsig"])))
            if color_delta <= cfg["color_delta_max"] and zmad <= cfg["zmad_max"]:
                union(i, j)
                edges.append({"i": i, "j": j, "kind": "near", "dhash": dist, "color_delta": color_delta, "zmad": zmad})
    components: dict[int, list[int]] = {}
    for idx in range(len(usable)):
        components.setdefault(find(idx), []).append(idx)
    clusters = []
    for members in components.values():
        if len(members) < 2:
            continue
        names = sorted(usable[i][0].rel_path.as_posix() for i in members)
        member_set = set(members)
        pair_edges = [
            {
                "a": usable[e["i"]][0].rel_path.as_posix(),
                "b": usable[e["j"]][0].rel_path.as_posix(),
                "kind": e["kind"],
                "dhash": e["dhash"],
                "color_delta": round(e["color_delta"], 4),
                "zmad": round(e["zmad"], 4),
            }
            for e in edges
            if e["i"] in member_set and e["j"] in member_set
        ]
        exact = all(usable[i][0].sha256 == usable[members[0]][0].sha256 for i in members)
        representative = max(members, key=lambda i: DuplicatesDimension._tech_score(usable[i]))
        cluster_id = "dup-" + hashlib.sha256("|".join(names).encode("utf-8")).hexdigest()[:12]
        clusters.append(
            {
                "cluster_id": cluster_id,
                "exact": exact,
                "representative": usable[representative][0].rel_path.as_posix(),
                "members": names,
                "member_sha_equal": exact,
                "edges": sorted(pair_edges, key=lambda item: (item["a"], item["b"])),
            }
        )
    return sorted(clusters, key=lambda item: item["cluster_id"])
