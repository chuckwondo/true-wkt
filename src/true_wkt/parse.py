"""Reads Well-Known Text into a geometry, or into the reason that it is not one.

The grammar in `wkt.lark` describes the text's structure, and this module checks the
rules that the grammar does not. The grammar passes on each ordinate whole, so that a
fault can quote all of a bad one, rather than only its first wrong character. This
module refuses an ordinate that contains whitespace, and a function that the caller
chooses parses every other one. Every coordinate of a geometry must also contain the
same ordinates, those of the geometry's tag (OGC 06-103r4 Section 7.2.1). That rule
relates one coordinate to the next, which a context-free grammar can do only with a
separate set of rules for each tag.

The time that a parse takes grows linearly with the length of the text, because the
grammar is LALR(1), and the ordinate parsers parse each ordinate once. So text from an
untrusted source can make a parse slow only by being long.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar, assert_never, cast

from lark import (
    Lark,
    Token,
    Transformer,
    UnexpectedToken,
    v_args,  # pyright: ignore[reportUnknownVariableType]
)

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
    Parsed,
    Point,
    Polygon,
    PolyhedralSurface,
    SyntaxFault,
    Triangle,
)
from true_wkt.ordinates import BadOrdinate, decimal

if TYPE_CHECKING:
    from true_wkt.ordinates import OrdinateParser

_GRAMMAR = (Path(__file__).parent / "wkt.lark").read_text()
_WHITESPACE = re.compile(r"\s")
_T = TypeVar("_T")


def parse(text: str, *, parse_ordinate: OrdinateParser = decimal) -> Parsed:
    """Read Well-Known Text.

    Text that cannot be read gives a fault, never an exception.

    Parameters
    ----------
    text
        The text to read.
    parse_ordinate
        The function that parses each ordinate. The default accepts only what the
        standard's grammar does.

    Returns
    -------
    parsed :
        The geometry, a `SyntaxFault` for text that is not Well-Known Text, or a
        `ModelFault` for text that the grammar accepts, but whose dimensions do not
        agree.

    See Also
    --------
    true_wkt.ordinates.decimal :
        The default, which accepts only what the standard's grammar does.
    true_wkt.ordinates.decimal_or_non_finite :
        Also accepts strings representing non-finite values.

    Examples
    --------
    >>> parse("POINT(1 2)")
    Point(dim=<Dim.XY: ''>, coordinate=(1.0, 2.0))

    A tag says what a third ordinate means, so a measure is not mistaken for a height:

    >>> parse("LINESTRING M (0 0 100, 1 1 200)")
    LineString(dim=<Dim.XYM: 'M'>, coordinates=((0.0, 0.0, 100.0), (1.0, 1.0, 200.0)))

    Text that is not Well-Known Text gives a fault with its position:

    >>> parse("POINT(0")
    SyntaxFault(column=8, token=None,
        detail='the text ended early; a geometry is unfinished here.')

    A fault quotes a bad ordinate whole:

    >>> parse("POINT(1_000 0)")
    SyntaxFault(column=7, token='1_000',
        detail="an ordinate must not use digit separators; got '1_000'.")
    """
    try:
        # lark annotates its parse() as returning a Tree, which is true only without a
        # transformer. _parser_for always gives it one, so it returns what _Build
        # returns, a Geometry.
        geometry = cast(
            "Geometry",
            _parser_for(parse_ordinate).parse(text),  # pyright: ignore[reportUnknownMemberType]
        )
    except _OrdinateError as error:
        return error.fault
    # lark also has UnexpectedCharacters, for a character that no token can contain, but
    # every character is either in a token of the grammar or skipped.
    except UnexpectedToken as fault:
        return _syntax_fault(fault)

    return _check_dimension(geometry) or geometry


def _syntax_fault(fault: UnexpectedToken) -> SyntaxFault:
    """Describe a parse failure in terms of the text, not the parser.

    Parameters
    ----------
    fault
        What lark raised.

    Returns
    -------
    fault :
        The same failure, with its position and an explanation for whoever wrote the
        text.
    """
    token = cast("Token", fault.token)

    # The type, because the text itself can contain "$END".
    if token.type == "$END":
        return SyntaxFault(
            # lark gives the end of the text the last token's position, or no
            # end_column when the text has no tokens.
            column=token.end_column or 1,
            token=None,
            detail="the text ended early; a geometry is unfinished here.",
        )

    return SyntaxFault(
        column=fault.column, token=str(token), detail=f"unexpected {str(token)!r} here."
    )


class _OrdinateError(Exception):
    """Stop the parse at a bad ordinate, with the fault for `parse` to return.

    lark calls `_Build` during the parse, so raising an exception is the only way for
    `_Build` to stop it. `parse` catches this one and returns its `fault`.

    Attributes
    ----------
    fault
        What is wrong with the ordinate, and where.
    """

    def __init__(self, fault: SyntaxFault) -> None:
        super().__init__(fault.detail)
        self.fault = fault


@v_args(inline=True)
@dataclass(frozen=True)
class _Build(Transformer[Token, Geometry]):
    """Build geometries during the parse, without an intermediate tree.

    Every thread shares one instance for each ordinate parser, so state from one parse
    would leak into another. Freezing the class makes setting an attribute an error.
    """

    _parse_ordinate: OrdinateParser

    def empty(self) -> None:
        return None

    def zm(self) -> Dim:
        return Dim.XYZM

    def z(self) -> Dim:
        return Dim.XYZ

    def m(self) -> Dim:
        return Dim.XYM

    def coord(self, *ordinates: float) -> Coordinate:
        return ordinates

    # lark calls this as soon as the grammar accepts an ORDINATE token, before it reads
    # the next token, so a bad ordinate gets the fault even when the next token is also
    # wrong.
    def ORDINATE(self, token: Token) -> float:
        # A Token is a str, but its repr is `Token('ORDINATE', 'nan')`, which would show
        # in a fault that quotes it.
        text = str(token)

        # Python's `float` strips most whitespace, so a caller's parser that uses it
        # would read an ordinate that contains, e.g., a no-break space.
        value = (
            BadOrdinate(f"unexpected whitespace in {text!r}.")
            if _WHITESPACE.search(text)
            else self._parse_ordinate(text)
        )

        if isinstance(value, BadOrdinate):
            raise _OrdinateError(
                SyntaxFault(column=token.column or 0, token=text, detail=value.detail)
            )

        return value

    def coords(self, *coords: Coordinate) -> tuple[Coordinate, ...]:
        return coords

    def points(self, *points: Coordinate | None) -> tuple[Coordinate | None, ...]:
        return points

    def rings(
        self, *rings: tuple[Coordinate, ...]
    ) -> tuple[tuple[Coordinate, ...], ...]:
        return rings

    def surfaces(
        self, *items: tuple[tuple[Coordinate, ...], ...]
    ) -> tuple[tuple[tuple[Coordinate, ...], ...], ...]:
        return items

    def geometries(self, *items: Geometry) -> tuple[Geometry, ...]:
        return items

    def point(self, tag: Dim | None, body: Coordinate | None) -> Point:
        return Point(dim=_dimension(tag, body), coordinate=body)

    def linestring(
        self, tag: Dim | None, body: tuple[Coordinate, ...] | None
    ) -> LineString:
        return LineString(dim=_dimension(tag, _first(body)), coordinates=body or ())

    def multipoint(
        self, tag: Dim | None, body: tuple[Coordinate | None, ...] | None
    ) -> MultiPoint:
        points = body or ()
        sample = next((point for point in points if point is not None), None)
        return MultiPoint(dim=_dimension(tag, sample), coordinates=points)

    def polygon(
        self, tag: Dim | None, body: tuple[tuple[Coordinate, ...], ...] | None
    ) -> Polygon:
        return Polygon(dim=_dimension(tag, _first(_first(body))), rings=body or ())

    def triangle(
        self, tag: Dim | None, body: tuple[tuple[Coordinate, ...], ...] | None
    ) -> Triangle:
        return Triangle(dim=_dimension(tag, _first(_first(body))), rings=body or ())

    def multilinestring(
        self, tag: Dim | None, body: tuple[tuple[Coordinate, ...], ...] | None
    ) -> MultiLineString:
        return MultiLineString(
            dim=_dimension(tag, _first(_first(body))), lines=body or ()
        )

    def multipolygon(
        self,
        tag: Dim | None,
        body: tuple[tuple[tuple[Coordinate, ...], ...], ...] | None,
    ) -> MultiPolygon:
        sample = _first(_first(_first(body)))

        return MultiPolygon(dim=_dimension(tag, sample), surfaces=body or ())

    def polyhedralsurface(
        self,
        tag: Dim | None,
        body: tuple[tuple[tuple[Coordinate, ...], ...], ...] | None,
    ) -> PolyhedralSurface:
        sample = _first(_first(_first(body)))

        return PolyhedralSurface(dim=_dimension(tag, sample), surfaces=body or ())

    def tin(
        self,
        tag: Dim | None,
        body: tuple[tuple[tuple[Coordinate, ...], ...], ...] | None,
    ) -> TIN:
        sample = _first(_first(_first(body)))

        return TIN(dim=_dimension(tag, sample), surfaces=body or ())

    def geometrycollection(
        self, tag: Dim | None, body: tuple[Geometry, ...] | None
    ) -> GeometryCollection:
        members = body or ()
        dim = tag if tag is not None else (members[0].dim if members else Dim.XY)

        return GeometryCollection(dim=dim, geometries=members)


@lru_cache(maxsize=8)
def _parser_for(parse_ordinate: OrdinateParser) -> Lark:
    """Build the WKT parser that uses one ordinate parser, once.

    Building the parser's tables takes milliseconds, far longer than a short parse, so
    the cache keeps one for each ordinate parser. The cache needs a hashable ordinate
    parser, which `OrdinateParser` requires.

    Parameters
    ----------
    parse_ordinate
        The function that parses each ordinate.

    Returns
    -------
    parser :
        The parser, which builds geometries as it reads.
    """
    return Lark(
        _GRAMMAR,
        start="geometry",
        parser="lalr",
        transformer=_Build(parse_ordinate),
        # Without this, a keyword also matches letters outside ASCII, e.g., a dotless i
        # (U+0131) as the `I` of `POINT`.
        g_regex_flags=re.ASCII,
    )


def _first(items: tuple[_T, ...] | None) -> _T | None:
    """Return the first element, or `None` when there is none.

    Parameters
    ----------
    items
        A sequence, or `None`.

    Returns
    -------
    item :
        The first element, or `None` when `items` is empty or `None`.

    Examples
    --------
    >>> _first(((1.0, 2.0), (3.0, 4.0)))
    (1.0, 2.0)
    >>> print(_first(()))
    None
    >>> print(_first(None))
    None
    """
    return items[0] if items else None  # ty: ignore[truthiness-test-of-none-union]


def _dimension(tag: Dim | None, sample: Coordinate | None) -> Dim:
    """Decide which ordinates a geometry's coordinates contain.

    The text's tag decides when there is one. Without one, the number of ordinates
    decides. Section 7.2.4 always writes a measure with a tag, so a third ordinate
    without a tag is a vertical ordinate.

    Parameters
    ----------
    tag
        The `Z`, `M`, or `ZM` tag, or `None` when the text does not have one.
    sample
        One of the geometry's coordinates, or `None` when it does not have any.

    Returns
    -------
    dim :
        The tag, or the member of `Dim` that the sample's length implies, which is
        `Dim.XY` without a sample.

    Examples
    --------
    >>> _dimension(Dim.XYM, (0.0, 0.0, 100.0))
    <Dim.XYM: 'M'>
    >>> _dimension(None, (0.0, 0.0, 5.0))
    <Dim.XYZ: 'Z'>
    >>> _dimension(None, None)
    <Dim.XY: ''>
    """
    if tag is not None:
        return tag

    if sample is None:
        return Dim.XY

    return {3: Dim.XYZ, 4: Dim.XYZM}.get(len(sample), Dim.XY)


def _own_coordinates(geometry: Geometry) -> tuple[Coordinate, ...]:
    """Return the geometry's own coordinates, flattened, in order.

    Parameters
    ----------
    geometry
        The geometry to read.

    Returns
    -------
    coordinates :
        The coordinates in the text's order, or an empty tuple for a collection, because
        its coordinates belong to its members.
    """
    match geometry:
        case Point(coordinate=coordinate):
            return (coordinate,) if coordinate is not None else ()

        case LineString(coordinates=coordinates):
            return coordinates

        case MultiPoint(coordinates=points):
            return tuple(point for point in points if point is not None)

        case Polygon(rings=rings) | Triangle(rings=rings):
            return tuple(c for ring in rings for c in ring)

        case MultiLineString(lines=lines):
            return tuple(c for line in lines for c in line)

        case (
            MultiPolygon(surfaces=surfaces)
            | PolyhedralSurface(surfaces=surfaces)
            | TIN(surfaces=surfaces)
        ):
            return tuple(c for surface in surfaces for ring in surface for c in ring)

        case GeometryCollection():
            return ()

        case _:
            assert_never(geometry)


def _check_dimension(geometry: Geometry) -> ModelFault | None:
    """Check that every coordinate contains the ordinates that `dim` says.

    Section 7.2.1 does not allow a mixture: all of a geometry's coordinates contain the
    same ordinates, and so do those of a collection's members.

    Parameters
    ----------
    geometry
        The geometry to check, including the members of a collection.

    Returns
    -------
    fault :
        The first coordinate or member that breaks the rule, or `None` when none does.
    """
    expected = ORDINATES[geometry.dim]

    for index, coordinate in enumerate(_own_coordinates(geometry)):
        if len(coordinate) != expected:
            return ModelFault(
                rule="uniform dimension",
                detail=(
                    f"every coordinate must carry {expected} ordinates for "
                    f"{geometry.dim.name}; coordinate {index} carries "
                    f"{len(coordinate)}."
                ),
            )

    if isinstance(geometry, GeometryCollection):
        for index, member in enumerate(geometry.geometries):
            if member.dim is not geometry.dim:
                return ModelFault(
                    rule="uniform dimension",
                    detail=(
                        f"every member must share the collection's "
                        f"{geometry.dim.name}; member {index} is "
                        f"{member.dim.name}."
                    ),
                )

            if (fault := _check_dimension(member)) is not None:
                return fault

    return None
