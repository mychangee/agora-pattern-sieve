from __future__ import annotations

import re

import numpy as np

NAMED_COLORS: dict[str, tuple[int, int, int]] = {
    "black": (0, 0, 0),
    "white": (255, 255, 255),
    "off-white": (246, 240, 230),
    "cream": (245, 235, 215),
    "ivory": (255, 250, 235),
    "beige": (222, 205, 175),
    "greige": (200, 190, 175),
    "taupe": (170, 155, 140),
    "oat": (224, 214, 190),
    "camel": (185, 150, 110),
    "warm camel": (190, 155, 115),
    "sand": (205, 185, 150),
    "warm sand": (200, 180, 145),
    "khaki": (190, 175, 130),
    "apricot": (245, 205, 170),
    "peach": (245, 200, 170),
    "blush pink": (240, 190, 200),
    "baby pink": (245, 200, 210),
    "dusty pink": (205, 155, 160),
    "pink": (240, 170, 185),
    "mauve": (175, 140, 150),
    "dusty mauve": (170, 135, 150),
    "lavender": (190, 170, 215),
    "lilac": (200, 175, 210),
    "purple": (128, 80, 150),
    "violet": (140, 90, 180),
    "burgundy": (120, 40, 50),
    "maroon": (110, 35, 40),
    "red": (200, 50, 50),
    "rust": (185, 95, 65),
    "warm rust": (180, 90, 60),
    "terracotta": (190, 110, 80),
    "clay": (170, 95, 75),
    "coral": (240, 120, 100),
    "orange": (235, 140, 60),
    "yellow": (230, 200, 80),
    "gold": (200, 165, 80),
    "rose gold": (205, 160, 140),
    "mustard": (190, 150, 60),
    "ochre": (190, 145, 70),
    "olive green": (110, 120, 55),
    "olive": (110, 120, 55),
    "emerald green": (20, 130, 90),
    "emerald": (20, 130, 90),
    "mint green": (160, 220, 185),
    "mint": (160, 220, 185),
    "sage green": (150, 170, 140),
    "sage": (150, 170, 140),
    "deep moss green": (65, 90, 55),
    "moss green": (70, 95, 60),
    "green": (70, 140, 80),
    "blue green teal": (60, 140, 140),
    "teal": (30, 130, 135),
    "turquoise": (60, 190, 190),
    "aqua": (70, 200, 200),
    "sky blue": (130, 185, 230),
    "dusty blue": (125, 155, 180),
    "blue": (70, 110, 190),
    "navy blue": (30, 50, 100),
    "dusty navy": (70, 85, 120),
    "navy": (30, 50, 100),
    "indigo": (60, 60, 130),
    "charcoal grey": (70, 70, 75),
    "charcoal": (55, 55, 60),
    "warm grey": (150, 140, 130),
    "light grey": (200, 200, 200),
    "grey": (140, 140, 140),
    "gray": (140, 140, 140),
    "brown": (130, 90, 60),
    "tan": (200, 170, 130),
    "slate": (100, 110, 120),
}


def srgb_to_lab(rgb: tuple[int, int, int] | np.ndarray) -> np.ndarray:
    c = np.asarray(rgb, dtype=np.float64) / 255.0
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    matrix = np.array(
        [
            [0.4124564, 0.3575761, 0.1804375],
            [0.2126729, 0.7151522, 0.0721750],
            [0.0193339, 0.1191920, 0.9503041],
        ]
    )
    xyz = matrix @ c
    xyz = xyz / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16.0 / 116.0)
    return np.array([116.0 * f[1] - 16.0, 500.0 * (f[0] - f[1]), 200.0 * (f[1] - f[2])])


_ANCHOR_LABS = {name: srgb_to_lab(rgb) for name, rgb in NAMED_COLORS.items()}


def nearest_named(rgb: tuple[int, int, int] | np.ndarray) -> tuple[str, float, np.ndarray]:
    lab = srgb_to_lab(rgb)
    best_name = ""
    best_dist = float("inf")
    for name, anchor_lab in _ANCHOR_LABS.items():
        dist = float(np.linalg.norm(lab - anchor_lab))
        if dist < best_dist:
            best_name, best_dist = name, dist
    return best_name, best_dist, lab


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().replace("-", " ")).strip()


_ANCHOR_PATTERNS = [
    (name, re.compile(r"(?<![a-z])" + re.escape(_norm(name)) + r"(?![a-z])"))
    for name in sorted(NAMED_COLORS, key=lambda n: (-len(n), n))
]


def anchors_for_phrase(phrase: str) -> list[tuple[str, tuple[int, int, int]]]:
    text = _norm(phrase)
    matches: list[tuple[str, tuple[int, int, int]]] = []
    remaining = text
    for name, pattern in _ANCHOR_PATTERNS:
        if pattern.search(remaining):
            matches.append((name, NAMED_COLORS[name]))
            remaining = pattern.sub(" ", remaining)
    return matches
