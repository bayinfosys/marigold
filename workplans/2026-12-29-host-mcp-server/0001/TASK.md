# Applications as tools at /mcp

The API is an MCP server whose tools are the operations that running
applications list in their manifests.

Effects:

- an MCP client given `http://localhost:8000/mcp` lists and calls them,
  named `<application>__<operation>`
- an application's tools appear when it starts and go when it stops
- `/mcp?apps=a,b` offers those of the named applications alone
- a failed call comes back as an error the model can read
- a page from another website is refused with 403
- the API image gains the `mcp` library
- docs/api.md, docs/building.md and docs/architecture.md describe it

Depends: 0000
Change: feat
Audience: users
