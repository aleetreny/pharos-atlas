"""Freeze the original 28 signals for follow-up, before reviewing the tower histories."""

from .sentinel import run

SITES = [
    "Q105648199",
    "Q105648263",
    "Q109239459",
    "Q115161253",
    "Q125931678",
    "Q2514617",
    "Q29922676",
    "Q3378269",
    "Q41701948",
    "Q5084156",
    "Q60667417",
    "Q66974694",
    "Q8026534",
    "nga:110-3160",
    "nga:112-31744",
    "nga:110-18330",
    "nga:110-18336",
    "nga:112-25068.5",
    "nga:113-21320",
    "nga:112-24104",
    "nga:112-25113",
    "nga:112-24731",
    "nga:112-27052",
    "nga:112-28124",
    "nga:112-21892",
    "nga:115-18752",
    "nga:111-14496",
    "nga:111-9512",
]


if __name__ == "__main__":
    run(SITES, [2018, 2019, 2020, 2024, 2025, 2026], 3, 10)
    # The two remaining P571 candidates predating 1914 after the museum check.
    run(["Q41701948", "Q8026534"], [2018, 2019, 2020, 2024, 2025, 2026], 8, 3)
