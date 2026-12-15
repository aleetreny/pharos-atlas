"""Interpret tower patterns by source without backfilling independent measurements."""

import re
from functools import lru_cache

import pandas as pd
from .sources import OUT

BOARD = re.compile(r"\b(?:day[ -]?(?:mark|board)|top[ -]?mark|board|panel|placard)s?\b")
MOTIF = re.compile(
    r"\b(?:diamonds?|check(?:er|ered|erboard)|chequer(?:ed|board)?|bands?|strip(?:es?|ed)|diagonal|spiral)\b"
)
NOUN = re.compile(r"\bstripes?\b")
BODY = re.compile(
    r"\b(?:tower|column|structure|beacon|post|mast|pyramid|framework|tripod|pylon)s?\b"
)
QUALIFIED = re.compile(
    r"\b(?:horizontal(?:ly)?|vertical(?:ly)?|horiz|vert|oblique|diagonal(?:ly)?|sloping|spiral|median|chevron|corner|alternate|bands?|slope|inclined|zigzag|helix)\b"
)
ACCESSORY = re.compile(
    r"\b(?:buoy|spar|topmark|float|lantern|gallery|roof|base|rock|building|dwelling|hut|pole|cage|cylinder|superstructure|shaft|flag|stake|sign)\b"
)


def head(text):
    """Stop at a board's first clause, including any adjectival pattern before its noun."""
    text = " ".join(text.casefold().split())
    m = BOARD.search(text)
    if not m:
        return text, False
    before = text[: m.start()]
    # A comma, 'with', or semicolon may attach the board to the tower.
    parts = re.split(r"[,;]|\b(?:with|bearing|carrying|supporting|and a)\b", before)
    return " ".join(parts[:-1]).strip(), True


@lru_cache(None)
def interpret(source, text, baseline):
    if source not in ("nga", "uscg"):
        raise ValueError("Unknown List of Lights convention")
    body, board = head(text)
    body = body.split(";")[0]
    # A diamond-shaped panel is not diamond paint on the tower. Ambiguous cases abstain.
    if board and (not MOTIF.search(body) or not BODY.search(body)):
        return ("unknown", "unknown", "board_excluded")
    if baseline == "unknown":
        return ("unknown", "unknown", "unobserved")
    rule = "baseline"
    if board:
        from .encyclopedia import lexical

        baseline = lexical(body)["pattern"]
        rule = "before_board"
    stripe = NOUN.search(body)
    if baseline != "other pattern" or not stripe:
        return (baseline, baseline, rule)
    if source != "nga":
        return ("other pattern", "other pattern", "agency_unspecified")
    if (
        not BODY.search(body)
        or QUALIFIED.search(body)
        or ACCESSORY.search(body[: stripe.end()])
        or re.search(r"\b(?:on|over|below|above|around|at)\b", body[stripe.end() :])
    ):
        return ("other pattern", "other pattern", "ambiguous_context")
    # NGA Pub 113/116, Description, column 7. This is an interpretation of the
    # inventory term, not a verified image, measured bearing or current appearance.
    return ("vertical stripes", "other pattern", "nga_convention")


def resolve():
    x = pd.read_parquet(
        OUT / "lights.parquet", columns=["record_id", "source", "structure"]
    )
    baseline = pd.read_parquet(
        OUT / "hybrid/structures.parquet", columns=["record_id", "pattern"]
    )
    d = baseline.merge(x, on="record_id", how="left", validate="1:1")
    if d.isna().any().any():
        raise ValueError("Missing structure lookup")
    result = pd.DataFrame(
        [interpret(r.source, r.structure, r.pattern) for r in d.itertuples()],
        columns=["catalog_pattern", "display_pattern", "pattern_rule"],
    )
    result.insert(0, "record_id", d.record_id)
    return result


def build():
    result = resolve()
    result.to_parquet(OUT / "hybrid/daymarks.parquet", index=False, compression="zstd")
    return result


if __name__ == "__main__":
    print(build().pattern_rule.value_counts())
