# Workplan 2026-12-12-board: workplan 0.8 and the board

A configuration and documentation change: marigold's workplans/ files
follow workplan 0.8.2, and the README shows the project's board.

## Goal

workplans/config.toml and workplans/README.md match the files workplan
0.8.2 writes, with `card = true`, so each merge commits
workplans/board.svg; marigold's README shows that card, linked to the
board at workplan.bayis.co.uk for bayinfosys/marigold.

## Context

- workplans/config.toml: written by workplan 0.5.0; its `[route]`
  table holds `classifier`, `model` and `timeout`, which workplan 0.8.0
  removed (routing uses the rules alone); `card = true` was added by
  hand, without the template's comment
- workplans/README.md: written by workplan 0.5.0; it describes
  BACKLOG.md as "in order of priority", which 0.8.2's text drops
- workplan 0.8.2's templates: src/workplan/templates/project/config.toml
  and README.md in the workplan package
- README.md: marigold's README, also the PyPI long description
  (pyproject.toml `readme`), so an image in it needs an absolute
  address; its Repository structure lists package/src/marigold/ only
- workplan's REFERENCE.md, Card: with `card = true`, each `wp merge`
  writes workplans/board.svg and commits it in the squash commit; a
  README rendered off GitHub names the card at
  raw.githubusercontent.com/OWNER/NAME/HEAD/workplans/board.svg
- the board for marigold:
  https://workplan.bayis.co.uk/board/?host=github.com&repo=bayinfosys/marigold

## Findings

- workplans/config.toml carries keys workplan no longer reads (0000)
- workplans/README.md differs from the text workplan 0.8.2 writes
  (0000)
- the README neither links the board nor names workplans/ (0001)

## Decisions

1. workplans/config.toml and workplans/README.md take workplan 0.8.2's
   template text, with the same values marigold uses: parent master,
   remote origin, agent none.
2. The README shows the card with an absolute address on
   raw.githubusercontent.com, so it renders on GitHub, on PyPI and on
   marigold.run alike; the card links to the board.
3. This workplan's merge writes the first board.svg.

## Tasks

0000  workplans/ files from workplan 0.8.2
0001  The board in the README

## Dropped
