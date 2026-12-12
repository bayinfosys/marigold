# workplans/ files from workplan 0.8.2

workplans/config.toml and workplans/README.md take the text workplan
0.8.2 writes, with `card = true`.

Effects:

- workplans/config.toml has `card = true` and no `classifier`, `model`
  or `timeout` under `[route]`; parent, remote, llm and agent keep
  their values
- workplans/README.md matches workplan 0.8.2's text
- each `wp merge` writes and commits workplans/board.svg

Depends: none
Change: chore
Audience: developers
