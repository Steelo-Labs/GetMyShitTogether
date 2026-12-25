# pyinstaller packaging/gmst.spec: the app with its own window, and the command line, for the computer it runs on.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(SPECPATH).parent))
from gmst import __version__

R = Path(SPECPATH).parent
MAC, ICON = sys.platform == "darwin", str(R / "docs/gmst.ico")
a = Analysis([str(R / "gmst/__main__.py")], pathex=[str(R)],
             datas=[(str(R / "gmst/ui"), "gmst/ui"), (str(R / "gmst/recipes"), "gmst/recipes"), (str(R / "gmst/words.toml"), "gmst")],
             hiddenimports=["pi_heif"] + (["AppKit", "Foundation", "WebKit"] if MAC else []))
pyz = PYZ(a.pure)
EXE(pyz, a.scripts, a.binaries, a.datas, name="gmst-mac" if MAC else "gmst", console=True, upx=False, icon=ICON)
if MAC:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="GetMyShitTogether", console=False, upx=False, icon=ICON)
    BUNDLE(COLLECT(exe, a.binaries, a.datas, name="GetMyShitTogether", upx=False), name="GetMyShitTogether.app", icon=ICON,
           bundle_identifier="com.steelolabs.getmyshittogether", version=__version__,
           info_plist={"NSHighResolutionCapable": True, "LSMinimumSystemVersion": "12.0", "NSRequiresAquaSystemAppearance": False,
                       **{f"NS{k}UsageDescription": "To show what is in this folder. Nothing moves until you say so."
                          for k in ("DownloadsFolder", "DesktopFolder", "DocumentsFolder", "RemovableVolumes", "NetworkVolumes")}})
else:
    EXE(pyz, a.scripts, a.binaries, a.datas, name="GetMyShitTogether", console=False, upx=False, icon=ICON)
