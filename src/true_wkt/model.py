"""The geometries that a parse of Well-Known Text produces, and the ways it fails.

These types contain what the text says and nothing more, except that each ordinate is a
64-bit float, which may round the number in the text. Ordinates are in whatever
coordinate reference system the caller knows that the text uses, because Well-Known Text
for geometry does not identify one. Rules that belong to an application rather than to
the format (e.g., which geometries it serves, whether a coordinate may be infinite, or
whether positions may repeat) are left out on purpose, and a caller applies them to the
geometry it gets back.

A parse returns either a geometry or a description of why the text is not one, never an
exception, so every input maps to a value, and the caller handles a refusal by type.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import TYPE_CHECKING, TypeAlias

if TYPE_CHECKING:
    from collections.abc import Mapping

Coordinate: TypeAlias = tuple[float, ...]
"""The ordinates of one position, in the order that the text gives them."""


class Dim(Enum):
    """Which ordinates each coordinate of a geometry contains.

    Well-Known Text gives this as an optional tag after the geometry's keyword (OGC
    06-103r4 Sections 7.2.3 to 7.2.5). Without a tag, the number of ordinates in the
    geometry's coordinates decides: two are horizontal, a third is vertical, and a
    fourth is a measure.

    `XYZ` and `XYM` are separate members because both have three ordinates, but the
    third means different things: a vertical ordinate under `Z`, and a measure (a
    value that the application defines, often time) under `M`.

    Each member's value is its tag, which is empty for `XY`.

    Examples
    --------
    >>> [dim.value for dim in Dim]
    ['', 'Z', 'M', 'ZM']
    """

    XY = ""
    XYZ = "Z"
    XYM = "M"
    XYZM = "ZM"


ORDINATES: Mapping[Dim, int] = MappingProxyType(
    {Dim.XY: 2, Dim.XYZ: 3, Dim.XYM: 3, Dim.XYZM: 4}
)
"""How many ordinates each coordinate contains, for each `Dim`."""


@dataclass(frozen=True)
class Point:
    """A single location, or none at all.

    Attributes
    ----------
    dim
        Which ordinates the coordinate contains.
    coordinate
        The location, or `None` for `POINT EMPTY`.
    """

    dim: Dim
    coordinate: Coordinate | None


@dataclass(frozen=True)
class LineString:
    """A path through an ordered sequence of coordinates.

    Attributes
    ----------
    dim
        Which ordinates each coordinate contains.
    coordinates
        The vertices in order, or an empty tuple for `LINESTRING EMPTY`.
    """

    dim: Dim
    coordinates: tuple[Coordinate, ...]


@dataclass(frozen=True)
class Polygon:
    """A surface bounded by one exterior ring and zero or more interior rings.

    Attributes
    ----------
    dim
        Which ordinates each coordinate contains.
    rings
        The boundary rings as `(exterior, *interiors)`, or an empty tuple for
        `POLYGON EMPTY`. Each empty ring occupies its own place as `()`. Whether
        each ring is closed is a rule about the geometry rather than the text, so
        the parser does not check it.
    """

    dim: Dim
    rings: tuple[tuple[Coordinate, ...], ...]


@dataclass(frozen=True)
class MultiPoint:
    """A collection of locations.

    Attributes
    ----------
    dim
        Which ordinates each coordinate contains.
    coordinates
        The locations in order, with `None` for each empty point. For example,
        `MULTIPOINT(EMPTY)` has one member, whereas `MULTIPOINT EMPTY` has none.
    """

    dim: Dim
    coordinates: tuple[Coordinate | None, ...]


@dataclass(frozen=True)
class MultiLineString:
    """A collection of paths.

    Attributes
    ----------
    dim
        Which ordinates each coordinate contains.
    lines
        Each path's vertices in order, or an empty tuple for
        `MULTILINESTRING EMPTY`. Each empty path occupies its own place as `()`.
    """

    dim: Dim
    lines: tuple[tuple[Coordinate, ...], ...]


@dataclass(frozen=True)
class MultiPolygon:
    """A collection of surfaces.

    Attributes
    ----------
    dim
        Which ordinates each coordinate contains.
    surfaces
        Each surface's rings as `(exterior, *interiors)`, or an empty tuple for
        `MULTIPOLYGON EMPTY`. An empty surface is `()`, and a surface with one
        empty ring is `((),)`.
    """

    dim: Dim
    surfaces: tuple[tuple[tuple[Coordinate, ...], ...], ...]


@dataclass(frozen=True)
class Triangle:
    """A triangle written with the same rings as a polygon.

    Attributes
    ----------
    dim
        Which ordinates each coordinate contains.
    rings
        The boundary rings in order, or an empty tuple for `TRIANGLE EMPTY`.
        The parser leaves the number of sides and rings to the caller to check.
    """

    dim: Dim
    rings: tuple[tuple[Coordinate, ...], ...]


@dataclass(frozen=True)
class PolyhedralSurface:
    """A surface made of polygonal patches.

    Attributes
    ----------
    dim
        Which ordinates each coordinate contains.
    surfaces
        The rings of each patch in order, or an empty tuple for
        `POLYHEDRALSURFACE EMPTY`. An empty patch occupies its own place as `()`.
    """

    dim: Dim
    surfaces: tuple[tuple[tuple[Coordinate, ...], ...], ...]


@dataclass(frozen=True)
class TIN:
    """A triangulated irregular network.

    Attributes
    ----------
    dim
        Which ordinates each coordinate contains.
    surfaces
        The rings of each triangle in order, or an empty tuple for `TIN EMPTY`.
        The parser leaves it to the caller to check that each patch is a triangle.
    """

    dim: Dim
    surfaces: tuple[tuple[tuple[Coordinate, ...], ...], ...]


@dataclass(frozen=True)
class GeometryCollection:
    """A collection of geometries of any type, including further collections.

    Attributes
    ----------
    dim
        Which ordinates each coordinate contains.
    geometries
        The member geometries in order, or an empty tuple for
        `GEOMETRYCOLLECTION EMPTY`.
    """

    dim: Dim
    geometries: tuple[Geometry, ...]


Geometry: TypeAlias = (
    Point
    | LineString
    | Polygon
    | MultiPoint
    | MultiLineString
    | MultiPolygon
    | GeometryCollection
    | Triangle
    | PolyhedralSurface
    | TIN
)
"""The ten geometry types in Section 7.2.2 of OGC 06-103r4.

Each keyword has its own type, even when two keywords take the same text.
"""


@dataclass(frozen=True)
class SyntaxFault:
    """Text that is not Well-Known Text, and where it stops being so.

    Attributes
    ----------
    column
        The 1-based column of the fault. When the text ends early, this is the column
        just after its last token, or 1 when it has no tokens.
    token
        The text at fault, or `None` when the text ended early.
    detail
        What is wrong, in words for whoever wrote the text.
    """

    column: int
    token: str | None
    detail: str


@dataclass(frozen=True)
class ModelFault:
    """Text that the grammar accepts, but whose dimensions do not agree.

    Every coordinate must contain the ordinates of its geometry's `dim`, and every
    member of a collection must have the collection's `dim` (OGC 06-103r4 Section
    7.2.1). A rule about the geometry rather than the text, e.g., that a ring is closed,
    is not checked, so text that breaks one does not give this fault.

    Attributes
    ----------
    rule
        The rule that the text breaks, as a short name that a caller can compare.
    detail
        What is wrong, in words for whoever wrote the text.
    """

    rule: str
    detail: str


Parsed: TypeAlias = Geometry | SyntaxFault | ModelFault
"""What a parse returns: a geometry, or why the text does not describe one."""
