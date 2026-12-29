# Inference routes from the table

The API makes a submission route for each entry in the table.

Effects:

- `asr`, `img2vid`, `vid2txt`, `vid2vid` and `obs2act` are served, under
  `/gen/`
- `/eval/image-text` reaches `image-text-eval` models
- every route served before keeps its path, schema and operation id
- docs/model-types.md lists the types and says how to add one

Depends: 0000
Change: feat
Audience: users
