"""Fill a new folder with a made-up, messy drive. For demos, screenshots and speed checks.

    python tests/make_demo.py E:/somewhere/demo [how many files]
"""

import os
import random
import sys
from pathlib import Path

SUBJECTS = "invoice acme;bank statement;payslip;tenancy agreement;boarding pass;cv final;lecture notes;user manual;prescription;letter;notes;list;draft".split(";")


def make(root: Path, count: int = 1500, seed: int = 7) -> None:
    root.mkdir(parents=True)  # refuses a folder that exists
    rnd = random.Random(seed)

    def put(path: str, kb: float, data: bytes | None = None) -> bytes:
        p = root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        data = data or rnd.randbytes(max(1, int(kb * 1024)))
        if not p.exists():
            p.write_bytes(data)
            when = rnd.randint(1_420_000_000, 1_790_000_000)
            os.utime(p, (when, when))
        return data

    keep: list[tuple[str, bytes]] = []
    for i in range(count):
        year, roll = rnd.randint(2015, 2026), rnd.random()
        place = rnd.choice(["Downloads", "Desktop", "New folder (2)", "Documents", "Old laptop/Desktop", "Phone backup/DCIM"])
        if roll < .40:
            name = f"IMG_{year}{rnd.randint(1, 12):02}{rnd.randint(1, 28):02}_{i:06}.jpg"
            where = rnd.choice(["Pictures/Rome 2019", "Pictures/Skiing", "Phone backup/DCIM", "Pictures", place])
            keep.append((name, put(f"{where}/{name}", rnd.uniform(20, 90))))
        elif roll < .62:
            name = f"{rnd.choice(SUBJECTS)} {year}-{i}{rnd.choice(['.pdf', '.docx', '.txt'])}"
            keep.append((name, put(f"{place}/{name}", rnd.uniform(2, 30))))
        elif roll < .70:
            put(f"{rnd.choice(['Videos', place])}/clip_{i}.mp4", rnd.uniform(200, 900))
        elif roll < .80:
            put(f"{rnd.choice(['Music/Mixtapes', place])}/track {i}.mp3", rnd.uniform(60, 200))
        elif roll < .86:
            put(f"Downloads/{rnd.choice(['setup', 'installer', 'archive'])}_{i}{rnd.choice(['.exe', '.zip', '.msi'])}", rnd.uniform(100, 500))
        elif roll < .97 and keep:
            name, data = rnd.choice(keep)
            stem, ext = os.path.splitext(name)
            put(f"{rnd.choice(['Old laptop/Desktop', 'Downloads', 'Desktop'])}/{stem} ({rnd.randint(1, 4)}){ext}", 0, data)
        else:
            put(f"Projects/shop/src/{i}.js", 4)
    put("Projects/shop/.git/objects/pack/a.pack", 9000)
    put("Projects/film/cut.prproj", 60)
    put("Projects/film/take1.mp4", 6000)
    put("Gran's recipes/soup.txt", 1)


if __name__ == "__main__":
    make(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 1500)
