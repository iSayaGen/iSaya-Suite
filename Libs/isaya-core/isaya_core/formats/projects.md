# projects.json, format 1

The person's projects: which folders belong to which project.

- **File:** `<data folder>\projects.json` (before API 1.10: `<vault>\store\meta\projects.json`; the Terminal takes that one over once and leaves
  it there) (UTF-8; a BOM is accepted when reading).
- **Format number:** `"version": 1`.
- **Who writes:** iSaya Terminal only (it registers a new project folder the first time a session runs there, and applies
  the person's own merge, rename and add-path commands). Every write is whole: temp file, then replace, the previous
  version kept as `projects.json.bak`, under `projects.lock` beside it.
- **Who reads:** iSaya Terminal (session groups, project list) and iSaya-md (Projects). The core's reader is
  `isaya_core.projects.read()`.

## Fields

```json
{"version": 1, "projects": {"demo": {"name": "Demo", "paths": ["C:\\work\\demo"], "git_root_commit": null}}}
```

| Field | Type | Meaning |
|---|---|---|
| `version` | int | Format number: `1`. Set on every write. |
| `projects` | object | Project id -> project. An id is a slug of the folder name (`a-z0-9-`), `-2`, `-3` … when taken. |
| `projects.<id>.name` | string | Name shown for the project. |
| `projects.<id>.paths` | list of strings | Every folder of the project (absolute). A folder inside one of them belongs to it; the longest path wins; compared case-insensitively. |
| `projects.<id>.git_root_commit` | string or null (or absent) | The repo's first commit, recorded once. Two projects with the same one are only suggested for a merge. |

## Rules for readers

- A missing file is an empty registry: `{"version": 1, "projects": {}}`.
- The shape check (`isaya_core.vault.check`) is the one rule for both reader and writer: `projects` must be an object, and
  every entry an object with a string `name`, a list of strings `paths`, and a `git_root_commit` that is a string or null.
- A file that is not JSON or fails the check is **unreadable**: the reader shows nothing from it and says
  `projects.json unreadable (<error>)`. An unreadable file is never written over.
- Readers ignore unknown fields (at the top and inside an entry); a writer keeps them.
