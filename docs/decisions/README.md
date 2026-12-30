# Architecture Decision Records

This folder records the architecture decisions for `true-wkt`, using
[MADR](https://adr.github.io/madr/) (Markdown Architectural Decision Records) 4.0.0. See
[0000-use-markdown-architectural-decision-records.md](0000-use-markdown-architectural-decision-records.md)
for why.

## Writing a new ADR

1. Copy [`adr-template.md`](adr-template.md) to `NNNN-title-with-dashes.md`, using the
   next sequential number (zero-padded to four digits) and a short dash-separated slug
   of the title.
2. Fill in the front matter and every section that applies. Most are marked optional in
   the template and can be removed if unused.
3. Add a row to the index table in this file, in the same PR.

## Conventions

* **Filenames are numbered, not dated**: `NNNN-title.md`. MADR's own rationale (see its
  [decision on the matter](https://github.com/adr/madr/blob/4.0.0/docs/decisions/0005-use-dashes-in-filenames.md))
  is that a record's creation date is of historical interest only, while the number
  gives a stable, referenceable identifier (`ADR-0007`) and a natural chronological
  order.
* **Metadata is YAML front matter** (`status`, `date`, `decision-makers`, `consulted`,
  `informed`), not a bullet list, per the current MADR format (4.0.0).
* **Status vocabulary**: `proposed`, `rejected`, `accepted`, `deprecated`, or
  `superseded by ADR-NNNN`.
* **Label decision drivers when a record cross-references them**: MADR renders drivers
  as an unlabeled bullet list, which is fine for a record that never refers back to
  them. Where a record's options, outcome, or other drivers do refer to one, give every
  driver in that record a short bold label (`**Import collision.** Should not...`) and
  cite it by that label. Do not number them, because a number identifies a position in a
  list, so it rots silently when a driver is added, removed, or reordered.
* **`date` tracks the record, not the file**: MADR defines it as when the decision was
  last updated. While a record is `proposed`, bump it on a substantive change (adding an
  option, reworking a driver) and leave it alone for a typo or a rewording. On the
  commit that moves `status` to `accepted`, set it to the date the decision-makers
  agreed, which is what the field is for once a record has stopped moving. Git contains
  the full edit history either way.

## Index

| ADR  | Title                                                                                              | Status   |
| ---- | -------------------------------------------------------------------------------------------------- | -------- |
| 0000 | [Use Markdown Architectural Decision Records](0000-use-markdown-architectural-decision-records.md) | accepted |
| 0001 | [Name the Project true-wkt](0001-name-the-project-true-wkt.md)                                     | accepted |
| 0002 | [Use the MIT License](0002-use-the-mit-license.md)                                                 | accepted |
| 0003 | [Require Python 3.11 or Later](0003-require-python-3-11-or-later.md)                               | accepted |
| 0004 | [Test the Dependency Lower Bounds](0004-test-the-dependency-lower-bounds.md)                       | accepted |
| 0005 | [Write a New WKT Reader](0005-write-a-new-wkt-reader.md)                                           | accepted |
| 0006 | [Read WKT with a Grammar](0006-read-wkt-with-a-grammar.md)                                         | accepted |
| 0007 | [Keep Surface Types Distinct](0007-keep-surface-types-distinct.md)                                 | proposed |
