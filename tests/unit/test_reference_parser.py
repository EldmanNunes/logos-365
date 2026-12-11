from __future__ import annotations

import pytest

from biblia_app.domain.models import PassageSegment
from biblia_app.domain.reference_parser import parse_reference_expression


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            "Gênesis 1,2",
            (
                PassageSegment("GEN", 1, None, 1, None),
                PassageSegment("GEN", 2, None, 2, None),
            ),
        ),
        (
            "Levítico 20-22, Salmo 95",
            (
                PassageSegment("LEV", 20, None, 22, None),
                PassageSegment("PSA", 95, None, 95, None),
            ),
        ),
        (
            "Números 11-12:16, Salmo 90",
            (
                PassageSegment("NUM", 11, 1, 12, 16),
                PassageSegment("PSA", 90, None, 90, None),
            ),
        ),
        (
            "1Samuel 19:19-24; 20,21; Salmo 56, 142",
            (
                PassageSegment("1SA", 19, 19, 19, 24),
                PassageSegment("1SA", 20, None, 20, None),
                PassageSegment("1SA", 21, None, 21, None),
                PassageSegment("PSA", 56, None, 56, None),
                PassageSegment("PSA", 142, None, 142, None),
            ),
        ),
        (
            "2Reis 24:17-20, 25",
            (
                PassageSegment("2KI", 24, 17, 24, 20),
                PassageSegment("2KI", 25, None, 25, None),
            ),
        ),
        (
            "Atos 15 a 18:11",
            (PassageSegment("ACT", 15, 1, 18, 11),),
        ),
        (
            "2Tessalonicenses 1-3; Atos 18:12 - 19:10",
            (
                PassageSegment("2TH", 1, None, 3, None),
                PassageSegment("ACT", 18, 12, 19, 10),
            ),
        ),
        (
            "2 João; 3 João; Judas",
            (
                PassageSegment("2JN", 1, None, 1, None),
                PassageSegment("3JN", 1, None, 1, None),
                PassageSegment("JUD", 1, None, 1, None),
            ),
        ),
    ],
)
def test_parse_pdf_edge_cases(raw: str, expected: tuple[PassageSegment, ...]) -> None:
    assert parse_reference_expression(raw) == expected


def test_unknown_book_raises_value_error() -> None:
    with pytest.raises(ValueError, match="desconhecido"):
        parse_reference_expression("Enoque 1-3")
