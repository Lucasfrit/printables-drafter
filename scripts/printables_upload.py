#!/usr/bin/env python3
"""
Local Printables.com draft uploader (calibrated to live Printables /model/create UI).

Exposes Printables' form fields via a neutral `printables.json` manifest without
imposing content rules. Uses a persistent local Chrome profile
(~/.printables-uploader/chrome-profile).

Subcommands:
  setup                         Sign in once + automatically inspect live form DOM
  login [--no-inspect]          Alias for setup (sign in + optional auto-inspect)
  inspect [--out FILE]          Dump live form fields from Printables /model/create
  categories                    List the category names Printables currently offers
  init <model_dir> [--force]    Scan a directory and create a blank printables.json
  validate <manifest.json>      Check JSON syntax, file paths, limits, and missing * fields
  upload <manifest.json>        Fill all provided fields & upload files/images as Draft
"""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import sys
import time
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
SELECTORS_PATH = SCRIPT_DIR / "selectors.json"
STATE_DIR = Path.home() / ".printables-uploader"
CHROME_PROFILE_DIR = STATE_DIR / "chrome-profile"
DEFAULT_FORM_MAP = STATE_DIR / "form_map.json"

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".heif"}
PRINTABLES_FILE_EXTS = {
    ".3dm", ".3ds", ".3dxml", ".3mf", ".ai", ".amf", ".asm", ".bgcode", ".blend",
    ".cdr", ".csv", ".ctb", ".dwg", ".dxf", ".easm", ".f3d", ".f3z", ".factory",
    ".fcstd", ".gcode", ".iges", ".igs", ".ini", ".ino", ".ipt", ".lys", ".lyt",
    ".mitcad", ".obj", ".par", ".pdf", ".ply", ".prt", ".py", ".rsdoc", ".sc",
    ".scad", ".shape", ".shapr", ".skp", ".sl1", ".sl1s", ".sldasm", ".sldprt",
    ".slvs", ".solidcraft", ".step", ".stl", ".stp", ".studio3", ".svg", ".txt",
    ".zip", ".zpr",
}

SUMMARY_MAX = 120  # Printables' own limit (textarea maxlength)


def load_selectors() -> dict[str, Any]:
    with SELECTORS_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def resolve_manifest_path(raw: str) -> Path:
    p = Path(raw).expanduser().resolve()
    if p.is_dir():
        p = p / "printables.json"
    return p


def resolve_paths(base_dir: Path, items: list[str] | None) -> list[Path]:
    resolved: list[Path] = []
    for item in items or []:
        if not item:
            continue
        p = Path(item).expanduser()
        if not p.is_absolute():
            p = (base_dir / p).resolve()
        resolved.append(p)
    return resolved


def collect_upload_paths(data: dict[str, Any], base_dir: Path) -> list[Path]:
    """Collect images and files into a single ordered deduplicated list for Printables' unified dropzone."""
    raw_items: list[str] = []
    raw_items.extend(data.get("images") or [])

    files_val = data.get("files")
    if isinstance(files_val, list):
        raw_items.extend(files_val)
    elif isinstance(files_val, dict):
        for key in ("model_files", "print_files", "other_files"):
            raw_items.extend(files_val.get(key) or [])

    seen: set[Path] = set()
    result: list[Path] = []
    for p in resolve_paths(base_dir, raw_items):
        if p not in seen:
            seen.add(p)
            result.append(p)
    return result


def load_description(data: dict[str, Any], base_dir: Path) -> str:
    desc_file = data.get("description_file")
    if desc_file:
        fp = Path(desc_file).expanduser()
        if not fp.is_absolute():
            fp = (base_dir / fp).resolve()
        if fp.is_file():
            return fp.read_text(encoding="utf-8")
    return data.get("description") or ""


def markdown_to_html(md_text: str) -> str:
    try:
        import markdown as md_lib

        return md_lib.markdown(md_text, extensions=["tables", "fenced_code", "nl2br"])
    except Exception:
        escaped = (
            md_text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace("\n", "<br>")
        )
        return f"<p>{escaped}</p>"


# ---------------------------------------------------------------------------
# Subcommand: init
# ---------------------------------------------------------------------------
def cmd_init(args: argparse.Namespace) -> int:
    model_dir = Path(args.model_dir).expanduser().resolve()
    if not model_dir.is_dir():
        print(f"ERROR: Directory not found: {model_dir}", file=sys.stderr)
        return 1

    out_path = model_dir / "printables.json"
    if out_path.exists() and not args.force:
        print(f"Manifest already exists: {out_path} (use --force to overwrite)")
        return 0

    images: list[str] = []
    files: list[str] = []

    for p in sorted(model_dir.rglob("*")):
        if not p.is_file():
            continue
        rel_parts = p.relative_to(model_dir).parts
        if any(part.startswith(".") for part in rel_parts):
            continue
        if p.name == "printables.json":
            continue
        ext = p.suffix.lower()
        rel = str(p.relative_to(model_dir))
        if ext in IMAGE_EXTS:
            images.append(rel)
        elif ext in PRINTABLES_FILE_EXTS:
            files.append(rel)

    manifest = {
        "title": "",
        "summary": "",
        "category": "",
        "license": "",
        "description": "",
        "tags": [],
        "authorship": None,
        "remix_urls": [],
        "ai_generated": None,
        "nsfw": False,
        "political": False,
        "images": images,
        "files": files,
        "draft_url": "",
    }

    out_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Created {out_path}")
    print(f"  Images discovered: {len(images)}")
    print(f"  Files discovered : {len(files)}")
    return 0


# ---------------------------------------------------------------------------
# Subcommand: validate
# ---------------------------------------------------------------------------
def validate_manifest(manifest_path: Path) -> tuple[list[str], list[str], dict[str, Any]]:
    """Hard errors for broken JSON, missing files, duplicate basenames, or >120-char summary. Empty * fields are info."""
    errors: list[str] = []
    missing_required: list[str] = []

    if not manifest_path.is_file():
        return [f"Manifest not found: {manifest_path}"], [], {}

    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return [f"Invalid JSON in {manifest_path}: {e}"], [], {}

    base_dir = manifest_path.parent

    desc_file = data.get("description_file")
    if desc_file:
        fp = Path(desc_file).expanduser()
        if not fp.is_absolute():
            fp = (base_dir / fp).resolve()
        if not fp.is_file():
            errors.append(f"description_file not found: {fp}")

    upload_paths = collect_upload_paths(data, base_dir)
    for p in upload_paths:
        if not p.is_file():
            errors.append(f"File not found: {p}")

    n_summary = len((data.get("summary") or "").strip())
    if n_summary > SUMMARY_MAX:
        errors.append(f"summary is {n_summary} chars; Printables allows {SUMMARY_MAX}")

    names = [p.name for p in upload_paths]
    for dup in sorted({n for n in names if names.count(n) > 1}):
        errors.append(f"two files share the name {dup!r}; Printables lists files by name only")

    if not (data.get("title") or "").strip():
        missing_required.append("title (* Model name)")
    if not (data.get("summary") or "").strip():
        missing_required.append("summary (* Summary)")
    if not data.get("category"):
        missing_required.append("category (* Main category)")
    if not (data.get("license") or "").strip():
        missing_required.append("license (* License)")

    return errors, missing_required, data


def cmd_validate(args: argparse.Namespace) -> int:
    manifest_path = resolve_manifest_path(args.manifest)
    errors, missing_required, data = validate_manifest(manifest_path)

    if errors:
        print("ERRORS:")
        for e in errors:
            print(f"  - {e}")
        return 1

    base_dir = manifest_path.parent
    upload_paths = collect_upload_paths(data, base_dir)
    print(f"OK: {manifest_path}")
    print(f"  Title  : {data.get('title') or '(empty)'}")
    print(f"  Summary: {len((data.get('summary') or '').strip())}/{SUMMARY_MAX} chars")
    print(f"  Files  : {len(upload_paths)} total (images + files)")
    if missing_required:
        print("  Note — Printables required (*) fields currently empty:")
        for m in missing_required:
            print(f"    - {m}")
    return 0


# ---------------------------------------------------------------------------
# Browser helpers
# ---------------------------------------------------------------------------
def has_system_chrome() -> bool:
    sys_name = platform.system()
    if sys_name == "Darwin":
        return Path("/Applications/Google Chrome.app").exists()
    if sys_name == "Linux":
        return bool(shutil.which("google-chrome") or shutil.which("google-chrome-stable"))
    if sys_name == "Windows":
        candidates = [
            Path("C:/Program Files/Google/Chrome/Application/chrome.exe"),
            Path("C:/Program Files (x86)/Google/Chrome/Application/chrome.exe"),
        ]
        return any(c.exists() for c in candidates)
    return False


def set_window_state(context: Any, page: Any, minimized: bool) -> None:
    try:
        cdp = context.new_cdp_session(page)
        win = cdp.send("Browser.getWindowForTarget")
        win_id = win["windowId"]
        if minimized:
            cdp.send("Browser.setWindowBounds", {"windowId": win_id, "bounds": {"windowState": "minimized"}})
        else:
            cdp.send(
                "Browser.setWindowBounds",
                {"windowId": win_id, "bounds": {"windowState": "normal", "left": 80, "top": 80, "width": 1440, "height": 960}},
            )
    except Exception:
        pass


def launch_chrome(playwright: Any, background: bool = False):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    CHROME_PROFILE_DIR.mkdir(parents=True, exist_ok=True)

    args = ["--disable-blink-features=AutomationControlled"]
    if background:
        args.append("--window-position=-32000,-32000")

    launch_kwargs: dict[str, Any] = {
        "user_data_dir": str(CHROME_PROFILE_DIR),
        "headless": False,
        "viewport": {"width": 1440, "height": 960},
        "args": args,
    }
    if has_system_chrome():
        launch_kwargs["channel"] = "chrome"

    context = playwright.chromium.launch_persistent_context(**launch_kwargs)
    page = context.pages[0] if context.pages else context.new_page()
    if background:
        set_window_state(context, page, minimized=True)
    return context, page


def is_login_required(page: Any) -> bool:
    url = page.url.lower()
    if "login" in url or "account.prusa3d.com" in url or "/auth" in url:
        return True
    try:
        if page.locator("input[type='password']").first.is_visible(timeout=500):
            return True
    except Exception:
        pass
    return False


def is_create_form_ready(page: Any, selectors: dict[str, Any]) -> bool:
    try:
        return page.locator(selectors["fields"]["title"][0]).first.is_visible(timeout=500)
    except Exception:
        return False


def wait_for_user_login_if_needed(
    context: Any,
    page: Any,
    target_url: str,
    selectors: dict[str, Any],
    timeout_s: int = 300,
    reminimize: bool = False,
) -> bool:
    if not is_login_required(page) and (is_create_form_ready(page, selectors) or "/model/" in page.url.lower()):
        return True

    set_window_state(context, page, minimized=False)
    print("\n[ACTION REQUIRED] Sign into Printables in the open Chrome window.")
    print(f"Waiting automatically up to {timeout_s}s for the Printables form to load...")

    deadline = time.time() + timeout_s
    while time.time() < deadline:
        time.sleep(1.5)
        try:
            if len(context.pages) == 0:
                return False
            url = page.url.lower()
            if "printables.com" in url and not is_login_required(page):
                if target_url and "/model/" not in url:
                    page.goto(target_url, wait_until="domcontentloaded", timeout=30000)
                    time.sleep(2)
                if is_create_form_ready(page, selectors):
                    print("Login detected and form is ready.")
                    if reminimize:
                        set_window_state(context, page, minimized=True)
                    return True
        except Exception:
            return False
    return False


# ---------------------------------------------------------------------------
# Subcommand: inspect / setup / login / categories
# ---------------------------------------------------------------------------
INSPECT_JS = """
() => {
  const clean = (s) => (s || '').replace(/\\s+/g, ' ').trim().slice(0, 140);
  const labelFor = (el) => {
    if (el.id) {
      const lbl = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (lbl) return clean(lbl.innerText);
    }
    const parentLabel = el.closest('label');
    if (parentLabel) return clean(parentLabel.innerText);
    const aria = el.getAttribute('aria-label');
    if (aria) return clean(aria);
    let p = el.parentElement;
    for (let i = 0; i < 3 && p; i++) {
      const lbl = p.querySelector('label, h2, h3, h4, .label');
      if (lbl && lbl !== el && clean(lbl.innerText)) return clean(lbl.innerText);
      p = p.parentElement;
    }
    return '';
  };
  const describe = (el) => {
    const rect = el.getBoundingClientRect();
    return {
      tag: el.tagName.toLowerCase(),
      type: el.getAttribute('type') || '',
      name: el.getAttribute('name') || '',
      id: el.id || '',
      placeholder: el.getAttribute('placeholder') || '',
      accept: el.getAttribute('accept') || '',
      multiple: el.hasAttribute('multiple'),
      classes: clean(typeof el.className === 'string' ? el.className : ''),
      label: labelFor(el),
      text: clean(el.innerText || el.value || ''),
      visible: rect.width > 0 && rect.height > 0,
    };
  };
  return {
    url: window.location.href,
    title: document.title,
    inputs: Array.from(document.querySelectorAll('input, textarea, select')).map(describe),
    contenteditables: Array.from(document.querySelectorAll('[contenteditable="true"]')).map(describe),
    buttons: Array.from(document.querySelectorAll('button'))
      .map(describe)
      .filter(b => b.visible && (b.text || b.label || b.id)),
  };
}
"""


def dump_form_map(page: Any, out_path: Path) -> dict[str, Any]:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot = page.evaluate(INSPECT_JS)
    out_path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Saved form map to: {out_path}")
    print(f"  URL    : {snapshot.get('url')}")
    print(f"  Inputs : {len(snapshot.get('inputs', []))}")
    print(f"  Editors: {len(snapshot.get('contenteditables', []))}")
    print(f"  Buttons: {len(snapshot.get('buttons', []))}")
    return snapshot


def cmd_setup(args: argparse.Namespace) -> int:
    from playwright.sync_api import sync_playwright

    selectors = load_selectors()
    target_url = selectors["create_url"]
    out_path = Path(args.out).expanduser().resolve() if getattr(args, "out", None) else DEFAULT_FORM_MAP
    do_inspect = not getattr(args, "no_inspect", False)

    print(f"Opening Chrome with persistent profile: {CHROME_PROFILE_DIR}")
    print("Sign into Printables if prompted — setup will automatically finish once /model/create loads.")

    with sync_playwright() as p:
        context, page = launch_chrome(p, background=False)
        try:
            page.goto(target_url, wait_until="domcontentloaded", timeout=45000)
            time.sleep(2.5)
            if not wait_for_user_login_if_needed(context, page, target_url, selectors, timeout_s=300):
                print("ERROR: Setup did not detect a logged-in Printables form in time.", file=sys.stderr)
                return 1
            time.sleep(1.5)
            if do_inspect:
                dump_form_map(page, out_path)
            print(f"Setup complete. Session saved in {CHROME_PROFILE_DIR}")
        finally:
            try:
                context.close()
            except Exception:
                pass
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    from playwright.sync_api import sync_playwright

    selectors = load_selectors()
    out_path = Path(args.out).expanduser().resolve() if args.out else DEFAULT_FORM_MAP
    target_url = args.url or selectors["create_url"]
    background = not args.show

    with sync_playwright() as p:
        context, page = launch_chrome(p, background=background)
        try:
            page.goto(target_url, wait_until="domcontentloaded", timeout=45000)
            time.sleep(2.5)
            if not wait_for_user_login_if_needed(context, page, target_url, selectors, reminimize=background):
                print("ERROR: Login did not complete in time.", file=sys.stderr)
                return 1
            time.sleep(1.5)
            dump_form_map(page, out_path)
        finally:
            try:
                context.close()
            except Exception:
                pass
    return 0


def cmd_categories(args: argparse.Namespace) -> int:
    from playwright.sync_api import sync_playwright

    selectors = load_selectors()
    with sync_playwright() as p:
        context, page = launch_chrome(p, background=True)
        try:
            page.goto(selectors["create_url"], wait_until="domcontentloaded", timeout=45000)
            time.sleep(2.5)
            if not wait_for_user_login_if_needed(context, page, selectors["create_url"], selectors, reminimize=True):
                print("ERROR: Login required. Run `printables.sh setup` first.", file=sys.stderr)
                return 1
            loc, _ = find_first(page, selectors["fields"]["category_trigger"])
            if not loc:
                print("ERROR: category dropdown not found.", file=sys.stderr)
                return 1
            loc.click()
            time.sleep(0.8)
            print("\n".join(t.strip() for t in page.locator(selectors["fields"]["dropdown_option"]).all_inner_texts() if t.strip()))
        finally:
            try:
                context.close()
            except Exception:
                pass
    return 0


# ---------------------------------------------------------------------------
# Form-filling core
# ---------------------------------------------------------------------------
def find_first(page: Any, candidate_selectors: list[str], require_visible: bool = True):
    for sel in candidate_selectors:
        try:
            loc = page.locator(sel).first
            if loc.count() == 0:
                continue
            if require_visible and not loc.is_visible(timeout=800):
                continue
            return loc, sel
        except Exception:
            continue
    return None, None


def fill_tiptap(page: Any, loc: Any, md_text: str, html_text: str) -> bool:
    """Replace the whole description. Returns False if the editor does not end up with just this text."""
    select_all = "Meta+A" if platform.system() == "Darwin" else "Control+A"
    loc.click()
    for _ in range(3):
        if not loc.inner_text().strip():
            break
        page.keyboard.press(select_all)
        time.sleep(0.2)
        page.keyboard.press("Backspace")
        time.sleep(0.2)
    pasted = loc.evaluate(
        """(el, payload) => {
            try {
              el.focus();
              const dt = new DataTransfer();
              dt.setData('text/html', payload.html);
              dt.setData('text/plain', payload.text);
              const evt = new ClipboardEvent('paste', {
                clipboardData: dt,
                bubbles: true,
                cancelable: true
              });
              el.dispatchEvent(evt);
              return el.innerText.trim().length > 0;
            } catch (e) {
              return false;
            }
        }""",
        {"html": html_text, "text": md_text},
    )
    if not pasted:
        page.keyboard.press(select_all)
        page.keyboard.insert_text(md_text)
        return True
    time.sleep(0.3)
    letters = lambda s: "".join(c for c in s if c.isalnum())
    expected = loc.evaluate(
        "(el, html) => new DOMParser().parseFromString(html, 'text/html').body.textContent", html_text
    )
    return letters(loc.inner_text()) == letters(expected)


def select_dropdown_option(page: Any, trigger_loc: Any, option_selector: str, candidates: list[str]) -> tuple[bool, str]:
    trigger_loc.click()
    time.sleep(0.6)
    options = page.locator(option_selector)
    count = options.count()
    for target in candidates:
        t_low = target.strip().lower()
        if not t_low:
            continue
        for i in range(count):
            opt = options.nth(i)
            try:
                if not opt.is_visible():
                    continue
                txt = opt.inner_text().strip()
                if txt.lower() == t_low:
                    opt.click()
                    time.sleep(0.3)
                    return True, txt
            except Exception:
                continue
    for target in candidates:
        t_low = target.strip().lower()
        if not t_low:
            continue
        for i in range(count):
            opt = options.nth(i)
            try:
                if not opt.is_visible():
                    continue
                txt = opt.inner_text().strip()
                if t_low in txt.lower():
                    opt.click()
                    time.sleep(0.3)
                    return True, txt
            except Exception:
                continue
    page.keyboard.press("Escape")
    return False, f"no option matched {candidates}"


def wait_for_uploads_complete(page: Any, timeout_s: int = 180) -> None:
    """Wait until queued file uploads appear settled before clicking SAVE DRAFT."""
    time.sleep(2.0)
    deadline = time.time() + timeout_s
    stable_ticks = 0
    while time.time() < deadline:
        busy = page.evaluate(
            """() => {
                const indicators = document.querySelectorAll(
                    'progress, [role="progressbar"], .upload-progress, [class*="uploading"], [class*="progress-bar"]'
                );
                for (const el of indicators) {
                    if (el.offsetParent !== null) return true;
                }
                const saveBtn = Array.from(document.querySelectorAll('button'))
                    .find(b => /save draft/i.test(b.innerText || ''));
                if (saveBtn && saveBtn.disabled) return true;
                return false;
            }"""
        )
        if not busy:
            stable_ticks += 1
            if stable_ticks >= 2:
                return
        else:
            stable_ticks = 0
        time.sleep(1.0)


def listed_photos(page: Any) -> list[str]:
    """File stems of the photos in the form, in display order (first = cover)."""
    return page.evaluate(
        """() => Array.from(document.querySelectorAll('.images .image img'))
            .map(i => decodeURIComponent((i.src || '').split('/').pop() || '').replace(/\\.[^.]+$/, '').toLowerCase())"""
    )


def listed_files(page: Any) -> set[str]:
    """Names of the non-image files in the form. Printables shows name and extension separately."""
    return set(
        page.evaluate(
            """() => Array.from(document.querySelectorAll('.print-file-name-input')).map(w =>
                ((w.querySelector('input')?.value || '') + (w.querySelector('.input-group-text')?.innerText || '')).trim().toLowerCase())"""
        )
    )


def photo_stem(path: Path) -> str:
    return path.stem.lower()


def upload_files(page: Any, selectors: dict[str, Any], paths: list[Path], existing: bool) -> tuple[str, str]:
    """Upload what the form does not list yet. Photos go one at a time so order is preserved."""
    sel = selectors["fields"]["files_dropzone"]
    photos = [p for p in paths if p.suffix.lower() in IMAGE_EXTS]
    others = [p for p in paths if p.suffix.lower() not in IMAGE_EXTS]
    have_photos = set(listed_photos(page)) if existing else set()
    have_files = listed_files(page) if existing else set()
    new_photos = [p for p in photos if photo_stem(p) not in have_photos]
    new_others = [p for p in others if p.name.lower() not in have_files]

    def send(batch: list[Path], done: Any, timeout_s: int) -> bool:
        loc, _ = find_first(page, sel, require_visible=False)
        if not loc:
            return False
        loc.set_input_files([str(p) for p in batch])
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            if done():
                return True
            time.sleep(0.5)
        return False

    for p in new_photos:
        n = len(listed_photos(page))
        if not send([p], lambda: len(listed_photos(page)) > n, 90):
            return "MANUAL", f"photo did not appear: {p.name}"
    if new_others:
        want = {p.name.lower() for p in new_others}
        if not send(new_others, lambda: want <= listed_files(page), 300):
            return "MANUAL", "files did not appear: " + ", ".join(sorted(want - listed_files(page)))
    sent = len(new_photos) + len(new_others)
    skipped = len(paths) - sent
    return "OK", f"uploaded {sent}" + (f", {skipped} already in the draft" if skipped else "")


def ensure_cover(page: Any, first_photo: Path) -> tuple[str, str]:
    stem = photo_stem(first_photo)
    photos = listed_photos(page)
    if stem not in photos:
        return "MANUAL", f"{first_photo.name} not found among the photos"
    item = page.locator(".images .image").nth(photos.index(stem))
    if item.locator("button.cover-btn.set").count():
        item.scroll_into_view_if_needed()
        item.hover()
        time.sleep(0.3)
        btn = item.locator("button.cover-btn.set").first
        try:
            btn.click(timeout=3000)
        except Exception:
            btn.evaluate("(el) => el.click()")
        time.sleep(0.8)
        photos = listed_photos(page)
        item = page.locator(".images .image").nth(photos.index(stem))
    is_cover = item.locator("span.cover-btn").count() > 0
    return ("OK" if is_cover else "MANUAL"), first_photo.name


def upload_one_manifest(
    context: Any,
    page: Any,
    manifest_path: Path,
    data: dict[str, Any],
    missing_required: list[str],
    selectors: dict[str, Any],
    *,
    force_new: bool = False,
    no_save: bool = False,
    background: bool = True,
) -> tuple[bool, str, list[tuple[str, str, str]]]:
    base_dir = manifest_path.parent
    fields = selectors["fields"]
    option_sel = fields["dropdown_option"]

    target_url = selectors["create_url"] if force_new else ((data.get("draft_url") or "").strip() or selectors["create_url"])

    title = (data.get("title") or "").strip()
    summary = (data.get("summary") or "").strip()
    desc_md = load_description(data, base_dir).strip()
    tags = [str(t).strip() for t in (data.get("tags") or []) if str(t).strip()]
    category = data.get("category")
    license_raw = (data.get("license") or "").strip()
    authorship = data.get("authorship")
    if authorship is None and data.get("is_remix") is True:
        authorship = "remix"
    remix_urls = [str(u).strip() for u in (data.get("remix_urls") or []) if str(u).strip()]
    ai_generated = data.get("ai_generated")
    nsfw = data.get("nsfw")
    political = data.get("political")
    upload_paths = collect_upload_paths(data, base_dir)

    report: list[tuple[str, str, str]] = []

    print(f"Opening {target_url} ({'background' if background else 'visible'}) ...")
    page.goto(target_url, wait_until="domcontentloaded", timeout=45000)
    time.sleep(2.5)

    if not wait_for_user_login_if_needed(context, page, target_url, selectors, reminimize=background):
        return False, "login required", report

    try:
        page.locator(fields["title"][0]).wait_for(timeout=15000)
    except Exception:
        time.sleep(2)

    # 1. Files & Images (unified dropzone)
    if upload_paths:
        status, detail = upload_files(page, selectors, upload_paths, existing=target_url != selectors["create_url"])
        report.append(("files+images", status, detail))
        first_photo = next((p for p in upload_paths if p.suffix.lower() in IMAGE_EXTS), None)
        if first_photo:
            report.append(("cover", *ensure_cover(page, first_photo)))
    else:
        report.append(("files+images", "SKIP", "none provided"))

    # 2. Model name (*)
    if title:
        loc, _ = find_first(page, fields["title"])
        if loc:
            loc.fill(title)
            report.append(("title *", "OK", title))
        else:
            report.append(("title *", "MANUAL", "input not found"))
    else:
        report.append(("title *", "SKIP", "empty"))

    # 3. Summary (*)
    if summary:
        loc, _ = find_first(page, fields["summary"])
        if loc:
            loc.fill(summary)
            report.append(("summary *", "OK", f"{len(summary)} chars"))
        else:
            report.append(("summary *", "MANUAL", "textarea not found"))
    else:
        report.append(("summary *", "SKIP", "empty"))

    # 4. Main category (*)
    if category:
        cat_list = category if isinstance(category, list) else [c.strip() for c in str(category).split(">")]
        candidates = list(reversed([c for c in cat_list if c]))
        loc, _ = find_first(page, fields["category_trigger"])
        if loc:
            ok, msg = select_dropdown_option(page, loc, option_sel, candidates)
            report.append(("category *", "OK" if ok else "MANUAL", msg))
        else:
            report.append(("category *", "MANUAL", f"select {category}"))
    else:
        report.append(("category *", "SKIP", "empty"))

    # 5. Additional tags (space-separated in Printables)
    if tags:
        loc, _ = find_first(page, fields["tags_input"])
        if loc:
            present = loc.evaluate("(el) => (el.closest('.form-group') || el.parentElement.parentElement).innerText.toLowerCase()").split()
            for tag in tags:
                clean_tag = tag.replace(" ", "") if " " in tag else tag
                if clean_tag.lower() in present:
                    continue
                loc.click()
                loc.type(clean_tag, delay=20)
                loc.press("Space")
                time.sleep(0.15)
            report.append(("tags", "OK", f"{len(tags)} tag(s)"))
        else:
            report.append(("tags", "MANUAL", ", ".join(tags)))
    else:
        report.append(("tags", "SKIP", "none provided"))

    # 6. Authorship (original / remix / reupload) + optional remix URLs
    if authorship:
        auth_key = str(authorship).strip().lower()
        auth_label = selectors["radio_labels"]["authorship"].get(auth_key)
        if auth_label:
            try:
                page.locator("label", has_text=auth_label).first.click()
                time.sleep(0.5)
                report.append(("authorship", "OK", auth_key))
            except Exception as e:
                report.append(("authorship", "MANUAL", f"{auth_key} ({e})"))
        else:
            report.append(("authorship", "MANUAL", f"unknown value '{authorship}'"))

        if auth_key == "remix" and remix_urls:
            rloc, _ = find_first(page, fields["remix_url_input"])
            if rloc:
                linked = 0
                for url in remix_urls:
                    rloc.fill(url)
                    time.sleep(0.6)
                    btn, _ = find_first(page, fields["remix_link_button"])
                    if btn:
                        btn.click()
                        time.sleep(0.6)
                    else:
                        rloc.press("Enter")
                        time.sleep(0.6)
                    linked += 1
                report.append(("remix_urls", "OK", f"linked {linked} URL(s)"))
            else:
                report.append(("remix_urls", "MANUAL", ", ".join(remix_urls)))

    # 7. AI-assisted radio (true / false)
    if ai_generated is not None:
        ai_key = "true" if bool(ai_generated) else "false"
        ai_label = selectors["radio_labels"]["ai_generated"][ai_key]
        try:
            page.locator("label", has_text=ai_label).first.click()
            time.sleep(0.3)
            report.append(("ai_generated", "OK", ai_key))
        except Exception as e:
            report.append(("ai_generated", "MANUAL", f"{ai_key} ({e})"))

    # 8. Content flags (NSFW / Political)
    for flag_key, flag_val in (("nsfw", nsfw), ("political", political)):
        if flag_val is True:
            lbl = selectors["checkbox_labels"][flag_key]
            try:
                page.locator("label", has_text=lbl).first.click()
                time.sleep(0.2)
                report.append((flag_key, "OK", "checked"))
            except Exception as e:
                report.append((flag_key, "MANUAL", str(e)))

    # 9. Description (Tiptap / ProseMirror)
    if desc_md:
        loc, _ = find_first(page, fields["description"])
        if loc:
            clean = fill_tiptap(page, loc, desc_md, markdown_to_html(desc_md))
            report.append(("description", "OK" if clean else "MANUAL", f"{len(desc_md)} chars" if clean else "text in the editor differs from the manifest"))
        else:
            report.append(("description", "MANUAL", "editor not found"))
    else:
        report.append(("description", "SKIP", "empty"))

    # 10. License (*)
    if license_raw:
        aliases = selectors.get("license_aliases", {})
        mapped = next((v for k, v in aliases.items() if k.lower() == license_raw.lower()), None)
        candidates = [c for c in [mapped, license_raw] if c]
        loc, _ = find_first(page, fields["license_trigger"])
        if loc:
            ok, msg = select_dropdown_option(page, loc, option_sel, candidates)
            report.append(("license *", "OK" if ok else "MANUAL", msg))
        else:
            report.append(("license *", "MANUAL", license_raw))
    else:
        report.append(("license *", "SKIP", "empty"))

    if upload_paths:
        wait_for_uploads_complete(page)

    # 11. Save Draft
    saved_id = ""
    if not no_save:
        save_loc, _ = find_first(page, fields["save_draft_button"])
        if save_loc:
            try:
                # Printables stays on /model/create after saving, so the model id is read from the GraphQL response.
                with page.expect_response(
                    lambda r: r.request.method == "POST"
                    and any(op in (r.request.post_data or "")[:200] for op in ("ModelUpdate", "ModelCreate")),
                    timeout=60000,
                ) as info:
                    save_loc.click()
                answer = next(iter((info.value.json().get("data") or {}).values()), None) or {}
                saved_id = str((answer.get("output") or {}).get("id") or "")
                if answer.get("ok") and saved_id:
                    report.append(("save_draft", "OK", f"saved as model {saved_id}"))
                else:
                    saved_id = ""
                    report.append(("save_draft", "MANUAL", f"rejected: {json.dumps(answer.get('errors') or answer)[:300]}"))
            except Exception as e:
                report.append(("save_draft", "MANUAL", f"click SAVE DRAFT ({e})"))
        else:
            report.append(("save_draft", "MANUAL", "SAVE DRAFT button not found"))

    final_url = f"https://www.printables.com/model/{saved_id}/edit" if saved_id else page.url
    if saved_id:
        data["draft_url"] = final_url
        manifest_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print("\n=== PRINTABLES UPLOAD REPORT ===")
    for field_name, status, detail in report:
        print(f"  [{status:6}] {field_name:13} : {detail}")
    print(f"  Draft URL : {final_url}")
    if missing_required:
        print(f"  Empty (*) fields: {', '.join(missing_required)}")

    problems = [name for name, status, _ in report if status == "MANUAL"]
    if problems:
        print(f"  NEEDS ATTENTION: {', '.join(problems)}")
    return not problems, final_url, report


# ---------------------------------------------------------------------------
# Subcommand: upload
# ---------------------------------------------------------------------------
def cmd_upload(args: argparse.Namespace) -> int:
    from playwright.sync_api import sync_playwright

    manifest_path = resolve_manifest_path(args.manifest)
    errors, missing_required, data = validate_manifest(manifest_path)
    if errors:
        print("Manifest validation failed:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1

    selectors = load_selectors()
    keep_open = bool(args.keep_open)
    background = not (args.show or keep_open)

    with sync_playwright() as p:
        context, page = launch_chrome(p, background=background)
        try:
            ok, _, report = upload_one_manifest(
                context,
                page,
                manifest_path,
                data,
                missing_required,
                selectors,
                force_new=bool(args.new),
                no_save=bool(args.no_save),
                background=background,
            )
            if not ok:
                hint = "Login required. Run `printables.sh setup` first." if not report else "Some fields were not filled; see the report."
                print(f"ERROR: {hint}", file=sys.stderr)
                if not keep_open:
                    return 1

            if keep_open:
                print("\nChrome left open for review. Close Chrome (or press Ctrl+C) when done.")
                try:
                    while len(context.pages) > 0:
                        time.sleep(1)
                except KeyboardInterrupt:
                    pass
        finally:
            try:
                context.close()
            except Exception:
                pass
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Printables.com local draft uploader")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_setup = sub.add_parser("setup", help="Sign into Printables once and automatically inspect live form DOM")
    p_setup.add_argument("--no-inspect", action="store_true", help="Skip saving form_map.json after login")
    p_setup.add_argument("--out", help=f"Optional form_map.json output path (default: {DEFAULT_FORM_MAP})")

    p_login = sub.add_parser("login", help="Alias for setup (sign in + auto-inspect)")
    p_login.add_argument("--no-inspect", action="store_true", help="Skip saving form_map.json after login")
    p_login.add_argument("--out", help=f"Optional form_map.json output path (default: {DEFAULT_FORM_MAP})")

    p_inspect = sub.add_parser("inspect", help="Dump live DOM form fields from Printables /model/create")
    p_inspect.add_argument("--url", help="Optional URL to inspect (defaults to /model/create)")
    p_inspect.add_argument("--out", help=f"Output JSON path (default: {DEFAULT_FORM_MAP})")
    p_inspect.add_argument("--show", action="store_true", help="Show Chrome window instead of running minimized")

    sub.add_parser("categories", help="List the category names Printables currently offers")

    p_init = sub.add_parser("init", help="Scan a model directory and scaffold printables.json")
    p_init.add_argument("model_dir", help="Path to model folder")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing printables.json")

    p_val = sub.add_parser("validate", help="Check manifest JSON, file paths, limits, and empty (*) fields")
    p_val.add_argument("manifest", help="Path to printables.json or model directory")

    p_up = sub.add_parser("upload", help="Fill Printables form & upload files/images from printables.json as Draft")
    p_up.add_argument("manifest", help="Path to printables.json or model directory")
    p_up.add_argument("--new", action="store_true", help="Ignore saved draft_url and open /model/create")
    p_up.add_argument("--no-save", action="store_true", help="Fill fields without clicking SAVE DRAFT")
    p_up.add_argument("--show", action="store_true", help="Show Chrome window instead of running minimized in background")
    p_up.add_argument("--keep-open", action="store_true", help="Show Chrome and keep it open after filling for manual review")

    args = parser.parse_args()
    return {
        "setup": cmd_setup,
        "login": cmd_setup,
        "inspect": cmd_inspect,
        "categories": cmd_categories,
        "init": cmd_init,
        "validate": cmd_validate,
        "upload": cmd_upload,
    }[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
