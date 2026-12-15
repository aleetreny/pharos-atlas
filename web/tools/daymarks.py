"""Drawing instructions for horizontal paint on the shaft, never the light."""

import csv
import re
from pathlib import Path

COLOUR = r"white|black|red|green|blue|yellow|orange|brown|gr[ae]y"
NUMBERS = dict(one=1, two=2, three=3, four=4, five=5, six=6)
BAND = re.compile(
    rf"\b(?:(?P<n>{'|'.join(NUMBERS)}|[1-6]) )?"
    rf"(?:(?P<first>{COLOUR}) and )?(?P<colour>{COLOUR}) (?:horizontal )?(?P<word>bands?)\b"
)


def reviews():
    result = {}
    with Path(__file__).with_name("band_review.csv").open(encoding="utf8") as f:
        for row in csv.DictReader(f):
            key = row["station_id"], row["photo_sha1"]
            text = row["shaft_percent"]
            spans = []
            if text != "hold":
                for interval in text.split():
                    a, b = map(int, interval.split("-"))
                    if not 0 <= a < b <= 100 or (spans and a <= spans[-1][1]):
                        raise ValueError((key, text))
                    spans.append([a, b])
                if not spans:
                    raise ValueError(key)
            if key in result:
                raise ValueError(key)
            result[key] = spans
    return result


def banding(description, base, review=None):
    """Use the printed colour, with optional positions checked on this exact photo.

    Percentages are drawing coordinates from the gallery to the foot. Empty
    review means conflicting/unsuitable evidence. Missing review means text only.
    """
    raw = " ".join((description or "").lower().replace("grey", "gray").split())
    match = BAND.search(raw)
    if not match or len(re.findall(r"\bbands?\b", raw)) != 1:
        return None
    before, after = raw[: match.start()], raw[match.end() :]
    if re.search(r"\b(daymark|dayboard|topmark|without|no|signal board)\b", before):
        return None
    if re.match(r" on (?:octagonal building|two sides|[a-z]+\. side)", after):
        return None
    colour = match["colour"]
    if review == []:
        return {"held": True}
    if match["first"]:
        return {"pair": [match["first"], colour]}
    if base == colour:
        return None
    n = match["n"]
    count = int(n) if n and n.isdigit() else NUMBERS.get(n)
    if match["word"] == "band" and count is None:
        count = 1
    item = {"colour": colour}
    if review:
        item.update(spans=review, photo=True)
        if (count and count != len(review)) or (not count and len(review) == 1):
            item["disputed"] = True
    elif count == 1:
        if after.startswith(" at top"):
            item["spans"] = [[0, 20]]
        elif after.startswith(" around bottom"):
            item["spans"] = [[80, 100]]
        else:
            item["spans"] = [[36, 60]]
    elif count:
        step = 100 / (count * 2 + 1)
        item["spans"] = [
            [round(i * step), round((i + 1) * step)] for i in range(1, 2 * count, 2)
        ]
    # A bare plural supplies a colour for a sample, never a number of bands.
    return item
