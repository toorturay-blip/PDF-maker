#!/usr/bin/env python3
# pdfmaker.py — Standalone PDF Maker (single file).
# Builds "news media monitoring report" PDFs from a day folder of newspaper
# clipping images: longest-name-first newspaper sort, combined groups,
# per-subfolder PDFs, smart compression, and a Reorder tab to put important
# news first (drag / arrow keys; order saved per day folder).
#
# Runs a tiny local web server on 127.0.0.1 and shows the UI in its own
# native desktop window (pywebview / WebView2 on Windows) -- no browser.
# If the native window is unavailable it falls back to the default browser;
# --browser forces browser mode, --no-window serves headless (testing).
# Dependencies: Pillow + reportlab + pywebview. Package to PDFMaker.exe with
# build.bat (PyInstaller --onefile); the UI is embedded below, so the exe
# needs no extra data files.
import os
import re
import io
import sys
import json
import time
import logging
import threading
import datetime as _dt
import base64
import hashlib
import concurrent.futures

def _config_dir():
    """Per-user config folder. PDFMAKER_CONFIG_DIR env var overrides (testing)."""
    override = os.environ.get("PDFMAKER_CONFIG_DIR")
    if override:
        return override
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "PDFMaker")
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/PDFMaker")
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "pdfmaker")


def _default_base_root():
    docs = os.path.join(os.path.expanduser("~"), "Documents")
    return docs if os.path.isdir(docs) else os.path.expanduser("~")


CONFIG_FILE = os.path.join(_config_dir(), "pdfmaker_config.json")

# Custom news order (important news first), set from the Reorder tab.
# Stored inside each day folder, keyed by output PDF name, image paths
# relative to the day folder so the folder can be moved/renamed safely:
#   { "<pdf name>": ["Beximco/Bank/Daily Star 1.jpg", ...], ... }
ORDER_FILE = ".nab_pdf_order.json"
IMAGE_EXTS = (".jpg", ".jpeg", ".png")

DEFAULT_CONFIG = {
    "sort_order": ["Daily Star", "TBS", "Financial Express", "Daily Observer", "Dhaka Tribune", "New Age", "Daily Sun",
                   "New Nation", "Asian Age", "Bangladesh Today", "TOB", "Prothom Alo", "Samakal", "Ittefaq", "Jugantor",
                   "Kaler Kantha", "Janakantha", "Naya Diganta", "Daily Inqilab", "Bonik Barta", "Bangladesh Pratidin",
                   "Sangbad", "Jaijaidin", "Manabzamin", "Amader Shomoy", "Sharebiz", "Ajker Patrika",
                   "Protidiner Bangladesh", "Shomoyer Alo", "Pratidiner Sangbad", "Desh Rupantor", "Kalbela",
                   "Rupali Bangladesh", "Khoborer Kagoj", "Amardesh", "Alokito Bangladesh"],
    "custom_names": {
        "Bank": "Bank news media monitoring report on {date}",
        "Economy": "Economy news media monitoring report on {date}",
        "Finance": "Finance news media monitoring report on {date}",
        "LPG": "LPG news media monitoring report on {date}",
        "LNG": "LNG news media monitoring report on {date}",
        "Power": "Power news media monitoring report on {date}",
    },
    "combined_groups": {
        "Banking & Finance news media monitoring report on {date}": ["Bank", "Economy", "Finance"],
        "Power, Energy & Mineral news media monitoring report on {date}": ["LPG", "LNG", "Power"],
    },
    "categories_to_process": ["Beximco", "Mineral", "Pride Group", "United Group"],
    "generic_pattern": "{folder} news media monitoring report on {date}.pdf",
    "blacklist": ["Old_Data", "Temp", "Backup", "OutputPDF"],
    "group_only": ["Economy", "Finance", "LPG"],
    "auto_open": True,
    "compress_enabled": True,
    "smart_compression": True,
    "manual_quality": 65,
    "base_root": "",  # archive root (YYYY/Month/DD-MM-YYYY); "" = Documents
    "ui_state": {},   # last day folder / PDF / tab / zoom, restored on reopen
}


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        if os.path.exists(CONFIG_FILE):
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                cfg.update({k: v for k, v in saved.items() if v is not None})
    except Exception as e:
        logging.error(f"pdfmaker.load_config: {e}")
    if not cfg.get("base_root"):
        cfg["base_root"] = _default_base_root()
    return cfg


def save_config(cfg):
    try:
        os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=4, ensure_ascii=False)
        return True
    except Exception as e:
        logging.error(f"pdfmaker.save_config: {e}")
        return False


def detect_date(folder):
    m = re.search(r"\d{2}-\d{2}-\d{4}", folder)
    if not m:
        return folder
    try:
        return _dt.datetime.strptime(m.group(0), "%d-%m-%Y").strftime("%B %d, %Y")
    except Exception:
        return m.group(0)


def make_sorter(sort_order):
    ranked = sorted(((n.lower().replace("_", " ").replace("-", " "), i) for i, n in enumerate(sort_order) if n.strip()),
                    key=lambda t: len(t[0]), reverse=True)

    def get_sort(path):
        base = os.path.basename(path).lower().replace("_", " ").replace("-", " ")
        for name, idx in ranked:
            if name in base:
                return (idx, os.path.basename(path).lower())
        return (999, os.path.basename(path).lower())
    return get_sort


def _images_in(folder):
    try:
        return [os.path.join(folder, f) for f in os.listdir(folder) if f.lower().endswith(IMAGE_EXTS)]
    except OSError:
        return []


def _rel(day_folder, path):
    """Path relative to the day folder, forward slashes (stable in JSON)."""
    return os.path.relpath(path, day_folder).replace(os.sep, "/")


def load_orders(day_folder):
    """{pdf_name: [relative image paths]} saved for this day, {} if none/bad."""
    try:
        with open(os.path.join(day_folder, ORDER_FILE), "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return {str(k): [str(p) for p in v] for k, v in data.items() if isinstance(v, list)}
    except Exception:
        pass
    return {}


def save_orders(day_folder, orders):
    """Write the order file atomically; remove it when no orders remain."""
    path = os.path.join(day_folder, ORDER_FILE)
    try:
        if not orders:
            if os.path.exists(path):
                os.remove(path)
            return True
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(orders, f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
        return True
    except Exception as e:
        logging.error(f"pdfmaker.save_orders: {e}")
        return False


def apply_order(images, day_folder, pdf_name, orders):
    """Saved-order images first (exact sequence), the rest keep the order
    they arrived in (newspaper sort). Deleted files in the saved order and
    duplicates are ignored."""
    saved = orders.get(pdf_name) if orders else None
    if not saved:
        return images
    by_rel = {}
    for p in images:
        by_rel.setdefault(_rel(day_folder, p).lower(), p)
    out, used = [], set()
    for rel in saved:
        p = by_rel.get(str(rel).replace("\\", "/").lower())
        if p is not None and p not in used:
            out.append(p)
            used.add(p)
    out.extend(p for p in images if p not in used)
    return out


def _inside(day_folder, rel):
    """Absolute path for `rel` if it stays inside the day folder, else None."""
    if not rel or os.path.isabs(str(rel)):
        return None
    base = os.path.realpath(day_folder)
    full = os.path.realpath(os.path.join(base, str(rel).replace("/", os.sep)))
    try:
        if os.path.commonpath([base, full]) != base:
            return None
    except ValueError:
        return None
    return full


def build_tasks(day_folder, cfg, create_out=True):
    date_str = detect_date(os.path.basename(os.path.normpath(day_folder)))
    orders = load_orders(day_folder)
    out_dir = os.path.join(day_folder, "OutputPDF")
    comp = cfg.get("compress_enabled", True)
    smart = cfg.get("smart_compression", True)
    qual = int(cfg.get("manual_quality", 65) or 65)
    black = {b.lower() for b in cfg.get("blacklist", [])}
    gonly = {g.lower() for g in cfg.get("group_only", [])}
    key = make_sorter(cfg.get("sort_order", []))
    tasks = []
    for cat in cfg.get("categories_to_process", []):
        if cat.lower() in black:
            continue
        cp = os.path.join(day_folder, cat)
        if not os.path.isdir(cp):
            continue
        j = _images_in(cp)
        if j:
            j.sort(key=key)
            name = f"{cat} news media monitoring report on {date_str}.pdf"
            tasks.append((apply_order(j, day_folder, name, orders), os.path.join(out_dir, name), comp, smart, qual))
        for pattern, groups in cfg.get("combined_groups", {}).items():
            cj = []
            for g in groups:
                if g.lower() in black:
                    continue
                p = os.path.join(cp, g)
                if os.path.isdir(p):
                    cj.extend(_images_in(p))
            if cj:
                cj.sort(key=key)
                try:
                    name = pattern.format(date=date_str)
                except (KeyError, IndexError, ValueError):
                    name = pattern
                if not name.lower().endswith(".pdf"):
                    name += ".pdf"
                tasks.append((apply_order(cj, day_folder, name, orders), os.path.join(out_dir, name), comp, smart, qual))
        try:
            subs = sorted(d for d in os.listdir(cp) if os.path.isdir(os.path.join(cp, d)) and d.lower() not in black)
        except OSError:
            subs = []
        for sf in subs:
            if sf.lower() in gonly:
                continue
            j = _images_in(os.path.join(cp, sf))
            if not j:
                continue
            j.sort(key=key)
            pat = cfg.get("custom_names", {}).get(sf, cfg.get("generic_pattern", "{folder} {date}.pdf"))
            try:
                name = pat.format(folder=sf, date=date_str)
            except (KeyError, IndexError, ValueError):
                name = f"{sf} {date_str}"
            if not name.lower().endswith(".pdf"):
                name += ".pdf"
            tasks.append((apply_order(j, day_folder, name, orders), os.path.join(out_dir, name), comp, smart, qual))
    if tasks and create_out:
        os.makedirs(out_dir, exist_ok=True)
    return tasks


def render_pdf(task):
    from PIL import Image
    from reportlab.pdfgen import canvas as pdf_canvas
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    files, out, comp, smart, qual = task
    name = os.path.basename(out)
    if not files:
        return False, f"Skipped (no images): {name}", 0
    failed = []
    try:
        pw, ph = A4
        c = pdf_canvas.Canvas(out, pagesize=A4)
        c.setTitle(os.path.splitext(name)[0])
        pages = 0
        for jpg in files:
            try:
                do, tw, tq = False, 1600, 65
                if comp:
                    if smart:
                        do = os.path.getsize(jpg) > 400 * 1024
                    else:
                        do, tq = True, qual
                        tw = 2500 if qual > 80 else (1600 if qual > 50 else 1000)
                if do:
                    with Image.open(jpg) as im:
                        im = im.convert("RGB") if im.mode != "RGB" else im
                        w, h = im.size
                        if w > tw:
                            im = im.resize((tw, max(1, int(h * tw / float(w)))), Image.Resampling.LANCZOS)
                        buf = io.BytesIO()
                        im.save(buf, format="JPEG", quality=tq, optimize=True)
                        buf.seek(0)
                        obj = ImageReader(buf)
                else:
                    obj = ImageReader(jpg)
                wpx, hpx = obj.getSize()
                sc = min(pw / wpx, ph / hpx, 1.0)
                dw, dh = wpx * sc, hpx * sc
                c.setFillColorRGB(1, 1, 1)
                c.rect(0, 0, pw, ph, fill=1, stroke=0)
                c.drawImage(obj, (pw - dw) / 2, (ph - dh) / 2, dw, dh, preserveAspectRatio=True, anchor="c")
                c.showPage()
                pages += 1
            except Exception as e:
                failed.append(f"{os.path.basename(jpg)} ({type(e).__name__})")
        if pages == 0:
            return False, f"{name}: every page failed ({len(failed)} image(s))", 0
        c.save()
        if failed:
            more = f" +{len(failed) - 3} more" if len(failed) > 3 else ""
            return True, f"{name} — {pages} page(s), SKIPPED: {', '.join(failed[:3])}{more}", pages, "warn"
        return True, f"{name} — {pages} page(s)", pages
    except Exception as e:
        return False, f"{name}: {type(e).__name__}: {e}", 0


def reveal(path):
    """Open a folder in the OS file manager (Explorer/Finder/xdg-open)."""
    p = (path or "").strip().strip('"')
    if not os.path.isdir(p):
        return {"ok": False, "error": "That folder doesn't exist."}
    try:
        if sys.platform.startswith("win"):
            os.startfile(p)  # noqa: S606 - user's own folder, by request
        elif sys.platform == "darwin":
            import subprocess
            subprocess.Popen(["open", p])
        else:
            import subprocess
            subprocess.Popen(["xdg-open", p])
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": f"Could not open folder: {e}"}



# ---------------------------------------------------------------------------
# Page preview images: generated once, cached on disk in the config folder
# (never in the day folder), served as binary JPEG via GET /img so the
# WebView handles decode/caching/parallelism natively.
# ---------------------------------------------------------------------------
_PREVIEW_SEM = threading.BoundedSemaphore(4)  # cap concurrent PIL decodes

def _preview_cache_dir():
    d = os.path.join(_config_dir(), "preview-cache")
    os.makedirs(d, exist_ok=True)
    return d

def make_preview(full, width):
    """JPEG bytes for `full` scaled to <=width px. Disk-cached by
    path+mtime+size+width; uses JPEG draft mode so huge newspaper scans
    decode at reduced size instead of full resolution."""
    width = max(80, min(1600, int(width or 1200)))
    st = os.stat(full)
    key = hashlib.sha1(f"{os.path.realpath(full)}|{st.st_mtime_ns}|{st.st_size}|{width}".encode()).hexdigest()
    cache = os.path.join(_preview_cache_dir(), key + ".jpg")
    try:
        with open(cache, "rb") as f:
            return f.read(), key
    except OSError:
        pass
    with _PREVIEW_SEM:
        # Another thread may have generated it while we waited.
        try:
            with open(cache, "rb") as f:
                return f.read(), key
        except OSError:
            pass
        from PIL import Image, ImageOps
        with Image.open(full) as im:
            try:
                im.draft("RGB", (width, width * 4))  # fast partial JPEG decode
            except Exception:
                pass
            im = ImageOps.exif_transpose(im)
            if im.mode != "RGB":
                im = im.convert("RGB")
            if im.width > width:
                im = im.resize((width, max(1, round(im.height * width / im.width))),
                               Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=78)  # no optimize: much faster
            data = buf.getvalue()
        try:
            tmp = cache + f".{threading.get_ident()}.tmp"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, cache)
            _prune_preview_cache()
        except OSError:
            pass
        return data, key

_prune_counter = [0]
def _prune_preview_cache(limit=3000):
    """Keep the preview cache bounded (checked occasionally, cheap)."""
    _prune_counter[0] += 1
    if _prune_counter[0] % 50:
        return
    try:
        d = _preview_cache_dir()
        files = sorted((os.path.join(d, f) for f in os.listdir(d) if f.endswith(".jpg")),
                       key=lambda f: os.path.getmtime(f))
        for f in files[:-limit] if len(files) > limit else []:
            try: os.remove(f)
            except OSError: pass
    except OSError:
        pass

class Tool:
    """All PDF Maker operations. The HTTP layer maps POST /api/pdf_<name>
    to api_<name>(args_dict) and returns the dict as JSON."""

    def __init__(self):
        self.running = False
        self.lock = threading.Lock()
        self.events = []          # progress events, polled by the UI
        self._events_lock = threading.Lock()

    def _emit(self, **kw):
        with self._events_lock:
            self.events.append({"tool": "pdf", **kw})
            del self.events[:-500]  # keep the log bounded

    def api_progress(self, a):
        since = max(0, int(a.get("since") or 0))
        with self._events_lock:
            total = len(self.events)
            evs = self.events[since:] if since <= total else []
        return {"ok": True, "events": evs, "next": total, "running": self.running}

    def api_browse(self, a):
        """Native folder-picker dialog (tkinter). Returns {ok, path} or
        {ok: True, path: ""} when cancelled."""
        try:
            import tkinter as tk
            from tkinter import filedialog
        except Exception:
            return {"ok": False, "error": "Folder dialog unavailable — paste the path instead."}
        try:
            root = tk.Tk()
            root.withdraw()
            try:
                root.attributes("-topmost", True)
            except Exception:
                pass
            initial = (a.get("initial") or "").strip().strip('"')
            chosen = filedialog.askdirectory(
                title="Choose folder",
                initialdir=initial if os.path.isdir(initial) else _default_base_root())
            root.destroy()
            return {"ok": True, "path": chosen or ""}
        except Exception as e:
            return {"ok": False, "error": f"Folder dialog failed: {e}"}

    def _day_path(self, base, d):
        return os.path.join(base, d.strftime("%Y"), d.strftime("%B"), d.strftime("%d-%m-%Y"))

    def api_days(self, a):
        """Day folders that exist in the archive, newest first (last ~45), with how many images each has."""
        out, seen = [], set()
        base = load_config().get("base_root") or _default_base_root()
        today = _dt.date.today()
        for i in range(0, 45):
            d = today - _dt.timedelta(days=i)
            p = self._day_path(base, d)
            if os.path.isdir(p):
                out.append({"path": p, "label": d.strftime("%a %d %b %Y"), "date": d.isoformat(), "pdf": os.path.isdir(os.path.join(p, "OutputPDF"))})
                seen.add(p)
        return {"ok": True, "days": out, "today": self._day_path(base, today), "base": base}

    def api_preview(self, a):
        p = (a.get("path") or "").strip().strip('"')
        if not os.path.isdir(p):
            return {"ok": False, "error": "That folder doesn't exist."}
        try:
            tasks = build_tasks_dry(p, load_config())
        except Exception as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "items": tasks}

    def api_plan(self, a):
        """Reorder tab: every PDF that will be made, with its images in the
        order they will appear (saved custom order applied). Duplicate
        output names (combined groups built per category) are merged."""
        p = (a.get("path") or "").strip().strip('"')
        if not os.path.isdir(p):
            return {"ok": False, "error": "That folder doesn't exist."}
        try:
            tasks = build_tasks(p, load_config(), create_out=False)
        except Exception as e:
            return {"ok": False, "error": str(e)}
        orders = load_orders(p)
        pdfs, by_name = [], {}
        for files, out, _c, _s, _q in tasks:
            name = os.path.basename(out)
            entry = by_name.get(name)
            if entry is None:
                entry = {"name": name, "custom": name in orders, "images": []}
                by_name[name] = entry
                pdfs.append(entry)
            seen = {i["rel"].lower() for i in entry["images"]}
            for f in files:
                rel = _rel(p, f)
                if rel.lower() in seen:
                    continue
                seen.add(rel.lower())
                entry["images"].append({
                    "rel": rel,
                    "file": os.path.basename(f),
                    "source": os.path.dirname(rel).replace("/", " / "),
                })
        return {"ok": True, "pdfs": pdfs}

    def api_thumb(self, a):
        """JPEG preview (data URI) for one image — kept for compatibility;
        the UI now loads pages via GET /img (binary, cached)."""
        p = (a.get("path") or "").strip().strip('"')
        full = _inside(p, a.get("rel")) if os.path.isdir(p) else None
        if not full or not full.lower().endswith(IMAGE_EXTS) or not os.path.isfile(full):
            return {"ok": False, "error": "Image not found in that folder."}
        try:
            data, _key = make_preview(full, a.get("width") or 320)
            uri = "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")
            return {"ok": True, "uri": uri}
        except Exception as e:
            return {"ok": False, "error": f"Could not read image: {e}"}

    def api_order_save(self, a):
        """Save the custom order for one PDF: {path, name, order:[rel, ...]}."""
        p = (a.get("path") or "").strip().strip('"')
        name = os.path.basename((a.get("name") or "").strip())
        if not os.path.isdir(p):
            return {"ok": False, "error": "That folder doesn't exist."}
        if not name.lower().endswith(".pdf"):
            return {"ok": False, "error": "Bad PDF name."}
        rels, seen = [], set()
        for rel in a.get("order") or []:
            full = _inside(p, rel)
            if not full or not full.lower().endswith(IMAGE_EXTS) or not os.path.isfile(full):
                return {"ok": False, "error": f"Not an image in that folder: {rel}"}
            clean = _rel(p, full)
            if clean.lower() not in seen:
                seen.add(clean.lower())
                rels.append(clean)
        orders = load_orders(p)
        if rels:
            orders[name] = rels
        else:
            orders.pop(name, None)
        return {"ok": save_orders(p, orders), "count": len(rels)}

    def api_order_reset(self, a):
        """Drop the saved order for one PDF (back to newspaper sort)."""
        p = (a.get("path") or "").strip().strip('"')
        name = os.path.basename((a.get("name") or "").strip())
        if not os.path.isdir(p):
            return {"ok": False, "error": "That folder doesn't exist."}
        orders = load_orders(p)
        orders.pop(name, None)
        return {"ok": save_orders(p, orders)}

    def api_config(self, a):
        return {"ok": True, "cfg": load_config(), "defaults": DEFAULT_CONFIG}

    def api_config_save(self, a):
        cfg = load_config()
        new = a.get("cfg") or {}
        for k in DEFAULT_CONFIG:
            if k in new:
                cfg[k] = new[k]
        if not isinstance(cfg.get("manual_quality"), int):
            try:
                cfg["manual_quality"] = max(10, min(100, int(cfg["manual_quality"])))
            except Exception:
                cfg["manual_quality"] = 65
        return {"ok": save_config(cfg)}

    def api_config_reset(self, a):
        cfg = json.loads(json.dumps(DEFAULT_CONFIG))
        old = load_config()  # keep where-they-left-off + archive folder
        cfg["ui_state"] = old.get("ui_state") or {}
        cfg["base_root"] = old.get("base_root") or ""
        return {"ok": save_config(cfg), "cfg": load_config()}

    def api_ui_save(self, a):
        """Persist lightweight UI state (last folder/PDF/tab/zoom) in the
        config file, so reopening the app restores where they left off.
        Backend storage is used instead of localStorage, whose persistence
        inside a pywebview window is not guaranteed."""
        ui = a.get("ui") or {}
        if not isinstance(ui, dict):
            return {"ok": False, "error": "Bad UI state."}
        cfg = load_config()
        state = cfg.get("ui_state") if isinstance(cfg.get("ui_state"), dict) else {}
        for k in ("last_path", "last_pdf", "last_tab"):
            if isinstance(ui.get(k), str):
                state[k] = ui[k][:1000]
        try:
            state["zoom"] = max(25, min(200, int(ui.get("zoom"))))
        except (TypeError, ValueError):
            pass
        if isinstance(ui.get("autosave"), bool):
            state["autosave"] = ui["autosave"]
        if ui.get("mode") in ("list", "grid"):
            state["mode"] = ui["mode"]
        cfg["ui_state"] = state
        return {"ok": save_config(cfg)}

    def api_start(self, a):
        p = (a.get("path") or "").strip().strip('"')
        if not os.path.isdir(p):
            return {"ok": False, "error": "That folder doesn't exist."}
        with self.lock:
            if self.running:
                return {"ok": False, "error": "A PDF job is already running."}
            self.running = True
        threading.Thread(target=self._work, args=(p,), daemon=True, name="PDFMaker").start()
        return {"ok": True}

    def _work(self, folder):
        t0 = time.time()
        ok = done = 0
        try:
            cfg = load_config()
            self._emit(ev="scan", text="Scanning folder…")
            tasks = build_tasks(folder, cfg)
            total = len(tasks)
            if not total:
                self._emit(ev="done", ok=0, total=0, msg="No PDFs to create — check the folder, Categories and Blacklist in Settings.")
                return
            self._emit(ev="begin", total=total)
            workers = max(1, min(4, (os.cpu_count() or 2)))
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
                futs = [ex.submit(render_pdf, t) for t in tasks]
                for f in concurrent.futures.as_completed(futs):
                    done += 1
                    try:
                        r = f.result()
                    except Exception as e:
                        r = (False, f"Worker crashed: {e}", 0)
                    good, msg = r[0], r[1]
                    lvl = "warn" if (len(r) > 3 and r[3] == "warn") else ("ok" if good else "bad")
                    if good:
                        ok += 1
                    self._emit(ev="item", n=done, total=total, ok=good, level=lvl, msg=msg)
            out = os.path.join(folder, "OutputPDF")
            self._emit(ev="done", ok=ok, total=total, secs=round(time.time() - t0, 1), out=out)
            if cfg.get("auto_open", True) and ok and os.path.isdir(out):
                reveal(out)
        except Exception as e:
            logging.exception("pdf job")
            self._emit(ev="done", ok=ok, total=0, msg=f"Failed: {e}")
        finally:
            self.running = False

    def api_open(self, a):
        return reveal(a.get("path"))


def build_tasks_dry(folder, cfg):
    """Preview: what would be made, without writing anything."""
    date_str = detect_date(os.path.basename(os.path.normpath(folder)))
    out = []
    import tempfile
    # build_tasks creates OutputPDF only when there are tasks; do the same walk without that side effect
    black = {b.lower() for b in cfg.get("blacklist", [])}
    gonly = {g.lower() for g in cfg.get("group_only", [])}
    for cat in cfg.get("categories_to_process", []):
        if cat.lower() in black:
            continue
        cp = os.path.join(folder, cat)
        if not os.path.isdir(cp):
            continue
        n = len(_images_in(cp))
        if n:
            out.append({"name": f"{cat} news media monitoring report on {date_str}.pdf", "pages": n})
        for pattern, groups in cfg.get("combined_groups", {}).items():
            n = sum(len(_images_in(os.path.join(cp, g))) for g in groups if g.lower() not in black and os.path.isdir(os.path.join(cp, g)))
            if n:
                try:
                    nm = pattern.format(date=date_str)
                except (KeyError, IndexError, ValueError):
                    nm = pattern
                out.append({"name": nm if nm.lower().endswith(".pdf") else nm + ".pdf", "pages": n})
        try:
            subs = sorted(d for d in os.listdir(cp) if os.path.isdir(os.path.join(cp, d)) and d.lower() not in black)
        except OSError:
            subs = []
        for sf in subs:
            if sf.lower() in gonly:
                continue
            n = len(_images_in(os.path.join(cp, sf)))
            if n:
                pat = cfg.get("custom_names", {}).get(sf, cfg.get("generic_pattern", "{folder} {date}.pdf"))
                try:
                    nm = pat.format(folder=sf, date=date_str)
                except (KeyError, IndexError, ValueError):
                    nm = f"{sf} {date_str}"
                out.append({"name": nm if nm.lower().endswith(".pdf") else nm + ".pdf", "pages": n})
    return out


# ---------------------------------------------------------------------------
# Local web server + entry point
# ---------------------------------------------------------------------------
import argparse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

HTML_PAGE = r"""
<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PDF Maker</title>
<style>
:root{
 --bg:#f5f5f7;--card:#fff;--text:#1d1d1f;--sub:#6e6e73;--border:rgba(0,0,0,.09);
 --pri:#0071e3;--pri-h:#0077ed;--ok:#248a3d;--warn:#b25e09;--bad:#d70015;
 --chip:#e8f0fe;--radius:16px;--shadow:0 4px 24px rgba(0,0,0,.08),0 1px 4px rgba(0,0,0,.06);
 --page-shadow:0 8px 32px rgba(0,0,0,.16),0 2px 8px rgba(0,0,0,.10);
 --glass:rgba(251,251,253,.85);--side:rgba(246,246,248,.92);
}
*{box-sizing:border-box}
html,body{height:100%}
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text","Segoe UI",Inter,Roboto,Helvetica,Arial,sans-serif;background:var(--bg);color:var(--text);-webkit-font-smoothing:antialiased;overflow:hidden}
button,input,select,textarea{font-family:inherit}
.sub{color:var(--sub);font-size:13px}
#shell{display:grid;grid-template-columns:304px minmax(0,1fr);height:100vh}
/* ---------- sidebar ---------- */
#sidebar{background:var(--side);backdrop-filter:saturate(180%) blur(20px);-webkit-backdrop-filter:saturate(180%) blur(20px);border-right:1px solid var(--border);display:flex;flex-direction:column;min-height:0;padding:16px 14px 12px;gap:12px}
#sidebar h1{margin:0;font-size:20px;font-weight:700;letter-spacing:-.02em}
#sidebar .tagline{color:var(--sub);font-size:12.5px;margin-top:2px}
.seg{display:flex;background:rgba(118,118,128,.16);border-radius:11px;padding:3px;gap:2px}
.seg button{flex:1;border:0;background:transparent;padding:7px 4px;border-radius:8px;cursor:pointer;font-size:13.5px;font-weight:500;color:var(--text);transition:all .2s;white-space:nowrap}
.seg button.on{background:#fff;box-shadow:0 2px 8px rgba(0,0,0,.15);font-weight:600}
.side-label{font-size:11.5px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--sub);margin:2px 2px 6px}
.pathrow{display:flex;gap:6px}
.pathrow input{flex:1;min-width:0;padding:8px 10px;border:1px solid rgba(0,0,0,.14);border-radius:10px;font-size:13px;background:#fff}
#pdDays{display:flex;flex-wrap:wrap;gap:6px;max-height:118px;overflow-y:auto;padding-right:2px}
#sideScroll{flex:1;min-height:0;overflow-y:auto;display:flex;flex-direction:column;gap:12px;padding-right:2px}
#sideFoot{display:flex;flex-direction:column;gap:8px;border-top:1px solid var(--border);padding-top:12px}
#sideFoot .btn{width:100%;padding:10px 14px}
.pdf-list{display:flex;flex-direction:column;gap:6px}
.pdf-item{display:flex;align-items:center;gap:8px;width:100%;text-align:left;border:1px solid var(--border);background:#fff;border-radius:12px;padding:9px 11px;cursor:pointer;font-size:13px;transition:all .15s}
.pdf-item:hover{background:#f0f4fb}
.pdf-item.on{border-color:var(--pri);background:var(--chip);box-shadow:inset 0 0 0 1px var(--pri)}
.pdf-item .nm{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:550}
.pdf-item .meta{color:var(--sub);font-size:12px;white-space:nowrap}
.pdf-item .custom{color:var(--ok);font-weight:700}
.chip{border:1px solid var(--border);background:#fff;padding:5px 11px;border-radius:980px;cursor:pointer;font-size:12.5px;transition:all .15s}
.chip:hover{background:#f0f4fb}
.chip.ok{background:var(--pri);color:#fff;border-color:transparent;font-weight:600}
/* ---------- main ---------- */
#main{min-width:0;min-height:0;display:flex;flex-direction:column}
.view{flex:1;min-height:0;display:flex;flex-direction:column}
.view-scroll{flex:1;min-height:0;overflow-y:auto;padding:18px 20px 40px}
.card{background:var(--card);border:1px solid var(--border);border-radius:var(--radius);padding:16px 18px;box-shadow:var(--shadow)}
.card h4{margin:0 0 10px;font-size:15px;font-weight:600;letter-spacing:-.01em}
.btn{border:1px solid var(--border);background:#fff;color:var(--text);padding:7px 15px;border-radius:980px;cursor:pointer;font-size:14px;font-weight:500;transition:all .15s;white-space:nowrap}
.btn:hover{background:#f5f5f7}.btn:active{transform:scale(.97)}
.btn.pri{background:var(--pri);color:#fff;border-color:transparent}
.btn.pri:hover{background:var(--pri-h)}
.btn:disabled{opacity:.42;cursor:default;transform:none}
.btn.small{padding:5px 11px;font-size:13px}
.field{margin-bottom:10px}.field label{display:block;font-size:13px;color:var(--sub);margin-bottom:5px;font-weight:500}
.field input,textarea,select{padding:9px 12px;border:1px solid rgba(0,0,0,.14);border-radius:10px;font-size:14px;background:#fff;transition:border-color .15s,box-shadow .15s}
input:focus,textarea:focus,select:focus{outline:none;border-color:var(--pri);box-shadow:0 0 0 4px rgba(0,113,227,.16)}
.field input,textarea{width:100%}textarea{resize:vertical}
input[type=range]{width:100%;accent-color:var(--pri)}
input[type=checkbox]{accent-color:var(--pri);width:16px;height:16px;flex:none}
.row{display:flex;gap:8px;align-items:center;margin:8px 0;font-size:14px}
.tag{display:inline-block;padding:2px 10px;border-radius:980px;background:var(--chip);font-size:12px}
.tag.bad{background:#fdecea;color:var(--bad)}.tag.warn{background:#fff4e5;color:var(--warn)}
.kv{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:8px;padding:7px 0;border-bottom:1px solid var(--border);font-size:13.5px;align-items:center}
.kv .nm{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
/* make tab */
.make-grid{display:grid;grid-template-columns:minmax(320px,1fr) minmax(320px,1.15fr);gap:16px;align-items:start;max-width:1280px;margin:0 auto}
.pd-prog{height:8px;background:rgba(118,118,128,.18);border-radius:980px;overflow:hidden;margin:10px 0 6px}
#pdBar{height:100%;width:0;background:var(--pri);border-radius:980px;transition:width .3s}
.pd-log{border:1px solid var(--border);border-radius:12px;padding:10px 14px;margin-top:10px;max-height:46vh;overflow:auto;font-size:13px;background:#fbfbfd}
.pd-log:empty{display:none}.pd-l{padding:3px 0;word-break:break-word}.pd-l.bad{color:var(--bad)}.pd-l.warn{color:var(--warn)}
/* settings */
.set-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:16px;align-items:start;max-width:1280px;margin:0 auto}
.set-foot{max-width:1280px;margin:16px auto 0;display:flex;gap:8px;align-items:center}
.grow{flex:1}
/* ---------- reorder toolbar ---------- */
#roBar{background:var(--glass);backdrop-filter:saturate(180%) blur(20px);-webkit-backdrop-filter:saturate(180%) blur(20px);border-bottom:1px solid var(--border);padding:10px 16px;display:flex;flex-wrap:wrap;gap:8px 10px;align-items:center;flex:none;z-index:20}
#roBar .grp{display:flex;gap:6px;align-items:center;flex-wrap:wrap;min-width:0}
#roBar .sep{width:1px;align-self:stretch;background:var(--border)}
#roBar label{font-size:13px;color:var(--sub);font-weight:500}
#roBar input[type=number]{width:62px;padding:7px 9px;border:1px solid rgba(0,0,0,.14);border-radius:9px;font-size:14px;background:#fff}
#roQuick{width:112px;padding:7px 11px;border:1px solid rgba(0,0,0,.14);border-radius:980px;font-size:14px;background:#fff}
#roSearch{width:168px;padding:7px 12px;border:1px solid rgba(0,0,0,.14);border-radius:980px;font-size:14px;background:#fff}
#roCount{font-size:13px;color:var(--sub);font-weight:600;white-space:nowrap}
#roDirty{color:var(--warn);font-weight:700;font-size:13px;white-space:nowrap}
#roTitle{font-size:15px;font-weight:650;max-width:340px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.mode-seg{display:inline-flex;background:rgba(118,118,128,.16);border-radius:10px;padding:2px;gap:2px}
.mode-seg button{border:0;background:transparent;padding:5px 12px;border-radius:8px;cursor:pointer;font-size:13px;font-weight:500;color:var(--text);transition:all .15s}
.mode-seg button.on{background:#fff;box-shadow:0 1px 6px rgba(0,0,0,.15);font-weight:600}
#roKeys{display:none;margin:14px 20px 0}
#roKeys table{border-collapse:collapse;font-size:13.5px}
#roKeys td{padding:4px 16px 4px 0;vertical-align:top}
kbd{background:#f5f5f7;border:1px solid rgba(0,0,0,.14);border-bottom-width:2px;border-radius:6px;padding:1px 7px;font-size:12.5px;font-weight:600}
/* ---------- page viewer ---------- */
#roScroll{flex:1;min-height:0;overflow-y:auto;overflow-x:hidden;padding:20px 22px 48px;scroll-behavior:auto}
#roPages{margin:0 auto}
#roPages.mode-list{display:flex;flex-direction:column;align-items:center;gap:24px;max-width:980px}
#roPages.mode-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(var(--col,230px),1fr));gap:18px;max-width:1500px;align-items:start}
.pg{background:#fff;border-radius:12px;box-shadow:var(--page-shadow);outline:none;position:relative;content-visibility:auto;contain-intrinsic-size:auto 640px;transition:box-shadow .18s;cursor:grab;touch-action:none}
.mode-list .pg{width:var(--zoomw,100%)}
.mode-grid .pg{width:100%;contain-intrinsic-size:auto 340px}
.pg:focus,.pg.sel{box-shadow:0 0 0 3px var(--pri),var(--page-shadow)}
.pg.multi{box-shadow:0 0 0 3px #bf5af2,var(--page-shadow)}
.pg.match{box-shadow:0 0 0 3px #ff9f0a,var(--page-shadow)}
.pg.flash{animation:flash 1.1s ease}
@keyframes flash{0%,55%{box-shadow:0 0 0 5px #30d158,var(--page-shadow)}100%{box-shadow:var(--page-shadow)}}
.pg.drag-src{opacity:.25}
.pg-head{display:flex;align-items:center;gap:8px;padding:8px 12px;border-bottom:1px solid var(--border);background:rgba(251,251,253,.95);border-radius:12px 12px 0 0;user-select:none;-webkit-user-select:none}
.pg-num{background:var(--pri);color:#fff;font-weight:700;border-radius:980px;min-width:56px;text-align:center;padding:3px 10px;font-size:13px;white-space:nowrap;flex:none}
.pg-name{font-size:13px;flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.pg-name .src{color:var(--sub);font-size:12px}
.pg-act{display:flex;gap:4px;align-items:center;flex:none}
.pg-act .btn{padding:3px 9px;font-size:13px}
.pg-send{width:56px;padding:4px 7px;border:1px solid rgba(0,0,0,.14);border-radius:8px;font-size:13px}
.mode-grid .pg-name .src{display:none}
.mode-grid .pg-send{display:none}
.pg-imgwrap{min-height:220px;display:flex;align-items:flex-start;justify-content:center;background:#fff;border-radius:0 0 12px 12px;overflow:hidden;position:relative}
.mode-grid .pg-imgwrap{min-height:150px;aspect-ratio:4/3}
.pg-img{width:100%;height:auto;display:block;opacity:0;transition:opacity .3s;pointer-events:none}
.mode-grid .pg-img{height:100%;object-fit:cover;object-position:top}
.pg-img.loaded{opacity:1}
.pg-skel{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:var(--sub);font-size:13.5px;background:linear-gradient(100deg,#f5f5f7 40%,#ececf0 50%,#f5f5f7 60%);background-size:200% 100%;animation:shimmer 1.4s infinite}
@keyframes shimmer{to{background-position:-200% 0}}
.pg-err{position:absolute;inset:0;display:flex;flex-direction:column;gap:10px;align-items:center;justify-content:center;color:var(--bad);font-size:14px;background:#fff5f5;padding:20px;text-align:center}
/* placeholder + drag ghost: you see the image you hold AND where it lands */
.pg-placeholder{border:2.5px dashed var(--pri);border-radius:12px;background:rgba(0,113,227,.07);display:flex;align-items:center;justify-content:center;min-height:120px}
.mode-list .pg-placeholder{width:var(--zoomw,100%)}
.pg-placeholder .ph-label{background:var(--pri);color:#fff;font-weight:700;border-radius:980px;padding:6px 16px;font-size:14px;box-shadow:0 4px 16px rgba(0,113,227,.4);white-space:nowrap}
#dragGhost{position:fixed;z-index:80;pointer-events:none;border-radius:12px;overflow:hidden;background:#fff;box-shadow:0 28px 64px rgba(0,0,0,.42),0 6px 18px rgba(0,0,0,.25);transform:rotate(1.6deg) scale(1.02);opacity:.94;will-change:left,top}
#dragGhost img{width:100%;display:block;max-height:46vh;object-fit:cover;object-position:top}
#dragGhost .g-head{display:flex;align-items:center;gap:8px;padding:7px 11px;background:rgba(251,251,253,.96);border-bottom:1px solid var(--border);font-size:12.5px}
#dragGhost .g-name{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:550}
#dragGhost .g-count{background:#bf5af2;color:#fff;font-weight:700;border-radius:980px;padding:2px 10px;font-size:12.5px;white-space:nowrap}
#dragGhost::after{content:"";position:absolute;inset:0;border-radius:12px;box-shadow:inset 0 0 0 2px rgba(0,113,227,.55)}
body.dragging-pages{user-select:none;-webkit-user-select:none;cursor:grabbing!important}
body.dragging-pages *{cursor:grabbing!important}
#toasts{position:fixed;bottom:20px;left:50%;transform:translateX(-50%);z-index:90;display:flex;flex-direction:column;gap:8px;align-items:center;pointer-events:none}
.toast{background:rgba(29,29,31,.92);backdrop-filter:blur(12px);color:#fff;padding:11px 20px;border-radius:980px;font-size:14px;box-shadow:0 8px 28px rgba(0,0,0,.28);animation:tin .25s ease;max-width:88vw}
@keyframes tin{from{opacity:0;transform:translateY(8px)}}
.toast.ok{background:rgba(36,138,61,.94)}.toast.warn{background:rgba(178,94,9,.94)}.toast.error{background:rgba(215,0,21,.94)}
@media (max-width:1180px){
 #shell{grid-template-columns:262px minmax(0,1fr)}
 .make-grid{grid-template-columns:1fr}
 #roTitle{max-width:200px}
}
@media (max-width:900px){
 #shell{grid-template-columns:216px minmax(0,1fr)}
 #roSearch{width:120px}#roQuick{width:92px}
 .seg button{font-size:12.5px;padding:7px 2px}
}

/* ---- Apple HIG: switches, large titles, grouped lists, dark mode ---- */
.large-title{max-width:1280px;margin:0 auto 16px}
.large-title h2{margin:0;font-size:30px;font-weight:700;letter-spacing:-.025em}
.large-title p{margin:4px 0 0;color:var(--sub);font-size:14.5px}
.switch-row{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:10px 0;border-bottom:1px solid var(--border);font-size:14.5px;cursor:pointer}
.switch-row:last-child{border-bottom:0}
.switch{position:relative;flex:none;width:50px;height:30px}
.switch input{position:absolute;opacity:0;width:100%;height:100%;margin:0;cursor:pointer;z-index:2}
.switch .track{position:absolute;inset:0;border-radius:980px;background:rgba(120,120,128,.32);transition:background .25s}
.switch .track::after{content:"";position:absolute;top:2px;left:2px;width:26px;height:26px;border-radius:50%;background:#fff;box-shadow:0 2px 6px rgba(0,0,0,.25);transition:transform .28s cubic-bezier(.3,1.4,.4,1)}
.switch input:checked + .track{background:#34c759}
.switch input:checked + .track::after{transform:translateX(20px)}
.switch input:focus-visible + .track{box-shadow:0 0 0 4px rgba(0,113,227,.35)}
.ic{width:16px;height:16px;flex:none;vertical-align:-3px}
.seg button{display:flex;align-items:center;justify-content:center;gap:5px}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:6px}
#roAutoWrap{display:inline-flex;align-items:center;gap:7px}
@media (prefers-color-scheme:dark){
 :root{--bg:#1c1c1e;--card:#2c2c2e;--text:#f5f5f7;--sub:#98989f;--border:rgba(255,255,255,.12);
 --chip:rgba(0,113,227,.28);--glass:rgba(28,28,30,.82);--side:rgba(36,36,38,.92);
 --shadow:0 4px 24px rgba(0,0,0,.4);--page-shadow:0 8px 32px rgba(0,0,0,.55)}
 .seg button.on,.mode-seg button.on{background:#48484a;color:#fff}
 .btn,.chip,.pdf-item,.pathrow input,#roBar input,#roBar select,.field input,textarea,select,.pg-send{background:#3a3a3c;color:var(--text);border-color:var(--border)}
 .btn:hover,.chip:hover,.pdf-item:hover{background:#48484a}
 .pg,.pg-imgwrap{background:#2c2c2e}
 .pg-head{background:rgba(44,44,46,.95)}
 #dragGhost{background:#2c2c2e}
 #dragGhost .g-head{background:rgba(44,44,46,.96)}
 .pd-log{background:#242426}
 kbd{background:#3a3a3c;border-color:var(--border)}
 .pg-skel{background:linear-gradient(100deg,#2c2c2e 40%,#3a3a3c 50%,#2c2c2e 60%);background-size:200% 100%}
}
</style></head><body>
<div id="shell">
 <aside id="sidebar">
  <div><h1>PDF Maker</h1><div class="tagline">News monitoring reports — important news first</div></div>
  <nav class="seg" id="tabs">
    <button data-k="make"><svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M7 3h7l5 5v13a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"/><path d="M14 3v5h5"/></svg>Make</button>
    <button data-k="order"><svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M8 5v14M8 19l-3.5-3.5M8 19l3.5-3.5M16 19V5M16 5l-3.5 3.5M16 5l3.5 3.5"/></svg>Reorder</button>
    <button data-k="set"><svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3.2"/><path d="M12 2.8v3M12 18.2v3M2.8 12h3M18.2 12h3M5.5 5.5l2.1 2.1M16.4 16.4l2.1 2.1M18.5 5.5l-2.1 2.1M7.6 16.4l-2.1 2.1"/></svg>Settings</button>
  </nav>
  <div>
    <div class="side-label">Day folder</div>
    <div class="pathrow"><input id="dayPath" title="Day folder path"><button class="btn small" id="dayBrowse">Browse…</button></div>
    <div class="side-label" style="margin-top:10px">Recent days</div>
    <div id="pdDays"><span class="sub">Loading…</span></div>
  </div>
  <div id="sideScroll">
    <div id="side-make">
      <div class="side-label">Will be made</div>
      <div id="pdPv"><span class="sub">Pick a day folder…</span></div>
    </div>
    <div id="side-order" style="display:none">
      <div class="side-label">PDFs — pick one to reorder</div>
      <div class="pdf-list" id="roPdfs"></div>
    </div>
    <div id="side-set" style="display:none">
      <div class="side-label">Settings</div>
      <p class="sub" style="margin:0">Archive folder, compression, categories, newspaper order, file names and combined PDFs. Edits are kept until you Save or Reset.</p>
    </div>
  </div>
  <div id="sideFoot">
    <button class="btn pri" id="sidePrimary">Make PDFs</button>
    <button class="btn" id="quitBtn" title="Close PDF Maker">Quit</button>
  </div>
 </aside>

 <main id="main">
  <!-- Views stay mounted; tab switching only hides/shows, so log, order,
       page images, edits and scroll positions are never lost. -->
  <section class="view" id="view-make">
   <div class="view-scroll" id="makeScroll">
    <div class="large-title"><h2>Make PDFs</h2><p>Build the day's monitoring reports — your saved page order is applied automatically.</p></div>
    <div class="make-grid">
      <div class="card"><h4>Build</h4>
        <p class="sub" style="margin-top:0">Pages follow your saved reorder (important news first); everything else keeps newspaper order.</p>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <button class="btn" id="pdPrev">Refresh preview</button>
          <button class="btn" id="pdOpen">Open folder</button>
          <button class="btn pri" id="pdGo">Make PDFs</button>
        </div>
        <div class="pd-prog"><div id="pdBar"></div></div>
        <div id="pdSt" class="sub">Ready.</div>
      </div>
      <div class="card"><h4>Progress</h4><div id="pdLog" class="pd-log"></div>
        <p class="sub" id="pdLogHint">Build results will appear here.</p></div>
    </div>
   </div>
  </section>

  <section class="view" id="view-order" style="display:none">
    <div id="roBar">
      <div class="grp"><span id="roTitle" title="">Reorder pages</span><span id="roCount"></span><span id="roDirty"></span></div>
      <div class="sep"></div>
      <div class="grp" title="Send a page to a position">
        <label>Send page</label><input type="number" id="roFrom" min="1" placeholder="69">
        <label>to</label><input type="number" id="roTo" min="1" placeholder="1">
        <button class="btn pri small" id="roSend">Send</button>
        <input id="roQuick" placeholder="69&gt;1 · 69 to 1" title="Quick command: 69>1, 69 to 1, 69->1">
      </div>
      <div class="sep"></div>
      <div class="grp">
        <button class="btn small" id="roUndo" title="Undo (Ctrl+Z)">↩</button>
        <button class="btn small" id="roRedo" title="Redo (Ctrl+Y)">↪</button>
        <button class="btn small" id="roTop" title="Send selected to top (T)">⤒ Top</button>
        <button class="btn small" id="roBottom" title="Send selected to bottom (B)">⤓ Bottom</button>
        <select id="roSort" title="Sort helpers (undoable)">
          <option value="">Sort…</option>
          <option value="news">Newspaper order</option>
          <option value="name">Filename A–Z</option>
          <option value="rev">Reverse current</option>
        </select>
      </div>
      <div class="sep"></div>
      <div class="grp">
        <input id="roSearch" placeholder="Search pages… ( / )">
        <span class="sub" id="roSearchInfo"></span>
        <label>Go to</label><input type="number" id="roJump" min="1" placeholder="#">
      </div>
      <div class="sep"></div>
      <div class="grp">
        <div class="mode-seg" id="roMode" title="Viewer mode">
          <button data-m="list">☰ Pages</button><button data-m="grid">▦ Grid</button>
        </div>
        <label>Zoom <select id="roZoom">
          <option value="50">50%</option><option value="75">75%</option>
          <option value="100" selected>Fit</option></select></label>
        <span id="roAutoWrap" title="Save automatically after every change"><label for="roAuto">Auto-save</label><span class="switch" style="width:44px;height:26px"><input type="checkbox" id="roAuto"><span class="track"></span></span></span>
        <button class="btn small" id="roReset">Reset</button>
        <button class="btn pri small" id="roSave">Save order</button>
        <button class="btn small" id="roKeysBtn" title="Keyboard shortcuts">⌨</button>
      </div>
    </div>
    <div class="card" id="roKeys">
      <h4>Keyboard shortcuts</h4>
      <table>
        <tr><td><kbd>↑</kbd> <kbd>↓</kbd></td><td>Move selected page up / down</td>
            <td><kbd>Ctrl</kbd>+<kbd>↑</kbd>/<kbd>↓</kbd></td><td>Jump 5 positions</td></tr>
        <tr><td><kbd>T</kbd> / <kbd>B</kbd></td><td>Send selected to top / bottom</td>
            <td><kbd>Home</kbd> / <kbd>End</kbd></td><td>First / last position</td></tr>
        <tr><td><kbd>Ctrl</kbd>+<kbd>Z</kbd> / <kbd>Ctrl</kbd>+<kbd>Y</kbd></td><td>Undo / redo</td>
            <td><kbd>Ctrl</kbd>+<kbd>S</kbd></td><td>Save order</td></tr>
        <tr><td><kbd>/</kbd></td><td>Search pages (Enter = next match)</td>
            <td><kbd>Ctrl</kbd>+click, <kbd>Shift</kbd>+click</td><td>Multi-select, move as a group</td></tr>
        <tr><td><kbd>Esc</kbd></td><td>Cancel a drag</td>
            <td colspan="2" class="sub">Drag any page by its image or header — the page image follows your cursor and the dashed gap shows where it will land. Command box: <b>69&gt;1</b> sends page 69 to position 1.</td></tr>
      </table>
    </div>
    <div id="roScroll"><div id="roPages" class="mode-list"></div></div>
  </section>

  <section class="view" id="view-set" style="display:none">
   <div class="view-scroll" id="setScroll"><div id="setBody"><div class="card"><span class="sub">Loading settings…</span></div></div></div>
  </section>
 </main>
</div>
<div id="toasts"></div>
<script>
"use strict";
/* ===== pure order logic (unit-tested) ===== */
function moveIndices(arr, indices, to) {
  const idx = [...new Set(indices)].sort((a, b) => a - b)
    .filter(i => i >= 0 && i < arr.length);
  if (!idx.length) return arr.slice();
  const moving = idx.map(i => arr[i]);
  const rest = arr.filter((_, i) => !idx.includes(i));
  const dest = Math.max(0, Math.min(rest.length, to));
  return rest.slice(0, dest).concat(moving, rest.slice(dest));
}
function parseCommand(text, total) {
  const m = String(text || "").trim().match(/^(\d+)\s*(?:>|->|→|to)\s*(\d+)$/i);
  if (!m) return null;
  const from = +m[1], to = +m[2];
  if (from < 1 || from > total || to < 1 || to > total) return { error: "Pages are 1–" + total };
  return { from: from - 1, to: to - 1 };
}
/* Insertion index among `rects` (non-dragged, in order) for a pointer.
   List mode: before first whose vertical midpoint is below pointer.
   Grid mode: row-major — before first cell that is on a lower row, or
   same row and right of pointer. Pure + unit-tested. */
function insertionIndex(rects, x, y, grid) {
  for (let k = 0; k < rects.length; k++) {
    const r = rects[k];
    if (!grid) { if (y < r.top + r.height / 2) return k; }
    else if (y < r.top + 6 || (y < r.top + r.height && x < r.left + r.width / 2)) return k;
  }
  return rects.length;
}
/* ===== helpers ===== */
const $ = (s, r) => (r || document).querySelector(s);
const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
async function api(name, args) {
  try {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 30000);
    const r = await fetch("/api/" + name, { method: "POST", signal: ctl.signal,
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(args || {}) });
    clearTimeout(timer);
    return await r.json();
  } catch (e) { return { ok: false, error: "Could not reach the app: " + e.message }; }
}
function toast(msg, type, ms) {
  const t = document.createElement("div"); t.className = "toast " + (type || ""); t.textContent = msg;
  $("#toasts").appendChild(t); setTimeout(() => t.remove(), ms || 2500);
}
const lines = (t) => t.split("\n").map(s => s.trim()).filter(Boolean);
const kvLines = (o, sep) => Object.keys(o).map(k => k + sep + (Array.isArray(o[k]) ? o[k].join(", ") : o[k])).join("\n");

const S = {
  tab: "make", scroll: { make: 0, order: 0, set: 0 },
  path: "", days: [], base: "", today: "",
  running: false, total: 0,
  plan: [], planPath: "", pdf: null, items: [], loaded: "",
  zoom: 100, mode: "list", sel: -1, selSet: new Set(), anchor: -1,
  undo: [], redo: [], autosave: false, searchIdx: -1, dragging: false,
  cfg: null, settingsLoaded: false,
};
let uiSaveTimer = null, autoSaveTimer = null;
function persistUI() {
  clearTimeout(uiSaveTimer);
  uiSaveTimer = setTimeout(() => api("pdf_ui_save",
    { ui: { last_path: S.path, last_pdf: S.pdf || "", last_tab: S.tab,
            zoom: S.zoom, autosave: S.autosave, mode: S.mode } }), 400);
}
const scrollEl = { make: () => $("#makeScroll"), order: () => $("#roScroll"), set: () => $("#setScroll") };
function go(k) {
  const cur = scrollEl[S.tab](); if (cur) S.scroll[S.tab] = cur.scrollTop;
  S.tab = k;
  $$("#tabs button").forEach(b => b.classList.toggle("on", b.dataset.k === k));
  ["make", "order", "set"].forEach(t => {
    $("#view-" + t).style.display = t === k ? "" : "none";
    $("#side-" + t).style.display = t === k ? "" : "none";
  });
  const prim = $("#sidePrimary");
  prim.textContent = k === "order" ? "💾 Save order" : k === "set" ? "💾 Save settings" : "📄 Make PDFs";
  prim.disabled = k === "order" ? (!S.pdf || !dirty()) : (k === "make" && S.running);
  const el = scrollEl[k](); if (el) el.scrollTop = S.scroll[k] || 0;
  if (k === "order") observeImages();
  persistUI();
}
$$("#tabs button").forEach(b => b.onclick = () => go(b.dataset.k));
$("#sidePrimary").onclick = () => {
  if (S.tab === "order") saveOrder(false);
  else if (S.tab === "set") { const b = $("#cSave"); if (b) b.click(); }
  else $("#pdGo").click();
};

/* ---------- day folder / Make ---------- */
async function loadDays() {
  const r = await api("pdf_days");
  S.days = r.days || []; S.base = r.base || ""; S.today = r.today || "";
  $("#pdDays").innerHTML = S.days.length
    ? S.days.map(d => `<button class="chip${d.path === S.path ? " ok" : ""}" data-p="${esc(d.path)}" title="${esc(d.path)}">${esc(d.label)}${d.pdf ? " · PDF ✓" : ""}</button>`).join("")
    : '<span class="sub">No day folders found under ' + esc(S.base) + "</span>";
  $$("#pdDays .chip").forEach(b => b.onclick = () => setPath(b.dataset.p, true));
}
function setPath(p, refresh) {
  p = (p || "").trim();
  if (refresh && p !== S.path && dirty() && !S.autosave &&
      !confirm("Unsaved order changes for this day will be lost. Change folder anyway?")) {
    $("#dayPath").value = S.path; return;
  }
  S.path = p; $("#dayPath").value = p;
  $$("#pdDays .chip").forEach(x => x.classList.toggle("ok", x.dataset.p === p));
  persistUI();
  if (refresh) { preview(); loadPlan(); }
}
async function preview() {
  const pv = $("#pdPv");
  const r = await api("pdf_preview", { path: S.path });
  if (!r.ok) { pv.innerHTML = '<span class="tag bad">' + esc(r.error) + "</span>"; return; }
  pv.innerHTML = r.items.length
    ? r.items.map(i => `<div class="kv"><span class="nm" title="${esc(i.name)}">${esc(i.name)}</span><span class="tag">${i.pages}p</span></div>`).join("")
    : '<span class="tag warn">Nothing to make here — check Categories / Blacklist in Settings.</span>';
}
$("#pdPrev").onclick = () => { setPath($("#dayPath").value, false); preview(); };
$("#dayPath").addEventListener("keydown", e => { if (e.key === "Enter") setPath($("#dayPath").value, true); });
$("#dayBrowse").onclick = async () => {
  const x = await api("pdf_browse", { initial: $("#dayPath").value });
  if (x.ok && x.path) setPath(x.path, true);
  else if (!x.ok && x.error) toast(x.error, "error", 3000);
};
$("#pdOpen").onclick = async () => {
  const x = await api("pdf_open", { path: S.path });
  if (!x.ok) toast(x.error, "error", 3000);
};
$("#pdGo").onclick = async () => {
  if (S.running) return;
  setPath($("#dayPath").value, false);
  $("#pdLog").innerHTML = ""; $("#pdLogHint").style.display = "none";
  $("#pdBar").style.width = "0"; $("#pdSt").textContent = "Starting…";
  $("#pdGo").disabled = true; if (S.tab === "make") $("#sidePrimary").disabled = true;
  S.running = true;
  const x = await api("pdf_start", { path: S.path });
  if (!x.ok) { toast(x.error, "error", 3500); S.running = false;
    $("#pdGo").disabled = false; $("#sidePrimary").disabled = false; $("#pdSt").textContent = x.error; }
};
let since = 0;
async function poll() {
  try {
    const r = await fetch("/api/progress?since=" + since); const d = await r.json();
    if (!d.ok) return;
    since = d.next;
    (d.events || []).forEach(ev => {
      const lg = $("#pdLog"), bar = $("#pdBar"), st = $("#pdSt");
      if (ev.ev === "scan") st.textContent = ev.text;
      if (ev.ev === "begin") { S.total = ev.total; st.textContent = "Building " + ev.total + " PDF(s)…"; bar.style.width = "2%"; }
      if (ev.ev === "item") {
        bar.style.width = Math.round(ev.n * 100 / ev.total) + "%";
        st.textContent = "Progress " + ev.n + "/" + ev.total;
        const div = document.createElement("div");
        div.className = "pd-l " + ev.level;
        div.textContent = (ev.level === "bad" ? "❌ " : ev.level === "warn" ? "⚠ " : "✅ ") + ev.msg;
        lg.appendChild(div); lg.scrollTop = 1e9;
      }
      if (ev.ev === "done") {
        S.running = false; $("#pdGo").disabled = false;
        if (S.tab === "make") $("#sidePrimary").disabled = false;
        bar.style.width = ev.total ? "100%" : "0";
        st.textContent = ev.msg || ("✅ " + ev.ok + "/" + ev.total + " done in " + ev.secs + "s");
        if (ev.msg) toast(ev.msg, "warn", 4000); else toast("PDFs ready ✓", "ok", 2500);
        loadDays();
      }
    });
  } catch (_) {}
}
setInterval(poll, 700);

/* ---------- Reorder ---------- */
const pageEls = new Map();  // rel -> element (built once per PDF, reused)
function dirty() { return S.items.map(i => i.rel).join("\n") !== S.loaded; }
function imgUrl(rel, w, retry) {
  return "/img?path=" + encodeURIComponent(S.path) + "&rel=" + encodeURIComponent(rel)
       + "&w=" + (w || 1200) + (retry ? "&r=" + retry : "");
}
async function loadPlan() {
  if (S.planPath === S.path && S.plan.length && !dirty()) { renderPdfList(); return; }
  const r = await api("pdf_plan", { path: S.path });
  if (!r.ok) {
    toast(r.error, "error", 3500);
    $("#roPdfs").innerHTML = '<span class="tag bad">' + esc(r.error) + "</span>";
    $("#roPages").innerHTML = ""; pageEls.clear();
    S.plan = []; S.items = []; S.loaded = ""; S.planPath = ""; S.pdf = null;
    updateBar(); return;
  }
  S.plan = r.pdfs || []; S.planPath = S.path;
  if (!S.plan.some(p => p.name === S.pdf)) S.pdf = S.plan.length ? S.plan[0].name : null;
  renderPdfList(); selectPdf(S.pdf);
}
function shortName(name) {  // "Bank news media monitoring report on April 21, 2026.pdf" -> "Bank"
  return name.replace(/ news media monitoring report on .*\.pdf$/i, "").replace(/\.pdf$/i, "");
}
function renderPdfList() {
  $("#roPdfs").innerHTML = S.plan.length ? S.plan.map(p =>
    `<button class="pdf-item${p.name === S.pdf ? " on" : ""}" data-n="${esc(p.name)}" title="${esc(p.name)}">
       <span class="nm">${esc(shortName(p.name))}</span>
       ${p.custom ? '<span class="custom" title="Custom order saved">✓</span>' : ""}
       <span class="meta">${p.images.length}p</span></button>`).join("")
    : '<span class="tag warn">No PDFs from this folder — check Categories / Blacklist.</span>';
  $$("#roPdfs .pdf-item").forEach(b => b.onclick = () => {
    if (b.dataset.n === S.pdf) return;
    if (dirty() && !S.autosave && !confirm("Unsaved order changes will be lost. Switch PDF anyway?")) return;
    S.pdf = b.dataset.n; persistUI(); renderPdfList(); selectPdf(S.pdf);
  });
  const t = $("#roTitle");
  t.textContent = S.pdf ? shortName(S.pdf) : "Reorder pages";
  t.title = S.pdf || "";
}
function selectPdf(name) {
  const p = S.plan.find(x => x.name === name);
  S.items = p ? p.images.slice() : [];
  S.loaded = S.items.map(i => i.rel).join("\n");
  S.sel = S.items.length ? 0 : -1;
  S.selSet = new Set(S.sel >= 0 ? [0] : []); S.anchor = S.sel;
  S.undo = []; S.redo = []; S.searchIdx = -1;
  $("#roSearch").value = ""; $("#roSearchInfo").textContent = "";
  buildPages(); updateBar();
  $("#roScroll").scrollTop = 0;
}
function buildPages() {
  const wrap = $("#roPages");
  wrap.innerHTML = ""; pageEls.clear();
  S.items.forEach(it => {
    const pg = document.createElement("div");
    pg.className = "pg"; pg.tabIndex = 0; pg.dataset.rel = it.rel;
    pg.innerHTML = `
      <div class="pg-head" title="Drag to move · Ctrl/Shift+click to multi-select">
        <span class="pg-num"></span>
        <span class="pg-name" title="${esc(it.file)}">${esc(it.file)}<br><span class="src">${esc(it.source)}</span></span>
        <span class="pg-act">
          <button class="btn" data-a="top" title="Send to top (T)">⤒</button>
          <button class="btn" data-a="up" title="Move up (↑)">▲</button>
          <button class="btn" data-a="down" title="Move down (↓)">▼</button>
          <button class="btn" data-a="bottom" title="Send to bottom (B)">⤓</button>
          <input class="pg-send" type="number" min="1" placeholder="→ #" title="Send this page to position… (Enter)">
        </span>
      </div>
      <div class="pg-imgwrap">
        <div class="pg-skel">Loading page…</div>
        <img class="pg-img" alt="${esc(it.file)}" draggable="false">
      </div>`;
    pageEls.set(it.rel, pg);
    wrap.appendChild(pg);
    wirePage(pg, it);
  });
  applyMode(); syncDom(); observeImages();
}
function idxOfRel(rel) { return S.items.findIndex(i => i.rel === rel); }
function syncDom() {
  const wrap = $("#roPages");
  const scroller = $("#roScroll"), keep = scroller.scrollTop;
  S.items.forEach((it, i) => {
    const pg = pageEls.get(it.rel);
    if (!pg) return;
    wrap.appendChild(pg);  // re-append in order; nodes/images preserved
    pg.dataset.i = i;
    $(".pg-num", pg).textContent = "Page " + (i + 1);
    pg.classList.toggle("sel", i === S.sel && S.selSet.size <= 1);
    pg.classList.toggle("multi", S.selSet.has(i) && S.selSet.size > 1);
  });
  scroller.scrollTop = keep;
  updateBar();
}
function updateBar() {
  $("#roCount").textContent = S.pdf ? S.items.length + " pages" +
    (S.selSet.size > 1 ? " · " + S.selSet.size + " selected" : "") : "";
  $("#roDirty").textContent = dirty() ? "● Unsaved" : "";
  $("#roSave").disabled = !S.pdf || !dirty();
  if (S.tab === "order") $("#sidePrimary").disabled = !S.pdf || !dirty();
  $("#roReset").disabled = !S.pdf;
  $("#roUndo").disabled = !S.undo.length;
  $("#roRedo").disabled = !S.redo.length;
}
function applyMode() {
  const wrap = $("#roPages");
  wrap.className = "mode-" + S.mode;
  wrap.style.setProperty("--zoomw", S.zoom + "%");
  wrap.style.setProperty("--col", (S.zoom === 50 ? 170 : S.zoom === 75 ? 230 : 300) + "px");
  $$("#roMode button").forEach(b => b.classList.toggle("on", b.dataset.m === S.mode));
  observeImages();
}
/* image loading: binary /img, eager first pages, IO on the visible card
   with the viewer as root, fallback timer, error + retry (never infinite) */
let imgObserver = null;
function loadImg(pg) {
  const img = $(".pg-img", pg);
  if (!img || img.dataset.state === "loading" || img.dataset.state === "done") return;
  img.dataset.state = "loading";
  const rel = pg.dataset.rel;
  let tries = 0;
  const attempt = () => {
    img.onload = () => {
      img.dataset.state = "done"; img.classList.add("loaded");
      const sk = $(".pg-skel", pg); if (sk) sk.remove();
      const er = $(".pg-err", pg); if (er) er.remove();
    };
    img.onerror = () => {
      tries++;
      if (tries < 2) { setTimeout(() => { img.src = imgUrl(rel, 1200, tries); }, 600); return; }
      img.dataset.state = "error";
      const sk = $(".pg-skel", pg); if (sk) sk.remove();
      if (!$(".pg-err", pg)) {
        const er = document.createElement("div");
        er.className = "pg-err";
        er.innerHTML = "<div>⚠ Could not load this page image.</div>";
        const b = document.createElement("button");
        b.className = "btn small"; b.textContent = "Retry";
        b.onclick = ev => { ev.stopPropagation(); er.remove(); img.dataset.state = ""; loadImg(pg); };
        er.appendChild(b);
        $(".pg-imgwrap", pg).appendChild(er);
      }
    };
    img.src = imgUrl(rel, 1200, tries || 0);
  };
  attempt();
}
function observeImages() {
  if (imgObserver) imgObserver.disconnect();
  const pages = $$(".pg", $("#roPages"));
  if (!pages.length) return;
  pages.slice(0, S.mode === "grid" ? 12 : 3).forEach(loadImg);
  if ("IntersectionObserver" in window) {
    imgObserver = new IntersectionObserver(es => es.forEach(en => {
      if (en.isIntersecting) { imgObserver.unobserve(en.target); loadImg(en.target); }
    }), { root: $("#roScroll"), rootMargin: "900px" });
    pages.forEach(pg => imgObserver.observe(pg));
  } else pages.forEach(loadImg);
  setTimeout(() => {
    const vr = $("#roScroll").getBoundingClientRect();
    pages.forEach(pg => {
      const r = pg.getBoundingClientRect();
      if (r.top < vr.bottom + 900 && r.bottom > vr.top - 900) loadImg(pg);
    });
  }, 1500);
}
/* ---- order changes: one funnel, undoable, autosave-aware ---- */
function commit(newItems, opts) {
  opts = opts || {};
  if (newItems.map(i => i.rel).join("\n") === S.items.map(i => i.rel).join("\n")) return false;
  S.undo.push(S.items.map(i => i.rel));
  if (S.undo.length > 100) S.undo.shift();
  S.redo = [];
  S.items = newItems;
  if (opts.select != null) {
    S.selSet = new Set(opts.select); S.sel = opts.select[0] ?? -1; S.anchor = S.sel;
  }
  syncDom();
  if (opts.scrollTo != null) scrollToPage(opts.scrollTo, opts.flash);
  if (S.autosave) { clearTimeout(autoSaveTimer); autoSaveTimer = setTimeout(() => saveOrder(true), 500); }
  return true;
}
function restoreSnapshot(rels) {
  const byRel = new Map(S.items.map(i => [i.rel, i]));
  S.items = rels.map(r => byRel.get(r)).filter(Boolean);
  if (S.sel >= S.items.length) S.sel = S.items.length - 1;
  S.selSet = new Set(S.sel >= 0 ? [S.sel] : []);
  syncDom();
  if (S.autosave) { clearTimeout(autoSaveTimer); autoSaveTimer = setTimeout(() => saveOrder(true), 500); }
}
function undo() { if (S.undo.length) { S.redo.push(S.items.map(i => i.rel)); restoreSnapshot(S.undo.pop()); toast("Undone", "", 1200); } }
function redo() { if (S.redo.length) { S.undo.push(S.items.map(i => i.rel)); restoreSnapshot(S.redo.pop()); toast("Redone", "", 1200); } }
function selectedIndices() {
  return S.selSet.size ? [...S.selSet].sort((a, b) => a - b) : (S.sel >= 0 ? [S.sel] : []);
}
function sendSelected(to, label) {
  const idx = selectedIndices();
  if (!idx.length) { toast("Select a page first", "warn", 1800); return; }
  const dest = Math.max(0, Math.min(S.items.length - idx.length, to));
  const newItems = moveIndices(S.items, idx, dest);
  const first = newItems.indexOf(S.items[idx[0]]);
  if (commit(newItems, { select: idx.map((_, k) => first + k), scrollTo: first, flash: true }))
    toast((label || "Moved") + " → page " + (first + 1), "ok", 1600);
}
function sendPage(from, to) {
  if (from === to) { scrollToPage(to, true); return; }
  const newItems = moveIndices(S.items, [from], to);
  if (commit(newItems, { select: [to], scrollTo: to, flash: true }))
    toast("Page " + (from + 1) + " → position " + (to + 1), "ok", 1800);
}
function scrollToPage(i, flash) {
  const it = S.items[i]; if (!it) return;
  const pg = pageEls.get(it.rel); if (!pg) return;
  loadImg(pg);
  pg.scrollIntoView({ behavior: "smooth", block: "center" });
  pg.focus({ preventScroll: true });
  if (flash) { pg.classList.remove("flash"); void pg.offsetWidth; pg.classList.add("flash"); }
}
function select(i, ev) {
  if (ev && (ev.ctrlKey || ev.metaKey)) {
    S.selSet.has(i) ? S.selSet.delete(i) : S.selSet.add(i);
    S.sel = i; S.anchor = i;
  } else if (ev && ev.shiftKey && S.anchor >= 0) {
    const [a, b] = [Math.min(S.anchor, i), Math.max(S.anchor, i)];
    S.selSet = new Set(Array.from({ length: b - a + 1 }, (_, k) => a + k));
    S.sel = i;
  } else { S.selSet = new Set([i]); S.sel = i; S.anchor = i; }
  syncDom();
}
function wirePage(pg, it) {
  pg.addEventListener("click", ev => {
    if (pg.dataset.justDragged) { delete pg.dataset.justDragged; return; }
    if (ev.target.closest("button,input")) return;
    select(idxOfRel(it.rel), ev);
    pg.focus({ preventScroll: true });
  });
  pg.addEventListener("dblclick", ev => {
    if (ev.target.closest("button,input")) return;
    setMode(S.mode === "list" ? "grid" : "list");
  });
  $$(".pg-act .btn", pg).forEach(b => b.onclick = ev => {
    ev.stopPropagation();
    const i = idxOfRel(it.rel);
    if (!S.selSet.has(i)) select(i);
    if (b.dataset.a === "top") sendSelected(0, "Sent to top");
    else if (b.dataset.a === "bottom") sendSelected(S.items.length - 1, "Sent to bottom");
    else if (b.dataset.a === "up" && i > 0) sendPage(i, i - 1);
    else if (b.dataset.a === "down" && i < S.items.length - 1) sendPage(i, i + 1);
  });
  const send = $(".pg-send", pg);
  send.addEventListener("keydown", e => {
    e.stopPropagation();
    if (e.key !== "Enter") return;
    const to = parseInt(send.value, 10);
    if (!(to >= 1 && to <= S.items.length)) { toast("Position must be 1–" + S.items.length, "warn", 2000); return; }
    sendPage(idxOfRel(it.rel), to - 1); send.value = ""; send.blur();
  });
  pg.addEventListener("pointerdown", e => startDrag(e, pg, it));
}
/* ---- drag: floating copy of the page IMAGE follows the cursor, dashed
   placeholder gap shows the landing position, others FLIP-slide aside,
   viewer auto-scrolls ∝ edge proximity, Esc cancels ---- */
function startDrag(e, pg, it) {
  if (e.button !== 0 || S.dragging || e.target.closest("button,input,select")) return;
  const startIdx = idxOfRel(it.rel);
  const startX = e.clientX, startY = e.clientY;
  let active = false, cancelled = false, raf = 0;
  let lastX = e.clientX, lastY = e.clientY;
  let group = [], dragged = [], placeholder = null, ghost = null;
  let targetIdx = startIdx;  // insertion index among non-dragged pages
  const wrap = $("#roPages"), scroller = $("#roScroll");
  const others = () => S.items.filter((_, i) => !group.includes(i))
                               .map(o => pageEls.get(o.rel)).filter(Boolean);
  function flip(mutate) {
    const els = others();
    const before = new Map(els.map(el => { const r = el.getBoundingClientRect(); return [el, [r.left, r.top]]; }));
    mutate();
    els.forEach(el => {
      const r = el.getBoundingClientRect(), b = before.get(el);
      const dx = b[0] - r.left, dy = b[1] - r.top;
      if (dx || dy) {
        el.style.transition = "none";
        el.style.transform = `translate(${dx}px,${dy}px)`;
        requestAnimationFrame(() => {
          el.style.transition = "transform .3s cubic-bezier(.2,.9,.25,1)";
          el.style.transform = "";
          setTimeout(() => { el.style.transition = ""; }, 320);
        });
      }
    });
  }
  function placePlaceholder() {
    const rest = others();
    const ref = rest[targetIdx] || null;
    if (placeholder.parentElement === wrap &&
        (ref ? placeholder.nextSibling === ref : placeholder === wrap.lastChild)) return;
    flip(() => { ref ? wrap.insertBefore(placeholder, ref) : wrap.appendChild(placeholder); });
    $(".ph-label", placeholder).textContent =
      "→ Page " + (targetIdx + 1) + (group.length > 1 ? "–" + (targetIdx + group.length) : "");
  }
  function updateTarget() {
    const rects = others().map(el => el.getBoundingClientRect());
    const t = insertionIndex(rects, lastX, lastY, S.mode === "grid");
    if (t !== targetIdx) { targetIdx = t; placePlaceholder(); }
  }
  function moveGhost() {
    if (!ghost) return;
    const w = ghost.offsetWidth;
    ghost.style.left = Math.max(6, Math.min(window.innerWidth - w - 6, lastX - w / 2)) + "px";
    ghost.style.top = Math.max(6, lastY - 54) + "px";
  }
  function autoScroll() {
    if (!active) return;
    const vr = scroller.getBoundingClientRect();
    const edge = 110, maxSpeed = 46;
    let v = 0;
    if (lastY < vr.top + edge) v = -maxSpeed * Math.min(1, (vr.top + edge - lastY) / edge);
    else if (lastY > vr.bottom - edge) v = maxSpeed * Math.min(1, (lastY - (vr.bottom - edge)) / edge);
    if (v) { scroller.scrollTop += v; updateTarget(); }
    raf = requestAnimationFrame(autoScroll);
  }
  function activate() {
    active = true; S.dragging = true;
    if (!S.selSet.has(startIdx)) select(startIdx, e);
    group = selectedIndices();
    dragged = group.map(i => pageEls.get(S.items[i].rel));
    targetIdx = group[0];
    const rect = pg.getBoundingClientRect();
    placeholder = document.createElement("div");
    placeholder.className = "pg-placeholder";
    placeholder.style.height = rect.height + "px";
    placeholder.innerHTML = '<span class="ph-label"></span>';
    flip(() => wrap.insertBefore(placeholder, dragged[0]));
    dragged.forEach(el => el.classList.add("drag-src"));
    // Ghost: the actual page image you are holding, with badge + name.
    const first = S.items[group[0]];
    ghost = document.createElement("div");
    ghost.id = "dragGhost";
    ghost.style.width = Math.max(220, Math.min(360, rect.width)) + "px";
    ghost.innerHTML =
      `<div class="g-head"><span class="pg-num">Page ${group[0] + 1}</span>
         <span class="g-name" title="${esc(first.file)}">${esc(first.file)}</span>
         ${group.length > 1 ? `<span class="g-count">${group.length} pages</span>` : ""}</div>
       <img alt="" draggable="false">`;
    const gimg = $("img", ghost);
    const srcImg = $(".pg-img", pg);
    gimg.src = (srcImg && srcImg.dataset.state === "done" && srcImg.src)
      ? srcImg.src : imgUrl(first.rel, 640);
    document.body.appendChild(ghost);
    document.body.classList.add("dragging-pages");
    moveGhost(); placePlaceholder();
    raf = requestAnimationFrame(autoScroll);
  }
  function cleanup() {
    document.removeEventListener("pointermove", onMove);
    document.removeEventListener("pointerup", onUp);
    document.removeEventListener("pointercancel", onCancel);
    document.removeEventListener("keydown", onKey, true);
    cancelAnimationFrame(raf);
    if (ghost) ghost.remove();
    if (placeholder) placeholder.remove();
    dragged.forEach(el => el.classList.remove("drag-src"));
    document.body.classList.remove("dragging-pages");
    S.dragging = false;
  }
  function onMove(ev) {
    lastX = ev.clientX; lastY = ev.clientY;
    if (!active) {
      if (Math.hypot(ev.clientX - startX, ev.clientY - startY) < 7) return;
      activate();
    }
    moveGhost(); updateTarget();
  }
  function finish(commitIt) {
    const wasActive = active;
    cleanup();
    if (!wasActive) return;
    pg.dataset.justDragged = "1";
    setTimeout(() => delete pg.dataset.justDragged, 250);
    if (commitIt && !cancelled) {
      const newItems = moveIndices(S.items, group, targetIdx);
      const first = newItems.indexOf(S.items[group[0]]);
      if (!commit(newItems, { select: group.map((_, k) => first + k), scrollTo: first, flash: true }))
        syncDom();
      else toast("Moved to page " + (first + 1), "ok", 1500);
    } else syncDom();
  }
  function onUp() { finish(true); }
  function onCancel() { cancelled = true; finish(false); }
  function onKey(ev) {
    if (ev.key === "Escape" && active) { ev.preventDefault(); ev.stopPropagation(); cancelled = true; finish(false); toast("Drag cancelled", "", 1200); }
  }
  document.addEventListener("pointermove", onMove);
  document.addEventListener("pointerup", onUp);
  document.addEventListener("pointercancel", onCancel);
  document.addEventListener("keydown", onKey, true);
}
function setMode(m) {
  if (m === S.mode) return;
  S.mode = m; persistUI(); applyMode();
  const sel = S.items[S.sel];
  if (sel) { const el = pageEls.get(sel.rel); if (el) el.scrollIntoView({ block: "center" }); }
}
$$("#roMode button").forEach(b => b.onclick = () => setMode(b.dataset.m));
/* ---- toolbar wiring ---- */
function runCommand(fromVal, toVal) {
  const total = S.items.length;
  const from = parseInt(fromVal, 10), to = parseInt(toVal, 10);
  if (!(from >= 1 && from <= total && to >= 1 && to <= total)) {
    toast("Enter page and position between 1 and " + total, "warn", 2200); return;
  }
  sendPage(from - 1, to - 1);
}
$("#roSend").onclick = () => runCommand($("#roFrom").value, $("#roTo").value);
[$("#roFrom"), $("#roTo")].forEach(inp => inp.addEventListener("keydown", e => {
  if (e.key === "Enter") runCommand($("#roFrom").value, $("#roTo").value);
}));
$("#roQuick").addEventListener("keydown", e => {
  if (e.key !== "Enter") return;
  const c = parseCommand($("#roQuick").value, S.items.length);
  if (!c) { toast("Type like 69>1 or 69 to 1", "warn", 2200); return; }
  if (c.error) { toast(c.error, "warn", 2200); return; }
  sendPage(c.from, c.to); $("#roQuick").value = "";
});
$("#roUndo").onclick = undo;
$("#roRedo").onclick = redo;
$("#roTop").onclick = () => sendSelected(0, "Sent to top");
$("#roBottom").onclick = () => sendSelected(S.items.length - 1, "Sent to bottom");
$("#roSort").onchange = () => {
  const v = $("#roSort").value; $("#roSort").value = "";
  if (!v || !S.items.length) return;
  if (v === "rev") { if (commit(S.items.slice().reverse(), { select: [0] })) toast("Order reversed (undoable)", "ok", 1800); }
  else if (v === "name") {
    const sorted = S.items.slice().sort((a, b) => a.file.localeCompare(b.file));
    if (commit(sorted, { select: [0] })) toast("Sorted by filename (undoable)", "ok", 1800);
  } else if (v === "news") resetOrder();
};
$("#roJump").addEventListener("keydown", e => {
  if (e.key !== "Enter") return;
  const n = parseInt($("#roJump").value, 10);
  if (!(n >= 1 && n <= S.items.length)) { toast("Page must be 1–" + S.items.length, "warn", 2000); return; }
  select(n - 1); scrollToPage(n - 1, true);
});
function searchHits() {
  const q = $("#roSearch").value.trim().toLowerCase();
  if (!q) return [];
  return S.items.map((it, i) => [it, i])
    .filter(([it]) => (it.file + " " + it.source).toLowerCase().includes(q)).map(([, i]) => i);
}
$("#roSearch").addEventListener("input", () => {
  const hits = new Set(searchHits());
  S.searchIdx = -1;
  S.items.forEach((it, i) => { const pg = pageEls.get(it.rel); if (pg) pg.classList.toggle("match", hits.has(i)); });
  $("#roSearchInfo").textContent = $("#roSearch").value.trim()
    ? hits.size + " match" + (hits.size === 1 ? "" : "es") : "";
});
$("#roSearch").addEventListener("keydown", e => {
  if (e.key !== "Enter") return;
  const hits = searchHits();
  if (!hits.length) { toast("No matching page", "warn", 1800); return; }
  const next = hits.find(i => i > S.searchIdx) ?? hits[0];
  S.searchIdx = next; select(next); scrollToPage(next, true);
});
$("#roAuto").onchange = () => {
  S.autosave = $("#roAuto").checked; persistUI();
  toast(S.autosave ? "Auto-save on — every change saves itself" : "Auto-save off", "", 2000);
  if (S.autosave && dirty()) saveOrder(true);
};
$("#roKeysBtn").onclick = () => {
  const k = $("#roKeys");
  k.style.display = k.style.display === "block" ? "none" : "block";
};
async function saveOrder(silent) {
  if (!S.pdf) return;
  const r = await api("pdf_order_save", { path: S.path, name: S.pdf, order: S.items.map(i => i.rel) });
  if (!r.ok) { toast(r.error || "Could not save order", "error", 3500); return; }
  S.loaded = S.items.map(i => i.rel).join("\n");
  const p = S.plan.find(x => x.name === S.pdf);
  if (p) { p.custom = true; p.images = S.items.slice(); }
  renderPdfList(); updateBar();
  if (!silent) toast("Order saved ✓ — Make PDFs will use it", "ok", 2500);
}
async function resetOrder() {
  if (!S.pdf || !confirm("Reset this PDF to the default newspaper order?")) return;
  const r = await api("pdf_order_reset", { path: S.path, name: S.pdf });
  if (!r.ok) { toast(r.error || "Could not reset", "error", 3500); return; }
  toast("Back to newspaper order ✓", "ok", 2000);
  S.planPath = ""; S.loaded = S.items.map(i => i.rel).join("\n"); loadPlan();
}
$("#roSave").onclick = () => saveOrder(false);
$("#roReset").onclick = resetOrder;
$("#roZoom").onchange = () => { S.zoom = +$("#roZoom").value; persistUI(); applyMode(); };
/* keyboard shortcuts: never fire while typing, never hijack Ctrl+T etc. */
document.addEventListener("keydown", e => {
  if (S.tab !== "order" || S.dragging) return;
  const ae = document.activeElement;
  const inField = ae && (/INPUT|TEXTAREA|SELECT/.test(ae.tagName) || ae.isContentEditable);
  const mod = e.ctrlKey || e.metaKey;
  if (mod && e.key.toLowerCase() === "s") { e.preventDefault(); if (dirty()) saveOrder(false); return; }
  if (inField) return;
  if (mod && e.key.toLowerCase() === "z") { e.preventDefault(); e.shiftKey ? redo() : undo(); return; }
  if (mod && e.key.toLowerCase() === "y") { e.preventDefault(); redo(); return; }
  if (mod || e.altKey) {
    if (!(mod && (e.key === "ArrowUp" || e.key === "ArrowDown"))) return;
  }
  if (e.key === "/") { e.preventDefault(); $("#roSearch").focus(); $("#roSearch").select(); return; }
  const idx = selectedIndices();
  if (!idx.length) return;
  const first = idx[0], last = idx[idx.length - 1];
  let handled = true;
  if (e.key === "ArrowUp") {
    const step = mod ? 5 : 1;
    if (first > 0) sendSelected(Math.max(0, first - step), "Moved up");
  } else if (e.key === "ArrowDown") {
    const step = mod ? 5 : 1;
    if (last < S.items.length - 1) sendSelected(Math.min(S.items.length - idx.length, first + step), "Moved down");
  } else if (e.key === "Home") sendSelected(0, "Sent to top");
  else if (e.key === "End") sendSelected(S.items.length - 1, "Sent to bottom");
  else if (e.key.toLowerCase() === "t") sendSelected(0, "Sent to top");
  else if (e.key.toLowerCase() === "b") sendSelected(S.items.length - 1, "Sent to bottom");
  else if (e.key.toLowerCase() === "g") setMode(S.mode === "list" ? "grid" : "list");
  else handled = false;
  if (handled) e.preventDefault();
});

/* ---------- Settings: grouped inset lists, loaded once ---------- */
async function loadSettings(force) {
  if (S.settingsLoaded && !force) return;
  const r = await api("pdf_config"); const c = S.cfg = r.cfg;
  S.settingsLoaded = true;
  const sw = (id, on, label) =>
    `<label class="switch-row"><span>${label}</span>
       <span class="switch"><input type="checkbox" id="${id}" ${on ? "checked" : ""}><span class="track"></span></span></label>`;
  $("#setBody").innerHTML = `
   <div class="large-title"><h2>Settings</h2><p>Archive, compression and report layout. Edits are kept until you save.</p></div>
   <div class="set-grid">
    <div class="card"><h4>Archive folder</h4>
      <p class="sub" style="margin-top:0">Contains YYYY / Month / DD-MM-YYYY day folders.</p>
      <div class="pathrow"><input id="cBase" style="flex:1" value="${esc(c.base_root || "")}"><button class="btn small" id="cBrowse">Browse…</button></div></div>
    <div class="card"><h4>Compression</h4>
      ${sw("cEn", c.compress_enabled, "Compress images")}
      ${sw("cSm", c.smart_compression, "Smart — only images over 400 KB")}
      <div class="field" style="margin-top:8px"><label>Manual quality (when Smart is off): <b id="qV">${c.manual_quality}</b>%</label>
      <input type="range" id="cQ" min="20" max="100" value="${c.manual_quality}"></div>
      ${sw("cOpen", c.auto_open, "Open the folder when finished")}</div>
    <div class="card"><h4>Categories to process <span class="sub">(one per line)</span></h4><textarea id="cCat" rows="4">${esc(c.categories_to_process.join("\n"))}</textarea></div>
    <div class="card"><h4>Newspaper order <span class="sub">(top = first page)</span></h4><textarea id="cSort" rows="9">${esc(c.sort_order.join("\n"))}</textarea></div>
    <div class="card"><h4>File names for sub-folders <span class="sub">(Folder = pattern, {date} replaced)</span></h4><textarea id="cNames" rows="5">${esc(kvLines(c.custom_names, " = "))}</textarea>
      <div class="field" style="margin-top:8px"><label>Default pattern ({folder}, {date})</label><input id="cGen" value="${esc(c.generic_pattern)}"></div></div>
    <div class="card"><h4>Combined PDFs <span class="sub">(Name pattern = Folder, Folder, …)</span></h4><textarea id="cGrp" rows="4">${esc(kvLines(c.combined_groups, " = "))}</textarea>
      <h4 style="margin-top:12px">Only in combined PDF <span class="sub">(no own PDF)</span></h4><textarea id="cGo" rows="2">${esc(c.group_only.join("\n"))}</textarea></div>
    <div class="card"><h4>Skip these folders</h4><textarea id="cBl" rows="3">${esc(c.blacklist.join("\n"))}</textarea></div>
   </div>
   <div class="set-foot"><button class="btn" id="cReset">Reset to defaults</button><span class="grow"></span>
     <button class="btn pri" id="cSave">Save settings</button></div>`;
  $("#cBrowse").onclick = async () => {
    const x = await api("pdf_browse", { initial: $("#cBase").value });
    if (x.ok && x.path) $("#cBase").value = x.path;
    else if (!x.ok && x.error) toast(x.error, "error", 3000);
  };
  $("#cQ").oninput = () => $("#qV").textContent = $("#cQ").value;
  $("#cReset").onclick = async () => {
    if (!confirm("Reset PDF settings to defaults?")) return;
    await api("pdf_config_reset"); S.settingsLoaded = false; await loadSettings(true);
    S.planPath = ""; loadDays(); preview(); loadPlan();
    toast("Reset ✓", "ok", 1500);
  };
  $("#cSave").onclick = async () => {
    const parse = t => { const o = {}; lines(t).forEach(l => { const i = l.indexOf("="); if (i > 0) o[l.slice(0, i).trim()] = l.slice(i + 1).trim(); }); return o; };
    const names = parse($("#cNames").value), grp = parse($("#cGrp").value);
    Object.keys(grp).forEach(k => grp[k] = grp[k].split(",").map(s => s.trim()).filter(Boolean));
    const cfg = { compress_enabled: $("#cEn").checked, smart_compression: $("#cSm").checked,
      manual_quality: +$("#cQ").value, auto_open: $("#cOpen").checked,
      categories_to_process: lines($("#cCat").value), sort_order: lines($("#cSort").value),
      custom_names: names, generic_pattern: $("#cGen").value.trim() || "{folder} {date}.pdf",
      combined_groups: grp, group_only: lines($("#cGo").value), blacklist: lines($("#cBl").value),
      base_root: $("#cBase").value.trim() };
    const x = await api("pdf_config_save", { cfg });
    toast(x.ok ? "Saved ✓" : "Could not save", x.ok ? "ok" : "error", 2000);
    if (x.ok) { S.planPath = ""; loadDays(); preview(); loadPlan(); }
  };
}

/* ---------- quit + startup ---------- */
$("#quitBtn").onclick = async () => {
  if (dirty() && !S.autosave && !confirm("You have unsaved order changes. Quit anyway?")) return;
  if (!confirm("Close PDF Maker?")) return;
  try { await fetch("/api/pdf_quit", { method: "POST", headers: {"Content-Type":"application/json"}, body: "{}" }); } catch (_) {}
  document.body.innerHTML = "<div style='padding:48px;font-family:-apple-system,'Segoe UI',sans-serif'><h2>PDF Maker closed.</h2><p>You can close this window.</p></div>";
};
(async function init() {
  const r = await api("pdf_config");
  const ui = (r.cfg && r.cfg.ui_state) || {};
  S.zoom = [50, 75, 100].includes(+ui.zoom) ? +ui.zoom : 100;
  $("#roZoom").value = String(S.zoom);
  S.mode = ui.mode === "grid" ? "grid" : "list";
  if (ui.last_pdf) S.pdf = ui.last_pdf;
  S.autosave = !!ui.autosave; $("#roAuto").checked = S.autosave;
  await loadDays();
  const startPath = (ui.last_path && ui.last_path.trim()) || (S.days[0] ? S.days[0].path : S.today);
  setPath(startPath, false);
  preview(); loadPlan(); loadSettings(false); poll();
  go(["make", "order", "set"].includes(ui.last_tab) ? ui.last_tab : "make");
})();
</script>
</body></html>
"""
TOOL = Tool()


class Handler(BaseHTTPRequestHandler):
    server_version = "PDFMaker/1.0"

    def log_message(self, *args):  # keep the console clean
        pass

    def _send(self, code, body, ctype, extra=None):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
        else:
            self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if data:
            self.wfile.write(data)

    def _img(self, query):
        """GET /img?path=<day folder>&rel=<relative image>&w=1200
        Binary JPEG preview with ETag + private caching. Path traversal
        outside the day folder is rejected."""
        q = parse_qs(query)
        day = (q.get("path", [""])[0] or "").strip().strip('"')
        rel = q.get("rel", [""])[0]
        try:
            width = int(q.get("w", ["1200"])[0])
        except ValueError:
            width = 1200
        full = _inside(day, rel) if os.path.isdir(day) else None
        if not full or not full.lower().endswith(IMAGE_EXTS) or not os.path.isfile(full):
            self._json({"ok": False, "error": "Image not found in that folder."}, 404)
            return
        try:
            data, key = make_preview(full, width)
        except Exception as e:
            logging.exception("img preview")
            self._json({"ok": False, "error": f"Could not read image: {e}"}, 500)
            return
        etag = '"' + key + '"'
        headers = {"Cache-Control": "private, max-age=86400", "ETag": etag}
        if self.headers.get("If-None-Match") == etag:
            self._send(304, b"", "image/jpeg", headers)
            return
        self._send(200, data, "image/jpeg", headers)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            self._send(200, HTML_PAGE, "text/html; charset=utf-8")
        elif u.path == "/img":
            self._img(u.query)
        elif u.path == "/api/progress":
            since = parse_qs(u.query).get("since", ["0"])[0]
            self._json(TOOL.api_progress({"since": since if str(since).isdigit() else 0}))
        else:
            self._json({"ok": False, "error": "Not found."}, 404)

    def do_POST(self):
        u = urlparse(self.path)
        m = re.fullmatch(r"/api/pdf_([a-z_]+)", u.path)
        if not m:
            self._json({"ok": False, "error": "Not found."}, 404)
            return
        if m.group(1) == "quit":
            self._json({"ok": True})
            threading.Timer(0.3, _shutdown).start()
            return
        method = getattr(TOOL, "api_" + m.group(1), None)
        if method is None:
            self._json({"ok": False, "error": "Unknown action."}, 404)
            return
        try:
            length = min(int(self.headers.get("Content-Length") or 0), 5 * 1024 * 1024)
            raw = self.rfile.read(length) if length else b"{}"
            args = json.loads(raw.decode("utf-8") or "{}")
            if not isinstance(args, dict):
                args = {}
        except Exception:
            self._json({"ok": False, "error": "Bad request."}, 400)
            return
        try:
            self._json(method(args))
        except Exception as e:
            logging.exception("api %s", u.path)
            self._json({"ok": False, "error": f"{type(e).__name__}: {e}"}, 500)


_SERVER = None
_WINDOW = None
_QUIT = threading.Event()


def _shutdown():
    """Close the native window (if any) and stop the server. Falls back to
    a hard exit after a grace period so no orphan process is left behind."""
    def _force():
        time.sleep(3)
        os._exit(0)
    _QUIT.set()
    threading.Thread(target=_force, daemon=True).start()
    try:
        if _WINDOW is not None:
            _WINDOW.destroy()
    except Exception:
        pass
    try:
        if _SERVER is not None:
            _SERVER.shutdown()
    except Exception:
        pass


def main(argv=None):
    global _SERVER, _WINDOW
    ap = argparse.ArgumentParser(description="Standalone PDF Maker")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PDFMAKER_PORT") or 0),
                    help="Port to serve on (default: pick a free one)")
    ap.add_argument("--browser", action="store_true",
                    help="Open in the default browser instead of a native window")
    ap.add_argument("--no-window", "--no-browser", dest="no_window", action="store_true",
                    help="Serve only, open nothing (headless testing)")
    args = ap.parse_args(argv)
    # Localhost only: the UI/API are never exposed to the network.
    _SERVER = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    _SERVER.daemon_threads = True
    url = f"http://127.0.0.1:{_SERVER.server_address[1]}/"
    print(f"PDF Maker running at {url}", flush=True)

    if args.no_window:
        print("Headless mode. Press Ctrl+C to stop.")
        try:
            _SERVER.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            _SERVER.shutdown()
        return 0

    threading.Thread(target=_SERVER.serve_forever, daemon=True, name="PDFMakerHTTP").start()

    if not args.browser:
        # Native desktop window (WebView2 on Windows) -- the normal way.
        try:
            import webview
            _WINDOW = webview.create_window(
                "PDF Maker", url, width=1400, height=940, min_size=(1024, 640))
            # Closing the window shuts the server/app down with it.
            _WINDOW.events.closed += lambda: threading.Thread(
                target=_SERVER.shutdown, daemon=True).start()
            webview.start()  # blocks until the window closes
            _WINDOW = None
            _shutdown()
            return 0
        except Exception as e:
            # Never just die: fall back to the browser and keep running.
            print(f"Native window unavailable ({e}); opening in browser instead.", flush=True)
            _WINDOW = None

    print("Opening in your browser. Use the Quit button in the app to stop.", flush=True)
    threading.Timer(0.5, webbrowser.open, args=(url,)).start()
    try:
        _QUIT.wait()
    except KeyboardInterrupt:
        pass
    finally:
        _SERVER.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
