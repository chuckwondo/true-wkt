"""Tests for `parse` and the ordinate parsers."""

from __future__ import annotations

import math
import re
import sys
import time
from collections.abc import Callable, Iterable
from typing import TypeVar, assert_never, get_args

import lark
import pytest
from hypothesis import given
from hypothesis import strategies as st

from true_wkt.model import (
    ORDINATES,
    TIN,
    Coordinate,
    Dim,
    Geometry,
    GeometryCollection,
    LineString,
    ModelFault,
    MultiLineString,
    MultiPoint,
    MultiPolygon,
    Point,
    Polygon,
    PolyhedralSurface,
    SyntaxFault,
    Triangle,
)
from true_wkt.ordinates import BadOrdinate, decimal, decimal_or_non_finite
from true_wkt.parse import (
    _GRAMMAR,  # pyright: ignore[reportPrivateUsage]
    _parser_for,  # pyright: ignore[reportPrivateUsage]
    parse,
)

_T = TypeVar("_T")


@pytest.mark.parametrize(
    ("wkt", "expected"),
    [
        (
            "triangle((0 0, 1 0, 1 1, 0 0))",
            Triangle(Dim.XY, (((0, 0), (1, 0), (1, 1), (0, 0)),)),
        ),
        (
            "POLYHEDRALSURFACE Z (((0 0 0, 0 0 1, 0 1 1, 0 0 0)))",
            PolyhedralSurface(
                Dim.XYZ, ((((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 0, 0)),),)
            ),
        ),
        (
            "TIN M (((0 0 0, 0 0 1, 0 1 1, 0 0 0)))",
            TIN(Dim.XYM, ((((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 0, 0)),),)),
        ),
        (
            (
                "GEOMETRYCOLLECTION ZM (TRIANGLE ZM EMPTY, "
                "POLYHEDRALSURFACE ZM (EMPTY, (EMPTY)), TIN ZM (((1 2 3 4)), EMPTY))"
            ),
            GeometryCollection(
                Dim.XYZM,
                (
                    Triangle(Dim.XYZM, ()),
                    PolyhedralSurface(Dim.XYZM, ((), ((),))),
                    TIN(Dim.XYZM, ((((1, 2, 3, 4),),), ())),
                ),
            ),
        ),
        ("point m (1 2 3)", Point(Dim.XYM, (1, 2, 3))),
        ("point zm (1e-3 1E+3 3 4)", Point(Dim.XYZM, (0.001, 1000, 3, 4))),
        ("linestring m (1 2 3, 4 5 6)", LineString(Dim.XYM, ((1, 2, 3), (4, 5, 6)))),
        (
            "polygon m ((1 2 3, 4 5 6), (7 8 9, 1 1 1))",
            Polygon(Dim.XYM, (((1, 2, 3), (4, 5, 6)), ((7, 8, 9), (1, 1, 1)))),
        ),
        (
            "multipoint m ((1 2 3), (4 5 6))",
            MultiPoint(Dim.XYM, ((1, 2, 3), (4, 5, 6))),
        ),
        (
            "multilinestring m ((1 2 3, 4 5 6), (7 8 9, 1 1 1))",
            MultiLineString(Dim.XYM, (((1, 2, 3), (4, 5, 6)), ((7, 8, 9), (1, 1, 1)))),
        ),
        (
            "multipolygon m (((1 2 3), (4 5 6)), ((7 8 9)))",
            MultiPolygon(Dim.XYM, ((((1, 2, 3),), ((4, 5, 6),)), (((7, 8, 9),),))),
        ),
        (
            "geometrycollection m (point m empty, point m (1 2 3))",
            GeometryCollection(
                Dim.XYM, (Point(Dim.XYM, None), Point(Dim.XYM, (1, 2, 3)))
            ),
        ),
        ("geometrycollection m empty", GeometryCollection(Dim.XYM, ())),
        (
            "geometrycollection(point(1 2 3))",
            GeometryCollection(Dim.XYZ, (Point(Dim.XYZ, (1, 2, 3)),)),
        ),
        ("point(-75.12345678901234 0)", Point(Dim.XY, (-75.12345678901234, 0))),
        ("linestring(1 2)", LineString(Dim.XY, ((1, 2),))),
        ("linestring(1 2, 1 2)", LineString(Dim.XY, ((1, 2), (1, 2)))),
        (
            "polygon((0 0, 1 0, 1 1, 0 0))",
            Polygon(Dim.XY, (((0, 0), (1, 0), (1, 1), (0, 0)),)),
        ),
        ("multipoint((1 2), (1 2))", MultiPoint(Dim.XY, ((1, 2), (1, 2)))),
        (
            "geometrycollection(point(1 2), point(1 2))",
            GeometryCollection(Dim.XY, (Point(Dim.XY, (1, 2)), Point(Dim.XY, (1, 2)))),
        ),
        ("polygon((1 2), (1 2))", Polygon(Dim.XY, (((1, 2),), ((1, 2),)))),
        (
            "multipolygon(((1 2)), ((1 2)))",
            MultiPolygon(Dim.XY, ((((1, 2),),), (((1, 2),),))),
        ),
        (
            "geometrycollection(geometrycollection(point(1 2)))",
            GeometryCollection(
                Dim.XY, (GeometryCollection(Dim.XY, (Point(Dim.XY, (1, 2)),)),)
            ),
        ),
    ],
    ids=[
        "triangle",
        "polyhedralsurface",
        "tin",
        "surfaces-in-collection",
        "point",
        "point-zm-with-exponents",
        "linestring",
        "polygon",
        "multipoint",
        "multilinestring",
        "multipolygon",
        "geometrycollection",
        "empty-geometrycollection",
        "untagged-geometrycollection",
        "negative-ordinate-with-16-digits",
        "one-vertex",
        "repeated-vertex",
        "closed-ring",
        "repeated-point",
        "repeated-member",
        "repeated-ring",
        "repeated-surface",
        "collection-of-one-collection",
    ],
)
def test_reads_the_whole_geometry(wkt: str, expected: Geometry) -> None:
    """The geometry has the text's type, dimension, and every part in order.

    Checking only the type would miss a lost part, e.g., a polygon without its hole, a
    minus sign, or a position that repeats an earlier one.
    """
    assert parse(wkt) == expected


@pytest.mark.parametrize(
    ("keyword", "geometry", "contents"),
    [
        ("POINT", Point, None),
        ("LINESTRING", LineString, ()),
        ("POLYGON", Polygon, ()),
        ("MULTIPOINT", MultiPoint, ()),
        ("MULTILINESTRING", MultiLineString, ()),
        ("MULTIPOLYGON", MultiPolygon, ()),
        ("GEOMETRYCOLLECTION", GeometryCollection, ()),
        ("TRIANGLE", Triangle, ()),
        ("POLYHEDRALSURFACE", PolyhedralSurface, ()),
        ("TIN", TIN, ()),
    ],
    ids=[
        "point",
        "linestring",
        "polygon",
        "multipoint",
        "multilinestring",
        "multipolygon",
        "geometrycollection",
        "triangle",
        "polyhedralsurface",
        "tin",
    ],
)
@pytest.mark.parametrize(
    ("tag", "dim"),
    [("", Dim.XY), (" Z", Dim.XYZ), (" M", Dim.XYM), (" ZM", Dim.XYZM)],
    ids=["untagged", "z", "m", "zm"],
)
def test_parses_empty_in_every_type_and_tag(
    keyword: str,
    geometry: Callable[[Dim, object], Geometry],
    contents: object,
    tag: str,
    dim: Dim,
) -> None:
    """Every type and tag has an empty form, which keeps its type and its dimension.

    An empty geometry does not contain a coordinate, so only the tag gives the
    dimension, and checking only that the text is read would miss a lost tag.
    """
    assert parse(f"{keyword}{tag} EMPTY") == geometry(dim, contents)


@pytest.mark.parametrize(
    ("wkt", "expected"),
    [
        ("POLYGON((0 0, 1 1), EMPTY)", Polygon(Dim.XY, (((0, 0), (1, 1)), ()))),
        ("POLYGON Z (EMPTY, (1 2 3))", Polygon(Dim.XYZ, ((), ((1, 2, 3),)))),
        (
            "MULTILINESTRING Z (empty, (0 0 1, 1 1 2), EMPTY)",
            MultiLineString(Dim.XYZ, ((), ((0, 0, 1), (1, 1, 2)), ())),
        ),
        ("MULTILINESTRING M (EMPTY, EMPTY)", MultiLineString(Dim.XYM, ((), ()))),
        ("MULTIPOLYGON(EMPTY)", MultiPolygon(Dim.XY, ((),))),
        ("MULTIPOLYGON Z ((EMPTY))", MultiPolygon(Dim.XYZ, (((),),))),
        (
            "MULTIPOLYGON ZM (EMPTY, (EMPTY), (EMPTY, (1 2 3 4)))",
            MultiPolygon(Dim.XYZM, ((), ((),), ((), ((1, 2, 3, 4),)))),
        ),
    ],
    ids=[
        "empty-interior-ring",
        "empty-exterior-ring",
        "empty-lines",
        "tagged-empty-lines",
        "empty-surface",
        "empty-ring-in-surface",
        "empty-surface-and-rings",
    ],
)
def test_keeps_empty_rings_lines_and_surfaces(wkt: str, expected: Geometry) -> None:
    """Empty members keep their places without deciding the dimension.

    A surface with one empty ring differs from an empty surface.
    """
    assert parse(wkt) == expected


def test_checks_dimensions_across_empty_lines() -> None:
    """Empty lines neither hide a mismatch nor count toward the coordinate index."""
    detail = "every coordinate must carry 3 ordinates for XYZ; coordinate 1 carries 2."

    assert parse("MULTILINESTRING Z (EMPTY, (0 0 1), EMPTY, (1 2))") == ModelFault(
        rule="uniform dimension", detail=detail
    )


@pytest.mark.parametrize(
    ("wkt", "expected"),
    [
        ("POINT(0 0)", Dim.XY),
        ("POINT Z (0 0 5)", Dim.XYZ),
        ("POINT M (0 0 9)", Dim.XYM),
        ("POINT ZM (0 0 5 9)", Dim.XYZM),
        ("POINT(0 0 5)", Dim.XYZ),
        ("POINT(0 0 5 9)", Dim.XYZM),
        ("pointz(0 0 5)", Dim.XYZ),
    ],
    ids=[
        "bare",
        "tagged-z",
        "tagged-m",
        "tagged-zm",
        "untagged-3",
        "untagged-4",
        "no-space-tag",
    ],
)
def test_reads_dimensionality_from_the_tag_then_the_count(
    wkt: str, expected: Dim
) -> None:
    """The tag decides the dimension, and the ordinate count does without a tag."""
    parsed = parse(wkt)

    assert isinstance(parsed, Point)
    assert parsed.dim is expected


@pytest.mark.parametrize(
    "wkt",
    ["MULTIPOINT((0 0), (1 1))", "MULTIPOINT(0 0, 1 1)"],
    ids=["parenthesized", "bare"],
)
def test_accepts_both_multipoint_forms(wkt: str) -> None:
    """Both forms give the same positions, so the form does not matter to a caller."""
    parsed = parse(wkt)

    assert isinstance(parsed, MultiPoint)
    assert parsed.coordinates == ((0.0, 0.0), (1.0, 1.0))


def test_empty_multipoint_members() -> None:
    """Keep empty members in place and infer the dimension from a nonempty point.

    An empty point has no ordinates, but it still counts as a member.
    """
    assert parse("MULTIPOINT(EMPTY)") == MultiPoint(Dim.XY, (None,))
    assert parse("MULTIPOINT M (EMPTY, EMPTY)") == MultiPoint(Dim.XYM, (None, None))
    assert parse("MULTIPOINT(EMPTY, (1 2 3), EMPTY)") == MultiPoint(
        Dim.XYZ, (None, (1, 2, 3), None)
    )


def _wkt(geometry: Geometry) -> str:
    """Write a geometry as Well-Known Text, with the tag that its `dim` calls for.

    Examples
    --------
    >>> _wkt(MultiPolygon(Dim.XYM, (((), ((1.0, 2.0, 3.0),)), ())))
    'MULTIPOLYGON M ((EMPTY, (1.0 2.0 3.0)), EMPTY)'
    """

    def text(items: Iterable[str]) -> str:
        joined = ", ".join(items)
        return f"({joined})" if joined else "EMPTY"

    def numbers(coordinate: Coordinate) -> str:
        return " ".join(map(repr, coordinate))

    def point(coordinate: Coordinate | None) -> str:
        return text(() if coordinate is None else (numbers(coordinate),))

    def line(coordinates: tuple[Coordinate, ...]) -> str:
        return text(map(numbers, coordinates))

    def polygon(rings: tuple[tuple[Coordinate, ...], ...]) -> str:
        return text(map(line, rings))

    match geometry:
        case Point(coordinate=coordinate):
            body = point(coordinate)
        case LineString(coordinates=coordinates):
            body = line(coordinates)
        case Polygon(rings=rings) | Triangle(rings=rings):
            body = polygon(rings)
        case MultiPoint(coordinates=points):
            body = text(map(point, points))
        case MultiLineString(lines=lines):
            body = text(map(line, lines))
        case (
            MultiPolygon(surfaces=surfaces)
            | PolyhedralSurface(surfaces=surfaces)
            | TIN(surfaces=surfaces)
        ):
            body = text(map(polygon, surfaces))
        case GeometryCollection(geometries=geometries):
            body = text(map(_wkt, geometries))
        case _:
            assert_never(geometry)

    tag = f" {geometry.dim.value}" if geometry.dim.value else ""

    return f"{type(geometry).__name__.upper()}{tag} {body}"


@pytest.mark.parametrize("dim", Dim)
@given(data=st.data())
def test_round_trip(dim: Dim, data: st.DataObject) -> None:
    """Reading a geometry's text gives the same geometry, whatever is empty in it.

    A parser that drops, moves, or merges an empty member would return a different
    geometry without a fault.
    """

    def tuples(items: st.SearchStrategy[_T]) -> st.SearchStrategy[tuple[_T, ...]]:
        return st.lists(items, max_size=4).map(tuple)

    # Any finite float, so that an ordinate that loses precision also fails the test.
    ordinate = st.floats(allow_nan=False, allow_infinity=False)
    coordinate = st.tuples(*[ordinate] * ORDINATES[dim])
    line = tuples(coordinate)
    polygon = tuples(line)
    bodies: dict[type[Geometry], st.SearchStrategy[object]] = {
        Point: st.none() | coordinate,
        LineString: line,
        Polygon: polygon,
        MultiPoint: tuples(st.none() | coordinate),
        MultiLineString: tuples(line),
        MultiPolygon: tuples(polygon),
        Triangle: polygon,
        PolyhedralSurface: tuples(polygon),
        TIN: tuples(polygon),
    }
    # Without this, a type missing from `bodies` would go untested unnoticed.
    assert {*bodies, GeometryCollection} == {*get_args(Geometry)}
    leaves: list[st.SearchStrategy[Geometry]] = [
        st.builds(kind, st.just(dim), body) for kind, body in bodies.items()
    ]
    geometry = data.draw(
        st.recursive(
            st.one_of(leaves),
            lambda members: st.builds(
                GeometryCollection, st.just(dim), tuples(members)
            ),
            max_leaves=5,
        )
    )

    parsed = parse(_wkt(geometry))

    assert parsed == geometry
    # `==` treats -0.0 and 0.0 as equal, but their `repr()` differs.
    assert repr(parsed) == repr(geometry)


@pytest.mark.parametrize(
    ("wkt", "expected"),
    [
        ("MULTIPOINT((0 0), 1 1)", SyntaxFault(19, "1", "unexpected '1' here.")),
        ("MULTIPOINT(0 0, (1 1))", SyntaxFault(17, "(", "unexpected '(' here.")),
    ],
    ids=["paren-then-bare", "bare-then-paren"],
)
def test_rejects_a_multipoint_that_mixes_forms(wkt: str, expected: SyntaxFault) -> None:
    """A list uses one form throughout, so a mixture is refused rather than guessed.

    The fault points at the first position whose form differs from the one before it.
    """
    assert parse(wkt) == expected


@pytest.mark.parametrize(
    ("wkt", "detail"),
    [
        (
            "MULTIPOINT(0 0, 1 1 1)",
            "every coordinate must carry 2 ordinates for XY; coordinate 1 carries 3.",
        ),
        (
            "MULTIPOINT(EMPTY, (0 0), EMPTY, (1 1 1))",
            "every coordinate must carry 2 ordinates for XY; coordinate 1 carries 3.",
        ),
        (
            "LINESTRING M (0 0 100, 1 1)",
            "every coordinate must carry 3 ordinates for XYM; coordinate 1 carries 2.",
        ),
        (
            "POLYGON((0 0, 1 0, 1 1 1, 0 0))",
            "every coordinate must carry 2 ordinates for XY; coordinate 2 carries 3.",
        ),
        (
            "GEOMETRYCOLLECTION(POINT(0 0), POINT Z (1 1 1))",
            "every member must share the collection's XY; member 1 is XYZ.",
        ),
        (
            "POLYGON((0 0, 1 1), (0 0, 1 1 1))",
            "every coordinate must carry 2 ordinates for XY; coordinate 3 carries 3.",
        ),
        (
            "MULTILINESTRING((0 0, 1 1), (0 0, 1 1 1))",
            "every coordinate must carry 2 ordinates for XY; coordinate 3 carries 3.",
        ),
        (
            "MULTIPOLYGON(((0 0, 1 1), (0 0, 1 1 1)))",
            "every coordinate must carry 2 ordinates for XY; coordinate 3 carries 3.",
        ),
        (
            "GEOMETRYCOLLECTION(LINESTRING(0 0, 1 1 1))",
            "every coordinate must carry 2 ordinates for XY; coordinate 1 carries 3.",
        ),
        (
            "TRIANGLE((1 2, 3 4 5))",
            "every coordinate must carry 2 ordinates for XY; coordinate 1 carries 3.",
        ),
        (
            "POLYHEDRALSURFACE(((1 2 3)), ((4 5)))",
            "every coordinate must carry 3 ordinates for XYZ; coordinate 1 carries 2.",
        ),
        (
            "TIN M (EMPTY, ((1 2 3), (4 5)))",
            "every coordinate must carry 3 ordinates for XYM; coordinate 1 carries 2.",
        ),
        (
            "GEOMETRYCOLLECTION Z (POINT M (1 2 3))",
            "every member must share the collection's XYZ; member 0 is XYM.",
        ),
        (
            "GEOMETRYCOLLECTION(GEOMETRYCOLLECTION(LINESTRING(0 0, 1 1 1)))",
            "every coordinate must carry 2 ordinates for XY; coordinate 1 carries 3.",
        ),
    ],
    ids=[
        "multipoint",
        "multipoint-with-empty-members",
        "tagged-linestring",
        "polygon-ring",
        "collection-member",
        "polygon-last-ring",
        "multilinestring-last-line",
        "multipolygon-last-ring",
        "inside-collection-member",
        "triangle",
        "polyhedralsurface-last-patch",
        "tin-last-ring",
        "same-count-different-tags",
        "inside-nested-collection",
    ],
)
def test_requires_one_dimensionality_throughout(wkt: str, detail: str) -> None:
    """A geometry with mixed dimensions gets a fault, not coordinates of two lengths.

    Checking only part of the fault would miss one that blames the wrong coordinate.
    """
    assert parse(wkt) == ModelFault("uniform dimension", detail)


@pytest.mark.parametrize(
    ("token", "fragment"),
    [
        ("nan", "finite"),
        ("-Infinity", "finite"),
        ("1_000", "digit separators"),
        ("1__000", "digit separators"),
        ("_1000", "digit separators"),
        ("1000_", "digit separators"),
        ("٢", "only ASCII characters"),
        ("\N{MINUS SIGN}1", "only ASCII characters"),
        ("abc", "must be a number"),
        ("abc1_2", "must be a number"),
        ("_", "must be a number"),
        (".", "must be a number"),
        ("1e", "must be a number"),
        ("1;2", "must be a number"),
    ],
    ids=[
        "nan",
        "infinity",
        "separator",
        "double-separator",
        "leading-separator",
        "trailing-separator",
        "non-ascii-digit",
        "non-ascii-sign",
        "letters",
        "letters-with-separator",
        "only-separator",
        "no-digits",
        "no-exponent-digits",
        "semicolon",
    ],
)
def test_explains_what_is_wrong_with_an_ordinate(token: str, fragment: str) -> None:
    """A fault quotes the whole ordinate and gives the most specific explanation."""
    parsed = parse(f"POINT({token} 0)")

    assert isinstance(parsed, SyntaxFault)
    assert parsed.token == token
    assert fragment in parsed.detail


def test_an_overflowing_literal_becomes_infinity() -> None:
    """The text is well formed, so the parser leaves judging its value to the caller."""
    parsed = parse("POINT(1e400 0)")

    assert isinstance(parsed, Point)
    assert parsed.coordinate == (float("inf"), 0.0)


@pytest.mark.parametrize(
    ("wkt", "column"),
    [
        ("POINT(0", 8),
        ("POINT(123456", 13),
        ("POINT(0 0)junk", 11),
        ("CIRCLE(0 0)", 1),
        ("TRIANGLE(0 0)", 10),
        ("POLYHEDRALSURFACE((1 2))", 20),
        ("TIN((0 1))", 6),
    ],
    ids=[
        "unfinished",
        "unfinished-long-token",
        "trailing",
        "unknown-keyword",
        "triangle-missing-ring",
        "polyhedralsurface-missing-ring",
        "tin-missing-ring",
    ],
)
def test_locates_a_syntax_fault(wkt: str, column: int) -> None:
    """The column points at the fault, so whoever wrote the text can find it."""
    parsed = parse(wkt)

    assert isinstance(parsed, SyntaxFault)
    assert parsed.column == column


def test_does_not_mistake_text_for_the_end_of_the_text() -> None:
    """A fault quotes `$END`, lark's name for the end, when the text contains it."""
    parsed = parse("POINT(0 0) $END")

    assert isinstance(parsed, SyntaxFault)
    assert (parsed.column, parsed.token) == (12, "$END")


@pytest.mark.skipif(
    lark.__version__ in {"1.1.3", "1.1.4", "1.1.5"},
    reason="lark before 1.1.6 does not have the strict mode",
)
def test_no_two_grammar_rules_compete_for_the_same_text() -> None:
    """Strict mode refuses two rules that match the same text.

    Without it, lark picks one of the rules without saying so, and a text could be read
    in a way that nobody chose.
    """
    lark.Lark(
        _GRAMMAR,
        start="geometry",
        parser="lalr",
        strict=True,
        g_regex_flags=re.ASCII,
    )


def test_every_character_is_skipped_or_part_of_a_token() -> None:
    """The grammar does not leave out any character, so `parse` can quote each one.

    A character that no token can contain would make `parse` raise, although it promises
    a fault.
    """
    text = "".join(map(chr, range(sys.maxunicode + 1)))
    tokens = "".join(
        _parser_for(decimal).lex(text)  # pyright: ignore[reportUnknownMemberType]
    )

    # A failure would print more than a million characters, so compare what differs.
    assert set(text) - set(tokens) == set(" \t\f\r\n")


def test_nests_collections() -> None:
    """A collection keeps its members' own structure rather than flattening it."""
    inner = GeometryCollection(Dim.XY, (Point(Dim.XY, (1, 1)),))
    outer = GeometryCollection(Dim.XY, (Point(Dim.XY, (0, 0)), inner))

    parsed = parse("GEOMETRYCOLLECTION(POINT(0 0), GEOMETRYCOLLECTION(POINT(1 1)))")

    assert parsed == outer


@pytest.mark.parametrize(
    ("start", "repeated", "end"),
    [("MULTIPOINT(", "0 0 , ", "X)"), ("POINT(", "1111", "x 0)")],
    ids=["many-ordinates", "one-long-ordinate"],
)
def test_rejects_a_long_malformed_value_in_linear_time(
    start: str, repeated: str, end: str
) -> None:
    """Refusing text takes time linear in its length, however malformed it is.

    The text may come from an untrusted source, so a refusal that took quadratic time
    would let one long text tie up the process.
    """
    # The first parse also builds the parser, which would make the short text look slow.
    parse("POINT(0 0)")
    elapsed: list[float] = []

    for count in (500, 5000):
        wkt = start + repeated * count + end
        # A busy machine can pause this process while it runs others. process_time
        # counts only the CPU time that this process uses. perf_counter would also count
        # the pause, so a pause during either parse would change the ratio, although the
        # parser would do no more work.
        began = time.process_time()
        parse(wkt)
        elapsed.append(time.process_time() - began)

    # The second text is 10 times as long, so it takes about 10 times as long to refuse
    # in linear time, and about 100 times in quadratic time. 40 is between the two, with
    # room for timing noise.
    assert elapsed[1] < elapsed[0] * 40, "rejection is not scaling linearly"
    assert elapsed[1] < 2.0


def test_refuses_a_comma_as_a_decimal_point() -> None:
    """The parser refuses a comma as a decimal point, which the standard's BNF accepts.

    A comma also separates two positions, and nothing tells the two uses apart, as
    `docs/conformance.md` explains.
    """
    expected = SyntaxFault(8, ",", "unexpected ',' here.")

    assert parse("POINT(1,5 2,5)") == expected


def test_empty_point_before_or_after_a_location() -> None:
    """Read EMPTY as a whole point, not an ordinate or a reason to drop the point."""
    assert parse("MULTIPOINT(EMPTY, (1 1))") == MultiPoint(Dim.XY, (None, (1, 1)))
    assert parse("MULTIPOINT((1 1), EMPTY)") == MultiPoint(Dim.XY, ((1, 1), None))


@pytest.mark.parametrize(
    ("wkt", "expected"),
    [
        ("POINT 1 2", SyntaxFault(7, "1", "unexpected '1' here.")),
        ("LINESTRING 0 0, 1 1)", SyntaxFault(12, "0", "unexpected '0' here.")),
        ("POLYGON (0 0, 1 1))", SyntaxFault(10, "0", "unexpected '0' here.")),
        ("MULTILINESTRING (0 0, 1 1))", SyntaxFault(18, "0", "unexpected '0' here.")),
        (
            "GEOMETRYCOLLECTION POINT(0 0))",
            SyntaxFault(20, "POINT", "unexpected 'POINT' here."),
        ),
        ("POINT MZ (1 2 3 4)", SyntaxFault(8, "Z", "unexpected 'Z' here.")),
        ("POINT Z M (1 2 3 4)", SyntaxFault(9, "M", "unexpected 'M' here.")),
        ("LINESTRING(0 0,, 1 1)", SyntaxFault(16, ",", "unexpected ',' here.")),
        ("POLYGON((0 0, 1 1),)", SyntaxFault(20, ")", "unexpected ')' here.")),
        ("MULTIPOLYGON((0 0, 1 1))", SyntaxFault(15, "0", "unexpected '0' here.")),
        (
            "GEOMETRYCOLLECTION(EMPTY)",
            SyntaxFault(20, "EMPTY", "unexpected 'EMPTY' here."),
        ),
        (
            "SRID=4326;POINT(1 2)",
            SyntaxFault(1, "SRID=4326;POINT", "unexpected 'SRID=4326;POINT' here."),
        ),
    ],
    ids=[
        "no-parentheses",
        "linestring-not-opened",
        "polygon-not-opened",
        "multilinestring-not-opened",
        "geometrycollection-not-opened",
        "reversed-tag",
        "split-tag",
        "doubled-comma",
        "trailing-comma",
        "missing-parentheses",
        "empty-without-a-keyword",
        "srid-prefix",
    ],
)
def test_refuses_text_that_is_almost_wkt(wkt: str, expected: SyntaxFault) -> None:
    """Text that is one edit away from Well-Known Text gets a fault about that edit.

    Each text breaks one rule of the grammar, so a change that loosens that rule fails
    here rather than letting the parser guess what the text means. Checking only that
    there is a fault would miss one that points at the wrong place.
    """
    assert parse(wkt) == expected


@pytest.mark.parametrize(
    ("wkt", "expected"),
    [
        (
            "POINT(1\u00a02)",
            SyntaxFault(
                7,
                "1\u00a02",
                "unexpected whitespace in '1\\xa02'.",
            ),
        ),
        ("POINT\u00a0(1 2)", SyntaxFault(6, "\u00a0", "unexpected '\\xa0' here.")),
        (
            "MULTIPOINT(\u00a0(1 2))",
            SyntaxFault(12, "\u00a0", "unexpected whitespace in '\\xa0'."),
        ),
    ],
    ids=[
        "no-break-space",
        "no-break-space-after-a-keyword",
        "no-break-space-before-a-parenthesis",
    ],
)
def test_quotes_whitespace_that_it_does_not_skip(
    wkt: str, expected: SyntaxFault
) -> None:
    """The fault quotes the character, which is hard to see where the text is shown."""
    assert parse(wkt) == expected


@pytest.mark.parametrize(
    ("wkt", "expected"),
    [
        (
            "POINT(1_0 2",
            SyntaxFault(
                7, "1_0", "an ordinate must not use digit separators; got '1_0'."
            ),
        ),
        (
            "MULTIPOINT(x(1 2))",
            SyntaxFault(12, "x", "an ordinate must be a number; got 'x'."),
        ),
    ],
    ids=[
        "digit-separator-then-the-end",
        "letter-then-a-parenthesis",
    ],
)
def test_reports_a_bad_ordinate_before_a_later_mistake(
    wkt: str, expected: SyntaxFault
) -> None:
    """A bad ordinate gets the fault, even when a later mistake follows it.

    Otherwise, whoever wrote the text would learn about the bad ordinate only after
    fixing what follows it.
    """
    assert parse(wkt) == expected


def test_skips_or_refuses_every_whitespace_character() -> None:
    """No whitespace reaches the ordinate parser, and none makes `parse` raise.

    Python's `float` strips most whitespace, so a caller's parser that uses it would
    read an ordinate that contains some. The grammar lists the whitespace that it skips
    twice, in `WS` and in `ORDINATE`, and a character that only `ORDINATE` lists would
    make `parse` raise.
    """
    whitespace = [c for c in map(chr, range(sys.maxunicode + 1)) if c.isspace()]
    parsed = {c: parse(f"POINT({c}1 2)", parse_ordinate=float) for c in whitespace}

    assert parsed == {
        c: (
            Point(Dim.XY, (1, 2))
            if c in " \t\f\r\n"
            else SyntaxFault(
                7,
                f"{c}1",
                f"unexpected whitespace in {c + '1'!r}.",
            )
        )
        for c in whitespace
    }


@pytest.mark.parametrize(
    ("wkt", "ordinates"),
    [("POINT(123)", 1), ("POINT(1234)", 1), ("POINT(1 2 3 4 5)", 5)],
    ids=["three-digits", "four-digits", "five-ordinates"],
)
def test_a_digit_run_is_one_token_not_two_ordinates(wkt: str, ordinates: int) -> None:
    """A run of digits is one ordinate, so `POINT(123)` is refused rather than guessed.

    The standard does not say how to split text into tokens. Read literally, it lets a
    run of digits split anywhere, so `POINT(123)` could mean `(1, 23)` or `(12, 3)`.
    """
    parsed = parse(wkt)

    assert isinstance(parsed, ModelFault)
    assert f"carries {ordinates}" in parsed.detail


@pytest.mark.parametrize(
    ("wkt", "expected"),
    [
        ("POINT(10 10)", Point(Dim.XY, (10, 10))),
        (
            "LineString ( 10 10, 20 20, 30 40)",
            LineString(Dim.XY, ((10, 10), (20, 20), (30, 40))),
        ),
        (
            "MULTIPOINT((10 10), (20 20))",
            MultiPoint(Dim.XY, ((10, 10), (20, 20))),
        ),
    ],
    ids=["point", "linestring", "multipoint"],
)
def test_parses_the_standards_own_examples(wkt: str, expected: Geometry) -> None:
    """The parser reads examples from Table 6 of the standard.

    Read literally, the standard's productions do not allow whitespace in a geometry,
    so they refuse these examples.
    """
    assert parse(wkt) == expected


def test_only_a_delimiter_separates_two_ordinates() -> None:
    """A sign does not separate two ordinates, so `1-2` is one bad ordinate, not two.

    Otherwise, whether two ordinates need whitespace between them would depend on
    whether the second one starts with a sign.
    """
    expected = SyntaxFault(7, "1-2", "an ordinate must be a number; got '1-2'.")

    assert parse("POINT(1-2)") == expected


@pytest.mark.parametrize(
    ("wkt", "expected"),
    [
        (
            "LINEARRING(0 0, 1 0, 1 1, 0 0)",
            SyntaxFault(1, "LINEARRING", "unexpected 'LINEARRING' here."),
        ),
        (
            "POINT(1d 2)",
            SyntaxFault(7, "1d", "an ordinate must be a number; got '1d'."),
        ),
        (
            "POINT(0x1p3 0)",
            SyntaxFault(7, "0x1p3", "an ordinate must be a number; got '0x1p3'."),
        ),
    ],
    ids=["linearring", "java-float-suffix", "java-hex-float"],
)
def test_refuses_text_that_jts_reads(wkt: str, expected: SyntaxFault) -> None:
    """Text that JTS reads but the standard does not define is refused.

    JTS reads numbers as Java does, with type suffixes and hexadecimal, and it documents
    `LINEARRING` as a non-standard tag.
    """
    assert parse(wkt) == expected


@pytest.mark.parametrize(
    ("token", "value"),
    [("NaN", math.nan), ("-Inf", -math.inf), ("+inf", math.inf)],
    ids=["nan", "negative-infinity", "positive-infinity"],
)
def test_the_non_finite_extension_is_opt_in_not_default(
    token: str, value: float
) -> None:
    """`"NaN"` and `"Inf"`, in any case, are read only when the caller asks for them."""
    wkt = f"POINT({token} 0)"
    refused = SyntaxFault(
        7, token, f"an ordinate must be a finite number; got {token!r}."
    )
    accepted = parse(wkt, parse_ordinate=decimal_or_non_finite)

    assert parse(wkt) == refused
    assert isinstance(accepted, Point)
    # A NaN does not equal itself, so a plain comparison would fail for that case.
    assert accepted.coordinate == pytest.approx((value, 0.0), nan_ok=True)


@pytest.mark.parametrize("token", ["infin", "null"])
def test_the_non_finite_extension_accepts_no_other_word(token: str) -> None:
    """Another word gets a fault, even one that starts like `"infinity"`.

    Python's `float` raises for such a word, so accepting it would make `parse` raise.
    """
    parsed = parse(f"POINT({token} 0)", parse_ordinate=decimal_or_non_finite)

    assert isinstance(parsed, SyntaxFault)
    assert parsed.token == token


@pytest.mark.parametrize(
    ("wkt", "expected"),
    [
        (
            "PO\u0131NT(0 0)",
            SyntaxFault(1, "PO\u0131NT", "unexpected 'PO\u0131NT' here."),
        ),
        (
            "LINE\u017fTRING(0 0)",
            SyntaxFault(1, "LINE\u017fTRING", "unexpected 'LINE\u017fTRING' here."),
        ),
        (
            "POINT(\u0131nf 0)",
            SyntaxFault(
                7,
                "\u0131nf",
                "an ordinate must use only ASCII characters; got '\u0131nf'.",
            ),
        ),
    ],
    ids=[
        "keyword-dotless-i",
        "keyword-long-s",
        "inf-dotless-i",
    ],
)
def test_ignores_case_only_for_ascii_letters(wkt: str, expected: SyntaxFault) -> None:
    """A letter outside ASCII never matches an ASCII letter of a word.

    By Unicode's rules for ignoring case, these letters match `I` and `S`, but the
    standard's keywords have only ASCII letters, and Python's `float` raises for them.
    """
    assert parse(wkt, parse_ordinate=decimal_or_non_finite) == expected


def test_reads_each_ordinate_with_the_callers_parser() -> None:
    """A caller's own ordinate parser decides each value, and why one is refused.

    Without it, a caller whose text writes numbers another way, e.g., in hexadecimal,
    would have to rewrite the text before parsing it.
    """

    def hexadecimal(token: str) -> float | BadOrdinate:
        try:
            return float.fromhex(token)
        except ValueError:
            return BadOrdinate(f"not hexadecimal: {token}")

    read = parse("POINT(0x10 0x1p3)", parse_ordinate=hexadecimal)
    refused = parse("POINT(0x10 xyz)", parse_ordinate=hexadecimal)

    assert read == Point(Dim.XY, (16, 8))
    assert refused == SyntaxFault(12, "xyz", "not hexadecimal: xyz")


@pytest.mark.parametrize("wkt", ["", " \n\t"], ids=["empty", "whitespace"])
def test_reports_text_without_a_geometry(wkt: str) -> None:
    """Text without a geometry gets a fault, so an empty file does not raise."""
    parsed = parse(wkt)

    assert isinstance(parsed, SyntaxFault)
    assert (parsed.column, parsed.token) == (1, None)


def test_ignores_newlines_and_tabs_between_tokens() -> None:
    """Whitespace between tokens is not significant, so text from a file parses.

    A file from Windows ends each line with a carriage return and a newline.
    """
    parsed = parse(" \r\n\tPOINT\f(1\r\n2)\n")

    assert parsed == Point(dim=Dim.XY, coordinate=(1.0, 2.0))


def test_quotes_a_byte_order_mark() -> None:
    """The fault quotes the mark, which is invisible where the text is displayed."""
    parsed = parse("\ufeffPOINT(1 2)")

    assert isinstance(parsed, SyntaxFault)
    assert (parsed.column, parsed.token) == (1, "\ufeffPOINT")


def test_overlapping_parses_do_not_mix() -> None:
    """Threads share a parser, so a parse in the middle of another changes neither."""
    template = (
        "GEOMETRYCOLLECTION {0} (POINT {0} ({1}), LINESTRING {0} ({1}, {1}),"
        " POLYGON {0} (({1}, {1})), MULTIPOINT {0} (({1}), ({1})),"
        " MULTILINESTRING {0} (({1}, {1})), MULTIPOLYGON {0} ((({1}, {1}))))"
    )
    outer, inner = template.format("Z", "1 2 3"), template.format("M", "4 5 6")
    expected_outer, expected_inner = parse(outer), parse(inner)
    inners: set[object] = set()

    # Without these, the test would also pass when both texts are refused, because
    # equal faults compare equal, and no geometry would have been built.
    assert isinstance(expected_outer, GeometryCollection)
    assert isinstance(expected_inner, GeometryCollection)

    # Python calls this at each function call and return during the outer parse, so
    # the overlaps do not depend on when threads switch.
    def interrupt(*_: object) -> None:
        inners.add(parse(inner))

    previous = sys.getprofile()
    sys.setprofile(interrupt)

    try:
        parsed = parse(outer)
    finally:
        sys.setprofile(previous)

    assert parsed == expected_outer
    assert inners == {expected_inner}
