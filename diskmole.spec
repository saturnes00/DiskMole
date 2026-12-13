# Recette PyInstaller (même principe que JamJay) : transforme DiskMole en appli autonome.
#   python3 -m PyInstaller diskmole.spec
# Résultat : dist/DiskMole.app sur Mac, dist/DiskMole.exe (un seul fichier) sur Windows,
# dist/DiskMole/ sur Linux.
import sys

MAC = sys.platform == "darwin"
WINDOWS = sys.platform.startswith("win")
VERSION = "0.1"

a = Analysis(
    ["app.py"],
    datas=[("icone.png", "."), ("polices/*.ttf", "polices"), ("polices/OFL-Silkscreen.txt", "polices")],
    hiddenimports=["PySide6.QtSvg", "scan", "nettoyage", "mascotte"],
    excludes=["tkinter", "matplotlib", "scipy", "pandas", "IPython", "numpy", "PIL"],
)
pyz = PYZ(a.pure)

if WINDOWS:  # un seul .exe à double-cliquer (il se décompresse au lancement : 2-3 s de plus)
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="DiskMole", console=False,
              icon="icone.ico", upx=False)
else:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="DiskMole",
        console=False,
        icon="icone.icns" if MAC else "icone.ico",
        target_arch=None,
    )
    coll = COLLECT(exe, a.binaries, a.datas, name="DiskMole")

if MAC:
    app = BUNDLE(
        coll,
        name="DiskMole.app",
        icon="icone.icns",
        bundle_identifier="io.github.saturnes00.diskmole",
        version=VERSION,
        info_plist={
            "CFBundleName": "DiskMole",
            "CFBundleDisplayName": "DiskMole",
            "CFBundleShortVersionString": VERSION,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "14.0",
        },
    )
