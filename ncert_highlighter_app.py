import base64
import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pymupdf  # PyMuPDF
import webview
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

CONFIG_PATH = Path.home() / ".ncert_highlighter_config.json"
LIBRARY_DIR = Path.home() / ".chroma_ncert_library"
UPDATES_DIR = Path.home() / ".chroma_ncert_updates"

DEFAULT_APP_META = {
    "app_name": "Chroma NCERT",
    "version": "1.0.0",
    "github_repo": "aarush230908-lgtm/chroma-ncert",
    "manifest_url": "",
    "release_notes": "",
}

RED_INK = (0.85, 0.08, 0.18)
PYQ_FILL = (1.00, 0.92, 0.94)
FLOWCHART_TEXT = (0.35, 0.08, 0.55)
FLOWCHART_FILL = (0.97, 0.94, 1.00)
MNEMONIC_TEXT = (0.75, 0.15, 0.10)
MNEMONIC_FILL = (1.00, 0.95, 0.90)

BOOK_PALETTES = [
    ("#1E3A8A", "#00D2FF"),
    ("#065F46", "#34D399"),
    ("#581C87", "#C084FC"),
    ("#7C2D12", "#FBBF24"),
    ("#831843", "#F472B6"),
    ("#0F766E", "#5EEAD4"),
]


def default_book_look(filename: str, doc_id: str) -> dict:
    stem = Path(filename or "NCERT").stem.replace("_", " ").strip() or "NCERT Book"
    idx = sum(ord(ch) for ch in (doc_id or filename or "a")) % len(BOOK_PALETTES)
    cov, acc = BOOK_PALETTES[idx]
    return {
        "title": stem,
        "subtitle": "NCERT Study Book",
        "cover_style": "classic",
        "cover_color": cov,
        "accent_color": acc,
        "pattern": "none",
        "emblem": "📘",
        "cover_image": "",
    }


def draw_template_page(
    page: pymupdf.Page,
    page_type: str = "lined",
    paper_tint: str = "white",
    title: str = "",
) -> None:
    """Draw a vector study page template (blank, lined, grid, dotted, cornell, formula)."""
    pw, ph = float(page.rect.width), float(page.rect.height)
    tints = {
        "white": (1.0, 1.0, 1.0),
        "cream": (1.0, 0.98, 0.92),
        "blue": (0.95, 0.98, 1.0),
    }
    bg_col = tints.get(paper_tint, (1.0, 1.0, 1.0))
    page.draw_rect(pymupdf.Rect(0, 0, pw, ph), color=None, fill=bg_col)

    line_col = (0.83, 0.87, 0.93)
    major_col = (0.71, 0.77, 0.86)
    margin_col = (0.90, 0.56, 0.62)
    ink_col = (0.16, 0.22, 0.34)
    clean_title = sanitize_ascii_pdf_text((title or "").strip())

    if clean_title and page_type not in ("cornell", "formula"):
        page.insert_text((36, 38), clean_title, fontsize=12.5, fontname="hebo", color=ink_col)

    if page_type == "blank":
        if clean_title:
            page.draw_line((32, 48), (pw - 32, 48), color=major_col, width=0.8)
        return

    if page_type == "lined":
        page.draw_line((58, 24), (58, ph - 24), color=margin_col, width=0.9)
        if clean_title:
            page.draw_line((28, 52), (pw - 28, 52), color=major_col, width=0.9)
        y = 74.0
        while y < ph - 32.0:
            page.draw_line((28, y), (pw - 28, y), color=line_col, width=0.65)
            y += 22.0
        return

    if page_type == "grid":
        step = 16.0
        x0, x1 = 24.0, pw - 24.0
        y0, y1 = 52.0 if clean_title else 24.0, ph - 24.0
        shape = page.new_shape()
        col_i = 0
        x = x0
        while x <= x1 + 0.1:
            shape.draw_line((x, y0), (x, y1))
            shape.finish(color=major_col if col_i % 5 == 0 else line_col, width=0.65 if col_i % 5 == 0 else 0.4)
            col_i += 1
            x += step
        row_i = 0
        y = y0
        while y <= y1 + 0.1:
            shape.draw_line((x0, y), (x1, y))
            shape.finish(color=major_col if row_i % 5 == 0 else line_col, width=0.65 if row_i % 5 == 0 else 0.4)
            row_i += 1
            y += step
        shape.commit()
        return

    if page_type == "dotted":
        shape = page.new_shape()
        y0 = 56.0 if clean_title else 30.0
        y = y0
        while y <= ph - 28.0:
            x = 30.0
            while x <= pw - 28.0:
                shape.draw_circle((x, y), 0.7)
                x += 18.0
            y += 18.0
        shape.finish(color=None, fill=(0.68, 0.74, 0.84))
        shape.commit()
        return

    if page_type == "cornell":
        hdr_y = 60.0
        cue_x = round(pw * 0.30, 1)
        sum_y = ph - 126.0
        page.insert_text((32, 38), clean_title or "CORNELL REVISION NOTES", fontsize=12.5, fontname="hebo", color=ink_col)
        page.draw_line((26, hdr_y), (pw - 26, hdr_y), color=major_col, width=1.1)
        page.draw_line((cue_x, hdr_y), (cue_x, sum_y), color=major_col, width=1.0)
        page.draw_line((26, sum_y), (pw - 26, sum_y), color=major_col, width=1.1)
        page.insert_text((32, hdr_y + 16), "CUES / KEYWORDS", fontsize=8.0, fontname="hebo", color=(0.45, 0.52, 0.65))
        page.insert_text((cue_x + 12, hdr_y + 16), "DETAILED NOTES", fontsize=8.0, fontname="hebo", color=(0.45, 0.52, 0.65))
        page.insert_text((32, sum_y + 16), "SUMMARY / TAKEAWAYS", fontsize=8.0, fontname="hebo", color=(0.45, 0.52, 0.65))
        y = hdr_y + 34.0
        while y < sum_y - 12.0:
            page.draw_line((cue_x + 10, y), (pw - 28, y), color=line_col, width=0.55)
            y += 22.0
        sy = sum_y + 34.0
        while sy < ph - 24.0:
            page.draw_line((30, sy), (pw - 28, sy), color=line_col, width=0.55)
            sy += 22.0
        return

    if page_type == "formula":
        hdr_y = 64.0
        mid_x = round(pw * 0.44, 1)
        page.draw_rect(pymupdf.Rect(26, 24, pw - 26, hdr_y), color=major_col, fill=(0.93, 0.96, 1.0), width=0.8)
        page.insert_text((36, 48), clean_title or "FORMULAS, EQUATIONS & KEY CONSTANTS", fontsize=11.5, fontname="hebo", color=ink_col)
        page.insert_text((34, hdr_y + 18), "Formula / Reaction", fontsize=8.5, fontname="hebo", color=(0.35, 0.42, 0.56))
        page.insert_text((mid_x + 12, hdr_y + 18), "Variables, Units & Exam Notes", fontsize=8.5, fontname="hebo", color=(0.35, 0.42, 0.56))
        page.draw_line((26, hdr_y + 26), (pw - 26, hdr_y + 26), color=major_col, width=0.9)
        page.draw_line((mid_x, hdr_y), (mid_x, ph - 28), color=major_col, width=0.85)
        y = hdr_y + 26.0 + 44.0
        while y < ph - 28.0:
            page.draw_line((26, y), (pw - 26, y), color=line_col, width=0.65)
            y += 44.0


def enable_high_dpi_awareness() -> None:
    """Enable Windows Per-Monitor v2 DPI awareness for crisp 4K / HiDPI rendering."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def resource_path(filename: str) -> Path:
    """Resolve bundled asset paths for both source and PyInstaller --onefile runs."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / filename


def load_bundled_version_info() -> dict:
    info = dict(DEFAULT_APP_META)
    vf = resource_path("version.json")
    if vf.exists():
        try:
            parsed = json.loads(vf.read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                info.update({k: v for k, v in parsed.items() if v is not None})
        except Exception:
            pass
    return info


def parse_semver(ver_str: str) -> tuple[int, ...]:
    nums = [int(n) for n in re.findall(r"\d+", str(ver_str or ""))]
    return tuple(nums) if nums else (0,)


def is_newer_version(remote_ver: str, local_ver: str) -> bool:
    ra = list(parse_semver(remote_ver))
    la = list(parse_semver(local_ver))
    n = max(len(ra), len(la))
    ra.extend([0] * (n - len(ra)))
    la.extend([0] * (n - len(la)))
    return tuple(ra) > tuple(la)


def _fetch_json_url(url: str, timeout: int = 12) -> dict:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Chroma-NCERT-Updater/1.0",
            "Accept": "application/vnd.github+json, application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _normalize_update_source(repo_or_url: str, manifest_url: str = "") -> tuple[str, str]:
    custom = (manifest_url or "").strip()
    if custom:
        if "github.com/" in custom and not custom.endswith(".json") and "raw.githubusercontent.com" not in custom:
            m = re.search(r"github\.com/([^/]+/[^/]+?)(?:\.git|/releases.*|/.*)?$", custom.rstrip("/"))
            if m:
                return ("github", m.group(1))
        return ("direct", custom)
    repo = (repo_or_url or "").strip()
    if repo.startswith(("http://", "https://")):
        m = re.search(r"github\.com/([^/]+/[^/]+?)(?:\.git|/releases.*|/.*)?$", repo.rstrip("/"))
        if m:
            return ("github", m.group(1))
        return ("direct", repo)
    if "\\" in repo or repo.startswith(("\\\\", ".")) or (len(repo) >= 2 and repo[1] == ":") or Path(repo).exists():
        return ("direct", repo)
    if "/" in repo:
        return ("github", repo.strip("/"))
    return ("github", DEFAULT_APP_META["github_repo"])


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def resolve_update_manifest(repo_or_url: str, manifest_url: str = "", local_version: str | None = None) -> dict:
    """Resolve update metadata from GitHub Releases, custom HTTPS JSON URL, or local manifest file."""
    local_ver = local_version or load_bundled_version_info()["version"]
    kind, target = _normalize_update_source(repo_or_url, manifest_url)

    try:
        if kind == "direct":
            p = Path(target)
            if not target.startswith(("http://", "https://")) and p.exists():
                if p.is_dir():
                    p = p / "update_manifest.json"
                data = json.loads(p.read_text(encoding="utf-8"))
                base_dir = p.parent
                dl = str(data.get("download_url", "")).strip()
                if dl and not dl.startswith(("http://", "https://")) and not Path(dl).is_absolute():
                    dl = str((base_dir / dl).resolve())
                remote_ver = str(data.get("version", local_ver)).lstrip("vV")
                return {
                    "ok": True,
                    "current_version": local_ver,
                    "latest_version": remote_ver,
                    "update_available": is_newer_version(remote_ver, local_ver),
                    "notes": str(data.get("notes") or data.get("release_notes") or ""),
                    "download_url": dl,
                    "sha256": str(data.get("sha256", "")).lower().removeprefix("sha256:"),
                    "size_bytes": int(data.get("size_bytes") or 0),
                    "published_at": str(data.get("released_at", "")),
                    "source_label": str(p),
                    "html_url": "",
                }

            data = _fetch_json_url(target)
            remote_ver = str(data.get("version", local_ver)).lstrip("vV")
            return {
                "ok": True,
                "current_version": local_ver,
                "latest_version": remote_ver,
                "update_available": is_newer_version(remote_ver, local_ver),
                "notes": str(data.get("notes") or data.get("release_notes") or ""),
                "download_url": str(data.get("download_url", "")).strip(),
                "sha256": str(data.get("sha256", "")).lower().removeprefix("sha256:"),
                "size_bytes": int(data.get("size_bytes") or 0),
                "published_at": str(data.get("released_at", "")),
                "source_label": target,
                "html_url": str(data.get("html_url", "")),
            }

        # GitHub Releases resolution
        api_url = f"https://api.github.com/repos/{target}/releases/latest"
        rel = _fetch_json_url(api_url)
        assets = rel.get("assets") or []
        tag_ver = str(rel.get("tag_name") or "").lstrip("vV").strip() or local_ver
        body_notes = str(rel.get("body") or "").strip()
        html_url = str(rel.get("html_url") or "")
        pub_at = str(rel.get("published_at") or "")[:10]

        manifest_asset = next(
            (a for a in assets if str(a.get("name", "")).lower() in ("update_manifest.json", "version.json")),
            None,
        )
        exe_asset = next(
            (
                a for a in assets
                if str(a.get("name", "")).lower().endswith(".exe")
                and "setup" not in str(a.get("name", "")).lower()
            ),
            None,
        )
        zip_asset = next(
            (a for a in assets if str(a.get("name", "")).lower().endswith(".zip")),
            None,
        )

        dl_url = ""
        expected_sha = ""
        size_bytes = 0
        remote_ver = tag_ver
        notes = body_notes

        if manifest_asset and manifest_asset.get("browser_download_url"):
            try:
                m_data = _fetch_json_url(manifest_asset["browser_download_url"])
                remote_ver = str(m_data.get("version") or tag_ver).lstrip("vV")
                notes = str(m_data.get("notes") or m_data.get("release_notes") or body_notes)
                dl_url = str(m_data.get("download_url") or "").strip()
                expected_sha = str(m_data.get("sha256") or "").lower().removeprefix("sha256:")
                size_bytes = int(m_data.get("size_bytes") or 0)
            except Exception:
                pass

        chosen = exe_asset or zip_asset
        if not dl_url and chosen:
            dl_url = str(chosen.get("browser_download_url") or "")
            size_bytes = int(chosen.get("size") or 0)
            digest = str(chosen.get("digest") or "")
            if digest.lower().startswith("sha256:") and not expected_sha:
                expected_sha = digest.split(":", 1)[1].strip().lower()
        elif exe_asset and not expected_sha:
            digest = str(exe_asset.get("digest") or "")
            if digest.lower().startswith("sha256:"):
                expected_sha = digest.split(":", 1)[1].strip().lower()
        if exe_asset and not size_bytes:
            size_bytes = int(exe_asset.get("size") or 0)

        return {
            "ok": True,
            "current_version": local_ver,
            "latest_version": remote_ver,
            "update_available": is_newer_version(remote_ver, local_ver),
            "notes": notes,
            "download_url": dl_url,
            "sha256": expected_sha,
            "size_bytes": size_bytes,
            "published_at": pub_at,
            "source_label": f"github.com/{target}",
            "html_url": html_url,
        }
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {
                "ok": False,
                "current_version": local_ver,
                "latest_version": local_ver,
                "update_available": False,
                "source_label": f"github.com/{target}" if kind == "github" else target,
                "error": f"No published release found yet for {target}. Upload a release on GitHub or check your update URL.",
            }
        return {
            "ok": False,
            "current_version": local_ver,
            "latest_version": local_ver,
            "update_available": False,
            "error": f"Update check failed (HTTP {exc.code}).",
        }
    except Exception as exc:
        return {
            "ok": False,
            "current_version": local_ver,
            "latest_version": local_ver,
            "update_available": False,
            "error": f"Unable to check updates right now: {exc}",
        }


def stage_update_binary(src_path: Path, staging_dir: Path, expected_sha256: str = "") -> Path:
    """Validate an update .exe or .zip package and stage an atomic replacement executable."""
    staging_dir.mkdir(parents=True, exist_ok=True)
    staged_exe = staging_dir / "ChromaNCERT.staged.exe"
    if staged_exe.exists():
        staged_exe.unlink()

    ext = src_path.suffix.lower()
    if ext == ".zip":
        zip_sha = _sha256_file(src_path) if expected_sha256 else ""
        with zipfile.ZipFile(src_path, "r") as zf:
            candidates = [
                info for info in zf.infolist()
                if not info.is_dir()
                and info.filename.lower().endswith(".exe")
                and "setup" not in Path(info.filename).name.lower()
                and ".." not in Path(info.filename).parts
            ]
            if not candidates:
                raise ValueError("ZIP update package does not contain an application .exe.")
            chosen = next(
                (c for c in candidates if "chroma" in Path(c.filename).name.lower()),
                candidates[0],
            )
            with zf.open(chosen, "r") as src_f, staged_exe.open("wb") as out_f:
                shutil.copyfileobj(src_f, out_f)
        if expected_sha256:
            exp = expected_sha256.lower().strip()
            exe_sha = _sha256_file(staged_exe)
            if zip_sha != exp and exe_sha != exp:
                staged_exe.unlink(missing_ok=True)
                raise ValueError("Downloaded update checksum verification failed (SHA-256 mismatch).")
    else:
        if expected_sha256:
            got_sha = _sha256_file(src_path)
            if got_sha != expected_sha256.lower().strip():
                raise ValueError("Downloaded update checksum verification failed (SHA-256 mismatch).")
        shutil.copy2(src_path, staged_exe)

    if not staged_exe.exists() or staged_exe.stat().st_size < 1_000_000:
        raise ValueError("Update file is invalid or incomplete (expected Chroma NCERT executable).")
    with staged_exe.open("rb") as f:
        if f.read(2) != b"MZ":
            raise ValueError("Update file is not a valid Windows executable.")
    return staged_exe


def write_windows_update_helper(staged_exe: Path, target_exe: Path, app_pid: int, helper_dir: Path) -> Path:
    """Create a PowerShell helper that swaps the running executable cleanly after exit and relaunches it."""
    helper_dir.mkdir(parents=True, exist_ok=True)
    ps_script = helper_dir / "apply_update.ps1"
    script_text = """param(
    [int]$AppPid,
    [string]$StagedExe,
    [string]$TargetExe
)
$ErrorActionPreference = 'Stop'
for ($i = 0; $i -lt 45; $i++) {
    $proc = Get-Process -Id $AppPid -ErrorAction SilentlyContinue
    if (-not $proc) { break }
    Start-Sleep -Milliseconds 300
}
$BakExe = "$TargetExe.bak"
for ($attempt = 0; $attempt -lt 30; $attempt++) {
    try {
        if (Test-Path -LiteralPath $BakExe) { Remove-Item -LiteralPath $BakExe -Force }
        if (Test-Path -LiteralPath $TargetExe) { Move-Item -LiteralPath $TargetExe -Destination $BakExe -Force }
        Move-Item -LiteralPath $StagedExe -Destination $TargetExe -Force
        if (Test-Path -LiteralPath $BakExe) { Remove-Item -LiteralPath $BakExe -Force -ErrorAction SilentlyContinue }
        Start-Process -FilePath $TargetExe
        Remove-Item -LiteralPath $MyInvocation.MyCommand.Path -Force -ErrorAction SilentlyContinue
        exit 0
    } catch {
        if ((Test-Path -LiteralPath $BakExe) -and -not (Test-Path -LiteralPath $TargetExe)) {
            Move-Item -LiteralPath $BakExe -Destination $TargetExe -Force -ErrorAction SilentlyContinue
        }
        Start-Sleep -Milliseconds 400
    }
}
"""
    ps_script.write_text(script_text, encoding="utf-8")
    return ps_script


def hex_to_rgb01(hex_str: str) -> tuple[float, float, float]:
    h = hex_str.strip().lstrip("#")
    if len(h) != 6:
        return (0.0, 0.82, 1.0)
    return tuple(int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))


def rgb01_to_hex(rgb: tuple | list) -> str:
    if not rgb or len(rgb) < 3:
        return "#00D2FF"
    r, g, b = [max(0, min(255, int(round(c * 255)))) for c in rgb[:3]]
    return f"#{r:02X}{g:02X}{b:02X}"


# =============================================================================
# Structured Output Schemas for Gemini Auto-Highlight
# =============================================================================
class AnnotationItem(BaseModel):
    phrase: str = Field(
        description="Exact verbatim 4-18 word substring from the page text."
    )
    topic: str = Field(
        default="",
        description="Short NCERT topic/subheading name this phrase belongs to (e.g. 'Spermatogenesis', 'Species-Area').",
    )
    color: str = Field(
        description="One of the allowed colour IDs from the prompt."
    )
    neet_pyq: str = Field(
        default="",
        description="NEET/AIPMT PYQ year(s), e.g. 'NEET 2024' or 'NEET 2020, 2024', else ''.",
    )
    is_formula: bool = Field(
        default=False,
        description="True if phrase is a key mathematical or scientific formula/equation.",
    )
    is_variable_def: bool = Field(
        default=False,
        description="True if phrase defines a formula variable or symbol.",
    )


class MarginNote(BaseModel):
    anchor_phrase: str = Field(
        description="Short verbatim phrase from the page near where this note belongs."
    )
    title: str = Field(
        description="Short 2-4 word title, e.g. 'Stability Chain' or 'Mnemonic'."
    )
    lines: list[str] = Field(
        default_factory=list,
        description="2 to 4 concise short lines using ASCII '->' arrows or memory hooks.",
    )
    note_type: str = Field(
        default="flowchart",
        description="Either 'flowchart' or 'mnemonic'.",
    )


class PageAnnotations(BaseModel):
    topic_summary: str = Field(
        default="",
        description="Brief 1-sentence summary of the topic on this page for cross-page context.",
    )
    annotations: list[AnnotationItem] = Field(default_factory=list)
    margin_notes: list[MarginNote] = Field(default_factory=list)


# =============================================================================
# Prompt, Search & Collision-Free Margin Placement Helpers
# =============================================================================
def parse_page_range(spec: str, total_pages: int) -> list[int]:
    """Parse 1-based page range strings like 'All', '1-5', or '1-3, 7' into 0-based indices."""
    cleaned = spec.strip().lower()
    if not cleaned or cleaned == "all":
        return list(range(total_pages))

    indices = set()
    for part in cleaned.split(","):
        token = part.strip()
        if not token:
            continue
        if "-" in token:
            pieces = token.split("-", 1)
            if len(pieces) != 2 or not pieces[0].strip().isdigit() or not pieces[1].strip().isdigit():
                raise ValueError(f"Invalid page range segment: '{token}'")
            start, end = int(pieces[0].strip()), int(pieces[1].strip())
            if start < 1 or end > total_pages or start > end:
                raise ValueError(f"Page range '{token}' is out of bounds (1-{total_pages}).")
            for p in range(start, end + 1):
                indices.add(p - 1)
        else:
            if not token.isdigit():
                raise ValueError(f"Invalid page number: '{token}'")
            p = int(token)
            if p < 1 or p > total_pages:
                raise ValueError(f"Page {p} is out of bounds (1-{total_pages}).")
            indices.add(p - 1)

    if not indices:
        raise ValueError("No valid pages specified.")
    return sorted(indices)


def build_system_prompt(
    swatches: list[dict],
    subject: str = "Auto (NCERT)",
    color_mode: str = "role",
    topic_color_map: dict[str, dict] | None = None,
    enable_pyq: bool = True,
    enable_formulas: bool = True,
    enable_flowcharts: bool = True,
) -> str:
    color_rules = "\n".join(
        f'   - "{sw["id"]}": {sw["label"]}' for sw in swatches
    )
    allowed_keys = "|".join(sw["id"] for sw in swatches)
    subject_note = (
        "NCERT Biology/Chemistry/Physics"
        if subject == "Auto (NCERT)"
        else f"NCERT {subject}"
    )
    pyq_rule = (
        '3. If a line is a known NEET / AIPMT Previous Year Question (PYQ), set "neet_pyq" to the year(s), e.g. "NEET 2024" or "NEET 2020, 2024". Otherwise set it to "".'
        if enable_pyq
        else '3. Set "neet_pyq" to "" for all items.'
    )
    formula_rule = (
        '4. If the phrase is a key mathematical/scientific formula or equation, set "is_formula" to true. If it defines a variable/symbol, set "is_variable_def" to true.'
        if enable_formulas
        else '4. Set "is_formula" and "is_variable_def" to false for all items.'
    )
    margin_rule = (
        "5. Include up to 2 concise margin_notes per page for dense cause-effect chains (note_type: 'flowchart', 2-4 very short lines with ASCII '->' arrows) or diagram memory hooks (note_type: 'mnemonic'). Keep each line under 28 characters."
        if enable_flowcharts
        else '5. Return an empty list [] for "margin_notes".'
    )

    if color_mode == "topic":
        existing_topics = ""
        if topic_color_map:
            pairs = ", ".join(f'"{t}" -> "{v["id"]}"' for t, v in topic_color_map.items())
            existing_topics = f"\n   Already assigned topic colours (reuse these for continuing topics): {pairs}"
        color_instruction = (
            f'2. Group every phrase by its NCERT section/topic ("topic", e.g., "Male Reproductive System", "Spermatogenesis"). '
            f'Use the SAME colour ID for all phrases belonging to the same topic, and switch to a DIFFERENT allowed colour ID when a new topic begins. '
            f'Choose colour IDs ONLY from: {allowed_keys}.{existing_topics}'
        )
    elif color_mode == "hybrid":
        existing_topics = ""
        if topic_color_map:
            pairs = ", ".join(f'"{t}" -> "{v["id"]}"' for t, v in topic_color_map.items())
            existing_topics = f"\n   Existing topic colours: {pairs}"
        color_instruction = (
            f'2. Tag each phrase with its NCERT "topic". Colour-code primarily by topic (keeping one signature colour per topic), '
            f'except use specialized alert colours for exam traps/exceptions and formulas/numbers from this list:\n{color_rules}{existing_topics}'
        )
    else:
        color_instruction = (
            f'2. Set "topic" to the NCERT subheading/topic name and assign each phrase the best colour ONLY from this allowed list based on what the phrase is:\n{color_rules}'
        )

    return f"""
You are an expert NEET UG {subject_note} annotator.
Given the text of a single NCERT PDF page, identify high-yield phrases to highlight.

Rules:
1. Extract EXACT verbatim substrings (4 to 18 words long) from the page text so they can be located on the PDF. Never highlight entire paragraphs; alternate colours cleanly.
{color_instruction}
{pyq_rule}
{formula_rule}
{margin_rule}
6. Provide a 1-sentence "topic_summary" of the page.

Return ONLY valid JSON matching this schema:
{{
  "topic_summary": "short 1-sentence summary",
  "annotations": [
    {{
      "phrase": "exact verbatim text from page",
      "topic": "Short Topic Name",
      "color": "{allowed_keys}",
      "neet_pyq": "NEET 2024",
      "is_formula": false,
      "is_variable_def": false
    }}
  ],
  "margin_notes": [
    {{
      "anchor_phrase": "exact short phrase from page",
      "title": "Short Title",
      "lines": ["Step 1 -> Step 2", "-> Outcome"],
      "note_type": "flowchart"
    }}
  ]
}}
"""


def normalize_text(text: str) -> str:
    replacements = {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u00a0": " ",
        "\ufb01": "fi",
        "\ufb02": "fl",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    return re.sub(r"\s+", " ", text).strip()


def sanitize_ascii_pdf_text(text: str) -> str:
    replacements = {
        "\u2192": "->",
        "\u21d2": "=>",
        "\u2190": "<-",
        "\u2264": "<=",
        "\u2265": ">=",
        "\u00d7": "x",
        "\u2022": "*",
        "\u2013": "-",
        "\u2014": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    return text.encode("latin-1", errors="replace").decode("latin-1")


def parse_ai_response(raw_text: str) -> dict:
    if not raw_text:
        return {}
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def _token_key(token: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", normalize_text(token).lower())


def _search_by_word_sequence(page: pymupdf.Page, phrase: str) -> list[pymupdf.Rect]:
    target_tokens = [_token_key(w) for w in normalize_text(phrase).split() if _token_key(w)]
    if len(target_tokens) < 2:
        return []

    raw_words = page.get_text("words")
    page_tokens = []
    for w in raw_words:
        key = _token_key(w[4])
        if key:
            page_tokens.append((key, pymupdf.Rect(w[0], w[1], w[2], w[3]), w[5], w[6]))

    n = len(target_tokens)
    for idx in range(len(page_tokens) - n + 1):
        if all(page_tokens[idx + j][0] == target_tokens[j] for j in range(n)):
            matched = page_tokens[idx : idx + n]
            line_rects: dict[tuple[int, int], pymupdf.Rect] = {}
            for _, rect, block_no, line_no in matched:
                k = (block_no, line_no)
                if k in line_rects:
                    line_rects[k] |= rect
                else:
                    line_rects[k] = pymupdf.Rect(rect)
            return list(line_rects.values())
    return []


def search_phrase_rects(page: pymupdf.Page, phrase: str) -> list[pymupdf.Rect]:
    if not phrase:
        return []
    flags = getattr(pymupdf, "TEXT_DEHYPHENATE", 0)
    candidates = [
        phrase,
        normalize_text(phrase),
        normalize_text(phrase).strip(".,;:()[]{}\"'"),
    ]
    for cand in candidates:
        if len(cand) < 4:
            continue
        quads = page.search_for(cand, quads=True, flags=flags)
        if quads:
            return [q.rect if hasattr(q, "rect") else pymupdf.Rect(q) for q in quads]
    return _search_by_word_sequence(page, phrase)


def union_rects(rects: list[pymupdf.Rect]) -> pymupdf.Rect:
    combined = pymupdf.Rect(rects[0])
    for r in rects[1:]:
        combined |= r
    return combined


def get_page_text_bounds(page: pymupdf.Page) -> tuple[float, float]:
    page_w = page.rect.width
    x0_vals, x1_vals = [], []
    for block in page.get_text("blocks"):
        bx0, by0, bx1, by1, text, *_ = block
        if len(text.strip()) < 15 or (bx1 - bx0) < 20:
            continue
        x0_vals.append(bx0)
        x1_vals.append(bx1)
    min_x0 = min(x0_vals) if x0_vals else 72.0
    max_x1 = max(x1_vals) if x1_vals else page_w - 72.0
    return min_x0, max_x1


def collect_page_obstacles(page: pymupdf.Page) -> list[pymupdf.Rect]:
    """Collect text blocks, real images, and non-watermark diagrams for blank-side placement."""
    page_w = page.rect.width
    page_h = page.rect.height
    obstacles: list[pymupdf.Rect] = []

    for block in page.get_text("blocks"):
        bx0, by0, bx1, by1, text, *_ = block
        clean = text.strip()
        if len(clean) < 2 or "not to be republished" in clean.lower():
            continue
        obstacles.append(pymupdf.Rect(bx0, by0, bx1, by1))

    for img in page.get_images(full=True):
        try:
            bbox = page.get_image_bbox(img)
        except Exception:
            continue
        if bbox.is_empty or bbox.is_infinite:
            continue
        if bbox.width > 0.82 * page_w or bbox.height > 0.82 * page_h or bbox.y1 < 72.0:
            continue
        obstacles.append(bbox)

    try:
        for d in page.get_drawings():
            r = d.get("rect")
            if not r or r.is_empty:
                continue
            if r.width > 0.72 * page_w or r.height > 0.60 * page_h:
                continue
            if r.y0 < 72.0 or r.y1 > page_h - 28.0:
                continue
            col = d.get("color") or d.get("fill")
            if col and len(col) >= 3 and min(col[:3]) > 0.78:
                continue
            obstacles.append(r)
    except Exception:
        pass

    return obstacles


def _rect_has_clearance(
    candidate: pymupdf.Rect,
    obstacles: list[pymupdf.Rect],
    occupied_rects: list[pymupdf.Rect],
    pad: float = 4.0,
) -> bool:
    expanded = candidate + (-pad, -pad, pad, pad)
    return not any(expanded.intersects(o) for o in obstacles) and not any(
        expanded.intersects(occ) for occ in occupied_rects
    )


def wrap_pyq_tag(tag_text: str, max_chars: int = 10) -> tuple[str, int]:
    clean = sanitize_ascii_pdf_text(tag_text).strip()
    if len(clean) <= max_chars:
        return clean, 1

    parts = [p.strip() for p in clean.split(",") if p.strip()]
    if len(parts) > 1:
        lines = []
        current = parts[0]
        for p in parts[1:]:
            candidate = f"{current}, {p}"
            if len(candidate) <= max_chars:
                current = candidate
            else:
                lines.append(current + ",")
                current = p
        lines.append(current)
        return "\n".join(lines), len(lines)

    words = clean.split()
    lines, current = [], ""
    for w in words:
        cand = f"{current} {w}".strip()
        if len(cand) <= max_chars or not current:
            current = cand
        else:
            lines.append(current)
            current = w
    if current:
        lines.append(current)
    return "\n".join(lines), len(lines)


def _column_left_x_for_y(
    first_rect: pymupdf.Rect, obstacles: list[pymupdf.Rect], fallback_min_x0: float
) -> float:
    row_x0s = [
        obs.x0
        for obs in obstacles
        if obs.y0 - 4.0 <= first_rect.y1
        and obs.y1 + 4.0 >= first_rect.y0
        and obs.x0 <= first_rect.x0 + 2.0
    ]
    if not row_x0s:
        return fallback_min_x0
    containing = [
        obs.x0
        for obs in obstacles
        if obs.y0 - 4.0 <= first_rect.y1
        and obs.y1 + 4.0 >= first_rect.y0
        and obs.x0 - 4.0 <= first_rect.x0 <= obs.x1 + 4.0
    ]
    return min(containing) if containing else min(row_x0s)


def compute_pyq_rect(
    page: pymupdf.Page,
    pyq_tag: str,
    first_rect: pymupdf.Rect,
    min_text_x0: float,
    obstacles: list[pymupdf.Rect],
    occupied_rects: list[pymupdf.Rect],
) -> tuple[pymupdf.Rect | None, str, float]:
    page_h = page.rect.height
    col_x0 = _column_left_x_for_y(first_rect, obstacles, min_text_x0)
    if col_x0 >= 48.0:
        tag_x1 = col_x0 - 4.0
        tag_x0 = max(6.0, tag_x1 - 38.0)
        fontsize = 5.6
        max_chars = 10
    else:
        tag_x0 = 2.0
        tag_x1 = max(29.0, col_x0 - 2.5)
        fontsize = 5.2
        max_chars = 9

    wrapped_tag, num_lines = wrap_pyq_tag(pyq_tag, max_chars=max_chars)
    tag_h = max(10.0, num_lines * 7.5 + 2.5)
    y_start = max(16.0, min(first_rect.y0, page_h - tag_h - 16.0))

    for step in range(25):
        y = y_start + step * (tag_h + 2.0)
        if y + tag_h > page_h - 16.0:
            break
        cand = pymupdf.Rect(tag_x0, y, tag_x1, y + tag_h)
        if not any(cand.intersects(occ) for occ in occupied_rects):
            occupied_rects.append(cand)
            return cand, wrapped_tag, fontsize
    return None, "", fontsize


def compute_margin_note_slot(
    page: pymupdf.Page,
    preferred_y: float,
    note: MarginNote,
    min_text_x0: float,
    max_text_x1: float,
    obstacles: list[pymupdf.Rect],
    occupied_rects: list[pymupdf.Rect],
) -> tuple[pymupdf.Rect | None, str]:
    page_w = page.rect.width
    page_h = page.rect.height

    title = sanitize_ascii_pdf_text(note.title.strip())
    body_lines = [sanitize_ascii_pdf_text(ln.strip()) for ln in note.lines[:4] if ln.strip()]
    if not body_lines:
        return None, ""

    card_text = f"[{title}]\n" + "\n".join(body_lines) if title else "\n".join(body_lines)
    est_lines = 1 + sum(max(1, (len(ln) // 20) + 1) for ln in body_lines)
    card_height = max(28.0, min(92.0, est_lines * 9.5 + 8.0))

    min_y = 74.0
    max_y = page_h - card_height - 32.0
    if max_y <= min_y:
        return None, ""

    base_y = max(min_y, min(preferred_y, max_y))
    y_offsets = [0.0]
    for delta in range(18, int(page_h), 18):
        y_offsets.extend([float(delta), -float(delta)])

    prefer_left = (min_text_x0 - 12.0) >= (page_w - max_text_x1 - 12.0)
    for card_w in (122.0, 96.0):
        left_x = (8.0, 8.0 + card_w)
        right_x = (page_w - 8.0 - card_w, page_w - 8.0)
        ordered = [left_x, right_x] if prefer_left else [right_x, left_x]
        for off in y_offsets:
            y = base_y + off
            if y < min_y or y > max_y:
                continue
            for x0, x1 in ordered:
                cand = pymupdf.Rect(x0, y, x1, y + card_height)
                if _rect_has_clearance(cand, obstacles, occupied_rects, pad=4.0):
                    occupied_rects.append(cand)
                    return cand, card_text
    return None, ""


# =============================================================================
# Minimalist PyWebView Backend API
# =============================================================================
class HighlightAppAPI:
    def __init__(self):
        self._window: webview.Window | None = None
        self._is_maximized = False
        self._doc: pymupdf.Document | None = None
        self._pdf_path: str = ""
        self._pdf_bytes: bytes = b""
        self._doc_id: str = ""
        self._has_custom_pages: bool = False
        self._pdf_dirty: bool = False
        self._run_token: int = 0
        self._closing: bool = False
        self._doc_lock = threading.Lock()
        self._save_lock = threading.Lock()
        self._export_lock = threading.Lock()
        self._bg_export_lock = threading.Lock()
        self._bg_export_pending: tuple[str, str, bytes, str, dict] | None = None
        self._bg_export_thread: threading.Thread | None = None
        self._summary_cache: dict[str, tuple[int, int, dict]] = {}
        self._stop_event = threading.Event()
        self._worker: threading.Thread | None = None
        self._update_stop_event = threading.Event()
        self._update_worker: threading.Thread | None = None
        self._version_info = load_bundled_version_info()
        LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
        self._cleanup_old_updates()

    def _cleanup_old_updates(self) -> None:
        try:
            if UPDATES_DIR.exists():
                for p in UPDATES_DIR.iterdir():
                    try:
                        p.unlink()
                    except Exception:
                        pass
            if getattr(sys, "frozen", False):
                bak = Path(f"{sys.executable}.bak")
                if bak.exists():
                    bak.unlink()
        except Exception:
            pass

    def _attach_window(self, window: webview.Window) -> None:
        self._window = window

    def _eval(self, js_code: str) -> None:
        win = self._window
        if self._closing or win is None:
            return
        try:
            win.evaluate_js(js_code)
        except Exception:
            pass

    # Window controls
    def minimize_window(self) -> None:
        if self._window is not None:
            self._window.minimize()

    def toggle_maximize_window(self) -> None:
        if self._window is None:
            return
        if self._is_maximized:
            self._window.restore()
            self._is_maximized = False
        else:
            self._window.maximize()
            self._is_maximized = True

    def close_window(self) -> None:
        self._closing = True
        self._run_token += 1
        self._stop_event.set()
        self._update_stop_event.set()
        with self._bg_export_lock:
            self._bg_export_pending = None
        win = self._window
        self._window = None
        with self._doc_lock:
            if self._doc is not None:
                try:
                    self._doc.close()
                except Exception:
                    pass
                self._doc = None
        if win is not None:
            try:
                win.destroy()
            except Exception:
                pass

    # Config persistence (supports multiple stored API keys + 14 colours + topic coding mode)
    def _load_config(self) -> dict:
        cfg = {
            "api_key": os.environ.get("GEMINI_API_KEY", ""),
            "api_keys": [],
            "active_key_id": "",
            "auto_rotate_keys": True,
            "model_name": "gemini-3.5-flash-lite",
            "subject": "Auto (NCERT)",
            "color_mode": "hybrid",
            "opt_pyq_tags": True,
            "opt_formula_boxes": True,
            "opt_flowcharts": True,
            "opt_legend_page": True,
            "opt_cross_page_ctx": True,
            "opacity": 0.38,
            "swatches": None,
            "update_repo": self._version_info.get("github_repo", DEFAULT_APP_META["github_repo"]),
            "update_url": self._version_info.get("manifest_url", ""),
            "auto_check_updates": True,
        }
        if CONFIG_PATH.exists():
            try:
                saved = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
                for k in (
                    "subject",
                    "color_mode",
                    "opt_pyq_tags",
                    "opt_formula_boxes",
                    "opt_flowcharts",
                    "opt_legend_page",
                    "opt_cross_page_ctx",
                    "auto_rotate_keys",
                    "active_key_id",
                    "update_repo",
                    "update_url",
                    "auto_check_updates",
                ):
                    if k in saved:
                        cfg[k] = saved[k]
                if isinstance(saved.get("api_keys"), list):
                    cfg["api_keys"] = [
                        k for k in saved["api_keys"]
                        if isinstance(k, dict) and str(k.get("key", "")).strip()
                    ]
                legacy_key = str(saved.get("api_key", "")).strip()
                if legacy_key and not any(k["key"] == legacy_key for k in cfg["api_keys"]):
                    cfg["api_keys"].insert(0, {"id": "k_1", "label": "Key 1", "key": legacy_key})
                if cfg["api_keys"]:
                    if not any(k["id"] == cfg["active_key_id"] for k in cfg["api_keys"]):
                        cfg["active_key_id"] = cfg["api_keys"][0]["id"]
                    active_obj = next(k for k in cfg["api_keys"] if k["id"] == cfg["active_key_id"])
                    cfg["api_key"] = active_obj["key"]
                elif cfg["api_key"]:
                    cfg["api_keys"] = [{"id": "k_env", "label": "Env Key", "key": cfg["api_key"]}]
                    cfg["active_key_id"] = "k_env"
                if saved.get("model_name") and saved["model_name"] not in ("gemini-2.5-flash", "gemini-2.0-flash"):
                    cfg["model_name"] = saved["model_name"]
                if isinstance(saved.get("opacity"), (int, float)):
                    cfg["opacity"] = float(saved["opacity"])
                if isinstance(saved.get("swatches"), list) and len(saved["swatches"]) >= 1:
                    cfg["swatches"] = saved["swatches"]
            except Exception:
                pass
        return cfg

    def _write_config(self, updates: dict) -> None:
        data = {}
        if CONFIG_PATH.exists():
            try:
                data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            except Exception:
                data = {}
        data.update(updates)
        try:
            CONFIG_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:
            pass

    def save_ui_prefs(self, prefs: dict) -> None:
        self._write_config({
            "opacity": prefs.get("opacity", 0.38),
            "swatches": prefs.get("swatches"),
        })

    def save_ai_settings(self, opts: dict) -> dict:
        api_keys = [
            {"id": str(k["id"]), "label": str(k.get("label", "Key")), "key": str(k["key"]).strip()}
            for k in (opts.get("api_keys") or [])
            if isinstance(k, dict) and str(k.get("key", "")).strip()
        ]
        active_id = str(opts.get("active_key_id", ""))
        active_key = ""
        if api_keys:
            match = next((k for k in api_keys if k["id"] == active_id), api_keys[0])
            active_id = match["id"]
            active_key = match["key"]
        else:
            active_key = str(opts.get("api_key", "")).strip()

        model_name = str(opts.get("model_name", "gemini-3.5-flash-lite")).strip() or "gemini-3.5-flash-lite"
        self._write_config({
            "api_key": active_key,
            "api_keys": api_keys,
            "active_key_id": active_id,
            "auto_rotate_keys": bool(opts.get("auto_rotate_keys", True)),
            "model_name": model_name,
            "subject": str(opts.get("subject", "Auto (NCERT)")),
            "color_mode": str(opts.get("color_mode", "hybrid")),
            "opt_pyq_tags": bool(opts.get("enable_pyq", True)),
            "opt_formula_boxes": bool(opts.get("enable_formulas", True)),
            "opt_flowcharts": bool(opts.get("enable_flowcharts", True)),
            "opt_legend_page": bool(opts.get("add_legend", True)),
            "opt_cross_page_ctx": bool(opts.get("cross_page_ctx", True)),
        })
        return {"ok": True, "has_key": bool(active_key), "count": len(api_keys)}

    def get_initial_state(self) -> dict:
        logo_uri = ""
        logo_file = resource_path("app_logo.png")
        if logo_file.exists():
            b64 = base64.b64encode(logo_file.read_bytes()).decode("ascii")
            logo_uri = f"data:image/png;base64,{b64}"
        cfg = self._load_config()
        return {
            "logoDataUri": logo_uri,
            "config": cfg,
            "savedLibrary": self.list_saved_pdfs(),
            "appVersion": self._version_info.get("version", "1.0.0"),
            "isFrozen": bool(getattr(sys, "frozen", False)),
            "exePath": str(Path(sys.executable).resolve()) if getattr(sys, "frozen", False) else "",
        }

    # App Auto-Updater Methods
    def save_update_settings(self, opts: dict) -> dict:
        repo = str((opts or {}).get("update_repo", "")).strip() or DEFAULT_APP_META["github_repo"]
        url = str((opts or {}).get("update_url", "")).strip()
        auto_chk = bool((opts or {}).get("auto_check_updates", True))
        self._write_config({
            "update_repo": repo,
            "update_url": url,
            "auto_check_updates": auto_chk,
        })
        return {"ok": True, "update_repo": repo, "update_url": url, "auto_check_updates": auto_chk}

    def check_for_updates(self, opts: dict | None = None) -> dict:
        cfg = self._load_config()
        repo = str((opts or {}).get("update_repo", cfg.get("update_repo", ""))).strip()
        url = str((opts or {}).get("update_url", cfg.get("update_url", ""))).strip()
        return resolve_update_manifest(repo, url, local_version=self._version_info.get("version", "1.0.0"))

    def start_update_download(self, opts: dict | None = None) -> dict:
        if self._update_worker and self._update_worker.is_alive():
            return {"error": "An update download is already in progress."}
        dl_url = str((opts or {}).get("download_url", "")).strip()
        expected_sha = str((opts or {}).get("sha256", "")).lower().strip()
        if not dl_url:
            info = self.check_for_updates(opts)
            if not info.get("ok") or not info.get("download_url"):
                return {"error": info.get("error") or "No downloadable update asset found."}
            dl_url = info["download_url"]
            expected_sha = str(info.get("sha256") or expected_sha).lower().strip()

        if not getattr(sys, "frozen", False):
            return {
                "error": "Self-install applies to the packaged Chroma NCERT.exe. Use 'Build Release.bat' when running directly from Python source.",
            }

        target_exe = Path(sys.executable).resolve()
        test_write = target_exe.parent / ".chroma_write_test"
        try:
            test_write.write_text("ok", encoding="utf-8")
            test_write.unlink()
        except Exception:
            return {
                "error": f"No write permission in {target_exe.parent}. Move Chroma NCERT.exe to Desktop or reinstall via Setup.",
            }

        self._update_stop_event.clear()
        self._update_worker = threading.Thread(
            target=self._run_update_download,
            args=(dl_url, expected_sha, target_exe),
            daemon=True,
        )
        self._update_worker.start()
        return {"started": True}

    def cancel_update_download(self) -> None:
        self._update_stop_event.set()

    def _run_update_download(self, dl_url: str, expected_sha: str, target_exe: Path) -> None:
        try:
            UPDATES_DIR.mkdir(parents=True, exist_ok=True)
            is_zip = ".zip" in dl_url.lower().split("?")[0]
            raw_dl = UPDATES_DIR / ("ChromaNCERT.download.zip" if is_zip else "ChromaNCERT.download.exe")
            if raw_dl.exists():
                raw_dl.unlink()

            self._eval(f"onUpdateProgress(2, {json.dumps('Connecting to update server...')})")
            src_local = Path(dl_url)
            if not dl_url.startswith(("http://", "https://")) and src_local.exists():
                shutil.copy2(src_local, raw_dl)
                self._eval(f"onUpdateProgress(90, {json.dumps('Verifying local update file...')})")
            else:
                req = urllib.request.Request(dl_url, headers={"User-Agent": "Chroma-NCERT-Updater/1.0"})
                with urllib.request.urlopen(req, timeout=60) as resp:
                    total = int(resp.headers.get("Content-Length") or 0)
                    done = 0
                    last_report = 0.0
                    with raw_dl.open("wb") as out_f:
                        while True:
                            if self._update_stop_event.is_set() or self._closing:
                                return
                            chunk = resp.read(65536)
                            if not chunk:
                                break
                            out_f.write(chunk)
                            done += len(chunk)
                            now = time.monotonic()
                            if now - last_report >= 0.15:
                                last_report = now
                                pct = min(92, int(round((done / total) * 90))) if total > 0 else 45
                                mb_done = done / (1024 * 1024)
                                mb_tot = total / (1024 * 1024)
                                msg = f"Downloading update... {mb_done:.1f} / {mb_tot:.1f} MB" if total > 0 else f"Downloading update... {mb_done:.1f} MB"
                                self._eval(f"onUpdateProgress({pct}, {json.dumps(msg)})")

            if self._update_stop_event.is_set() or self._closing:
                raw_dl.unlink(missing_ok=True)
                return

            self._eval(f"onUpdateProgress(95, {json.dumps('Verifying checksum & staging update...')})")
            staged_exe = stage_update_binary(raw_dl, UPDATES_DIR, expected_sha256=expected_sha)
            try:
                raw_dl.unlink()
            except Exception:
                pass

            self._launch_self_replace(staged_exe, target_exe)
        except Exception as exc:
            self._eval(f"onUpdateError({json.dumps(str(exc))})")

    def install_update_from_file(self) -> dict:
        if self._window is None:
            return {}
        if not getattr(sys, "frozen", False):
            return {"error": "File self-update works inside the packaged Chroma NCERT.exe."}
        result = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=False,
            file_types=("Chroma NCERT Update (*.exe;*.zip)",),
        )
        if not result:
            return {}
        chosen = Path(result[0] if isinstance(result, (list, tuple)) else result)
        try:
            staged_exe = stage_update_binary(chosen, UPDATES_DIR)
            self._launch_self_replace(staged_exe, Path(sys.executable).resolve())
            return {"ok": True, "restarting": True}
        except Exception as exc:
            return {"error": str(exc)}

    def _launch_self_replace(self, staged_exe: Path, target_exe: Path) -> None:
        ps_script = write_windows_update_helper(staged_exe, target_exe, os.getpid(), UPDATES_DIR)
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
        subprocess.Popen(
            [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-WindowStyle",
                "Hidden",
                "-File",
                str(ps_script),
                "-AppPid",
                str(os.getpid()),
                "-StagedExe",
                str(staged_exe),
                "-TargetExe",
                str(target_exe),
            ],
            creationflags=creation_flags,
            close_fds=True,
        )
        self._eval(f"onUpdateProgress(100, {json.dumps('Restarting into updated Chroma NCERT...')})")
        threading.Timer(0.25, self.close_window).start()

    # In-App Saved PDFs Library & Auto-Save Helpers
    def _compute_doc_id(self, path: str, raw_bytes: bytes) -> str:
        stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", Path(path).stem).strip("_")[:40] or "ncert"
        digest = hashlib.sha1(raw_bytes[:65536] + str(len(raw_bytes)).encode()).hexdigest()[:10]
        return f"{stem}_{digest}"

    def list_saved_pdfs(self) -> list[dict]:
        LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
        items = []
        seen_paths: set[str] = set()
        with self._save_lock:
            for meta_file in LIBRARY_DIR.glob("*.meta.json"):
                key = str(meta_file)
                seen_paths.add(key)
                try:
                    st = meta_file.stat()
                    cached = self._summary_cache.get(key)
                    if cached and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
                        summary = cached[2]
                        if os.path.exists(summary["saved_pdf_path"]):
                            items.append(summary)
                        continue
                    m = json.loads(meta_file.read_text(encoding="utf-8"))
                    pdf_file = LIBRARY_DIR / f"{m['doc_id']}.pdf"
                    if pdf_file.exists():
                        fname = m.get("filename", "NCERT.pdf")
                        base_look = default_book_look(fname, m["doc_id"])
                        if isinstance(m.get("book_look"), dict):
                            base_look.update({k: v for k, v in m["book_look"].items() if v is not None})
                        summary = {
                            "doc_id": m["doc_id"],
                            "filename": fname,
                            "total_pages": m.get("total_pages", 0),
                            "last_page": m.get("last_page", 1),
                            "highlight_count": m.get("highlight_count", 0),
                            "updated_at": m.get("updated_at", 0),
                            "updated_label": m.get("updated_label", ""),
                            "is_auto": m.get("is_auto", True),
                            "saved_pdf_path": str(pdf_file),
                            "book_look": base_look,
                        }
                        self._summary_cache[key] = (st.st_mtime_ns, st.st_size, summary)
                        items.append(summary)
                except Exception:
                    pass
            for stale_key in list(self._summary_cache.keys()):
                if stale_key not in seen_paths:
                    self._summary_cache.pop(stale_key, None)
        items.sort(key=lambda x: x.get("updated_at", 0), reverse=True)
        return items

    def update_book_look(self, doc_id: str, look: dict) -> dict:
        meta_file = LIBRARY_DIR / f"{doc_id}.meta.json"
        with self._save_lock:
            if not meta_file.exists():
                return {"error": "Book not found in app library."}
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
            except Exception:
                return {"error": "Failed to read book metadata."}

            merged = default_book_look(meta.get("filename", "NCERT.pdf"), doc_id)
            if isinstance(meta.get("book_look"), dict):
                merged.update(meta["book_look"])
            if isinstance(look, dict):
                for k in ("title", "subtitle", "cover_style", "cover_color", "accent_color", "pattern", "emblem", "cover_image"):
                    if k in look and look[k] is not None:
                        merged[k] = str(look[k])
            meta["book_look"] = merged
            tmp_meta = LIBRARY_DIR / f"{doc_id}.{threading.get_ident()}.meta.tmp"
            tmp_meta.write_text(json.dumps(meta), encoding="utf-8")
            os.replace(tmp_meta, meta_file)
            self._summary_cache.pop(str(meta_file), None)
        return {"ok": True, "book_look": merged, "library": self.list_saved_pdfs()}

    def pick_book_cover_image(self) -> dict:
        if self._window is None:
            return {}
        result = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=False,
            file_types=("Image Files (*.png;*.jpg;*.jpeg;*.webp)",),
        )
        if not result:
            return {}
        img_path = result[0] if isinstance(result, (list, tuple)) else result
        if not img_path or not os.path.exists(img_path):
            return {}
        try:
            tmp_doc = pymupdf.open()
            p = tmp_doc.new_page(width=320, height=440)
            p.insert_image(p.rect, filename=img_path, keep_proportion=False)
            pix = p.get_pixmap(dpi=96)
            img_bytes = pix.tobytes("jpeg", jpg_quality=82)
            tmp_doc.close()
            b64 = base64.b64encode(img_bytes).decode("ascii")
            return {"dataUri": f"data:image/jpeg;base64,{b64}"}
        except Exception as exc:
            return {"error": f"Could not load image: {exc}"}

    def _schedule_bg_pdf_export(
        self, doc_id: str, out_path: str, raw_bytes: bytes, src_path: str, payload: dict
    ) -> None:
        with self._bg_export_lock:
            self._bg_export_pending = (doc_id, out_path, raw_bytes, src_path, payload)
            if self._bg_export_thread is not None and self._bg_export_thread.is_alive():
                return
            t = threading.Thread(target=self._run_bg_pdf_export, daemon=True)
            self._bg_export_thread = t
            t.start()

    def _run_bg_pdf_export(self) -> None:
        while not self._closing:
            time.sleep(0.35)
            with self._bg_export_lock:
                job = self._bg_export_pending
                self._bg_export_pending = None
                if job is None:
                    self._bg_export_thread = None
                    return
            doc_id, out_path, raw_bytes, src_path, payload = job
            meta_file = LIBRARY_DIR / f"{doc_id}.meta.json"
            if self._closing or not meta_file.exists():
                continue
            try:
                self.export_pdf(
                    out_path,
                    payload,
                    raw_bytes_override=raw_bytes,
                    src_path_override=src_path,
                    fast_mode=True,
                    require_meta_file=meta_file,
                )
            except Exception:
                pass

    def auto_save_session(self, payload: dict) -> dict:
        """Persist current highlights/annotations/pages fast; export PDF annotations asynchronously."""
        with self._doc_lock:
            if not self._doc_id or not self._pdf_bytes:
                return {"ok": False}
            doc_id = self._doc_id
            src_path = self._pdf_path
            raw_bytes = self._pdf_bytes
            total_pages = len(self._doc) if self._doc is not None else 0
            has_custom_pages = self._has_custom_pages
            pdf_dirty = self._pdf_dirty
            self._pdf_dirty = False

        LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
        in_app_pdf = LIBRARY_DIR / f"{doc_id}.pdf"
        meta_file = LIBRARY_DIR / f"{doc_id}.meta.json"

        highlights = payload.get("highlights") or {}
        annots = payload.get("annots") or {}
        hl_count = sum(len(v) for v in highlights.values())

        with self._save_lock:
            old_meta = {}
            if meta_file.exists():
                try:
                    old_meta = json.loads(meta_file.read_text(encoding="utf-8"))
                except Exception:
                    old_meta = {}

            # Ensure base in-app PDF file exists right away without blocking garbage=4 rebuilds
            if not in_app_pdf.exists() or pdf_dirty:
                tmp_pdf = LIBRARY_DIR / f"{doc_id}.{threading.get_ident()}.base.tmp"
                try:
                    tmp_pdf.write_bytes(raw_bytes)
                    os.replace(tmp_pdf, in_app_pdf)
                finally:
                    if tmp_pdf.exists():
                        try:
                            tmp_pdf.unlink()
                        except Exception:
                            pass

            fname = os.path.basename(src_path)
            book_look = default_book_look(fname, doc_id)
            if isinstance(old_meta.get("book_look"), dict):
                book_look.update({k: v for k, v in old_meta["book_look"].items() if v is not None})

            meta = {
                "doc_id": doc_id,
                "filename": fname,
                "source_path": src_path,
                "total_pages": total_pages,
                "last_page": int(payload.get("current_page", 1)),
                "opacity": float(payload.get("opacity", 0.38)),
                "highlight_count": hl_count,
                "highlights": highlights,
                "annots": annots,
                "topicMap": payload.get("topicMap") or [],
                "has_custom_pages": bool(has_custom_pages or old_meta.get("has_custom_pages")),
                "book_look": book_look,
                "updated_at": time.time(),
                "updated_label": time.strftime("%d %b %I:%M %p"),
                "is_auto": bool(payload.get("is_auto", True)),
            }
            tmp_meta = LIBRARY_DIR / f"{doc_id}.{threading.get_ident()}.meta.tmp"
            tmp_meta.write_text(json.dumps(meta), encoding="utf-8")
            os.replace(tmp_meta, meta_file)
            self._summary_cache.pop(str(meta_file), None)

        if bool(payload.get("is_auto", True)):
            self._schedule_bg_pdf_export(doc_id, str(in_app_pdf), raw_bytes, src_path, payload)
        else:
            with self._bg_export_lock:
                if self._bg_export_pending and self._bg_export_pending[0] == doc_id:
                    self._bg_export_pending = None
            try:
                self.export_pdf(
                    str(in_app_pdf),
                    payload,
                    raw_bytes_override=raw_bytes,
                    src_path_override=src_path,
                    fast_mode=True,
                    require_meta_file=meta_file,
                )
            except Exception:
                pass

        return {
            "ok": True,
            "doc_id": doc_id,
            "saved_pdf_path": str(in_app_pdf),
            "updated_label": meta["updated_label"],
            "library": self.list_saved_pdfs(),
        }

    def open_saved_pdf(self, doc_id: str) -> dict:
        meta_file = LIBRARY_DIR / f"{doc_id}.meta.json"
        pdf_file = LIBRARY_DIR / f"{doc_id}.pdf"
        if not pdf_file.exists():
            return {"error": "Saved PDF not found in app library."}

        meta = {}
        if meta_file.exists():
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
            except Exception:
                meta = {}
        display_path = meta.get("source_path") or str(pdf_file)
        return self.load_pdf(str(pdf_file), saved_meta=meta if meta else None, forced_doc_id=doc_id, display_path=display_path)

    def delete_saved_pdf(self, doc_id: str) -> dict:
        with self._bg_export_lock:
            if self._bg_export_pending and self._bg_export_pending[0] == doc_id:
                self._bg_export_pending = None
        with self._doc_lock:
            if self._doc_id == doc_id:
                self._run_token += 1
                self._stop_event.set()
                self._doc_id = ""
                self._pdf_path = ""
                self._pdf_bytes = b""
                self._has_custom_pages = False
                self._pdf_dirty = False
                if self._doc is not None:
                    try:
                        self._doc.close()
                    except Exception:
                        pass
                    self._doc = None
        with self._export_lock:
            with self._save_lock:
                self._summary_cache.pop(str(LIBRARY_DIR / f"{doc_id}.meta.json"), None)
                for ext in (".pdf", ".meta.json", ".meta.tmp"):
                    p = LIBRARY_DIR / f"{doc_id}{ext}"
                    if p.exists():
                        try:
                            p.unlink()
                        except Exception:
                            pass
        return {"library": self.list_saved_pdfs()}

    # PDF Open, Render, Thumbnails & Save
    def open_pdf_dialog(self) -> dict:
        if self._window is None:
            return {}
        result = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=False,
            file_types=("PDF Files (*.pdf)",),
        )
        if not result:
            return {}
        return self.load_pdf(result[0])

    def load_pdf(self, path: str, saved_meta: dict | None = None, forced_doc_id: str | None = None, display_path: str | None = None) -> dict:
        if not path or not os.path.exists(path):
            return {}
        self._stop_event.set()
        raw_bytes = Path(path).read_bytes()
        doc_id = forced_doc_id or self._compute_doc_id(path, raw_bytes)

        if saved_meta is None:
            meta_file = LIBRARY_DIR / f"{doc_id}.meta.json"
            if meta_file.exists():
                try:
                    saved_meta = json.loads(meta_file.read_text(encoding="utf-8"))
                except Exception:
                    saved_meta = None

        app_pdf_file = LIBRARY_DIR / f"{doc_id}.pdf"
        if saved_meta and saved_meta.get("has_custom_pages") and app_pdf_file.exists():
            raw_bytes = app_pdf_file.read_bytes()

        eff_path = display_path or path
        with self._doc_lock:
            self._run_token += 1
            if self._doc is not None:
                try:
                    self._doc.close()
                except Exception:
                    pass
            doc = pymupdf.open(stream=raw_bytes, filetype="pdf")
            self._doc = doc
            self._pdf_path = eff_path
            self._pdf_bytes = raw_bytes
            self._doc_id = doc_id
            self._has_custom_pages = bool(saved_meta and saved_meta.get("has_custom_pages"))
            self._pdf_dirty = False

            page_sizes = []
            existing_highlights: dict[str, list] = {}
            existing_annots: dict[str, dict] = {}
            hl_counter = 1

            for idx in range(len(doc)):
                page = doc[idx]
                pw, ph = float(page.rect.width), float(page.rect.height)
                page_sizes.append({"w": pw, "h": ph})

                if not saved_meta:
                    page_hls = []
                    for annot in page.annots() or []:
                        if annot.type[0] == 8:
                            stroke = annot.colors.get("stroke") or (1.0, 0.92, 0.2)
                            hex_col = rgb01_to_hex(stroke)
                            verts = annot.vertices or []
                            rects = []
                            for k in range(0, len(verts) - 3, 4):
                                xs = [verts[k + m][0] for m in range(4)]
                                ys = [verts[k + m][1] for m in range(4)]
                                rects.append([
                                    round(min(xs) / pw, 5),
                                    round(min(ys) / ph, 5),
                                    round(max(xs) / pw, 5),
                                    round(max(ys) / ph, 5),
                                ])
                            if not rects:
                                r = annot.rect
                                rects.append([
                                    round(r.x0 / pw, 5),
                                    round(r.y0 / ph, 5),
                                    round(r.x1 / pw, 5),
                                    round(r.y1 / ph, 5),
                                ])
                            page_hls.append({
                                "id": f"imp_{hl_counter}",
                                "colorHex": hex_col,
                                "colorId": "custom",
                                "rects": rects,
                            })
                            hl_counter += 1
                    if page_hls:
                        existing_highlights[str(idx)] = page_hls

            restored = False
            restored_opacity = None
            restored_page = 1
            restored_topic_map = []
            if saved_meta:
                existing_highlights = saved_meta.get("highlights") or {}
                existing_annots = saved_meta.get("annots") or {}
                restored_opacity = saved_meta.get("opacity")
                restored_page = int(saved_meta.get("last_page", 1))
                restored_topic_map = saved_meta.get("topicMap") or []
                restored = True

            fname = os.path.basename(eff_path)
            book_look = default_book_look(fname, doc_id)
            if saved_meta and isinstance(saved_meta.get("book_look"), dict):
                book_look.update({k: v for k, v in saved_meta["book_look"].items() if v is not None})

            return {
                "doc_id": doc_id,
                "path": eff_path,
                "filename": fname,
                "total_pages": len(doc),
                "page_sizes": page_sizes,
                "existing_highlights": existing_highlights,
                "existing_annots": existing_annots,
                "restored": restored,
                "restored_opacity": restored_opacity,
                "restored_page": restored_page,
                "topic_map": restored_topic_map,
                "book_look": book_look,
            }

    def insert_pdf_page(self, opts: dict) -> dict:
        with self._doc_lock:
            if self._doc is None:
                return {"error": "Open a PDF first."}
            total = len(self._doc)
            try:
                index = int(opts.get("index", total))
            except Exception:
                index = total
            index = max(0, min(total, index))
            ref_idx = max(0, min(total - 1, index if index < total else total - 1))
            pw, ph = (float(self._doc[ref_idx].rect.width), float(self._doc[ref_idx].rect.height)) if total > 0 else (595.0, 842.0)

            page = self._doc.new_page(pno=index, width=pw, height=ph)
            draw_template_page(
                page,
                page_type=str(opts.get("page_type", "lined")),
                paper_tint=str(opts.get("paper_tint", "white")),
                title=str(opts.get("title", "")),
            )
            self._pdf_bytes = self._doc.tobytes(garbage=0)
            self._has_custom_pages = True
            self._pdf_dirty = True
            page_sizes = [{"w": float(p.rect.width), "h": float(p.rect.height)} for p in self._doc]
            return {
                "ok": True,
                "inserted_at": index,
                "total_pages": len(self._doc),
                "page_sizes": page_sizes,
            }

    def delete_pdf_page(self, index: int) -> dict:
        with self._doc_lock:
            if self._doc is None:
                return {"error": "Open a PDF first."}
            total = len(self._doc)
            if total <= 1:
                return {"error": "Cannot remove the only remaining page in the PDF."}
            idx = int(index)
            if idx < 0 or idx >= total:
                return {"error": "Page index out of range."}
            self._doc.delete_page(idx)
            self._pdf_bytes = self._doc.tobytes(garbage=0)
            self._has_custom_pages = True
            self._pdf_dirty = True
            page_sizes = [{"w": float(p.rect.width), "h": float(p.rect.height)} for p in self._doc]
            return {
                "ok": True,
                "deleted_at": idx,
                "total_pages": len(self._doc),
                "page_sizes": page_sizes,
            }

    def render_page(self, page_idx: int, dpi: int = 144) -> dict:
        with self._doc_lock:
            if self._doc is None or page_idx < 0 or page_idx >= len(self._doc):
                return {}
            page = self._doc[page_idx]
            pw, ph = float(page.rect.width), float(page.rect.height)
            pix = page.get_pixmap(dpi=min(200, max(96, int(dpi))), annots=False)
            words = [
                [
                    round(w[0] / pw, 4),
                    round(w[1] / ph, 4),
                    round(w[2] / pw, 4),
                    round(w[3] / ph, 4),
                    w[4][:28],
                ]
                for w in page.get_text("words")
            ]

        b64 = base64.b64encode(pix.tobytes("png")).decode("ascii")
        return {
            "imgSrc": f"data:image/png;base64,{b64}",
            "words": words,
        }

    def render_thumbnail(self, page_idx: int) -> str:
        with self._doc_lock:
            if self._doc is None or page_idx < 0 or page_idx >= len(self._doc):
                return ""
            page = self._doc[page_idx]
            scale = 140.0 / max(1.0, float(page.rect.width))
            pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), annots=False)

        b64 = base64.b64encode(pix.tobytes("png")).decode("ascii")
        return f"data:image/png;base64,{b64}"

    # Auto-Highlight Worker (with multi-API-key rotation on 429 quota limits)
    def start_auto_highlight(self, opts: dict) -> dict:
        if self._worker and self._worker.is_alive():
            return {"error": "Auto-Highlight is already running."}
        if self._doc is None:
            return {"error": "Open an NCERT PDF first."}

        api_keys = [
            {"id": str(k["id"]), "label": str(k.get("label", "Key")), "key": str(k["key"]).strip()}
            for k in (opts.get("api_keys") or [])
            if isinstance(k, dict) and str(k.get("key", "")).strip()
        ]
        active_key_id = str(opts.get("active_key_id", ""))
        fallback_key = str(opts.get("api_key", "")).strip()
        if not api_keys and fallback_key:
            api_keys = [{"id": "k_1", "label": "Key 1", "key": fallback_key}]
            active_key_id = "k_1"
        if not api_keys:
            return {"error": "Gemini API key is required."}

        # Order keys starting from the active key so rotation moves through backups cleanly
        start_idx = next((i for i, k in enumerate(api_keys) if k["id"] == active_key_id), 0)
        ordered_keys = api_keys[start_idx:] + api_keys[:start_idx]

        model_name = str(opts.get("model_name", "gemini-3.5-flash-lite")).strip() or "gemini-3.5-flash-lite"
        swatches = opts.get("swatches") or []
        if not swatches:
            return {"error": "No highlight colours configured."}

        with self._doc_lock:
            if self._doc is None:
                return {"error": "Open an NCERT PDF first."}
            total_doc_pages = len(self._doc)
            run_doc_id = self._doc_id
            run_token = self._run_token
        try:
            target_pages = parse_page_range(str(opts.get("page_range", "All")), total_doc_pages)
        except Exception as exc:
            return {"error": str(exc)}

        run_opts = {
            "api_keys": ordered_keys,
            "auto_rotate_keys": bool(opts.get("auto_rotate_keys", True)),
            "model_name": model_name,
            "subject": str(opts.get("subject", "Auto (NCERT)")),
            "color_mode": str(opts.get("color_mode", "hybrid")),
            "target_pages": target_pages,
            "enable_pyq": bool(opts.get("enable_pyq", True)),
            "enable_formulas": bool(opts.get("enable_formulas", True)),
            "enable_flowcharts": bool(opts.get("enable_flowcharts", True)),
            "cross_page_ctx": bool(opts.get("cross_page_ctx", True)),
            "swatches": swatches,
            "run_doc_id": run_doc_id,
            "run_token": run_token,
        }
        self._write_config({
            "api_key": ordered_keys[0]["key"],
            "api_keys": api_keys,
            "active_key_id": ordered_keys[0]["id"],
            "auto_rotate_keys": run_opts["auto_rotate_keys"],
            "model_name": model_name,
            "subject": run_opts["subject"],
            "color_mode": run_opts["color_mode"],
            "opt_pyq_tags": run_opts["enable_pyq"],
            "opt_formula_boxes": run_opts["enable_formulas"],
            "opt_flowcharts": run_opts["enable_flowcharts"],
            "opt_legend_page": bool(opts.get("add_legend", True)),
            "opt_cross_page_ctx": run_opts["cross_page_ctx"],
            "swatches": opts.get("all_swatches") or swatches,
        })
        self._stop_event.clear()
        self._worker = threading.Thread(
            target=self._run_auto_highlight,
            args=(run_opts,),
            daemon=True,
        )
        self._worker.start()
        return {"started": True}

    def stop_auto_highlight(self) -> None:
        self._stop_event.set()

    def _call_gemini(self, client: genai.Client, model_name: str, sys_prompt: str, user_prompt: str) -> dict:
        last_err = None
        for attempt in range(3):
            if self._stop_event.is_set():
                return {}
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=user_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=sys_prompt,
                        response_mime_type="application/json",
                        response_schema=PageAnnotations,
                        temperature=0.2,
                    ),
                )
                return parse_ai_response(resp.text)
            except Exception as exc:
                last_err = exc
                err_s = str(exc)
                if "404" in err_s or "NOT_FOUND" in err_s:
                    raise RuntimeError(f"Model '{model_name}' not found (404).") from exc
                if "429" in err_s or "RESOURCE_EXHAUSTED" in err_s or "401" in err_s or "403" in err_s:
                    # Surface immediately so key rotation can switch without waiting
                    if "per day" in err_s.lower() or "401" in err_s or "403" in err_s or attempt == 1:
                        raise
                wait_s = 2 * (attempt + 1)
                for _ in range(wait_s * 2):
                    if self._stop_event.is_set():
                        return {}
                    time.sleep(0.5)
        raise last_err

    def _run_auto_highlight(self, run_opts: dict) -> None:
        run_doc_id = run_opts.get("run_doc_id", "")
        run_token = run_opts.get("run_token", -1)
        try:
            key_list = run_opts["api_keys"]
            key_idx = 0
            client = genai.Client(api_key=key_list[key_idx]["key"])
            swatches = run_opts["swatches"]
            color_mode = run_opts.get("color_mode", "hybrid")
            topic_color_map: dict[str, dict] = {}
            swatch_map = {sw["id"]: sw for sw in swatches}
            fallback_sw = swatches[0]
            target_pages = run_opts["target_pages"]
            total_target = len(target_pages)

            rolling_context = ""
            for step_idx, idx in enumerate(target_pages):
                if self._stop_event.is_set() or self._closing or self._run_token != run_token:
                    break

                sys_prompt = build_system_prompt(
                    swatches=swatches,
                    subject=run_opts["subject"],
                    color_mode=color_mode,
                    topic_color_map=topic_color_map,
                    enable_pyq=run_opts["enable_pyq"],
                    enable_formulas=run_opts["enable_formulas"],
                    enable_flowcharts=run_opts["enable_flowcharts"],
                )

                active_lbl = key_list[key_idx]["label"]
                self._eval(
                    f"onAiProgress({step_idx}, {total_target}, {json.dumps(f'Highlighting Page {idx + 1} ({step_idx + 1} of {total_target}) • {active_lbl}...')})"
                )

                with self._doc_lock:
                    if self._doc is None or self._run_token != run_token or self._doc_id != run_doc_id or idx >= len(self._doc):
                        break
                    page = self._doc[idx]
                    dehyphen = getattr(pymupdf, "TEXT_DEHYPHENATE", 0)
                    text = page.get_text("text", flags=dehyphen).strip()

                if len(text) < 40:
                    continue

                ctx_hdr = f"Previous page topic: {rolling_context}\n\n" if (run_opts["cross_page_ctx"] and rolling_context) else ""
                user_prompt = f"{ctx_hdr}Analyze and annotate NCERT Page {idx + 1}:\n\n{text}"

                data = None
                while True:
                    try:
                        data = self._call_gemini(client, run_opts["model_name"], sys_prompt, user_prompt)
                        break
                    except Exception as exc:
                        err_s = str(exc)
                        can_rotate = (
                            run_opts["auto_rotate_keys"]
                            and key_idx + 1 < len(key_list)
                            and any(t in err_s for t in ("429", "RESOURCE_EXHAUSTED", "401", "403", "API_KEY"))
                        )
                        if can_rotate:
                            key_idx += 1
                            next_k = key_list[key_idx]
                            client = genai.Client(api_key=next_k["key"])
                            self._write_config({"api_key": next_k["key"], "active_key_id": next_k["id"]})
                            next_lbl = next_k["label"]
                            self._eval(f"onActiveKeyRotated({json.dumps(next_k['id'])}, {json.dumps(next_lbl)})")
                            self._eval(
                                f"onAiProgress({step_idx}, {total_target}, {json.dumps(f'Switched to {next_lbl} • Page {idx + 1}...')})"
                            )
                            continue
                        raise

                if self._stop_event.is_set() or data is None:
                    break

                if data.get("topic_summary"):
                    rolling_context = str(data["topic_summary"]).strip()

                with self._doc_lock:
                    if self._doc is None or self._run_token != run_token or self._doc_id != run_doc_id or idx >= len(self._doc):
                        break
                    page = self._doc[idx]
                    pw, ph = float(page.rect.width), float(page.rect.height)
                    min_x0, max_x1 = get_page_text_bounds(page)
                    obstacles = collect_page_obstacles(page)
                    occupied_rects: list[pymupdf.Rect] = []

                    highlights_out = []
                    formulas_out = []
                    checks_out = []
                    pyqs_out = []
                    flowcharts_out = []

                    for item in data.get("annotations", []):
                        phrase = str(item.get("phrase", "")).strip()
                        topic_name = str(item.get("topic", "")).strip()
                        col_id = str(item.get("color", fallback_sw["id"])).lower()
                        sw = swatch_map.get(col_id, fallback_sw)

                        # Enforce consistent topic-based colour when Topic mode is selected
                        if color_mode == "topic" and topic_name:
                            t_key = topic_name.lower()
                            if t_key in topic_color_map:
                                sw = topic_color_map[t_key]
                            else:
                                # Pick next unused swatch or Gemini's choice so topics stay visually distinct
                                used_ids = {v["id"] for v in topic_color_map.values()}
                                if sw["id"] in used_ids and len(used_ids) < len(swatches):
                                    sw = next(s for s in swatches if s["id"] not in used_ids)
                                topic_color_map[t_key] = {"id": sw["id"], "hex": sw["hex"], "topic": topic_name}
                        elif topic_name and topic_name.lower() not in topic_color_map:
                            topic_color_map[topic_name.lower()] = {"id": sw["id"], "hex": sw["hex"], "topic": topic_name}

                        pyq_tag = str(item.get("neet_pyq", "")).strip()
                        is_formula = bool(item.get("is_formula", False))
                        is_var = bool(item.get("is_variable_def", False))

                        rects = search_phrase_rects(page, phrase)
                        if not rects:
                            continue

                        norm_rects = [
                            [round(r.x0 / pw, 5), round(r.y0 / ph, 5), round(r.x1 / pw, 5), round(r.y1 / ph, 5)]
                            for r in rects
                        ]
                        highlights_out.append({
                            "colorHex": sw["hex"],
                            "colorId": sw["id"],
                            "topic": topic_name,
                            "rects": norm_rects,
                        })

                        full_r = union_rects(rects)
                        first_r = rects[0]
                        if run_opts["enable_formulas"] and is_formula:
                            fr = full_r + (-2.5, -2.0, 2.5, 2.0)
                            formulas_out.append([
                                round(fr.x0 / pw, 5), round(fr.y0 / ph, 5),
                                round(fr.x1 / pw, 5), round(fr.y1 / ph, 5),
                            ])
                        if run_opts["enable_formulas"] and is_var:
                            checks_out.append([round(first_r.x0 / pw, 5), round(first_r.y0 / ph, 5)])

                        if run_opts["enable_pyq"] and pyq_tag:
                            p_rect, wrapped_tag, fontsize = compute_pyq_rect(
                                page, pyq_tag, first_r, min_x0, obstacles, occupied_rects
                            )
                            if p_rect is not None:
                                pyqs_out.append({
                                    "rect": [
                                        round(p_rect.x0 / pw, 5), round(p_rect.y0 / ph, 5),
                                        round(p_rect.x1 / pw, 5), round(p_rect.y1 / ph, 5),
                                    ],
                                    "text": wrapped_tag,
                                    "fontsize": fontsize,
                                })

                    if run_opts["enable_flowcharts"]:
                        for raw_note in data.get("margin_notes", [])[:2]:
                            try:
                                note = MarginNote(**raw_note)
                            except Exception:
                                continue
                            anchor_rects = search_phrase_rects(page, note.anchor_phrase)
                            anchor_y = anchor_rects[0].y0 if anchor_rects else 90.0 + len(flowcharts_out) * 90.0
                            slot, card_text = compute_margin_note_slot(
                                page, anchor_y, note, min_x0, max_x1, obstacles, occupied_rects
                            )
                            if slot is not None:
                                flowcharts_out.append({
                                    "rect": [
                                        round(slot.x0 / pw, 5), round(slot.y0 / ph, 5),
                                        round(slot.x1 / pw, 5), round(slot.y1 / ph, 5),
                                    ],
                                    "text": card_text,
                                    "noteType": note.note_type.lower(),
                                })

                payload = {
                    "highlights": highlights_out,
                    "topicMap": list(topic_color_map.values()),
                    "annots": {
                        "formulas": formulas_out,
                        "checks": checks_out,
                        "pyqs": pyqs_out,
                        "flowcharts": flowcharts_out,
                    },
                }
                if self._run_token != run_token or self._closing:
                    break
                self._eval(f"onPageAnnotated({idx}, {json.dumps(payload)})")
                self._eval(
                    f"onAiProgress({step_idx + 1}, {total_target}, {json.dumps(f'Highlighting Page {idx + 1} ({step_idx + 1} of {total_target})...')})"
                )

            if self._run_token == run_token and not self._closing:
                self._eval(f"onAiFinished({json.dumps({'done': True})})")
        except Exception as exc:
            if self._run_token == run_token and not self._closing:
                self._eval(f"onAiFinished({json.dumps({'error': str(exc)})})")

    # Save PDF with Native PyMuPDF Annotations
    def save_pdf_dialog(self, payload: dict) -> dict:
        if self._window is None or not self._pdf_path:
            return {"error": "No PDF loaded."}

        base, ext = os.path.splitext(os.path.basename(self._pdf_path))
        default_name = base if base.endswith("_Highlighted") else f"{base}_Highlighted"
        result = self._window.create_file_dialog(
            webview.FileDialog.SAVE,
            directory=os.path.dirname(self._pdf_path),
            save_filename=f"{default_name}{ext}",
            file_types=("PDF Files (*.pdf)",),
        )
        if not result:
            return {}
        out_path = result[0] if isinstance(result, (list, tuple)) else result
        if not out_path.lower().endswith(".pdf"):
            out_path += ".pdf"

        return self.export_pdf(out_path, payload)

    def export_pdf(
        self,
        out_path: str,
        payload: dict,
        raw_bytes_override: bytes | None = None,
        src_path_override: str = "",
        fast_mode: bool = False,
        require_meta_file: Path | None = None,
    ) -> dict:
        opacity = float(payload.get("opacity", 0.38))
        highlights = payload.get("highlights") or {}
        annots = payload.get("annots") or {}

        if raw_bytes_override is not None or src_path_override:
            raw_bytes = raw_bytes_override or b""
            src_path = src_path_override
        else:
            with self._doc_lock:
                raw_bytes = self._pdf_bytes
                src_path = self._pdf_path
        out_doc = pymupdf.open(stream=raw_bytes, filetype="pdf") if raw_bytes else pymupdf.open(src_path)
        tmp_path = f"{out_path}.{threading.get_ident()}.tmp"
        try:
            for idx in range(len(out_doc)):
                page = out_doc[idx]
                pw, ph = float(page.rect.width), float(page.rect.height)

                # Clear prior Chroma NCERT annotations so edits/deletions persist cleanly
                for a in list(page.annots() or []):
                    if a.type[0] == 8 or (a.info or {}).get("subject") == "ChromaNCERT":
                        page.delete_annot(a)

                for item in highlights.get(str(idx), []):
                    rects = [
                        pymupdf.Rect(r[0] * pw, r[1] * ph, r[2] * pw, r[3] * ph)
                        for r in item.get("rects", [])
                    ]
                    if not rects:
                        continue
                    hl = page.add_highlight_annot(rects)
                    hl.set_colors(stroke=hex_to_rgb01(item.get("colorHex", "#00D2FF")))
                    hl.set_info(subject="ChromaNCERT")
                    hl.update(opacity=opacity)

                page_a = annots.get(str(idx), {})
                for fr in page_a.get("formulas", []):
                    box = page.add_rect_annot(pymupdf.Rect(fr[0] * pw, fr[1] * ph, fr[2] * pw, fr[3] * ph))
                    box.set_colors(stroke=RED_INK)
                    box.set_border(width=1.25)
                    box.set_info(subject="ChromaNCERT")
                    box.update()

                for pt in page_a.get("checks", []):
                    x_right = max(pt[0] * pw - 3.0, 10.0)
                    x_left = max(x_right - 9.0, 2.0)
                    y_mid = pt[1] * ph + 5.0
                    ink = page.add_ink_annot([[(x_left, y_mid), (x_left + 3.0, y_mid + 3.5), (x_right, y_mid - 4.0)]])
                    ink.set_colors(stroke=RED_INK)
                    ink.set_border(width=1.6)
                    ink.set_info(subject="ChromaNCERT")
                    ink.update()

                for p in page_a.get("pyqs", []):
                    pr = p["rect"]
                    tag = page.add_freetext_annot(
                        pymupdf.Rect(pr[0] * pw, pr[1] * ph, pr[2] * pw, pr[3] * ph),
                        p["text"],
                        fontsize=float(p.get("fontsize", 5.5)),
                        fontname="hebo",
                        text_color=RED_INK,
                        fill_color=PYQ_FILL,
                        align=pymupdf.TEXT_ALIGN_CENTER,
                    )
                    tag.set_border(width=0.25)
                    tag.set_info(subject="ChromaNCERT")
                    tag.update()

                for f in page_a.get("flowcharts", []):
                    fr = f["rect"]
                    is_mnem = f.get("noteType") == "mnemonic"
                    card = page.add_freetext_annot(
                        pymupdf.Rect(fr[0] * pw, fr[1] * ph, fr[2] * pw, fr[3] * ph),
                        f["text"],
                        fontsize=6.6,
                        fontname="helv",
                        text_color=MNEMONIC_TEXT if is_mnem else FLOWCHART_TEXT,
                        fill_color=MNEMONIC_FILL if is_mnem else FLOWCHART_FILL,
                        align=pymupdf.TEXT_ALIGN_LEFT,
                    )
                    card.set_border(width=0.6)
                    card.set_info(subject="ChromaNCERT")
                    card.update()

                for tb in page_a.get("textboxes", []):
                    raw_tb_txt = str(tb.get("text", "")).replace("\r\n", "\n").replace("\r", "\n").strip()
                    txt = sanitize_ascii_pdf_text(raw_tb_txt)
                    r = tb.get("rect")
                    if not txt or not r or len(r) < 4:
                        continue
                    x0, y0 = max(0.0, r[0] * pw), max(0.0, r[1] * ph)
                    x1 = min(pw, max(x0 + 36.0, r[2] * pw))
                    y1 = min(ph, max(y0 + 18.0, r[3] * ph))
                    bg = str(tb.get("bgHex", "transparent"))
                    has_bg = bg not in ("", "transparent", "none")
                    fill_col = hex_to_rgb01(bg) if has_bg else None
                    tb_annot = page.add_freetext_annot(
                        pymupdf.Rect(x0, y0, x1, y1),
                        txt,
                        fontsize=max(7.0, min(28.0, float(tb.get("fontSize", 11)))),
                        fontname="helv",
                        text_color=hex_to_rgb01(str(tb.get("colorHex", "#111827"))),
                        fill_color=fill_col,
                        align=pymupdf.TEXT_ALIGN_LEFT,
                    )
                    tb_annot.set_border(width=0.5 if has_bg else 0.0)
                    tb_annot.set_info(subject="ChromaNCERT")
                    tb_annot.update()

            if payload.get("add_legend"):
                leg_page = out_doc.new_page(pno=0, width=595, height=842)
                leg_page.insert_text((48, 56), "Chroma NCERT - Colour Code & Topic Legend", fontsize=18, fontname="hebo", color=(0.04, 0.06, 0.12))
                y = 100
                topic_map = payload.get("topicMap") or []
                if topic_map:
                    leg_page.insert_text((48, y), "Topics Covered:", fontsize=12, fontname="hebo", color=(0.15, 0.15, 0.15))
                    y += 18
                    for t_entry in topic_map[:12]:
                        leg_page.draw_rect(pymupdf.Rect(48, y - 9, 76, y + 5), color=(0.3, 0.3, 0.3), fill=hex_to_rgb01(t_entry["hex"]), width=0.6)
                        leg_page.insert_text((86, y + 2), sanitize_ascii_pdf_text(f"{t_entry['topic']} ({t_entry['id']})"), fontsize=9.8, fontname="helv", color=(0.15, 0.15, 0.15))
                        y += 20
                    y += 10
                leg_page.insert_text((48, y), "Colour Palette:", fontsize=12, fontname="hebo", color=(0.15, 0.15, 0.15))
                y += 18
                pal_start_y = y
                col_x = 48
                max_pal_y = y
                for sw in (payload.get("swatches") or []):
                    if y > 710:
                        if col_x < 280:
                            col_x = 305
                            y = pal_start_y
                        else:
                            break
                    swatch_rect = pymupdf.Rect(col_x, y - 9, col_x + 28, y + 5)
                    leg_page.draw_rect(swatch_rect, color=(0.3, 0.3, 0.3), fill=hex_to_rgb01(sw["hex"]), width=0.6)
                    lbl_txt = f"{sw['id'].capitalize()}: {sanitize_ascii_pdf_text(sw['label'])}"
                    if len(lbl_txt) > 36 and col_x >= 280:
                        lbl_txt = lbl_txt[:33] + "..."
                    leg_page.insert_text((col_x + 38, y + 2), lbl_txt, fontsize=8.8 if col_x >= 280 else 9.2, fontname="helv", color=(0.15, 0.15, 0.15))
                    y += 18
                    if y > max_pal_y:
                        max_pal_y = y
                y = max_pal_y + 12
                if payload.get("enable_pyq", True):
                    leg_page.draw_rect(pymupdf.Rect(48, y - 11, 108, y + 5), color=RED_INK, fill=PYQ_FILL, width=0.6)
                    leg_page.insert_text((55, y + 1), "NEET 2024", fontsize=8, fontname="hebo", color=RED_INK)
                    leg_page.insert_text((120, y + 1), "Left-margin red badge: Line previously tested in NEET PYQs", fontsize=10, fontname="helv", color=(0.15, 0.15, 0.15))
                    y += 26
                if payload.get("enable_formulas", True):
                    leg_page.draw_rect(pymupdf.Rect(48, y - 11, 108, y + 5), color=RED_INK, width=1.2)
                    leg_page.insert_text((56, y + 1), "S = CA^Z", fontsize=8, fontname="hebo", color=(0.2, 0.2, 0.2))
                    leg_page.insert_text((120, y + 1), "Red box: Must-memorise formula (red tick marks variable defs)", fontsize=10, fontname="helv", color=(0.15, 0.15, 0.15))
                    y += 26
                if payload.get("enable_flowcharts", True):
                    leg_page.draw_rect(pymupdf.Rect(48, y - 11, 108, y + 5), color=FLOWCHART_TEXT, fill=FLOWCHART_FILL, width=0.6)
                    leg_page.insert_text((53, y + 1), "A -> B -> C", fontsize=7.5, fontname="helv", color=FLOWCHART_TEXT)
                    leg_page.insert_text((120, y + 1), "Blank-side card: Arrow flowchart or diagram mnemonic", fontsize=10, fontname="helv", color=(0.15, 0.15, 0.15))

            out_doc.save(tmp_path, garbage=(1 if fast_mode else 4), deflate=True)
            out_doc.close()
            with self._export_lock:
                if require_meta_file is not None and not require_meta_file.exists():
                    return {"cancelled": True}
                os.replace(tmp_path, out_path)
            return {"saved_path": out_path, "filename": os.path.basename(out_path)}
        finally:
            try:
                out_doc.close()
            except Exception:
                pass
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass


def main() -> None:
    enable_high_dpi_awareness()
    api = HighlightAppAPI()
    html_file = resource_path("ui_studio.html")
    ico_file = resource_path("app_icon.ico")

    window = webview.create_window(
        title="Chroma NCERT",
        url=html_file.as_uri(),
        js_api=api,
        width=1260,
        height=800,
        min_size=(960, 620),
        frameless=True,
        easy_drag=False,
        background_color="#0B101E",
        text_select=False,
        zoomable=False,
    )
    api._attach_window(window)
    webview.start(icon=str(ico_file) if ico_file.exists() else None)


if __name__ == "__main__":
    main()
