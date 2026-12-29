# Every operation is a tool unless the manifest says otherwise

An application with an endpoint offers all its operations, so a
developer declares nothing for a language model to use it.

Effects:

- with no `tools` in the manifest, every operation in the application's
  OpenAPI document is a tool; a list keeps those named; `[]` offers none
- a tool takes the function's name: `count_words`, where FastAPI's id is
  `count_words_count_words_post`; `operation_id` is no longer needed
- two functions of one name keep their full ids; an operation with no
  id is named after its method and path
- `tools` in `GET /apps` is null for an application that lists none
- docs/building.md says what an operation is, what a tool is, and how to
  narrow them

Depends: 0001
Change: feat
Audience: users
