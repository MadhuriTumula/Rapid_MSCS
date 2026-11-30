"""Evidence-label tests."""

import pytest

from utils.data_classes import DataClass


def test_parse_accepts_section_9_labels() -> None:
    expected = (
        "public_source",
        "derived",
        "synthetic",
        "assumed_input",
        "estimated_value",
        "simulated_result",
    )
    assert tuple(item.value for item in DataClass) == expected
    for label in expected:
        assert DataClass.parse(label, where="sample").value == label


def test_parse_rejects_retired_and_unknown_labels() -> None:
    with pytest.raises(ValueError, match="data_class"):
        DataClass.parse("public_raw", where="sample")
    with pytest.raises(ValueError, match="data_class"):
        DataClass.parse(1, where="sample")
