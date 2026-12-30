---
status: "proposed"
date: 2026-12-28
---

# Keep Surface Types Distinct

## Context and Problem Statement

A polygon and a triangle can have the same rings. A multipolygon, a polyhedral
surface, and a triangulated irregular network can likewise have the same patches.
In particular, each can be empty. How can a caller tell which geometry the author
wrote, even when the coordinates give no clue?

## Considered Options

* Return a `Polygon` or `MultiPolygon` for every geometry with that shape.
* Subclass the two existing types.
* Give each keyword its own member of `Geometry`.

## Decision Outcome

Give each keyword its own member of `Geometry`. Reusing an existing type loses
the keyword. A subclass preserves it, but a caller's `case Polygon():` would
also handle a triangle, even if the caller only intended to accept polygons.

With separate types, an exhaustive match that ends in `assert_never` tells the
caller which cases still need handling. Adding cases later would make such
matches fail type checking, so [issue #8](https://github.com/chuckwondo/true-wkt/issues/8)
proposes adding all three before the first release.

### Consequences

The parser shares the grammar for the bodies and the checks on their coordinates.
Callers can match on `Triangle`, `PolyhedralSurface`, or `TIN` directly. As for
`Polygon`, callers check any geometric constraints they require.

## Confirmation

The tests compare the complete result for each keyword, including its empty form
under every dimension tag. The type checkers verify the exhaustive match that
collects a geometry's coordinates.
