# PDF Maker (standalone) — v1.9.0

## ⬇ Download the Windows app

**[Download PDFMaker.exe](https://github.com/toorturay-blip/PDF-maker/releases/download/v1.0.0/PDFMaker.exe)** — no installation, just double-click to run.
Windows SmartScreen may warn because the EXE is unsigned: **More info → Run anyway**.
Every push to `main` rebuilds the EXE on GitHub Actions and updates the release.

## Split / Share / Calendar / Perf pack (v1.9.0)
- ◫ **Split view**: two PDFs side by side (current order vs newspaper
  order), synced scrolling, swap sides, Open either as the main PDF.
- 📤 **Share menu**: Email / Google Drive / WhatsApp in one place for a
  built PDF — buttons only open the compose/share window, nothing is
  ever auto-sent; attach the PDF there (📁 Show file helps). Copy
  message / file path included.
- 🔌 **Plugin / MCP status panel**: local MCP readiness, tool list,
  copy-ready MCP + Claude Code commands, plugin folder contents
  (detected/listed only, never auto-run).
- 🚀 **Performance mode** toggle: animations/transitions/shadows off,
  fast thumbnails, instant counters — maximum speed. Remembered.
- 🤏 **Gestures** in the editor: pinch to zoom (two fingers), swipe
  ◀ ▶ to change page at fit zoom (zoomed-in drag still pans).
- 📅 **Calendar view**: month grid of day folders with built-PDF
  counts; tap a day to open it, tap today to create its folder.
- ⭐ **Favourite tools bar** in the editor: pin tools (📌 Pin current,
  or right-click any tool; right-click a favourite to unpin).
- 🔄 **Check for updates** button in Settings (plus About card), and a
  **What's new** popup on first launch after an update.

## UI pack 2 (v1.8.1)
- Page scrubber rail, category colour dots, build-time estimate,
  focus mode (F), Undo button inside toasts, auto dark following
  Windows, font-size slider, thumbnail quality Fast/Sharp toggle.

## UI pack (v1.8.0)
- 🏷 Batch rename with pattern ({paper} {page} {n} {date} {name} {pdf}) + preview.
- Filter chips: All / Blurry / Duplicate / Cut-off / Edited / Selected.
- Editor compare before/after slider, zoom slider + Fit/Width/100%/200%.
- 🕘 History panel (recent actions, undo/redo), auto-save session with
  crash restore, drag images from Explorer to add, right-click page menu.
- Compact list mode beside Pages/Grid, filename+paper multi-word search,
  live stats bar (clips / size / PDF estimate), update-ready badge,
  first-time onboarding tour (🎓 Tour replays it).

## Photoshop tools + Quick PDF (v1.7.0)
- Lightbox editor: marquee/ellipse/lasso select, magic-wand erase, brush,
  eraser, clone stamp (Alt+click source), text, highlight, redact, rectangle,
  line; brightness/contrast/saturation/sharpness/blur/gamma/levels sliders;
  filters; rotate/flip/resize; undo/redo. Edits bake into the PDF only.
- Big **⚡ Quick PDF — All Ready** button (sidebar + toolbar): one click
  builds every category PDF for the day with progress bar.
- Light UI polish: hover/press transitions, page fade-in, progress bar.

## Duplicates, quality, one-click report, Edit PDF (v1.5.0)

- **★ Importance sorting** (Sort menu): important news on top, strongest
  context first — edotco, GP/Grameenphone, Beximco, ASK, United, then
  Robi/Banglalink/Teletalk/Pride; newspaper order breaks ties. Undoable.
- **⧉ Duplicates**: finds exact copies and near duplicates (same clipping
  re-saved/resized) in the open PDF, badges the extra copies, and can
  delete all extras in one click (trash + Ctrl+Z undo, first copy kept).
- **🔍 Quality**: blur detection (sharpness score per page; blurry/soft
  flagged) plus cut-off headline detection (ink sliced by the image edge,
  per edge with a %). Flagged pages get badges and can be selected for
  review/delete. Heuristic — check flagged pages before deleting.
- **⚡ Report (one-click)**: builds every PDF for the day in importance
  order (the open PDF keeps your reorder/edits if you changed it) and
  writes `Report summary - <date>.txt` into OutputPDF with page counts,
  sizes, and duplicate/blurry/cut-off counts.
- **✎ Edit PDF**: edit a built PDF in OutputPDF — reorder, delete,
  duplicate and rotate pages, merge pages from another built PDF, save
  as an edited copy or overwrite (a `.bak` backup is kept). Page objects
  are copied, so quality/text are preserved. Encrypted PDFs and PDFs
  with object/cross-reference streams are refused with a clear message.

MCP gains the same powers: `sort_by_importance`, `find_duplicates`,
`quality_scan`, `one_click_report`, `list_output_pdfs`, `pdf_pages`,
`edit_pdf` (24 tools total).

## MCP server (v1.4.0) — let an AI drive PDF Maker

PDF Maker is also an [MCP](https://modelcontextprotocol.io) server, so an
MCP client **on the same computer** (Claude Code, Muse, …) can list
days/PDFs/images, delete/restore images (app trash, undo token), reorder
pages, build PDFs and clear the dashboard. 24 tools, no extra install:

- Windows EXE: `PDFMaker.exe --mcp`
- From source: `python pdfmaker.py --mcp` (or `python pdfmaker_mcp.py`)

Claude Code example:

```
claude mcp add pdfmaker -- "C:\path\to\PDFMaker.exe" --mcp
```

Order is never saved (same rule as the app): `move_page`/`reorder_pdf`
return the new order, pass it to `build_pdf`. Deletes go to the app trash
and come back with `restore_image` + the returned token.

Note: MCP stdio is local to the PC running PDF Maker. A cloud assistant
cannot reach it directly — that would need a tunnel/relay on the PC.

## Fits every screen (v1.3.3)

The top toolbar wraps into tidy rows on small windows instead of
clipping controls, and the sidebar collapses to an icon rail under
900px wide (☰ toggle opens it as an overlay). Works from small
1024×600 windows to ultrawide monitors, no horizontal scrolling.

## Antivirus says "virus detected"? (false positive)

**PDFMaker.exe is not a virus.** It is a Python app packed into a single
EXE with PyInstaller, and it is **not code-signed** (there is no signing
certificate), so some antivirus programs flag it heuristically — a very
common false positive for unsigned PyInstaller one-file apps. The source
is fully open in this repo (`pdfmaker.py`), and the EXE is built in the
open by GitHub Actions from that source.

What to do:

- **Windows SmartScreen** ("Windows protected your PC"): click
  **More info → Run anyway**.
- **Windows Defender / other antivirus quarantined it:** restore the file
  from quarantine/protection history and add an exclusion/allowlist entry
  for `PDFMaker.exe` (or its folder).
- **Report the false positive to Microsoft** so future builds stop being
  flagged: submit the file at
  <https://www.microsoft.com/wdsi/filesubmission> (choose "I believe this
  file should not be detected"). Other vendors have similar submission
  pages.
- The build embeds a proper Windows **version-info resource**
  (Properties → Details: PDF Maker, version, company) and is built
  **without UPX packing** — both reduce false-positive detections.
  Code signing would remove most warnings entirely, but needs a paid
  certificate, so for now SmartScreen's "Run anyway" is expected.

## Automatic updates (v1.2.0+)

Install once — after that the app updates itself. On startup it checks the
`VERSION` file in this repo; if a newer version exists, it downloads the new
`PDFMaker.exe`, swaps it in, and restarts automatically. You never download
or replace a file manually. If you have reordered pages but not saved the
PDF yet, the update waits until you Save PDF, so no work is lost. Settings →
**Check for updates** forces a check anytime. The window stays open with an
animated progress banner while downloading. Installation (v1.2.8+) is a
**rename-swap while running**: the download lands beside the app as
`PDFMaker_new.exe`, the running `PDFMaker.exe` is renamed to
`PDFMaker_old.exe` (Windows allows renaming a running EXE), the new file
takes the `PDFMaker.exe` name and is **launched directly by the old app**,
which exits only after confirming the new copy is running. The new copy
deletes `PDFMaker_old.exe` on startup. If anything fails, names are
rolled back and the old version keeps running (a PowerShell updater
remains only as fallback for folders that are not writable).
On the first launch after an update you get an "Updated to vX" confirmation;
if anything goes wrong, the log is at `%TEMP%\pdfmaker-update.log`
(Settings → **Open update log**).

**Releasing a new version:** bump `VERSION` in `pdfmaker.py` *and* the
repo-root `VERSION` file to the same new number, then push to `main`.
GitHub Actions rebuilds the EXE, and every installed copy updates itself on
next launch.


**Simple flow: today's news opens by default → pick a PDF → reorder its pages → Save PDF.** Use **Browse…** or the Recent days chips to open another day.
Pages always open in the built-in newspaper order. Nothing is built before
you reorder, and the reorder itself is never saved — **Save PDF** builds
that one PDF, in the exact order on screen, into `OutputPDF\`. That's it.

It is a single Python file (`pdfmaker.py`). When you run it, it opens in
its **own native app window** (WebView2 on Windows) — not in your browser.
The window opens sized to your monitor (at most 1400×940 and at most 92%
of the screen, centred), so it fits 1366×768 laptops, 1080p/1440p,
ultrawide and portrait screens; the layout adapts (sidebar shrinks,
toolbar wraps, grid columns reflow) with no horizontal scrolling.
The flame **app icon** (`icon.ico`) is used for the EXE, window/taskbar,
sidebar logo, favicon and the update animation.
Under the hood it uses a tiny local server on `127.0.0.1` (your own computer
only, nothing is exposed to the network). If the native window can't start
for some reason, it falls back to opening in your default browser instead
of failing. Closing the app window (or the **⏻ Quit** button) stops
everything cleanly.

Switching to Settings and back never loses your place: day folder, the PDF
you were reordering, loaded page images, and scroll positions are kept.
Reopening the app always opens **today's** day folder by default (not the last one you viewed); if today's folder doesn't exist yet it says so clearly instead of opening an older day. PDF choice, tab, zoom and view mode are remembered. If you
reorder and try to switch PDF/day or quit without saving, the app asks
first — an unbuilt reorder is never silently kept or applied later.

## View, crop & padding (v1.2.7)

**Click a page image** to pop open the **real full-resolution image**
(not the preview): Fit / 100%, mouse-wheel zoom, drag to pan,
double-click to toggle zoom, ←/→ for previous/next page, Esc to close.

In that view, **✂ Crop** lets you drag a box (8 handles + move) to cut
the page, and **▭ Padding** adds white padding (all-sides slider or
per-side %). **Apply edit** marks the card with an orange **Edited**
badge and the preview updates; the edit is baked into the PDF when you
Save PDF. Original image files are never modified, edits are undoable
(Ctrl+Z), and unsaved edits warn before switching PDF/day or quitting.
(G toggles Pages/Grid — double-click no longer does.)

## Look & feel (v1.2.7)

UI look reverted to the **v1.2.2 solid Apple style** (no glass blur,
aurora, or micro-motion), keeping all functional fixes since:
marquee select, exact hitbox drag targeting, updater restart, and
version-info build. Performance pass: smaller Grid previews (600px),
max 4 concurrent image loads, lazy/async decoding, cached marquee
rects, cheap shadows, no blur over scrolling content.

## Selecting & dragging pages (v1.2.3)

- **Drag on empty space** in the viewer to draw a blue selection box —
  every page it touches is selected (Shift/Ctrl+drag adds to the current
  selection, click empty space clears, Esc cancels). Selected pages move
  as one group: drag any of them, or use ⤒ Top / ⤓ Bottom / arrow keys.
- Each page has an **invisible hitbox exactly the size of its image**
  (from the image's real dimensions). Drop targeting uses these hitboxes
  with nearest-page snapping in the gaps, so the dashed blue gap lands
  where you point — no flicker on boundaries.
- **Colours, simplified:** blue ring = selected, dashed blue gap = where
  the page will land, pale blue ring = search match, brief green flash =
  move/save done. (The old magenta multi-select and orange search rings
  are gone.)

## New Apple-style UI (latest)

The whole app was redesigned in Apple Human Interface style: frosted-glass
**sidebar** (navigation, day folder, recent days, PDF list, main action),
large titles, grouped cards, iOS-style **switches**, segmented controls,
SF-style icons, and automatic **dark mode** following your system setting.

**Reorder** now uses the full window: a sticky toolbar (command card,
search, undo/redo, zoom, Save PDF) over a page viewer with two
modes — **☰ Pages** (full-width readable pages) and **▦ Grid**
(contact-sheet thumbnails for fast scanning). Toggle in the toolbar or
press **G**; double-click a page to switch. Your mode is remembered.

**Dragging:** grab any page by its image or header. A floating copy of the
page image follows your cursor (with page number + filename; stacked with a
count badge for multi-select), the dashed gap labelled **"→ Page N"** shows
exactly where it will land, other pages slide aside, and the viewer
auto-scrolls faster near the edge. **Esc** cancels the drag.

## Build PDFMaker.exe on Windows (one time)

1. Install **Python 3.11 or newer** from <https://www.python.org/downloads/>.
   During installation, tick **"Add python.exe to PATH"**.
2. Put these files in a folder (e.g. `Documents\PDFMaker`):
   `pdfmaker.py`, `build.bat`, `icon.ico`, `requirements.txt`.
3. Double-click **`build.bat`**. It creates a build environment, installs
   PyInstaller + Pillow + reportlab + pywebview, and builds the exe. First run needs
   internet and takes a few minutes.
4. Your exe is at **`dist\PDFMaker.exe`**. Copy it anywhere (Desktop,
   pen drive) — it is fully self-contained, no other files needed.

> The exe cannot be built on Linux/Mac for Windows — PyInstaller does not
> cross-compile — which is why this one build step runs on your PC. After
> that, you never need Python again to *run* the app.

## Run without building (any OS)

```bash
pip install -r requirements.txt
python pdfmaker.py
```

Options: `python pdfmaker.py --port 8765` (fixed port),
`--browser` (open in the default browser instead of the native window),
`--no-window` (serve only, open nothing — for testing).
Close the app window or use the **⏻ Quit** button to stop it.

## How to use

Your archive layout is expected to be:

```
<Archive folder>\
  2026\
    December\
      28-12-2026\          <- day folder
        Beximco\
          Bank\   *.jpg    <- clipping images
          Economy\ *.jpg
          ...
        OutputPDF\         <- PDFs are written here
```

1. **Settings** → set **Archive folder** to the folder containing the year
   folders (default: `Documents\Monitoring` if it exists, else your
   Documents). This powers the day chips and today's folder. If today's
   folder doesn't exist yet, the app shows the exact path it checked and
   offers a one-click **Create today's folder** button.
2. Pick a day chip (or paste/browse to any day folder), then pick a PDF
   from the sidebar list. Its pages open full-size in the built-in
   newspaper order — review them like scrolling a PDF.
3. **Reorder**: drag any page by its image or header, type `69>1` in the
   command box, use ↑ ↓ / T / B, multi-select with Ctrl/Shift+click —
   important news to Page 1. Then **💾 Save PDF** (or Ctrl+S): that PDF is
   built immediately in the order on screen, with page progress on the
   button, and saved to `OutputPDF\`. Repeat per PDF. A ✓ in the list
   marks PDFs built this session. **Default order** returns pages to
   newspaper order (undoable). The order is never stored — reopening a PDF
   always starts from newspaper order.
4. Settings also control compression, categories, newspaper order, file-name
   patterns, combined PDFs, and skipped folders — same as the NAB version.

## Where things are stored

- **Settings:** `%APPDATA%\PDFMaker\pdfmaker_config.json` on Windows
  (`~/.config/pdfmaker/` on Linux, `~/Library/Application Support/PDFMaker/`
  on macOS). Override with the `PDFMAKER_CONFIG_DIR` environment variable.
- **Page order:** not stored anywhere. Only the finished PDF is saved.
  (Old `.nab_pdf_order.json` files from earlier versions are ignored.)
- **Output:** `OutputPDF\` inside the day folder.

## Troubleshooting

- **Windows SmartScreen: "Windows protected your PC"** — the exe is unsigned
  (normal for self-built apps). Click **More info → Run anyway**.
- **Antivirus flags/slow first start** — PyInstaller one-file exes unpack to
  a temp folder on each launch and occasionally trigger false positives.
  Add an exclusion for `PDFMaker.exe` if your antivirus blocks it, and give
  the first launch a few seconds.
- **`build.bat` says Python not found** — reinstall Python and tick
  "Add python.exe to PATH", or make sure the `py` launcher is installed.
- **App window didn't open / opened in the browser instead** — the native
  window needs the Microsoft Edge **WebView2 Runtime**, which is
  preinstalled on Windows 11 and most up-to-date Windows 10 PCs. If yours
  is missing, install it free from
  <https://developer.microsoft.com/en-us/microsoft-edge/webview2/>
  ("Evergreen Standalone Installer"), then run PDFMaker.exe again. Until
  then the app still works — it automatically falls back to your browser.
  When running from Python, the console prints
  `PDF Maker running at http://127.0.0.1:<port>/` if you need the address.
- **"Today's folder not found" / "No day folders found"** — check the
  Archive folder in Settings (it should be the root containing the year
  folders, e.g. `Documents\Monitoring`, not Documents itself). The app
  auto-corrects the old Documents default to `Documents\Monitoring` when
  that folder holds the archive, recognises `YYYY/Month`, `YYYY/Mon`,
  `YYYY/MM` and `YYYY/DD-MM-YYYY` layouts, and can create today's folder
  for you from the empty-state button.
- **Browse… button does nothing** — the native dialog needs tkinter (included
  with the python.org installer). Pasting the path always works.
- **Port already in use** — only if you forced `--port`; the default picks a
  free port automatically.

## Reorder speed features

- **Command box** (sticky toolbar): type `69>1` or `69 to 1` and press Enter
  to send page 69 to position 1 — or use the *Send page __ to __* fields.
  The moved page is scrolled to and flashes green.
- **Per-page buttons:** ⤒ top, ▲ ▼, ⤓ bottom, and a `→ #` field to send
  that page to any position.
- **Multi-select:** Ctrl+click / Shift+click pages, then drag them, or use
  Top/Bottom/arrow keys — the group moves together, order preserved.
- **Undo/redo:** ↩ ↪ buttons or Ctrl+Z / Ctrl+Y (every change is undoable,
  including sorts and drags).
- **Search:** `/` focuses search; matching pages get an orange ring, Enter
  jumps to the next match. **Go to #** jumps straight to a page.
- **Sort helpers:** newspaper order, filename A–Z, reverse current.
- **Drag:** pages lift and follow the cursor, other pages slide aside to
  show the landing gap, and auto-scroll speeds up the closer you drag to
  the top/bottom edge.
- **Shortcuts:** ↑/↓ move, Ctrl+↑/↓ jump 5, T top, B bottom, Home/End,
  Ctrl+S Save PDF (build), Ctrl+Z/Y undo/redo, `/` search. The ⌨ button shows the list.

## Page image previews & cache

Page previews are served as real JPEGs and cached on disk in
`%APPDATA%\PDFMaker\preview-cache\` (next to the config file), keyed by
file path + modification time — so reopening a day is instant and the day
folder itself is never polluted. The cache keeps the newest ~3000 previews;
deleting the folder is always safe. If a page image ever fails to load you
get a visible error with a **Retry** button instead of endless "Loading…".
