# An address that only reads

Effects:

- `/mcp?access=read` lists the tools that read, and refuses calls to the
  others
- `?apps=` holds for calls as it does for the list
- an unknown parameter or value in the address is an error
- every tool carries `readOnlyHint`, from its tags or its method
- docs/api.md and docs/building.md describe the limits and the tags

Depends: none
Change: feat
Audience: users
