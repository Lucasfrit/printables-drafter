# printables-drafter

A lightweight, low-token CLI and Agent Skill for uploading 3D models to **Printables.com** as ready-to-review **Drafts** from a local `printables.json` manifest.

> **Disclaimer:** Unofficial community tool. Not affiliated with, endorsed by, or connected to Prusa Research a.s. or Printables.com. Always follow Printables' Terms & Conditions (no scraping, duplicate uploads, spam, or undeclared AI content).

![Manifest and CLI upload workflow](./docs/demo-cli.png)

## Why?

Printables does not offer a public write API for uploading models. Driving the web UI interactively through an AI browser agent works, but burns tens of thousands of tokens per upload on screenshots and DOM loops.

This tool separates the work cleanly:
1. You (or your AI agent) write a plain `printables.json` manifest in your model folder.
2. One local Playwright command fills the form, uploads your files & images in order, sets the cover photo, saves a **Draft**, verifies the server response, and prints the edit URL — **never auto-publishing**.

## Features

- **Draft-only by design** — always saves a Draft and verifies the server's `ModelCreate`/`ModelUpdate` response before returning exit code `0`.
- **Idempotent draft updates** — writes `draft_url` (`https://www.printables.com/model/<id>/edit`) back to `printables.json`; re-running `upload` skips photos, files, and tags already in the draft and replaces text fields cleanly.
- **Deterministic photo order & cover** — uploads photos one at a time so order is preserved and explicitly sets the first image as the cover photo.
- **Quiet background mode** — runs Chrome minimized off-screen by default so no browser window steals focus (pass `--show` or `--keep-open` to watch/review in place).
- **One-command setup** — `setup` opens Chrome for you to sign in once (including any 2FA/Cloudflare check), saves your persistent browser session locally outside the repo (`~/.printables-uploader/chrome-profile`), and refreshes the live form map automatically.
- **Live category lookup** — `categories` prints the exact category names Printables currently offers.
- **Unopinionated manifest** — exposes all Printables fields (noting required `*` fields and Printables' 120-character summary limit) without imposing editorial rules.
- **Zero Python venv boilerplate** — runs via [`uv`](https://docs.astral.sh/uv/) with inline dependencies.
- **Agent Skill ready** — includes a compact [SKILL.md](./SKILL.md) compatible with Antigravity, Claude Code, Cursor, and other `SKILL.md`-based agents.

## Requirements

- [uv](https://docs.astral.sh/uv/) (handles Python 3.12 + `playwright` + `markdown` automatically)
- Google Chrome installed (or Playwright's Chromium fallback)

## Quick Start

### 1. One-time login & calibration
```bash
./scripts/printables.sh setup
```
Sign into Printables in the Chrome window that opens. As soon as `/model/create` loads, setup automatically saves your session in `~/.printables-uploader/chrome-profile`, dumps a form map, and closes Chrome.

### 2. Initialize a manifest in your model folder
```bash
./scripts/printables.sh init /path/to/your-model
```
Edit the generated `printables.json` (see [examples/sample-model/printables.json](./examples/sample-model/printables.json) and [references/manifest-schema.md](./references/manifest-schema.md)). Run `./scripts/printables.sh categories` if you want the exact list of Printables categories.

### 3. Validate & upload as Draft
```bash
./scripts/printables.sh validate /path/to/your-model/printables.json
./scripts/printables.sh upload /path/to/your-model/printables.json
```

Example output:
```text
Opening https://www.printables.com/model/create (background) ...

=== PRINTABLES UPLOAD REPORT ===
  [OK    ] files+images  : uploaded 4
  [OK    ] cover         : cover.png
  [OK    ] title *       : Parametric Cable Clip
  [OK    ] summary *     : 54 chars
  [OK    ] category *    : Tools
  [OK    ] tags          : 4 tag(s)
  [OK    ] authorship    : original
  [OK    ] ai_generated  : false
  [OK    ] description   : 245 chars
  [OK    ] license *     : Creative Commons — Attribution — Share Alike
  [OK    ] save_draft    : saved as model 1234567
  Draft URL : https://www.printables.com/model/1234567/edit
```

`draft_url` is written back to `printables.json` so subsequent `upload` runs update the same draft unless `--new` is passed. (To replace a file with the same filename, delete the old file on Printables first or rename the new file.)

<details>
<summary>Screenshot: Printables form filled automatically from <code>examples/sample-model/printables.json</code></summary>

![Filled Printables Create Model form](./docs/demo-form.png)

</details>

### Useful flags
| Flag | Description |
|---|---|
| `--show` | Run Chrome visibly on screen instead of minimized |
| `--keep-open` | Run visibly and keep Chrome open after filling for immediate review |
| `--no-save` | Fill fields without clicking **SAVE DRAFT** |
| `--new` | Ignore any saved `draft_url` and open a fresh `/model/create` form |

## Using as an Agent Skill

Copy or symlink this folder into your skills directory:
- Cross-agent global: `~/.agents/skills/printables-publish/`
- Workspace: `.agents/skills/printables-publish/`

Then simply ask your agent to prepare or upload a model folder to Printables.

## Updating Selectors if Printables Changes Its UI

All DOM selectors live in [scripts/selectors.json](./scripts/selectors.json). If Printables updates its web UI:
```bash
./scripts/printables.sh inspect
```
Inspect `~/.printables-uploader/form_map.json` and update `scripts/selectors.json` without needing to rewrite the uploader logic.

## Printables Terms & Design Scope

This tool is built to stay within normal, personal use of Printables.com (see Prusa's [Terms of Service of Printables.com](https://www.prusa3d.com/page/terms-of-service-of-printables-com_231249/) and [General Terms and Conditions of Use](https://www.prusa3d.com/page/general-terms-and-conditions-of-use-of-the-prusa-websites_231226/)):

- **Draft-only, single model:** Never auto-publishes and does not include bulk/mass-upload features. You review and publish every draft yourself.
- **No scraping or anti-bot bypass:** Uses a standard Chrome session with your own login. It never scrapes other users' content or bypasses login/Cloudflare checks — if verification is needed, the Chrome window opens for you to handle it manually.
- **No duplicate uploads:** Saves and reuses `draft_url` on updates, skipping files and photos already on the draft.
- **Transparency fields included:** Supports Printables' `ai_generated`, `authorship`/`remix_urls`, `nsfw`, and `political` fields. You remain responsible for owning/licensing your files and labeling AI-generated geometry accurately.

## Credits

- Built with [Playwright](https://playwright.dev/) and [uv](https://docs.astral.sh/uv/).
- Inspired by the broader 3D-printing creator tooling ecosystem (such as [Positron3D/Radiation](https://github.com/Positron3D/Radiation) and [Thingport](https://github.com/TautvydasDerzinskas/Thingport)).

## License

[MIT](./LICENSE)
