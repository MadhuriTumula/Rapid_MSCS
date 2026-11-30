"""Interpret ACS summary-file special values without replacing them with guesses.

A normal number stays a reported estimate. A Census special code stays in the
raw column, and the parsed column is left empty with a status that names the code.
"""

from dataclasses import dataclass


# Codes used in the ACS summary files. Meanings follow the Census Bureau's
# summary-file special-value convention.
SPECIAL_VALUES = {
    "-666666666": "not_available",
    "-555555555": "controlled_no_sampling_error",
    "-333333333": "median_in_lowest_interval",
    "-222222222": "median_in_highest_interval",
}


@dataclass(frozen=True)
class ParsedCensusValue:
    raw: str
    parsed: float | None
    status: str


def parse_census_value(value: object) -> ParsedCensusValue:
    """Classify one ACS cell. Blank and special codes are not turned into zero."""
    if value is None:
        return ParsedCensusValue("", None, "blank")
    text = str(value).strip()
    if text == "" or text.lower() in {"nan", "none", "null"}:
        return ParsedCensusValue(text, None, "blank")
    if text in SPECIAL_VALUES:
        return ParsedCensusValue(text, None, SPECIAL_VALUES[text])
    try:
        number = float(text)
    except ValueError:
        return ParsedCensusValue(text, None, "not_numeric")
    if number < 0 and text.startswith("-") and len(text) >= 9:
        return ParsedCensusValue(text, None, "unrecognized_special_value")
    return ParsedCensusValue(text, number, "reported")


def block_group_geoid(acs_geo_id: str, prefix: str) -> str | None:
    """Return the 12-digit GEOID when an ACS GEO_ID uses the configured prefix."""
    if not isinstance(acs_geo_id, str) or not acs_geo_id.startswith(prefix):
        return None
    geoid = acs_geo_id[len("1500000US") :]
    if len(geoid) != 12 or not geoid.isdigit():
        return None
    return geoid
