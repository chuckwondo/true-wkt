# true-wkt

Well-Known Text (WKT) is the text format for geometries, e.g., `POINT(1 2)`, that the
Open Geospatial Consortium (OGC) defines in
[Simple Feature Access, Part 1](https://www.ogc.org/standards/sfa/) (OGC 06-103r4).
`true-wkt` is a Python library that reads it.

`true-wkt` is being built, and is not on PyPI yet.

## When to use true-wkt

Use `true-wkt` if you only need to parse WKT, and you want:

* **Strict parsing**: you get either the geometry that the text describes, without
  repairing it, or a clear reason why the text is not valid.
* **A small footprint**: it installs less than 0.5 MB, including
  [lark](https://github.com/lark-parser/lark), its only dependency. Both are written in
  Python, so there is nothing to compile.

Use another library, e.g., [Shapely](https://shapely.readthedocs.io/), if you need any
of these:

* **More than parsing**, e.g., geometry operations, or conversion to other formats
* **High volume**, e.g., loading many thousands of geometries at a time
* **High speed**, e.g., for very long texts, because Shapely's parser is compiled, and
  `true-wkt` is not

[ADR-0005] compares `true-wkt` with the alternatives.

## Usage

`parse()` returns a geometry:

```python
>>> from true_wkt.parse import parse
>>> parse("POINT Z (1 2 3)")
Point(dim=<Dim.XYZ: 'Z'>, coordinate=(1.0, 2.0, 3.0))

```

Each number becomes a Python `float`, so one with more than 15 significant digits may be
rounded.

For text that is not WKT, it returns a fault that says what is wrong, and where:

```python
>>> parse("POINT(1_000 0)")
SyntaxFault(column=7, token='1_000',
    detail="an ordinate must not use digit separators; got '1_000'.")

```

The standard does not allow `nan` or `inf` as a number, so `parse()` refuses both by
default. To read them, e.g., in text from GEOS or PostGIS, pass `decimal_or_non_finite`:

```python
>>> from true_wkt.ordinates import decimal_or_non_finite
>>> parse("POINT(nan 0)", parse_ordinate=decimal_or_non_finite)
Point(dim=<Dim.XY: ''>, coordinate=(nan, 0.0))

```

`true-wkt` reads all ten geometry types in Section 7.2.2, including `TRIANGLE`,
`POLYHEDRALSURFACE`, and `TIN`. [Conformance to the WKT standard] lists which forms
of each type it reads and where it differs from the standard.

## License

[MIT]

[ADR-0005]: https://github.com/chuckwondo/true-wkt/blob/main/docs/decisions/0005-write-a-new-wkt-reader.md
[Conformance to the WKT standard]: https://github.com/chuckwondo/true-wkt/blob/main/docs/conformance.md
[MIT]: https://github.com/chuckwondo/true-wkt/blob/main/LICENSE
