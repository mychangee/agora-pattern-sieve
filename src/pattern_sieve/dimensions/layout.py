from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageFilter

from pattern_sieve.dimensions import register
from pattern_sieve.imgutil import luma_array
from pattern_sieve.model import DimensionResult, Flag, PromptMeta


@register("layout")
class LayoutDimension:
    DEFAULT_CONFIG: dict[str, Any] = {
        "enabled": True,
        "frame_strength_min": 4.0,
        "frame_strong_min": 10.0,
        "ring_max": 0.85,
        "thin_border_ring_max": 0.9,
        "seamless_warn": 8.0,
        "sparse_coverage_warn": 0.65,
        "center_min_warn": 0.25,
        "corner_min_warn": 0.20,
        "scatter_entropy_warn": 0.55,
        "gradient_warn": 20.0,
    }

    def measure(
        self,
        path: Path,
        image: Image.Image | None,
        meta: PromptMeta | None,
        config: dict[str, Any],
    ) -> DimensionResult:
        result = DimensionResult(dimension="layout")
        if image is None:
            return result
        arr = luma_array(image, 512)
        h, w = arr.shape
        gy, gx = np.gradient(arr)
        mag = np.hypot(gx, gy)
        total_energy = float(mag.sum()) + 1e-6

        band = max(4, int(round(min(h, w) * 0.04)))
        mask = np.zeros_like(mag, dtype=bool)
        mask[:band, :] = True
        mask[-band:, :] = True
        mask[:, :band] = True
        mask[:, -band:] = True
        margin_edge_ratio = float(mag[mask].mean() / (mag.mean() + 1e-6)) if mask.any() else 0.0
        ring = arr[mask]
        ring_ratio = float(ring.std() / (arr.std() + 1e-6)) if ring.size else 0.0
        row_edge = np.abs(np.diff(arr, axis=0)).mean(axis=1)
        col_edge = np.abs(np.diff(arr, axis=1)).mean(axis=0)
        line_band = max(4, int(round(min(h, w) * 0.25)))
        eps = 1e-3
        ref_row = float(row_edge.mean()) + eps
        ref_col = float(col_edge.mean()) + eps
        side_top = float(row_edge[:line_band].max() / ref_row)
        side_bottom = float(row_edge[-line_band:].max() / ref_row)
        side_left = float(col_edge[:line_band].max() / ref_col)
        side_right = float(col_edge[-line_band:].max() / ref_col)
        frame_strength = min(side_top, side_bottom, side_left, side_right)
        has_border = frame_strength >= config["frame_strong_min"] or (
            frame_strength >= config["frame_strength_min"] and ring_ratio <= config["ring_max"]
        )

        interior_col = float(np.abs(np.diff(arr, axis=1)).mean()) + 1e-6
        interior_row = float(np.abs(np.diff(arr, axis=0)).mean()) + 1e-6
        seam_lr = float(np.abs(arr[:, 0] - arr[:, -1]).mean() / interior_col)
        seam_tb = float(np.abs(arr[0, :] - arr[-1, :]).mean() / interior_row)

        block = 8
        grid = arr[: (h // block) * block, : (w // block) * block].reshape(h // block, block, w // block, block)
        block_mean = grid.mean(axis=(1, 3))
        block_std = grid.std(axis=(1, 3))
        med = float(np.median(block_mean))
        coverage = float(np.mean((np.abs(block_mean - med) > 8.0) | (block_std > 12.0)))
        blank_ratio = 1.0 - coverage

        center_energy = float(mag[int(h * 0.3) : int(h * 0.7), int(w * 0.3) : int(w * 0.7)].sum())
        center_ratio = center_energy / total_energy
        c = max(1, int(round(min(h, w) * 0.2)))
        corners = [
            mag[:c, :c],
            mag[:c, -c:],
            mag[-c:, :c],
            mag[-c:, -c:],
        ]
        corner_ratio = float(sum(x.sum() for x in corners) / total_energy)

        quad = [
            mag[: h // 2, : w // 2].sum(),
            mag[: h // 2, w // 2 :].sum(),
            mag[h // 2 :, : w // 2].sum(),
            mag[h // 2 :, w // 2 :].sum(),
        ]
        q = np.asarray(quad, dtype=np.float64) / total_energy
        q = q[q > 0]
        entropy = float(-(q * np.log(q)).sum() / np.log(4)) if q.size > 1 else 0.0

        if arr.std() > 1e-6:
            a = arr.ravel()
            b = np.fliplr(arr).ravel()
            if a.std() > 1e-6 and b.std() > 1e-6:
                symmetry = float(np.corrcoef(a, b)[0, 1])
            else:
                symmetry = 0.0
        else:
            symmetry = 1.0

        gray = image.convert("L")
        width, height = gray.size
        scale = 512 / max(1, min(width, height))
        fitted = gray.resize((max(1, round(width * scale)), max(1, round(height * scale))), Image.Resampling.LANCZOS)
        blurred_low = fitted.filter(ImageFilter.GaussianBlur(radius=24))
        coarse = np.asarray(blurred_low.resize((16, 16), Image.Resampling.BOX), dtype=np.float32)
        gradient_energy = float(coarse.std())

        result.measures = {
            "edge_density": float(mag.mean()),
            "margin_edge_ratio": margin_edge_ratio,
            "ring_ratio": ring_ratio,
            "frame_strength": frame_strength,
            "has_border": 1.0 if has_border else 0.0,
            "seam_lr": seam_lr,
            "seam_tb": seam_tb,
            "content_coverage": coverage,
            "blank_ratio": blank_ratio,
            "center_ratio": center_ratio,
            "corner_ratio": corner_ratio,
            "quadrant_entropy": entropy,
            "symmetry": symmetry,
            "gradient_energy": gradient_energy,
        }
        result.artifacts["has_border"] = has_border

        layout = meta.fields.layout if meta and meta.prompt_source != "none" else []
        style = meta.fields.style if meta and meta.prompt_source != "none" else []

        if layout:
            border_free = any("border free" in s or "border-free" in s for s in layout)
            wants_border = any(
                any(k in s for k in ("border", "frame", "trim"))
                and "border free" not in s
                and "border-free" not in s
                for s in layout
            )
            if border_free and has_border:
                result.flags.append(
                    Flag(
                        dimension="layout",
                        code="border_unexpected",
                        level="warn",
                        reason=f"提示词要求无边框，但检测到边框（frame_strength {frame_strength:.2f}）",
                        evidence={"frame_strength": frame_strength, "prompt": "border-free"},
                    )
                )
            if has_border and any(("thin" in s or "narrow" in s) for s in layout):
                if ring_ratio > config["thin_border_ring_max"]:
                    result.flags.append(
                        Flag(
                            dimension="layout",
                            code="border_too_thick",
                            level="warn",
                            reason=f"提示词要求细边框，但外环纹理 / 宽度异常（ring_ratio {ring_ratio:.2f}）",
                            evidence={
                                "ring_ratio": ring_ratio,
                                "frame_strength": frame_strength,
                                "warn": config["thin_border_ring_max"],
                            },
                        )
                    )
            if wants_border and not has_border:
                result.flags.append(
                    Flag(
                        dimension="layout",
                        code="border_missing",
                        level="warn",
                        reason=f"提示词要求边框，但未检测到明显边框（frame_strength {frame_strength:.2f}）",
                        evidence={
                            "frame_strength": frame_strength,
                            "ring_ratio": ring_ratio,
                            "frame_strength_min": config["frame_strength_min"],
                        },
                    )
                )

            if any("seamless" in s for s in layout):
                worst = max(seam_lr, seam_tb)
                if worst > config["seamless_warn"]:
                    result.flags.append(
                        Flag(
                            dimension="layout",
                            code="seam_broken",
                            level="warn",
                            reason=f"提示词要求无缝平铺，但接缝错位比 {worst:.2f}",
                            evidence={"seam_lr": seam_lr, "seam_tb": seam_tb, "warn": config["seamless_warn"]},
                        )
                    )

            if any("sparse" in s or "ample empty negative space" in s for s in layout):
                if coverage > config["sparse_coverage_warn"]:
                    result.flags.append(
                        Flag(
                            dimension="layout",
                            code="density_mismatch",
                            level="warn",
                            reason=f"提示词要求稀疏留白，但内容覆盖率 {coverage:.2f}",
                            evidence={"content_coverage": coverage, "warn": config["sparse_coverage_warn"]},
                        )
                    )

            if any(k in s for s in layout for k in ("centered", "medallion", "central")):
                if center_ratio < config["center_min_warn"]:
                    result.flags.append(
                        Flag(
                            dimension="layout",
                            code="center_weak",
                            level="warn",
                            reason=f"提示词要求居中 / 徽章式构图，但中心能量占比仅 {center_ratio:.2f}",
                            evidence={"center_ratio": center_ratio, "warn": config["center_min_warn"]},
                        )
                    )
            if any("four corner" in s for s in layout):
                if corner_ratio < config["corner_min_warn"]:
                    result.flags.append(
                        Flag(
                            dimension="layout",
                            code="corners_weak",
                            level="warn",
                            reason=f"提示词要求四角布局，但四角能量占比仅 {corner_ratio:.2f}",
                            evidence={"corner_ratio": corner_ratio, "warn": config["corner_min_warn"]},
                        )
                    )
            if any("scattered" in s for s in layout):
                if entropy < config["scatter_entropy_warn"]:
                    result.flags.append(
                        Flag(
                            dimension="layout",
                            code="scatter_concentrated",
                            level="warn",
                            reason=f"提示词要求分散构图，但象限能量熵仅 {entropy:.2f}",
                            evidence={"quadrant_entropy": entropy, "warn": config["scatter_entropy_warn"]},
                        )
                    )

        if any("no gradients" in s or "no shadow" in s for s in style):
            if gradient_energy > config["gradient_warn"]:
                result.flags.append(
                    Flag(
                        dimension="layout",
                        code="gradient_unexpected",
                        level="warn",
                        reason=f"提示词要求无渐变 / 无阴影，但低频变化 {gradient_energy:.1f}",
                        evidence={"gradient_energy": gradient_energy, "warn": config["gradient_warn"]},
                    )
                )
        return result
