from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageFilter

from pattern_sieve.dimensions import register
from pattern_sieve.imgutil import ensure_rgb, fit_short_side, luma_array
from pattern_sieve.model import DimensionResult, Flag, PromptMeta


@register("technical")
class TechnicalDimension:
    DEFAULT_CONFIG: dict[str, Any] = {
        "enabled": True,
        "min_side": 128,
        "aspect_min": 0.5,
        "aspect_max": 2.0,
        "luma_std_fail": 7.0,
        "hist_peak_fail": 0.45,
        "low_contrast_warn": 16.0,
        "blur_p99_warn": 5.0,
        "dark_clip_warn": 0.35,
        "bright_clip_warn": 0.35,
        "noise_warn": 15.0,
    }

    def measure(
        self,
        path: Path,
        image: Image.Image | None,
        meta: PromptMeta | None,
        config: dict[str, Any],
    ) -> DimensionResult:
        result = DimensionResult(dimension="technical")
        if image is None:
            result.flags.append(
                Flag(
                    dimension="technical",
                    code="decode_failed",
                    level="fail",
                    reason="图片无法解码",
                    evidence={"path": str(path)},
                )
            )
            return result

        rgb = ensure_rgb(image)
        width, height = rgb.size
        shortest = min(width, height)
        aspect = width / height if height else 0.0
        arr = luma_array(rgb, 512)
        hist_bins = np.clip(arr.astype(np.int16) // 8, 0, 31)
        hist = np.bincount(hist_bins.ravel(), minlength=32)
        hist_peak = float(hist.max() / hist.sum())
        median = float(np.median(arr))
        near_median = float(np.mean(np.abs(arr - median) <= 8.0))

        gx = np.abs(np.diff(arr, axis=1)).mean()
        gy = np.abs(np.diff(arr, axis=0)).mean()
        laplacian = (
            -4.0 * arr[1:-1, 1:-1]
            + arr[:-2, 1:-1]
            + arr[2:, 1:-1]
            + arr[1:-1, :-2]
            + arr[1:-1, 2:]
        )
        laplacian_var = float(laplacian.var())
        laplacian_p99 = float(np.percentile(np.abs(laplacian), 99))

        small = fit_short_side(gray_image(rgb), 512)
        blurred_arr = np.asarray(small.filter(ImageFilter.BoxBlur(1)), dtype=np.float32)
        residual = arr - blurred_arr[: arr.shape[0], : arr.shape[1]]
        noise_mad = float(np.median(np.abs(residual)))

        hsv = np.asarray(fit_short_side(rgb.convert("HSV"), 512), dtype=np.float32)
        sat_mean = float(hsv[..., 1].mean() / 255.0)

        result.measures = {
            "width": float(width),
            "height": float(height),
            "min_side": float(shortest),
            "aspect": float(aspect),
            "luma_mean": float(arr.mean()),
            "luma_std": float(arr.std()),
            "dark_clip_ratio": float(np.mean(arr <= 8.0)),
            "bright_clip_ratio": float(np.mean(arr >= 247.0)),
            "hist_peak": hist_peak,
            "near_median_ratio": near_median,
            "laplacian_var": laplacian_var,
            "laplacian_p99": laplacian_p99,
            "edge_density": float((gx + gy) / 2.0),
            "noise_mad": noise_mad,
            "saturation_mean": sat_mean,
        }

        if shortest < config["min_side"]:
            result.flags.append(
                Flag(
                    dimension="technical",
                    code="too_small",
                    level="fail",
                    reason=f"最小边 {shortest}px 小于阈值 {config['min_side']}px",
                    evidence={"min_side": shortest, "threshold": config["min_side"]},
                )
            )
        if not (config["aspect_min"] <= aspect <= config["aspect_max"]):
            result.flags.append(
                Flag(
                    dimension="technical",
                    code="aspect_extreme",
                    level="warn",
                    reason=f"长宽比 {aspect:.2f} 超出范围 {config['aspect_min']} 到 {config['aspect_max']}",
                    evidence={"aspect": aspect},
                )
            )

        if (
            result.measures["luma_std"] < config["luma_std_fail"]
            and hist_peak >= config["hist_peak_fail"]
        ):
            result.flags.append(
                Flag(
                    dimension="technical",
                    code="near_uniform",
                    level="fail",
                    reason=f"近纯色图：luma std {result.measures['luma_std']:.1f}，直方图峰占比 {hist_peak:.2f}",
                    evidence={
                        "luma_std": result.measures["luma_std"],
                        "hist_peak": hist_peak,
                        "luma_std_fail": config["luma_std_fail"],
                        "hist_peak_fail": config["hist_peak_fail"],
                    },
                )
            )
        elif result.measures["luma_std"] < config["low_contrast_warn"]:
            result.flags.append(
                Flag(
                    dimension="technical",
                    code="low_contrast",
                    level="warn",
                    reason=f"对比度偏低：luma std {result.measures['luma_std']:.1f}",
                    evidence={"luma_std": result.measures["luma_std"], "warn": config["low_contrast_warn"]},
                )
            )

        if laplacian_p99 < config["blur_p99_warn"]:
            result.flags.append(
                Flag(
                    dimension="technical",
                    code="blur_suspect",
                    level="warn",
                    reason=f"清晰度偏低：Laplacian p99 {laplacian_p99:.1f}",
                    evidence={"laplacian_p99": laplacian_p99, "warn": config["blur_p99_warn"]},
                )
            )
        if result.measures["dark_clip_ratio"] > config["dark_clip_warn"]:
            result.flags.append(
                Flag(
                    dimension="technical",
                    code="dark_clipped",
                    level="warn",
                    reason=f"暗部剪切比例 {result.measures['dark_clip_ratio']:.2%}",
                    evidence={
                        "dark_clip_ratio": result.measures["dark_clip_ratio"],
                        "warn": config["dark_clip_warn"],
                    },
                )
            )
        if result.measures["bright_clip_ratio"] > config["bright_clip_warn"]:
            result.flags.append(
                Flag(
                    dimension="technical",
                    code="bright_clipped",
                    level="warn",
                    reason=f"高光剪切比例 {result.measures['bright_clip_ratio']:.2%}",
                    evidence={
                        "bright_clip_ratio": result.measures["bright_clip_ratio"],
                        "warn": config["bright_clip_warn"],
                    },
                )
            )
        if noise_mad > config["noise_warn"]:
            result.flags.append(
                Flag(
                    dimension="technical",
                    code="noisy",
                    level="warn",
                    reason=f"高频噪声偏高：MAD {noise_mad:.1f}",
                    evidence={"noise_mad": noise_mad, "warn": config["noise_warn"]},
                )
            )
        return result


def gray_image(rgb: Image.Image) -> Image.Image:
    return rgb.convert("L")
