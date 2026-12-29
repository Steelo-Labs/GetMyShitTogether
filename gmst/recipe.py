"""Recipes: which folders exist, and what belongs in each. Plain TOML, easy to share."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from .paths import DUPES, REVIEW, clean_folder

BUILT_IN = Path(__file__).parent / "recipes"
MAX_FOLDERS = 80


def _strings(value) -> list[str]:
    return [str(v).lower().strip()[:80] for v in value if str(v).strip()] if isinstance(value, list) else []


def validate(raw: dict) -> dict:
    """Check a recipe from a file, the page or a model. Raises ValueError with what to fix."""
    folders, ids = [], set()
    for f in raw.get("folder") or raw.get("folders") or []:
        fid = re.sub(r"[^a-z0-9-]+", "-", str(f.get("id") or f.get("path") or "").lower()).strip("-")[:40]
        if not fid or fid in ids or fid in ("stay", "clear"):
            raise ValueError(f"The id “{fid}” is taken or empty. Give this folder another one.")
        path = str(f.get("path", ""))
        clean = clean_folder(path)
        if clean.split("/")[0].lower() in (DUPES.lower(), REVIEW.lower()) or clean.startswith("{year}"):
            raise ValueError(f"“{clean}” cannot be the start of a folder. Choose another name.")
        ids.add(fid)
        folders.append(
            {
                "id": fid,
                "path": clean,
                "about": str(f.get("about", ""))[:300],
                "kinds": _strings(f.get("kinds")),
                "exts": _strings(f.get("exts")),
                "words": _strings(f.get("words")),
                "off": bool(f.get("off")),
            }
        )
    if not folders:
        raise ValueError("A recipe needs at least one folder.")
    if len(folders) > MAX_FOLDERS:
        raise ValueError(f"A recipe can hold {MAX_FOLDERS} folders at most.")
    return {"name": str(raw.get("name", "Recipe"))[:60], "about": str(raw.get("about", ""))[:300], "folders": folders}


def load(name_or_path: str = "everyday") -> dict:
    path = BUILT_IN / f"{name_or_path}.toml"
    if not re.fullmatch(r"[a-z0-9-]+", name_or_path) or not path.is_file():
        path = Path(name_or_path)
    with open(path, "rb") as f:
        return validate(tomllib.load(f))


def built_in() -> list[dict]:
    out = []
    for path in sorted(BUILT_IN.glob("*.toml")):
        r = load(path.stem)
        out.append({"id": path.stem, "name": r["name"], "about": r["about"], "folders": len(r["folders"])})
    return out
