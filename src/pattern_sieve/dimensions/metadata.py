from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from PIL import Image

from pattern_sieve.dimensions import register
from pattern_sieve.model import DimensionResult, Flag, PromptMeta

_FILENAME_RE = re.compile(r"^(?P<style>.+)_(?P<seed>\d+)_(?P<sha>[0-9a-f]{8})\.png$")


@register("metadata")
class MetadataDimension:
    DEFAULT_CONFIG: dict[str, Any] = {"enabled": True}

    def measure(
        self,
        path: Path,
        image: Image.Image | None,
        meta: PromptMeta | None,
        config: dict[str, Any],
    ) -> DimensionResult:
        result = DimensionResult(dimension="metadata")
        if meta is None:
            result.flags.append(
                Flag(
                    dimension="metadata",
                    code="missing_prompt",
                    level="warn",
                    reason="缺少提示词元数据",
                    evidence={"path": str(path)},
                )
            )
            return result

        if not meta.prompt_effective:
            result.flags.append(
                Flag(
                    dimension="metadata",
                    code="missing_prompt",
                    level="warn",
                    reason="缺少提示词元数据",
                    evidence={"path": str(path)},
                )
            )

        missing = []
        for name, value in (
            ("seed", meta.seed),
            ("style", meta.style),
            ("timestamp", meta.timestamp),
            ("sha256", meta.content_sha256),
        ):
            if not value:
                missing.append(name)
        if missing:
            result.flags.append(
                Flag(
                    dimension="metadata",
                    code="missing_metadata",
                    level="warn",
                    reason=f"缺少元数据字段：{', '.join(missing)}",
                    evidence={"missing": missing},
                )
            )

        if meta.style and meta.seed and meta.content_sha256 and path.suffix.lower() == ".png":
            expected = f"{meta.style}_{meta.seed}_{meta.content_sha256[:8]}.png"
            if path.name != expected:
                parsed = _FILENAME_RE.match(path.name)
                result.flags.append(
                    Flag(
                        dimension="metadata",
                        code="filename_mismatch",
                        level="warn",
                        reason=f"文件名与元数据不一致：期望 {expected}",
                        evidence={
                            "filename": path.name,
                            "expected": expected,
                            "parsed": parsed.groupdict() if parsed else None,
                            "style": meta.style,
                            "seed": meta.seed,
                        },
                    )
                )
        return result
