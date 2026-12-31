---
title: Manifests and digests
description: How Marigold identifies an application by its files -- the manifest format, the digest, and how to compute both with standard tools.
nav_order: 5.5
---

# Manifests and digests

A manifest lists every file of an application with its mode and sha256.
The application's digest is the sha256 of the manifest. Equal digests
identify equal files, independent of archive format and version.

Manifests are computed from the files and not stored:

| Command | Manifest of | Use of the digest |
|---|---|---|
| `application create` | source directory and archive | verify that they match; print |
| `registry build` | each archive | store in the index as `digest` |
| `application install` | installed files | verify against the index; store in `installed.json` |
| `application verify` | installed files | compare with the stored digest |
| `application diff` | both applications | list added, removed and changed files |

Commands display the first 12 characters of a digest.

## Format

```
<mode> <sha256>  <path>
```

```
100644 5c22...80  README.md
100755 a07b...12  bin/run.sh
100644 91de...4c  marigold.toml
100644 e3b0...55  models.yaml
```

| Field | Description |
|---|---|
| mode | git mode: `100755` if executable by the owner, otherwise `100644` |
| sha256 | checksum of the file, without line-ending conversion |
| path | relative to the application root, `/`-separated, UTF-8 |

Lines are sorted by the bytes of the path. Every line ends with a
newline.

## Included files

All regular files, including hidden files, except:

- names, at any depth: `.git`, `.hg`, `.svn`, `__pycache__`, `.venv`,
  `venv`, `node_modules`, `.mypy_cache`, `.pytest_cache`, `.ruff_cache`,
  `.DS_Store`, `dist`, `build`, `.env`
- suffixes: `.pyc`, `.pyo`, `.tar.gz`, `.tgz`, `.marigold`

Archives contain the same files. Symbolic links, and paths containing a
newline or tab, are errors. Empty directories are omitted.

## Equivalent shell commands

Run in the application root:

```sh
find . \( -name .git -o -name .hg -o -name .svn -o -name __pycache__ \
          -o -name .venv -o -name venv -o -name node_modules \
          -o -name .mypy_cache -o -name .pytest_cache -o -name .ruff_cache \
          -o -name .DS_Store -o -name dist -o -name build -o -name .env \
          -o -name '*.pyc' -o -name '*.pyo' -o -name '*.tar.gz' \
          -o -name '*.tgz' -o -name '*.marigold' \) -prune \
       -o -type f -print \
  | sed 's#^\./##' | LC_ALL=C sort \
  | while IFS= read -r f; do
      mode=100644
      [ -n "$(find "$f" -perm -u=x)" ] && mode=100755
      printf '%s %s  %s\n' "$mode" "$(sha256sum < "$f" | cut -d' ' -f1)" "$f"
    done > ../app.manifest

sha256sum ../app.manifest                         # the digest
cut -d' ' -f2- ../app.manifest | sha256sum -c     # check every file
```

To compare two versions, run `diff` on their manifests.
