"""Independent observations from ICOADS. No imputation of casualty weather or traffic."""

import re
import tarfile

from .sources import OUT, RAW, fetch, sha

INDEX = "https://gdex.ucar.edu/datasets/d548000/filelist/2"
GUIDE = "https://osdata.gdex.ucar.edu/web/datasets/d548000/docs/R3.0.2-imma1_short.pdf"
LICENCE = (
    "ICOADS Release 3.1.0, NSF NCAR GDEX, https://doi.org/10.5065/D6ZS2TR3 (CC BY 4.0)"
)
PERIODS = ("1800-1849", "1850-1899", "1900-1929")
BASE = RAW / "shiplogs"
ROOT = OUT / "shiplogs"


def collect():
    index = fetch("shiplogs/files.html", INDEX, LICENCE)
    for span in PERIODS:
        archive_fetch(index, span)
    guide = fetch(
        "shiplogs/short.pdf", GUIDE, "ICOADS IMMA documentation, internal reference"
    )
    if not guide.read_bytes().startswith(b"%PDF"):
        raise ValueError("IMMA format reference missing")


def archive_fetch(index, span):
    filename = f"IMMA1_R3.1.0_{span}.tar"
    locators = set(
        re.findall(
            r'href="(https://osdf-director.osg-htc.org/ncar/gdex/d548000/imma1_r3.1.0/'
            + re.escape(filename)
            + r')"',
            index.read_text(),
        )
    )
    (url,) = locators
    path = fetch("shiplogs/" + filename, url, LICENCE, timeout=480, attempts=2)
    with tarfile.open(path) as archive:
        print(
            path,
            path.stat().st_size,
            len(archive.getmembers()),
            archive.getnames()[:1],
            sha(path),
            flush=True,
        )


if __name__ == "__main__":
    collect()
