# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['ncert_highlighter_app.py'],
    pathex=[],
    binaries=[],
    datas=[('app_icon.ico', '.'), ('app_logo.png', '.'), ('ui_studio.html', '.'), ('startup_intro.mp4', '.'), ('version.json', '.')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Chroma NCERT',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['app_icon_v3.ico'],
)
