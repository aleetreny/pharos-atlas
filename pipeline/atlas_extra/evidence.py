"""Conservative projection of observations. Preserve the source's semantic scope."""

from pathlib import Path

import pandas as pd

from ..sources import sha, write
from .common import OUT, connect

SOURCE = OUT.parent / "heritage_extra"


def materialize():
    file = SOURCE / "contributions.parquet"
    digest = sha(file)
    if (
        digest + "  " + file.name
        not in (SOURCE / "SHA256SUMS").read_text().splitlines()
    ):
        raise ValueError("Wrong inputs")
    h = pd.read_parquet(file)
    db = connect()
    allowed = (
        db.execute(
            "select station_id from mapped where not code_conflict and members=1"
        )
        .df()
        .station_id
    )
    db.close()
    if (
        not h.status.eq("usable").all()
        or not h.rights_tier.isin(
            ["cc0", "permissive_attribution", "public_domain"]
        ).all()
    ):
        raise ValueError("Rights or status")
    if h.is_first_lit_claim.any() or h.is_substituting_release.any():
        raise ValueError("Date or baseline substitution")
    if not h.claim_id.is_unique:
        raise ValueError("Duplicated claim")
    new = h[h.baseline_relation.eq("new_vs_all_release")].copy()
    # Leave contradictory licence declarations, uncertain identity and
    # measurements of the daymark (or lamp) out of the tower projection.
    relevant = new[
        new.station_id.isin(allowed)
        & ~new.source.eq("ee_nma")
        & new.identity_tier.isin(
            ["direct_key", "release_link", "corroborated_multilingual"]
        )
        & (new.identity_distance_m.isna() | new.identity_distance_m.le(50))
        & ~(
            new.source.eq("fi_vayla")
            & new.attribute.isin(
                ["tower_height_m", "lamp_above_ground_m", "daymark_above_ground_m"]
            )
        )
    ]
    # Reject contradictions among new values for single-valued dimensions.
    single = relevant.attribute.isin(
        [
            "tower_height_m",
            "tower_built_year",
            "structure_base_color",
            "structure_shape",
        ]
    )
    multiple = (
        relevant.groupby(["station_id", "attribute"]).value.transform("nunique").gt(1)
    )
    relevant = relevant[~(single & multiple)].sort_values(
        ["station_id", "attribute", "claim_id"]
    )
    if (
        relevant[
            [
                "attribution",
                "license",
                "source_url",
                "raw_file",
                "raw_sha256",
                "locator",
            ]
        ]
        .isna()
        .any()
        .any()
    ):
        raise ValueError("Missing provenance")
    for f, expected in (
        relevant[["raw_file", "raw_sha256"]].drop_duplicates().itertuples(index=False)
    ):
        if sha(Path(f)) != expected:
            raise ValueError(f)
    relevant.to_parquet(OUT / "heritage.parquet", index=False, compression="zstd")
    report = {
        "source": str(file),
        "sha256": digest,
        "claims": len(relevant),
        "stations": relevant.station_id.nunique(),
        "countries": relevant.country.nunique(),
        "per_domain": relevant.groupby("domain").station_id.nunique().to_dict(),
        "per_source": relevant.groupby("source").station_id.nunique().to_dict(),
        "per_attribute": relevant.groupby("attribute").station_id.nunique().to_dict(),
    }
    write(OUT / "heritage.json", report)
    print(report)


if __name__ == "__main__":
    materialize()
