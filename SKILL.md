---
name: printables-publish
description: >-
  Publish or update 3D models on Printables.com as a Draft using a low-token
  local manifest (printables.json) and Playwright script. Use when the user asks
  to publish, upload, or update a 3D model on Printables.
---

# Printables Publish

Use the local Playwright script instead of interactive browser clicking to keep token usage low.

Script entrypoint (relative to this skill directory):
```bash
./scripts/printables.sh <subcommand>
```

## Subcommands
- `setup` — one-time setup: opens Chrome to sign in, automatically detects login, dumps live form DOM to `~/.printables-uploader/form_map.json`, and closes Chrome (`login` is an alias).
- `categories` — prints the live category names Printables currently offers.
- `init <dir>` — scans `<dir>` for images/files and creates a blank `<dir>/printables.json`.
- `validate <dir|manifest>` — checks JSON syntax, verifies referenced file paths exist (no duplicate basenames, summary <= 120 chars), and notes any empty required (`*`) fields.
- `upload <dir|manifest>` — runs Chrome minimized in the background (persistent session in `~/.printables-uploader/chrome-profile`), fills every provided field, uploads files/images, clicks **SAVE DRAFT**, verifies the server response, saves `draft_url` back to `printables.json`, and prints the Draft URL. Flags: `--show`, `--keep-open`, `--no-save`, `--new`.
- `inspect` — refreshes `~/.printables-uploader/form_map.json` if selectors in [selectors.json](./scripts/selectors.json) ever need updating.

## Updating an Existing Draft
When `draft_url` is set, `upload` reuses that draft: photos, files, and tags already present on Printables (matched by name) are skipped, while text fields are replaced. To replace a changed file that kept the same filename, delete the old one on Printables first or rename the new file. Check *3D Models → View drafts* before rerunning with `--new` so you do not create duplicate drafts.

A run succeeds (exit code `0`) only when no field reports `MANUAL` and `save_draft` returns a model ID. Everything stays a private Draft until you publish it yourself.

## Available Fields in `printables.json`
Only fill what is relevant; any optional field can be omitted or left empty (`""`, `[]`, `null`).
Fields marked **`*`** are required by Printables to publish:

- `title` **`*`** — Model name (string)
- `summary` **`*`** — Short summary (string, max 120 characters)
- `category` **`*`** — Main category name, e.g. `"Kitchen"` or `["Household", "Kitchen"]` (run `categories` for the live list)
- `license` **`*`** — License label or shorthand (e.g. `"CC BY 4.0"`, `"CC BY-SA 4.0"`, `"CC0"`, `"Standard Digital File License"`)
- `images` **`*`** *(to publish)* — Ordered list of image paths relative to `printables.json`; the first image is set as the cover photo
- `files` **`*`** *(to publish)* — List of file paths (`.stl`, `.3mf`, `.step`, `.gcode`, `.pdf`, etc.) relative to `printables.json`
- `description` / `description_file` — Full description (Markdown/text)
- `tags` — List of tags (single words/no spaces)
- `authorship` — `"original"`, `"remix"`, or `"reupload"`
- `remix_urls` — List of source Printables URLs (used when `authorship` is `"remix"`)
- `ai_generated` — `true` (AI-assisted) or `false` (human-made)
- `nsfw` — `true` / `false`
- `political` — `true` / `false`
- `draft_url` — Auto-populated after saving a draft; reused on subsequent runs

Full value list (e.g. all Printables licenses): [manifest-schema.md](./references/manifest-schema.md).
