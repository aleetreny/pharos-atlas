"""Optional directional tie-break for a damaged digit 3. No arithmetic inputs."""

from copy import deepcopy


def combine(cells, trials):
    """All decisions use the unmodified local reading of a single row.

    Qwen tends to close a 3 to 8 on thick print. Accept evidence in the
    opposite direction only, and only for a visually plausible runner-up.
    Never use a total field, a zero-equivalent, or a different-length number.
    """
    result = deepcopy(cells)
    for c in result:
        i, j = c["i"], c["j"]
        c["local_value"] = c["value"]
        c["qwen_reads"] = [int(grid[i, j]) for grid in trials]
        if i == 12 or j == 4 or c["state"] != "digits":
            continue
        row = cells[i * 10 : (i + 1) * 10]
        eligible = [
            g
            for g in trials
            if sum(
                g[i, k] >= 0 and g[i, k] == row[k]["value"]
                for k in range(10)
                if k not in (j, 4)
            )
            >= 6
        ]
        candidates = []
        for pos, (_, _, first, second, _, margin) in enumerate(c["digits"]):
            if first not in (1, 8) or second != 3 or margin > 0.015:
                continue
            value = int(c["text"][:pos] + "3" + c["text"][pos + 1 :])
            if sum(g[i, j] == value for g in eligible) >= 2:
                candidates.append(value)
        if len(candidates) == 1:
            c["value"] = candidates[0]
            c["flags"].append("qwen_tiebreak")
    return result
