# pyinstaller packaging/gmst.spec: the app with its own window, and the command line, for the computer it runs on.
import sys
from importlib.metadata import distributions
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

sys.path.insert(0, str(Path(SPECPATH).parent))
from gmst import __version__

R = Path(SPECPATH).parent
MAC, ICON = sys.platform == "darwin", str(R / "docs/gmst.ico")
# The licence of everything that is packed in goes with it.
LICENCES, OWN = [], R / "packaging/licences"  # there: the texts that a library has in its source, but not in what pip gets


def place(name, f):
    """A folder for each library, and in it one for each library that it brings along, as their files often have the same name."""
    parts = [p.split("-")[0] if p.endswith(".dist-info") else p for p in f.parts[:-1] if p not in ("licenses", "_vendor", "..")]
    return "/".join(["licences", name, *(p.replace(".", "_") for p in parts[1:])])


for d in distributions():
    name = d.metadata["Name"]
    if name.lower() == "getmyshittogether":
        continue
    found = [(str(f.locate()), place(name, f)) for f in d.files or [] if (f.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE", "THIRDPARTY")) or "licenses" in f.parts[:-1])
             and f.suffix not in (".py", ".pyc") and f.locate().is_file()]
    found += [(str(f), f"licences/{name}") for f in (OWN / name).glob("*")]
    if not found:
        raise SystemExit(f"{name} has no licence text. Put the one from its source in packaging/licences/{name}.")
    LICENCES += found
same = {}
for f, to in LICENCES:
    if same.setdefault((to, Path(f).name), Path(f).read_bytes()) != Path(f).read_bytes():
        raise SystemExit(f"two licence texts would be {to}/{Path(f).name}")
LICENCES += [(str(f), "licences/Python") for f in (Path(sys.base_prefix) / "LICENSE.txt", Path(sys.base_prefix) / f"lib/python3.{sys.version_info[1]}/LICENSE.txt") if f.is_file()]
LICENCES.append((str(R / "LICENSE"), "licences/GetMyShitTogether"))
for f in ("model_quantized.onnx", "vocab.txt"):
    if not (R / "gmst/model" / f).is_file():
        raise SystemExit("Get the language model first: python packaging/model.py")
LICENCES += [(str(f), "licences/bge-small-en-v1.5") for f in (OWN / "bge-small-en-v1.5").glob("*")]
a = Analysis([str(R / "gmst/__main__.py")], pathex=[str(R)],
             datas=[(str(R / "gmst/ui"), "gmst/ui"), (str(R / "gmst/recipes"), "gmst/recipes"), (str(R / "gmst/words.toml"), "gmst"), (str(R / "gmst/public.json"), "gmst"), (str(R / "gmst/examples"), "gmst/examples"), (str(R / "gmst/model"), "gmst/model"), *LICENCES, *collect_data_files("rapidocr", excludes=["**/*.ttf"])],
             hiddenimports=["pi_heif", "rapidocr", "rapidocr.inference_engine.onnxruntime",
                            "statistics", "fractions", "decimal", "textwrap", "unicodedata"] + (["AppKit", "Foundation", "WebKit"] if MAC else []))
a.binaries = [b for b in a.binaries if "videoio_ffmpeg" not in b[0]]  # reads films, which nobody asks for here. A third of the size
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
