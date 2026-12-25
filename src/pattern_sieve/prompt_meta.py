from __future__ import annotations

import re

from .model import PromptFields
from .prompt_terms import (
    DASH_TRANSLATION,
    MOTIF_PHRASES,
    STYLE_PHRASES,
    is_color_phrase,
    is_layout,
)


def normalize_prompt(text: str) -> str:
    normalized = text.translate(DASH_TRANSLATION).lower()
    normalized = normalized.replace("_", " ").replace("+", " + ")
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized.strip()


def split_segments(text: str | None) -> list[str]:
    if not text:
        return []
    segments = []
    for raw in normalize_prompt(text).split(","):
        seg = raw.strip()
        if seg:
            seg = re.sub(r"\s*\+\s*", " + ", seg)
            segments.append(seg)
    return segments


def parse_prompt(text: str | None) -> PromptFields:
    fields = PromptFields()
    for seg in split_segments(text):
        if seg.endswith(" base"):
            base = seg[: -len(" base")].strip()
            if fields.base is None and base:
                fields.base = base
            elif base:
                fields.raw_extra.append(seg)
            continue
        if is_layout(seg):
            fields.layout.append(seg)
        elif seg in STYLE_PHRASES:
            fields.style.append(seg)
        elif seg in MOTIF_PHRASES:
            fields.motif.append(seg)
        elif is_color_phrase(seg):
            fields.colors.append(seg)
        else:
            fields.raw_extra.append(seg)
    return fields


def classified_segments(fields: PromptFields) -> set[str]:
    out: set[str] = set()
    for values in (fields.motif, fields.colors, fields.layout, fields.style, fields.raw_extra):
        out.update(values)
    if fields.base:
        out.add(f"{fields.base} base")
    return out
