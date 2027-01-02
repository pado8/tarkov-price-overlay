# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for tarkov-price-overlay Python sidecar.
# Build with: pyinstaller tarkov-server.spec  (run from the repository root)

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

datas = collect_data_files("rapidocr_onnxruntime", excludes=["models/*_rec_*.onnx"])
binaries = collect_dynamic_libs("onnxruntime")
hiddenimports = [
    "cv2",
    "uvicorn.workers",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.protocols.websockets.websockets_impl",
    "uvicorn.lifespan.on",
    "uvicorn.lifespan.off",
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
]

datas += [("python-core/models/rapidocr/*.onnx", "models/rapidocr")]
# 레이더 자료: 우리 탈출구 표(extracts_ours.json, scripts/extracts_ours.py) + tarkov.dev 지도 그림 메타(td_maps.json)
datas += [("python-core/data", "data")]


a = Analysis(
    ["python-core/main.py"],
    pathex=["python-core"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["torch", "torchvision", "easyocr"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="tarkov-server",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,  # keep console while we beta-test; flip to False once stable
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # Win11 스마트 앱 컨트롤이 서명 없는 새 exe 를 막는다(releases 이슈 #5): 파이썬 코드 묶음(PKG)을 exe 뒤에 붙이지 않고
    # 옆 파일 tarkov-server.pkg 로 둔다 → tarkov-server.exe 는 PyInstaller 실행기만 남아, build.ps1 의 SOURCE_DATE_EPOCH 고정과 함께
    # 코드가 바뀌어도 해시가 같다. 한 번 평판이 쌓이면 다음 릴리즈에도 안 막힌다.
    # ⚠ PyInstaller·파이썬 버전이나 이 EXE 옵션을 바꾸면 exe 해시가 바뀌어 평판이 0부터 다시 시작한다.
    append_pkg=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="tarkov-server",
)
