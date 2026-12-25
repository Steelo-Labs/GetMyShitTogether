# pyinstaller packaging/gmst.spec: the app with its own window, and the command line, for the computer it runs on.
import sys
from importlib.metadata import distributions
from pathlib import Path

sys.path.insert(0, str(Path(SPECPATH).parent))
from gmst import __version__

R = Path(SPECPATH).parent
MAC, ICON = sys.platform == "darwin", str(R / "docs/gmst.ico")
# The licence of everything that is packed in goes with it.
LICENCES = [(str(f.locate()), f"licences/{d.metadata['Name']}") for d in distributions() for f in d.files or []
            if d.metadata["Name"].lower() != "getmyshittogether" and f.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE")) and f.locate().is_file()]
LICENCES += [(str(f), "licences/Python") for f in (Path(sys.base_prefix) / "LICENSE.txt", Path(sys.base_prefix) / f"lib/python3.{sys.version_info[1]}/LICENSE.txt") if f.is_file()]
LICENCES.append((str(R / "LICENSE"), "licences/GetMyShitTogether"))
a = Analysis([str(R / "gmst/__main__.py")], pathex=[str(R)],
             datas=[(str(R / "gmst/ui"), "gmst/ui"), (str(R / "gmst/recipes"), "gmst/recipes"), (str(R / "gmst/words.toml"), "gmst"), *LICENCES],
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
