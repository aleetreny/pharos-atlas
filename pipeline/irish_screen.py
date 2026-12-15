"""Audit Irish loss-place estimates without presenting place centroids as incident coordinates."""

import pandas as pd
import numpy as np
from .sources import OUT, write, sha
from .maritime_screen import (
    DATA,
    STATIONS,
    OPT,
    SPECTRA,
    join,
    classify,
    UNIT,
    RADIUS_NM,
)

INPUT = OUT / "irish_places/irish_places_accepted.parquet"
ROOT = OUT / "research_only/irish"


def report():
    ROOT.mkdir(parents=True, exist_ok=True)
    a = pd.read_parquet(INPUT)
    s = pd.read_parquet(DATA)
    valid = s[
        s.is_canonical_open_non_ukho
        & s.open_redistribution_ok
        & ~s.has_valid_coords
        & ~s.is_ukho_derived
        & ~s.is_restricted_source
        & s.source_id.eq("ie_nms_wiid")
    ]
    a = a.merge(
        valid[["record_uid", "source_url", "license", "raw_sha256", "loss_year"]],
        on=["record_uid", "loss_year"],
        how="left",
        validate="1:1",
    )
    if (
        not a.raw_sha256.notna().all()
        or not a.uncertainty_radius_m.between(1, 12500).all()
    ):
        raise ValueError("Invalid Irish cohort")
    # Apply to every ambiguous name, not only to the index record from the audit.
    bad = a.ref_toponym_norm.eq("foreland point")
    if not a.loc[bad, "record_uid"].eq("ie_nms_wiid:W07377").any():
        raise ValueError("Review toponym hold")
    d = a[~bad].copy()
    d = d.rename(
        columns=dict(
            record_uid="reference_id",
            casualty_lat="lat",
            casualty_lon="lon",
            uncertainty_radius_m="position_uncertainty_m_est",
        )
    )
    d["kind"] = "place_estimate"
    d["causal_eligible"] = False
    d["position_observed"] = False
    d["coincident"] = d.duplicated(["lat", "lon"], keep=False)
    station = pd.read_parquet(STATIONS)
    # Search to 15 NM in the base pass, then require the whole error disk to fit.
    pairs = join(d, station[station.has_coordinates])
    pairs = pairs.drop(columns=["azimuth_deg", "kind"]).merge(
        d[["reference_id", "position_uncertainty_m_est"]],
        on="reference_id",
        validate="m:1",
    )
    pairs["upper_m"] = pairs.distance_m + pairs.position_uncertainty_m_est
    pairs["lower_m"] = np.maximum(
        0, pairs.distance_m - pairs.position_uncertainty_m_est
    )
    pairs["inside_if_radius_holds"] = pairs.upper_m.le(UNIT * RADIUS_NM)
    pairs = pairs.drop(columns="distance_m")
    geo, grids = classify(pairs, d)
    test = geo.merge(pairs, on=["station_id", "reference_id"], validate="m:1")
    test["robust_probe"] = (
        test.inside_if_radius_holds
        & test.stable_sector
        & test.all_in_clear_sector
        & test.stable_terrain
        & test.modern_state.isin(["open", "shadow"])
    )
    robust = test[test.robust_probe].merge(d, on="reference_id")
    columns = "reference_id loss_year source_url license raw_sha256 ref_gazetteer_source ref_gazetteer_license cause_harmonized has_fog_mention is_night_mentioned casualty_position_basis position_uncertainty_m_est uncertainty_tier coincident causal_eligible position_observed".split()
    files = {
        "references": d[columns],
        "proximity": pairs,
        "sensitivity": test.drop(columns=["light_distance_m"]),
    }
    output = {}
    for k, v in files.items():
        f = ROOT / (k + ".parquet")
        v.to_parquet(f, compression="zstd", index=False)
        output[k] = sha(f)
    stats = dict(
        inputs={str(f): sha(f) for f in (DATA, INPUT, STATIONS, OPT, SPECTRA)},
        outputs=output,
        grids=len(grids),
        records=len(a),
        quarantined=int(bad.sum()),
        retained=len(d),
        coincident=int(d.coincident.sum()),
        radius_nm=RADIUS_NM,
        pairs=len(pairs),
        n_near=pairs.reference_id.nunique(),
        inner=pairs.loc[pairs.inside_if_radius_holds, "reference_id"].nunique(),
        probes=len(test),
        robust=len(robust),
        robust_references=robust.reference_id.nunique(),
        robust_by_state=robust.modern_state.value_counts().to_dict(),
        robust_night=robust.loc[robust.is_night_mentioned, "reference_id"].nunique(),
        publishable=False,
        estimate=None,
    )
    write(ROOT / "report.json", stats)
    print({k: v for k, v in stats.items() if k not in ("inputs", "outputs")})


if __name__ == "__main__":
    report()
