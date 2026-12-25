from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from pattern_sieve.dimensions import register
from pattern_sieve.imgutil import ensure_rgb, fit_short_side
from pattern_sieve.model import DimensionResult, Flag, PromptMeta
from pattern_sieve.palette_names import anchors_for_phrase, nearest_named, srgb_to_lab


@register("palette")
class PaletteDimension:
    DEFAULT_CONFIG: dict[str, Any] = {
        "enabled": True,
        "num_colors": 6,
        "base_distance_warn": 24.0,
        "present_distance": 32.0,
        "chroma_bw_max": 0.10,
        "sat_muted_warn": 0.50,
    }

    def measure(
        self,
        path: Path,
        image: Image.Image | None,
        meta: PromptMeta | None,
        config: dict[str, Any],
    ) -> DimensionResult:
        result = DimensionResult(dimension="palette")
        if image is None:
            return result
        rgb = ensure_rgb(image)
        small = fit_short_side(rgb, 256)
        quantized = small.quantize(colors=int(config["num_colors"]), method=Image.Quantize.MEDIANCUT)
        palette = quantized.getpalette() or []
        counts = quantized.getcolors(maxcolors=1 << 20) or []
        total = sum(c for c, _ in counts) or 1
        colors = []
        for count, index in sorted(counts, key=lambda item: (-item[0], item[1])):
            r, g, b = palette[index * 3 : index * 3 + 3]
            name, dist, lab = nearest_named((r, g, b))
            colors.append(
                {
                    "rgb": [int(r), int(g), int(b)],
                    "hex": f"#{r:02x}{g:02x}{b:02x}",
                    "share": count / total,
                    "nearest_name": name,
                    "nearest_distance": dist,
                    "lab": [float(x) for x in lab],
                }
            )

        arr = np.asarray(small, dtype=np.float32)
        hsv = np.asarray(small.convert("HSV"), dtype=np.float32)
        saturation = float(hsv[..., 1].mean() / 255.0)
        chroma = float(((arr.max(axis=2) - arr.min(axis=2)) / 255.0).mean())
        top = colors[0]
        top_lab = np.asarray(top["lab"], dtype=np.float64)

        result.measures = {
            "top_share": float(top["share"]),
            "top_nearest_distance": float(top["nearest_distance"]),
            "saturation_mean": saturation,
            "chroma_mean": chroma,
        }
        result.artifacts["colors"] = colors
        result.artifacts["top"] = top

        if meta is None or meta.prompt_source == "none":
            return result

        fields = meta.fields
        if fields.base:
            anchors = anchors_for_phrase(fields.base)
            if anchors:
                best_name = ""
                best_dist = float("inf")
                best_color = top
                for name, anchor_rgb in anchors:
                    anchor_lab = srgb_to_lab(anchor_rgb)
                    for color in colors:
                        dist = float(np.linalg.norm(np.asarray(color["lab"]) - anchor_lab))
                        if dist < best_dist:
                            best_name, best_dist, best_color = name, dist, color
                if best_dist > config["base_distance_warn"]:
                    result.flags.append(
                        Flag(
                            dimension="palette",
                            code="base_mismatch",
                            level="warn",
                            reason=(
                                f"提示词底色 `{fields.base}` 与图中配色差距 {best_dist:.1f}"
                                f"（最近色 {best_color['hex']} / {best_color['nearest_name']}）"
                            ),
                            evidence={
                                "prompt_base": fields.base,
                                "expected": best_name,
                                "actual_hex": best_color["hex"],
                                "actual_name": best_color["nearest_name"],
                                "lab_distance": best_dist,
                                "warn": config["base_distance_warn"],
                            },
                        )
                    )

        bw_requested = any("black and white" in c for c in fields.colors)
        if bw_requested and chroma > config["chroma_bw_max"]:
            result.flags.append(
                Flag(
                    dimension="palette",
                    code="bw_violation",
                    level="fail",
                    reason=f"提示词要求黑白配色，但平均色度 {chroma:.3f}",
                    evidence={"chroma_mean": chroma, "fail": config["chroma_bw_max"]},
                )
            )

        muted_requested = any(
            any(k in c for k in ("muted", "pastel", "soft")) for c in fields.colors
        ) or any("pastel" in s for s in fields.style)
        if muted_requested and saturation > config["sat_muted_warn"]:
            result.flags.append(
                Flag(
                    dimension="palette",
                    code="saturation_high",
                    level="warn",
                    reason=f"提示词要求低饱和 / 柔和配色，但平均饱和度 {saturation:.2f}",
                    evidence={"saturation_mean": saturation, "warn": config["sat_muted_warn"]},
                )
            )

        anchor_names: list[tuple[str, tuple[int, int, int]]] = []
        for phrase in fields.colors:
            if "black and white" in phrase:
                continue
            anchor_names.extend(anchors_for_phrase(phrase))
        if anchor_names:
            unique = {name: rgb_ for name, rgb_ in anchor_names}
            matched = []
            for name, anchor_rgb in unique.items():
                anchor_lab = srgb_to_lab(anchor_rgb)
                min_dist = min(
                    float(np.linalg.norm(np.asarray(color["lab"]) - anchor_lab)) for color in colors
                )
                supported = min_dist <= config["present_distance"]
                if not supported:
                    for other_name, other_rgb in anchors_for_phrase(fields.base or ""):
                        if float(np.linalg.norm(srgb_to_lab(other_rgb) - anchor_lab)) <= config["present_distance"]:
                            supported = True
                            break
                matched.append({"name": name, "min_distance": min_dist, "present": supported})
            if not any(item["present"] for item in matched):
                result.flags.append(
                    Flag(
                        dimension="palette",
                        code="colors_absent",
                        level="warn",
                        reason=f"提示词列出的颜色在图中均未出现：{', '.join(item['name'] for item in matched)}",
                        evidence={
                            "requested": unique and list(unique.keys()),
                            "distances": matched,
                            "present_distance": config["present_distance"],
                        },
                    )
                )
        return result
