"""Contrast a later US statistical compilation with the USLSS monthly table totals."""

import pandas as pd
from pathlib import Path
from .sources import OUT, fetch, sha, write

URL = "https://www2.census.gov/library/publications/1899/compendia/statab/21ed/1898-04.pdf"
PAGES = {
    "coast": 151,
    "great_lakes": 151,
    "rivers": 152,
    "at_sea_foreign": 152,
    "summary": 153,
}
METRICS = ["n", "lost", "other"]
DEST = OUT / "research_only/annual"


def bookkeeping(a):
    if (
        a.year.tolist() != list(range(1879, 1899))
        or a.shape != (20, 16)
        or a.isna().any().any()
    ):
        raise ValueError("Incomplete Statistical Abstract")
    records = []
    for key, page in PAGES.items():
        frame = a[["year"] + [key + "_" + k for k in METRICS]].copy()
        frame.columns = ["year", *METRICS]
        frame["region"] = key
        frame["pdf_page"] = page
        frame["url"] = URL + "#page=" + str(page)
        records.append(frame)
    x = pd.concat(records, ignore_index=True)
    x["horizontal_difference"] = x.n - x.lost - x.other
    x["uncertain_n"] = x.year.eq(1883) & x.region.eq("summary")
    x["eligible_for_causal_inference"] = False
    areas = x[x.region != "summary"]
    summary = x[x.region == "summary"].set_index("year")[METRICS]
    difference = areas.groupby("year")[METRICS].sum() - summary
    return x, difference


def compare(x, monthly):
    # Exclude the no-damage column instead of equating all tabulated incidents with losses.
    a = monthly.pivot(
        index=["fiscal_year", "section"], columns="field", values="review_subtotal"
    ).reset_index()
    a["region"] = a.section.replace({"atlantic_gulf": "coast", "pacific": "coast"})
    a["lost"] = a.total_loss
    a["other"] = a.partial_loss + a.uncertain
    a["n"] = a.total - a.no_damage
    if a[METRICS].isna().any().any() or not a.groupby("fiscal_year").size().eq(5).all():
        raise ValueError("Incomplete USLSS fields")
    y = a.groupby(["fiscal_year", "region"])[METRICS].sum().astype(int).reset_index()
    out = x.merge(
        y,
        left_on=["year", "region"],
        right_on=["fiscal_year", "region"],
        validate="1:1",
        suffixes=("_retrospective", "_report"),
    )
    for k in METRICS:
        out["difference_" + k] = out[k + "_retrospective"] - out[k + "_report"]
    return out


def build():
    path = fetch(
        "statab/1898-04.pdf",
        URL,
        "US Census Bureau, Statistical Abstract, US federal data",
    )
    if sha(path) != "56c89443187d2da6813f7d6adf683296f6de68efa447f08d1df5d44ea82e8250":
        raise ValueError("Source edition changed")
    key = Path("research/validation/statab155.csv")
    monthly = OUT / "monthly_corpus/checks.csv"
    x, diff = bookkeeping(pd.read_csv(key))
    overlap = compare(x, pd.read_csv(monthly))
    DEST.mkdir(exist_ok=True, parents=True)
    tables = {
        "statab155": x,
        "comparison": overlap,
        "components_minus_summary": diff.reset_index(),
    }
    assets = {}
    for name, df in tables.items():
        p = DEST / (name + ".parquet")
        df.to_parquet(p, index=False, compression="zstd")
        assets[p.name] = sha(p)
    report = dict(
        inputs={
            str(p): sha(p) for p in (path, key, monthly, Path("pipeline/annual.py"))
        },
        assets=assets,
        source=URL,
        table=155,
        printed_pages=[423, 424, 425],
        reference="AI visual reading with arithmetic review, no independent human labels",
        year_basis="printed year vs same numbered fiscal year, comparability unverified",
        horizontal_pass=int(x.horizontal_difference.eq(0).sum()),
        vertical_pass=int(diff.eq(0).sum().sum()),
        comparison_rows=len(overlap),
        matches={k: int(overlap["difference_" + k].eq(0).sum()) for k in METRICS},
        causal_eligible=False,
    )
    write(DEST / "report.json", report)
    print(report["matches"], len(overlap))
    print(overlap.groupby("year")[["difference_" + k for k in METRICS]].sum())
    print(diff.loc[diff.ne(0).any(axis=1)])


if __name__ == "__main__":
    build()
