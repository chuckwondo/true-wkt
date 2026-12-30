# Conformance to the WKT standard

This document says which Well-Known Text (WKT) true-wkt accepts and refuses, compared
with **OGC 06-103r4**, *OpenGIS Implementation Standard for Geographic information -
Simple feature access - Part 1: Common architecture*, version 1.2.1, which the standard
says is also called ISO 19125.

true-wkt reads only WKT for geometry, which is **Clause 7**. Its whole grammar is in
Section 7.2:

| Section | Contents |
| --- | --- |
| 7.2.1 | Introduction to the BNF: basic types, `<signed numeric literal>`, the coordinate-type rule, and case insensitivity |
| 7.2.2 | Productions for two-dimensional geometry |
| 7.2.3 | Productions for three-dimensional (`Z`) geometry |
| 7.2.4 | Productions for two-dimensional measured (`M`) geometry |
| 7.2.5 | Productions for three-dimensional measured (`ZM`) geometry |
| 7.2.6 | Examples |

Clause 6 defines the geometries that the text describes. The standard is available from
the [OGC standard page](https://www.ogc.org/standards/sfa/) and the
[Internet Archive](https://archive.org/details/ogc-06-103r4).

In this document, a *coordinate* is one position, e.g., `1 2` in
`LINESTRING(1 2, 3 4)`, and an *ordinate* is one number of a coordinate, e.g.,
`1`.  Clause 7 uses the words this way, although the standard's glossary
(Section 4.3) calls each number a coordinate.

## Geometry types

`<geometry tagged text>` in Section 7.2.2 defines ten types. true-wkt reads all ten.

| Type | Status |
| --- | --- |
| `POINT` | read |
| `LINESTRING` | read |
| `POLYGON` | read |
| `MULTIPOINT` | read, in both forms |
| `MULTILINESTRING` | read |
| `MULTIPOLYGON` | read |
| `GEOMETRYCOLLECTION` | read, but deep nesting is a known defect |
| `TRIANGLE` | read |
| `POLYHEDRALSURFACE` | read |
| `TIN` | read |

`TRIANGLE` uses `<polygon text>`, and `POLYHEDRALSURFACE` and `TIN` both use
`<polyhedralsurface text>`, which is a list of `<polygon text>`. Each has its own type
in the result, so a caller can distinguish a `TIN` from a `POLYHEDRALSURFACE` even
when both are empty.

## Text features

| Feature | Status |
| --- | --- |
| Keywords in any case (Section 7.2.1: "Well known text is case insensitive") | accepted |
| Extra whitespace between tokens: spaces, tabs, form feeds, carriage returns, or line feeds | accepted |
| `Z`, `M`, and `ZM` tags (Sections 7.2.3 to 7.2.5) | read, and recorded as `Dim` |
| A tag without a space before it (`POINTZ`), as in the note in Section 7.2.6 | accepted |
| `EMPTY` for every type that true-wkt reads, with or without a tag | read |
| `EMPTY` for a ring of a polygon, a line of a multilinestring, or a polygon of a multipolygon (Section 7.2.2) | read as an empty tuple in its original position |
| Three ordinates without a tag, which is not in the BNF | accepted by default, which is a known defect, and read as `Z` |
| Four ordinates without a tag, which is not in the BNF | accepted by default, which is a known defect, and read as `ZM` |
| A collection without a tag whose members have one, e.g., `GEOMETRYCOLLECTION(POINT Z (1 2 3))`, which is not in the BNF | accepted by default, which is a known defect, and read as if the collection had the same tag |
| Parenthesized `MULTIPOINT((0 0), (1 1))`, the only form in Section 7.2.2 | accepted |
| An empty point in `MULTIPOINT(EMPTY, (1 1))` | read as `None` in its position |
| Bare `MULTIPOINT(0 0, 1 1)`, which is not in the BNF | accepted by default, which is a known defect |
| A multipoint that mixes the two forms | refused |
| A signed numeric literal with an exponent (Section 7.2.1) | accepted |

Section 7.2.2 builds `<multipoint text>` from `<point text>`: each member is either
`EMPTY` or a point in parentheses. `MULTIPOINT EMPTY` has no members, while
`MULTIPOINT(EMPTY)` has one empty point. Without a tag, the first nonempty point
determines the dimension, or XY if all points are empty. true-wkt also accepts the bare
form, because much existing text uses it. GEOS wrote it before 3.12.0, and PostGIS
before 3.3.0. OGC's own earlier standards, 99-049 and 05-126, give
`MULTIPOINT (10 10, 20 20)` as an example, although their BNF does not have that form
either.

Section 7.2.2 also defines `<point>` as `<x> <y>`, and Sections 7.2.3 to 7.2.5 write a
tag before any coordinate with more ordinates. So the BNF does not have `POINT(1 2 3)`,
which true-wkt reads as `POINT Z (1 2 3)`, as GEOS does.

## Ordinate parsers

The grammar finds where each ordinate starts and ends, but does not decide whether its
text is a number. `parse()` leaves that to a function called an ordinate parser, which
it takes as its `parse_ordinate` parameter.

An ordinate parser takes the text of one ordinate, and returns either its value as a
`float`, or a `BadOrdinate` whose `detail` says what is wrong with it:

```python
>>> from true_wkt.ordinates import decimal
>>> decimal("1.5")
1.5
>>> decimal("nan")
BadOrdinate(detail="an ordinate must be a finite number; got 'nan'.")

```

`parse()` calls that function for each ordinate in turn, and puts each `float` in the
geometry. At the first `BadOrdinate`, it stops and returns a `SyntaxFault` with that
`detail`, the ordinate's text, and its column. It does the same at an ordinate that
contains whitespace, e.g., a no-break space, but without calling the function, so an
ordinate parser cannot accept one.

The `true_wkt.ordinates` module provides two ordinate parsers:

| Parser | What it accepts |
| --- | --- |
| `decimal`, the default | a `<signed numeric literal>`, as the standard defines it, but with only a period as the decimal point |
| `decimal_or_non_finite` | the same, and the words `nan`, `inf`, and `infinity`, in any case, with or without a sign |

GEOS and PostGIS can write `nan` and `inf`, so pass `decimal_or_non_finite` to read text
from them that may contain those words:

```python
>>> from true_wkt.ordinates import decimal_or_non_finite
>>> from true_wkt.parse import parse
>>> parse("POINT(nan 0)")
SyntaxFault(column=7, token='nan',
    detail="an ordinate must be a finite number; got 'nan'.")
>>> parse("POINT(nan 0)", parse_ordinate=decimal_or_non_finite)
Point(dim=<Dim.XY: ''>, coordinate=(nan, 0.0))

```

## Rules checked outside the grammar

| Rule | Where | Why it is not in the grammar |
| --- | --- | --- |
| Every coordinate of a geometry contains the same ordinates, those of its tag | `_check_dimension` in `parse.py` | The rule relates one coordinate to the next, which a context-free grammar can do only with a separate set of rules for each tag. |
| Every member of a collection has the collection's dimension | `_check_dimension` in `parse.py` | The same reason. |
| An ordinate does not contain whitespace | `_Build.ORDINATE` in `parse.py` | The grammar leaves whitespace that it does not skip, e.g., a no-break space, in the ordinate, so that a fault can quote it. The check comes before the ordinate parser, because one that uses Python's `float` would strip most whitespace. |
| An ordinate is a number | `decimal` in `ordinates.py` | The grammar takes everything between two delimiters as one token, so a fault can quote a bad ordinate whole. If the grammar matched only numbers, it would read the `1` of `1_000` as an ordinate, and the fault would be about the `_` rather than the whole ordinate. |

The first two rules come from a note in Section 7.2.1:

> All productions are segregated by coordinate type. This means that any two
> subelements of any element will always have the same coordinate type, which will be
> the coordinate type of the larger containing element.

The standard applies the note by writing a separate set of productions for each
coordinate type (Sections 7.2.2 to 7.2.5). true-wkt has one set, and checks the rule
after the parse. The grammar is then about a quarter of the size, and a fault can say
which coordinate breaks the rule.

## The standard does not define a lexer

The geometry productions are written in terms of tokens, but the standard does not say
how characters become tokens. It defines `<space>`, but uses it only in `<special>`,
which lists the characters allowed inside a *name*, and no geometry production uses it.
The words "whitespace", "white space", and "blank" do not appear in the document.

Read literally, with nothing added, the productions give:

| Text | Ways to read it |
| --- | --- |
| `POINT(12)` | 1, the point `(1, 2)` |
| `POINT(123)` | 2, `(1, 23)` and `(12, 3)` |
| `POINT(1234)` | 3 |
| `POINT(10 10)` | **0** |

The last row is an example from the standard's own Table 6. So every implementation has
to add a lexer that the standard does not describe, and that choice decides what a text
means.

### The lexer that true-wkt uses

> Delimiters are skipped whitespace, `(`, `)`, and `,`. Skipped whitespace is a space,
> tab, form feed, carriage return, or line feed. It separates tokens and is otherwise
> insignificant. Any other whitespace, e.g., a no-break space, is part of a token, and
> an ordinate that contains one is refused. An ordinate token is the longest run of
> characters that are not delimiters, and is checked as a `<signed numeric literal>`
> only once it is complete. Keywords are matched wherever the grammar expects one,
> without regard to the case of ASCII letters. No other letter matches one of theirs.

With this rule, there is exactly one way to split any text into tokens:

| Text | Read literally | With this lexer |
| --- | --- | --- |
| `POINT(123)` | 2 ways | one token, so one ordinate: **refused** |
| `POINT(1234)` | 3 ways | one token, so one ordinate: **refused** |
| `POINT(10 10)` | 0 ways | two tokens: accepted as `(10, 10)` |
| `POINT(1 2)` | 0 ways | two tokens: accepted as `(1, 2)` |

true-wkt refuses `POINT(123)` because the standard does not say which of the two
readings is right, and picking one silently could give a caller the wrong point.

The alternative is maximal munch: take the longest prefix that is already a valid
`<signed numeric literal>`. It also reads each of these texts in one way, but true-wkt
does not use it, for two reasons.

**It is inconsistent about what separates two ordinates:**

| Text | Maximal munch | This lexer |
| --- | --- | --- |
| `POINT(123)` | `['123']`: one token, refused | `['123']`: one token, refused |
| `POINT(1-2)` | `['1', '-2']`: two tokens, **accepted as `(1, -2)`** | `['1-2']`: one token, refused |

With maximal munch, whether two ordinates need whitespace between them depends on
whether the second one starts with a sign. With the delimiter rule, only a delimiter
separates two ordinates.

**It reports a bad ordinate from inside the ordinate:**

| Text | Maximal munch | This lexer |
| --- | --- | --- |
| `POINT(1_000 0)` | `['1']`, then it stops at `_`, so the fault is an unexpected character in the middle of the ordinate | `['1_000', '0']`, so the fault is "an ordinate must not use digit separators; got '1_000'." |

The cost of the delimiter rule is that true-wkt refuses `POINT(1-2)`, which the BNF
accepts.

### How other work treats the missing lexer

OGC's [opengeospatial/wkt](https://github.com/opengeospatial/wkt) repository is for "a
standalone reference describing the Well-known Text Representation of Geometry". Its
[issue 4](https://github.com/opengeospatial/wkt/issues/4), *Ambiguous decimal
separator*, reports that a comma is both a decimal point and a separator, and proposes
to accept only the period, as true-wkt does. No issue there reports the missing lexer.
OGC GeoSPARQL (22-047r1) normatively references ISO 19125-1 and does not define a lexer
either.

OGC is restructuring Simple Features into several parts, the second of which is WKT. Its
[request for comments](https://www.ogc.org/requests/ogc-seeks-public-comment-on-restructuring-of-the-simple-features-standard/)
declares the restructuring backward compatible, with two normative changes, neither of
them to WKT for geometry: it deprecates the Annotation Text requirements, and replaces
the BNF for coordinate reference systems with references to other standards. The
[draft of Part 2](https://portal.ogc.org/files/?artifact_id=111679&version=1) (OGC
25-035, dated 2025-10-14) repeats the geometry productions of Section 7.2, with the same
ten types and the same `<decimal point>`, and does not define a lexer either.

In practice, the closest thing to a specification of the lexer is JTS's `WKTReader`,
whose approach GEOS, and Shapely through GEOS, follow. Its documentation includes a
grammar of its own. Its lexer reads letters, digits, `-`, `+`, and `.` as parts of a
word, and the characters from 0 to the space as whitespace, so parentheses and commas
delimit words. It reports a bad ordinate as "Invalid number: " followed by the whole
word. So JTS made the same two choices as true-wkt: only delimiters separate ordinates,
and a fault quotes a bad ordinate whole.

JTS's grammar has seven of these ten types, plus `LINEARRING`. The three it lacks
are `TRIANGLE`, `TIN`, and `POLYHEDRALSURFACE`.

true-wkt and JTS differ on these texts:

| Text | JTS | true-wkt |
| --- | --- | --- |
| `POINT(NaN NaN)`, `POINT(-Inf 0)` | accepted, and documented | refused by default, and accepted with `decimal_or_non_finite` |
| `POINT(1d 2)`, `POINT(0x1p3 0)` | accepted, because its number is "a Java-style floating-point number", which can have a type suffix or be hexadecimal | refused, because a `<signed numeric literal>` can do neither |
| `LINEARRING(0 0, 1 0, 1 1, 0 0)` | accepted as a documented non-standard tag | refused |
| `POINT(1 2)` with a control character, e.g., a vertical tab, in place of the space | accepted, because every character from 0 to the space is whitespace | refused, unless the character is a tab, form feed, carriage return, or line feed |
| `POINT(1_000 0)` | refused in the middle of the ordinate, because `_` is not part of a word | refused, with the whole ordinate quoted |

For the first two rows, JTS accepts what Java reads as a number. true-wkt accepts what
the standard defines, and a caller can ask for the words `nan` and `inf` as well.

## Deliberate differences from the BNF

The geometry BNF accepts each of these texts and true-wkt refuses it, or the reverse:

* **A comma as a decimal point.** Section 7.2.1 defines
  `<decimal point> ::= <period> | <comma>`, while Section 7.2.2 separates points with
  `<comma>`, and nothing tells the two apart. true-wkt accepts only the period, because
  a rule that accepts the comma has to decide what `LINESTRING(1 2,3 4)` means, which
  other readers accept as two points.

  There are two ways to decide, and they disagree. Maximal munch reads
  `LINESTRING(1 2,3,4 5,6)` as the points `(1, 2.3)` and `(4, 5.6)`. Requiring
  whitespace after a comma that separates two points makes the same text an error,
  because `2,3,4` is then one token with two decimal points. The standard does not
  choose between them.
* **Ordinates that are not finite.** A `<signed numeric literal>` cannot be the
  word `nan` or `inf`, but GEOS and PostGIS read and write both. true-wkt refuses them
  by default, and accepts them with `decimal_or_non_finite`, as "Ordinate parsers"
  explains.
* **Two ordinates without whitespace between them.** The BNF accepts `POINT(1-2)`, and
  true-wkt refuses it, as "The lexer that true-wkt uses" explains.

A literal too large for a 64-bit float, e.g., in `POINT(1e400 0)`, is not a difference.
The text is well formed, so true-wkt accepts it as infinity, and leaves judging the
value to the caller.

Rounding is not a difference either, because the BNF defines which text is a number, not
how precisely to store it. true-wkt converts each literal to the nearest 64-bit float,
so one with more than 15 significant digits may be rounded, e.g.,
`POINT(9007199254740993 0)` gives `9007199254740992.0`, and one too close to zero, e.g.,
`1e-400`, becomes zero.

A number without digits, e.g., in `POINT(. 0)`, may look like a difference too, but is
not. Section 7.2.1 defines `<unsigned integer> ::= (<digit>)*`, and `*` as "the optional
use of multiple instances of that token", which true-wkt reads as one or more. The
productions for lists write zero or more differently, with braces
(`{<comma> <point>}*`). So `<unsigned integer>` has at least one digit, and true-wkt
refuses `POINT(. 0)` and accepts `POINT(1. 0)` and `POINT(.5 0)`.

## Known defects

* **Text outside the BNF, accepted by default.** true-wkt reads three or four ordinates
  without a tag, e.g., `POINT(1 2 3)`, and the bare form of a multipoint, e.g.,
  `MULTIPOINT(0 0, 1 1)`. It also reads a collection without a tag whose members have
  one, e.g., `GEOMETRYCOLLECTION(POINT Z (1 2 3))`, as if the collection had the same
  tag. It should refuse all three unless the caller asks for them, as it does for `nan`.
  The geometry does not show which form the text used, so a caller cannot refuse them
  afterward.
* **Deeply nested collections.** `parse()` raises a `RecursionError` for a collection
  that is nested too deeply, e.g., 1,000 levels, although the BNF does not limit the
  depth.

## Geometry rules that true-wkt does not check

These rules belong to Clause 6, which defines geometries rather than text. true-wkt
reads the text as it is, and leaves these rules to the caller:

| Rule | What true-wkt does |
| --- | --- |
| A triangle has three sides | accepts `TRIANGLE((0 0, 1 0, 1 1, 0 1, 0 0))` |
| A linear ring is closed: its first and last vertices are equal | accepts `POLYGON((0 0, 1 0, 1 1, 0 1))` |
| A linear ring has at least four vertices | accepts `POLYGON((0 0, 1 0, 0 0))` |
| A linestring has at least two vertices | accepts `LINESTRING(0 0)` |
| A polygon's rings do not cross, and its interior is connected (Section 6.1.11.1) | accepts `POLYGON((0 0, 1 1, 1 0, 0 1, 0 0))` |
| A multipoint is simple: no two of its points are equal | accepts `MULTIPOINT((0 0), (0 0))`, which the standard allows, because a multipoint need not be simple |

## Out of scope

* **Well-Known Binary** (Clause 8) and **WKT for spatial reference systems** (Clause 9),
  which are separate formats in the same standard
* **Curved types** from SQL/MM, e.g., `CIRCULARSTRING`, `COMPOUNDCURVE`, `CURVEPOLYGON`,
  `MULTICURVE`, and `MULTISURFACE`, which are not in the standard's
  `<geometry tagged text>`, and which true-wkt refuses
* **Extended WKT (EWKT)**, PostGIS's variant with an `SRID=` prefix, which true-wkt
  refuses
