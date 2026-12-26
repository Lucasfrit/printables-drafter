# `printables.json` Field Reference

All file paths are resolved relative to the directory containing `printables.json`.
Fields marked **`*`** are required by Printables to publish a model; all other fields are optional and may be omitted or left empty.

| Field | Required | Type | Notes |
|---|---|---|---|
| `title` | `*` | string | Model name |
| `summary` | `*` | string | Short summary, max 120 characters |
| `category` | `*` | string \| string[] | Printables subcategory name (run `printables.sh categories` for the live list) |
| `license` | `*` | string | Exact Printables license name or shorthand alias below |
| `images` | `*` (to publish) | string[] | Ordered image paths (`.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`, `.heic`); first image is set as cover |
| `files` | `*` (to publish) | string[] \| object | File paths (`.stl`, `.3mf`, `.step`, `.gcode`, `.pdf`, etc.); also accepts `{ "model_files": [], "print_files": [], "other_files": [] }` |
| `description` | optional | string | Markdown or plain text (pasted into Printables' rich-text editor) |
| `description_file` | optional | string | Path to a `.md`/`.txt` file (overrides `description` if set) |
| `tags` | optional | string[] | Space-separated tags on Printables |
| `authorship` | optional | string | `"original"`, `"remix"`, or `"reupload"` |
| `remix_urls` | optional | string[] | Original model URL(s) when `authorship` is `"remix"` |
| `ai_generated` | optional | boolean | `true` = AI-assisted creation, `false` = fully human-made |
| `nsfw` | optional | boolean | NSFW content for adults only |
| `political` | optional | boolean | Political Content |
| `draft_url` | auto | string | Saved automatically after first draft creation (`https://www.printables.com/model/<id>/edit`) |

## Printables Licenses (exact names & accepted aliases)
- `Creative Commons — Public Domain` (`CC0`, `Public Domain`)
- `Creative Commons — Attribution` (`CC BY`, `CC BY 4.0`)
- `Creative Commons — Attribution — Share Alike` (`CC BY-SA`, `CC BY-SA 4.0`)
- `Creative Commons — Attribution — NoDerivatives` (`CC BY-ND`, `CC BY-ND 4.0`)
- `Creative Commons — Attribution — Noncommercial` (`CC BY-NC`, `CC BY-NC 4.0`)
- `Creative Commons — Attribution — Noncommercial — Share Alike` (`CC BY-NC-SA`, `CC BY-NC-SA 4.0`)
- `Creative Commons — Attribution — Noncommercial — NoDerivatives` (`CC BY-NC-ND`, `CC BY-NC-ND 4.0`)
- `GNU General Public License v2.0` (`GPLv2`)
- `GNU General Public License v3.0` (`GPLv3`, `GPL`)
- `GNU Lesser General Public License` (`LGPL`)
- `BSD License` (`BSD`)
- `Standard Digital File License`
- `Open Community License v1.1` (+ variants: `+ General Attribution v1`, `+ Research & Development v1`, `+ Micro Business v1`, `+ GAtt v1 + Micro v1`, `+ GAtt v1 + RnD v1`)
- `CERN Open Hardware Licence Version 2 - Strongly Reciprocal`
- `Apache License 2.0` (`Apache 2.0`)
