from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

from PIL import Image

Level = Literal["fail", "warn", "info"]
Verdict = Literal["keep", "review", "reject"]
PromptSource = Literal["log", "png", "none"]


@dataclass
class PromptFields:
    motif: list[str] = field(default_factory=list)
    colors: list[str] = field(default_factory=list)
    base: str | None = None
    layout: list[str] = field(default_factory=list)
    style: list[str] = field(default_factory=list)
    raw_extra: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class PromptMeta:
    prompt_base: str | None
    prompt_full: str | None
    prompt_source: PromptSource
    fields: PromptFields
    seed: str | None = None
    style: str | None = None
    timestamp: str | None = None
    content_sha256: str | None = None

    @property
    def prompt_effective(self) -> str | None:
        return self.prompt_full or self.prompt_base


@dataclass(frozen=True)
class Flag:
    dimension: str
    code: str
    level: Level
    reason: str
    evidence: dict[str, Any] = field(default_factory=dict)


@dataclass
class DimensionResult:
    dimension: str
    measures: dict[str, float] = field(default_factory=dict)
    flags: list[Flag] = field(default_factory=list)
    artifacts: dict[str, Any] = field(default_factory=dict)


@dataclass
class ImageRecord:
    path: Path
    rel_path: Path
    sha256: str
    width: int = 0
    height: int = 0
    meta: PromptMeta | None = None
    results: list[DimensionResult] = field(default_factory=list)
    verdict: Verdict = "keep"
    decode_ok: bool = True
    warnings: list[str] = field(default_factory=list)
    duplicate_clusters: list[dict[str, Any]] = field(default_factory=list)
    duplicate_clusters_ready: bool = False


class Dimension(Protocol):
    name: str
    DEFAULT_CONFIG: dict[str, Any]

    def measure(
        self,
        path: Path,
        image: Image.Image | None,
        meta: PromptMeta | None,
        config: dict[str, Any],
    ) -> DimensionResult: ...

    def finish_batch(
        self,
        records: list[ImageRecord],
        config: dict[str, Any],
    ) -> dict[Path, list[Flag]]: ...


def aggregate_verdict(results: list[DimensionResult]) -> Verdict:
    levels = {flag.level for result in results for flag in result.flags}
    if "fail" in levels:
        return "reject"
    if "warn" in levels:
        return "review"
    return "keep"
