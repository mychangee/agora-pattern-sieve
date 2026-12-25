from __future__ import annotations

from pattern_sieve.prompt_meta import classified_segments, normalize_prompt, parse_prompt, split_segments


def test_parse_prompt_fields():
    prompt = (
        "flat print, no shadow, no gradients, sparse composition, few large motifs, "
        "ample empty negative space, bold oversized motifs, eucalyptus branch, "
        "retro color block, dusty blue base, double-layer border, vintage stamp style"
    )
    fields = parse_prompt(prompt)
    assert fields.base == "dusty blue"
    assert "eucalyptus branch" in fields.motif
    assert "sparse composition" in fields.layout
    assert "double-layer border" in fields.layout
    assert "no gradients" in fields.style
    assert "flat print" in fields.style


def test_parse_prompt_normalizes_unicode_hyphen():
    fields_ascii = parse_prompt("flat print, cream-greige base, border-free seamless repeat")
    fields_unicode = parse_prompt("flat print, cream\u2011greige base, border\u2011free seamless repeat")
    assert fields_ascii == fields_unicode
    assert fields_unicode.base == "cream-greige"
    assert "border-free seamless repeat" in fields_unicode.layout


def test_parse_prompt_keeps_unknown_segments():
    fields = parse_prompt("flat print, zqx unknown phrase, dusty blue base")
    assert fields.raw_extra == ["zqx unknown phrase"]
    assert fields.base == "dusty blue"


def test_every_segment_is_classified_exactly_once():
    prompts = [
        "no shadow, no gradients, sparse composition, clean composition, balanced, repeatable, "
        "paisley + micro leaf, muted peach cream light brown, warm off-white base, "
        "border free seamless repeat, ethnic flat graphic design",
        "flat print, no shadow, no gradients, repeating graphic pattern, sparse layout, "
        "ample empty negative space, bold oversized motifs, plaid tartan, black and white, "
        "light grey base, triple border layout, clean vector",
        "flat print, no shadow, no gradients, sparse composition, few large motifs, "
        "ample empty negative space, bold oversized motifs, sunset meadow, warm rust, "
        "blush pink, dusty blue base, four corner layout, bold block print",
    ]
    for prompt in prompts:
        segments = split_segments(prompt)
        fields = parse_prompt(prompt)
        classified = classified_segments(fields)
        assert sorted(classified) == sorted(segments)


def test_three_base_segments_only_first_kept_rest_raw():
    fields = parse_prompt("cream base, dusty blue base, second base")
    assert fields.base == "cream"
    assert set(fields.raw_extra) == {"dusty blue base", "second base"}


def test_color_phrase_classification():
    fields = parse_prompt("burgundy taupe cream, black and white, warm rust, dusty navy off-white soft gold")
    assert "burgundy taupe cream" in fields.colors
    assert "black and white" in fields.colors
    assert "warm rust" in fields.colors
    assert "dusty navy off-white soft gold" in fields.colors


def test_normalize_prompt_collapses_spaces():
    assert normalize_prompt("  Flat  Print ,  Cream\u2011Greige base ") == "flat print , cream-greige base"
