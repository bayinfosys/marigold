# Open WebUI starts with the connection

The `webui` service gives Open WebUI the host's `/mcp` on its first
start.

Effects:

- a new `chat` installation lists Marigold applications under Tools
- one first started by an earlier version keeps its settings, and
  docs/api.md says what to enter
- docs/porting.md shows the setting

Depends: 0001
Change: feat
Audience: users
