import argparse
import datetime
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SPEC_FILE = ROOT / "Chroma NCERT.spec"
VERSION_FILE = ROOT / "version.json"
TOKEN_FILE = ROOT / ".github_token.txt"
EXE_BUILT = ROOT / "dist" / "Chroma NCERT.exe"
RELEASE_DIR = ROOT / "dist" / "release"
SETUP_CS = ROOT / "installer" / "ChromaSetup.cs"
CSC_EXE = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")


def bump_semver(ver: str, kind: str) -> str:
    parts = [int(n) for n in re.findall(r"\d+", ver or "1.0.0")]
    while len(parts) < 3:
        parts.append(0)
    maj, mino, pat = parts[0], parts[1], parts[2]
    if kind == "major":
        return f"{maj + 1}.0.0"
    if kind == "minor":
        return f"{maj}.{mino + 1}.0"
    if kind == "patch":
        return f"{maj}.{mino}.{pat + 1}"
    return f"{maj}.{mino}.{pat}"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(131072)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def stop_running_app() -> None:
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", 'Get-Process -Name "Chroma NCERT" -ErrorAction SilentlyContinue | Stop-Process -Force'],
        capture_output=True,
        check=False,
    )


def build_installer_exe(version: str, out_setup_exe: Path) -> None:
    if not CSC_EXE.exists():
        raise FileNotFoundError(f".NET C# compiler not found at {CSC_EXE}")
    build_tmp = ROOT / "build" / "installer_tmp"
    build_tmp.mkdir(parents=True, exist_ok=True)
    payload_gz = build_tmp / "ChromaPayload.gz"

    print(f"[2/4] Compressing application payload -> {payload_gz.name}...")
    with EXE_BUILT.open("rb") as src_f, gzip.open(payload_gz, "wb", compresslevel=6) as gz_f:
        shutil.copyfileobj(src_f, gz_f, length=262144)

    out_setup_exe.parent.mkdir(parents=True, exist_ok=True)
    if out_setup_exe.exists():
        out_setup_exe.unlink()

    cmd = [
        str(CSC_EXE),
        "/nologo",
        "/optimize+",
        "/target:winexe",
        "/platform:anycpu",
        f"/win32icon:{ROOT / 'app_icon_v3.ico'}",
        f"/out:{out_setup_exe}",
        "/r:System.dll",
        "/r:System.Windows.Forms.dll",
        "/r:System.Drawing.dll",
        "/r:System.Core.dll",
        f"/resource:{payload_gz},ChromaPayload.gz",
        f"/resource:{ROOT / 'app_icon_v3.ico'},ChromaIcon.ico",
        f"/resource:{ROOT / 'app_logo.png'},ChromaLogo.png",
        f"/resource:{VERSION_FILE},ChromaVersion.json",
        str(SETUP_CS),
    ]
    print(f"[3/4] Compiling Windows GUI Installer -> {out_setup_exe.name}...")
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"csc.exe failed:\n{res.stdout}\n{res.stderr}")
    try:
        payload_gz.unlink()
    except Exception:
        pass


def build_portable_zip(version: str, out_zip: Path, ver_meta: dict) -> None:
    print(f"[4/4] Packaging Portable Share ZIP -> {out_zip.name}...")
    install_bat = """@echo off
title Install Chroma NCERT Shortcut
set "TARGET=%LOCALAPPDATA%\\ChromaNCERT"
if not exist "%TARGET%" mkdir "%TARGET%"
copy /Y "%~dp0Chroma NCERT.exe" "%TARGET%\\Chroma NCERT.exe" >nul
copy /Y "%~dp0version.json" "%TARGET%\\version.json" >nul
powershell -NoProfile -Command "$w = New-Object -ComObject WScript.Shell; $s = $w.CreateShortcut([Environment]::GetFolderPath('Desktop') + '\\Chroma NCERT.lnk'); $s.TargetPath = '%TARGET%\\Chroma NCERT.exe'; $s.WorkingDirectory = '%TARGET%'; $s.Save(); $sm = [Environment]::GetFolderPath('StartMenu') + '\\Programs\\Chroma NCERT.lnk'; $s2 = $w.CreateShortcut($sm); $s2.TargetPath = '%TARGET%\\Chroma NCERT.exe'; $s2.WorkingDirectory = '%TARGET%'; $s2.Save()"
echo Installed Chroma NCERT to %TARGET% with Desktop & Start Menu shortcuts!
start "" "%TARGET%\\Chroma NCERT.exe"
pause
"""
    readme = f"""Chroma NCERT v{version}
======================

Option A (Recommended): Double-click "Install Desktop Shortcut.bat"
  - Installs Chroma NCERT to %LocalAppData%\\ChromaNCERT so automatic
    in-app updates work cleanly whenever a new version is published.
  - Creates Desktop and Start Menu shortcuts and launches the app.

Option B (Run directly): Double-click "Chroma NCERT.exe"
  - Runs immediately without installation.

Updates:
  - Chroma NCERT automatically checks: github.com/{ver_meta.get('github_repo', 'aarush230908-lgtm/chroma-ncert')}
  - You can also click the version badge (v{version}) in the top-right bar
    to check for updates or apply a shared update file manually.

Your study books, highlights & API keys are saved safely in your user profile
and are preserved across all updates.
"""
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=5) as zf:
        zf.write(EXE_BUILT, arcname="Chroma NCERT/Chroma NCERT.exe")
        zf.write(VERSION_FILE, arcname="Chroma NCERT/version.json")
        zf.writestr("Chroma NCERT/Install Desktop Shortcut.bat", install_bat)
        zf.writestr("Chroma NCERT/README.txt", readme)


def write_guide(release_dir: Path, ver: str, repo: str) -> None:
    guide = f"""HOW TO SHARE & AUTO-UPDATE CHROMA NCERT (v{ver})
==================================================

1. SHARE THE APP WITH FRIENDS / STUDENTS:
   Send either of these files from:
     {release_dir}

   - Chroma-NCERT-Setup-v{ver}.exe     (Best: 1-click Windows Installer with icon & Desktop shortcut)
   - Chroma-NCERT-v{ver}-Portable.zip  (Alternative: Zipped bundle if WhatsApp/Gmail blocks .exe links)

2. PUBLISH AN UPDATE WHENEVER YOU EDIT THE CODE:
   Step A: Double-click "Publish New Update.bat" in:
             {ROOT}
           It bumps the version automatically, rebuilds the EXE, Setup & ZIP,
           and updates "update_manifest.json".

   Step B: Upload to GitHub Releases on:
             https://github.com/{repo}/releases/new
           - Tag version: v{ver}  (matching version.json, e.g. v1.0.1)
           - Attach ALL files from dist\\release\\ (especially:
               * Chroma-NCERT-Win64.exe
               * update_manifest.json
               * Chroma-NCERT-Setup-v{ver}.exe
               * Chroma-NCERT-v{ver}-Portable.zip)
           - Click "Publish release".

   Tip for automatic 1-click upload without opening the browser:
     Paste a GitHub Personal Access Token (with Contents Read/Write permission)
     into: {TOKEN_FILE}
     and run: python build_release.py --bump patch --publish

3. WHAT HAPPENS ON OTHER PEOPLE'S COMPUTERS:
   Next time they open Chroma NCERT, it checks GitHub Releases automatically,
   glows neon-blue ("Update vX.Y.Z"), and installs & restarts with 1 click
   while keeping all their highlighted NCERT books & API keys!
"""
    (release_dir / "SHARE_AND_UPDATE_GUIDE.txt").write_text(guide, encoding="utf-8")


def find_git_exe() -> str:
    found = shutil.which("git")
    if found:
        return found
    default_git = Path(r"C:\Program Files\Git\cmd\git.exe")
    if default_git.exists():
        return str(default_git)
    raise FileNotFoundError("git executable not found. Install Git for Windows or add it to PATH.")


def git_commit_and_push_release(version: str, repo: str, notes: str) -> None:
    git_exe = find_git_exe()
    tag = f"v{version}"
    if not (ROOT / ".git").exists():
        subprocess.run([git_exe, "init", "-b", "main"], cwd=str(ROOT), check=True)
    subprocess.run([git_exe, "remote", "remove", "origin"], cwd=str(ROOT), capture_output=True, check=False)
    subprocess.run([git_exe, "remote", "add", "origin", f"https://github.com/{repo}.git"], cwd=str(ROOT), check=True)
    subprocess.run([git_exe, "add", "-A"], cwd=str(ROOT), check=True)
    msg = f"Release {tag}: {notes}" if notes else f"Release {tag}"
    subprocess.run([git_exe, "commit", "-m", msg], cwd=str(ROOT), check=False)
    subprocess.run([git_exe, "tag", "-f", tag], cwd=str(ROOT), check=True)
    print(f"\nPushing branch main and tag {tag} to https://github.com/{repo}.git ...")
    push_res = subprocess.run([git_exe, "push", "-u", "origin", "main", "--tags"], cwd=str(ROOT))
    if push_res.returncode != 0:
        print("Notice: Git push did not complete. Make sure the GitHub repository exists and run 'Connect & Push to GitHub.bat'.")


def publish_to_github(repo: str, version: str, notes: str, files: list[Path], token: str) -> str:
    headers = {
        "Authorization": f"Bearer {token.strip()}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "Chroma-NCERT-Release-Publisher/1.0",
    }
    tag = f"v{version}"
    rel_data = None
    get_url = f"https://api.github.com/repos/{repo}/releases/tags/{tag}"
    try:
        with urllib.request.urlopen(urllib.request.Request(get_url, headers=headers), timeout=30) as resp:
            rel_data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise

    if rel_data is None:
        rel_payload = json.dumps({
            "tag_name": tag,
            "name": f"Chroma NCERT {tag}",
            "body": notes or f"Chroma NCERT release {tag}",
            "draft": False,
            "prerelease": False,
        }).encode("utf-8")
        create_url = f"https://api.github.com/repos/{repo}/releases"
        req = urllib.request.Request(create_url, data=rel_payload, headers={**headers, "Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                rel_data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"GitHub Release creation failed (HTTP {exc.code}): {body}") from exc

    existing_assets = {str(a.get("name")): int(a["id"]) for a in (rel_data.get("assets") or []) if a.get("name") and a.get("id")}
    upload_url_tmpl = rel_data["upload_url"].split("{")[0]
    for fpath in files:
        if fpath.name in existing_assets:
            del_url = f"https://api.github.com/repos/{repo}/releases/assets/{existing_assets[fpath.name]}"
            del_req = urllib.request.Request(del_url, headers=headers, method="DELETE")
            try:
                urllib.request.urlopen(del_req, timeout=30).read()
            except Exception:
                pass
        print(f"Uploading {fpath.name} to GitHub Release {tag}...")
        up_url = f"{upload_url_tmpl}?name={fpath.name}"
        raw = fpath.read_bytes()
        up_req = urllib.request.Request(
            up_url,
            data=raw,
            headers={**headers, "Content-Type": "application/octet-stream"},
            method="POST",
        )
        with urllib.request.urlopen(up_req, timeout=300) as resp:
            resp.read()
    return rel_data.get("html_url", f"https://github.com/{repo}/releases/tag/{tag}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Chroma NCERT shareable download packages & auto-update manifest.")
    parser.add_argument("--bump", choices=("none", "patch", "minor", "major"), default="none")
    parser.add_argument("--version", default="")
    parser.add_argument("--notes", default="")
    parser.add_argument("--repo", default="")
    parser.add_argument("--skip-pyinstaller", action="store_true")
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--git-push", action="store_true")
    args = parser.parse_args()

    meta = {
        "app_name": "Chroma NCERT",
        "version": "1.0.0",
        "github_repo": "aarush230908-lgtm/chroma-ncert",
        "manifest_url": "",
        "release_notes": "Initial shareable release of Chroma NCERT.",
    }
    if VERSION_FILE.exists():
        meta.update(json.loads(VERSION_FILE.read_text(encoding="utf-8")))

    if args.version:
        meta["version"] = args.version.lstrip("vV").strip()
    elif args.bump != "none":
        meta["version"] = bump_semver(meta["version"], args.bump)

    if args.notes.strip():
        meta["release_notes"] = args.notes.strip()
    if args.repo.strip():
        meta["github_repo"] = args.repo.strip()

    ver = meta["version"]
    repo = meta["github_repo"]
    VERSION_FILE.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"=== Building Chroma NCERT v{ver} (Repo: {repo}) ===")

    stop_running_app()
    if not args.skip_pyinstaller or not EXE_BUILT.exists():
        print("[1/4] Building Chroma NCERT.exe via PyInstaller...")
        pi = subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", str(SPEC_FILE)], cwd=str(ROOT))
        if pi.returncode != 0:
            raise RuntimeError("PyInstaller build failed.")
    else:
        print("[1/4] Reusing existing dist/Chroma NCERT.exe (--skip-pyinstaller).")

    if not EXE_BUILT.exists():
        raise FileNotFoundError(f"Expected built exe missing: {EXE_BUILT}")

    # Clean old versioned files in dist/release while keeping folder fresh
    RELEASE_DIR.mkdir(parents=True, exist_ok=True)
    for old in RELEASE_DIR.iterdir():
        if old.is_file():
            old.unlink()

    win64_exe = RELEASE_DIR / "Chroma-NCERT-Win64.exe"
    shutil.copy2(EXE_BUILT, win64_exe)
    exe_sha = sha256_file(win64_exe)
    exe_size = win64_exe.stat().st_size

    setup_exe = RELEASE_DIR / f"Chroma-NCERT-Setup-v{ver}.exe"
    build_installer_exe(ver, setup_exe)

    portable_zip = RELEASE_DIR / f"Chroma-NCERT-v{ver}-Portable.zip"
    build_portable_zip(ver, portable_zip, meta)

    manifest = {
        "app_name": "Chroma NCERT",
        "version": ver,
        "released_at": datetime.date.today().isoformat(),
        "notes": meta.get("release_notes", ""),
        "exe_filename": win64_exe.name,
        "download_url": f"https://github.com/{repo}/releases/download/v{ver}/{win64_exe.name}",
        "setup_url": f"https://github.com/{repo}/releases/download/v{ver}/{setup_exe.name}",
        "portable_url": f"https://github.com/{repo}/releases/download/v{ver}/{portable_zip.name}",
        "sha256": exe_sha,
        "size_bytes": exe_size,
    }
    manifest_file = RELEASE_DIR / "update_manifest.json"
    manifest_file.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    write_guide(RELEASE_DIR, ver, repo)

    print("\n=== RELEASE PACKAGE READY ===")
    print(f"Shareable Installer : {setup_exe}")
    print(f"Shareable Zip       : {portable_zip}")
    print(f"Auto-Update Binary  : {win64_exe}")
    print(f"Update Manifest     : {manifest_file}")
    print(f"SHA-256             : {exe_sha}")

    if args.git_push:
        git_commit_and_push_release(ver, repo, meta.get("release_notes", ""))

    if args.publish:
        tok = os.environ.get("GITHUB_TOKEN", "").strip()
        if not tok and TOKEN_FILE.exists():
            tok = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if not tok:
            print("\nNo GITHUB_TOKEN found; skipping automatic upload. Drag dist\\release files to GitHub Releases manually.")
        else:
            html_url = publish_to_github(
                repo,
                ver,
                meta.get("release_notes", ""),
                [win64_exe, manifest_file, setup_exe, portable_zip],
                tok,
            )
            print(f"\nPublished to GitHub Releases: {html_url}")


if __name__ == "__main__":
    main()
