"""Where did it go? For a person who misses a file, and for an agent with an old path."""

import json

from gmst import clear, mover, plan, scan, where
from gmst.cli import main


def go(drive):
    drive.look()
    r = mover.apply(drive.store)
    scan.follow(drive.store, r["went"])
    return r


def at(drive, rel):
    return str(drive.root / rel)


def test_an_old_path_leads_to_the_file(drive):
    drive.put("Downloads/IMG_20200101_1.jpg", "1")
    go(drive)
    (hit,) = where.find(at(drive, "Downloads/IMG_20200101_1.jpg"))
    assert hit["path"] == at(drive, "Media/Photos/2020/IMG_20200101_1.jpg") and hit["exists"]


def test_an_old_folder_leads_to_the_new_one(drive):
    for i in range(4):
        drive.put(f"Downloads/Rome 2019/day {i}/a{i}.jpg", str(i))
    go(drive)
    hit = [h for h in where.find(at(drive, "Downloads/Rome 2019")) if h["files"]][0]
    assert hit["path"].endswith("Rome 2019") and "Media" in hit["path"] and hit["files"] == 4


def test_a_second_move_and_an_undo_are_followed(drive):
    drive.put("Downloads/IMG_20200101_1.jpg", "1")
    first = go(drive)
    drive.store.set(
        "recipe",
        {
            "name": "x",
            "folders": [
                {"id": "p", "path": "Album", "about": "", "words": [], "kinds": ["photo"], "exts": "", "off": False}
            ],
        },
    )
    with drive.store.db:
        drive.store.db.execute("INSERT INTO overrides VALUES('Media/Photos/2020/IMG_20200101_1.jpg','p')")
    second = go(drive)
    old = at(drive, "Downloads/IMG_20200101_1.jpg")
    assert where.find(old)[0]["path"] == at(drive, "Album/IMG_20200101_1.jpg")
    mover.undo(drive.store, second["run"])
    mover.undo(drive.store, first["run"])
    assert where.find(old)[0]["path"] == old


def test_a_file_inside_a_folder_that_went_whole(drive):
    drive.put("code/shop/package.json", "{}", 1_300_000_000)
    drive.put("code/shop/node_modules/big/a.js", b"x" * (6 << 20), 1_300_000_000)
    drive.look()
    clear.choose(drive.store, ["code/shop/node_modules"], "discard")
    plan.make(drive.store)
    mover.apply(drive.store)
    assert where.find(at(drive, "code/shop/node_modules/big/a.js"))[0]["path"] == at(
        drive, "_SetAside/code/shop/node_modules/big/a.js"
    )


def test_words_find_folders_and_what_was_never_moved(drive, capsys):
    drive.put("Clients/Acme Ltd/letter.docx", "1", 1_700_000_000)
    drive.put("code/acme-site/package.json", "{}", 1_750_000_000)
    drive.look()
    found = where.find("acme")
    assert [h["path"] for h in found] == [
        at(drive, "code/acme-site"),
        at(drive, "Clients/Acme Ltd"),
    ]  # the newest first
    assert main(["where", "acme", "ltd", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["path"] == at(drive, "Clients/Acme Ltd")
    assert main(["where", "100%_nothing"]) == 1
    assert where.recent()[0]["path"] == at(drive, "code/acme-site")


def test_the_drive_itself_says_where_things_went(drive):
    drive.put("Downloads/Rome 2019/a.jpg", "1")
    drive.put("Downloads/Rome 2019/b.jpg", "2")
    run = go(drive)["run"]
    log = drive.root / "_Moved"
    assert "gmst where" in (log / "READ ME.md").read_text("utf-8")
    assert "| 2 | Downloads/Rome 2019 |" in (log / f"{run}.md").read_text("utf-8")
    assert at(drive, "Downloads/Rome 2019/a.jpg") + "\t" in (log / f"{run}.tsv").read_text("utf-8")
    scan.scan(drive.store)  # and the next scan does not take the lists for the person's files
    assert not drive.store.rows("SELECT * FROM files WHERE path LIKE '!_Moved%' ESCAPE '!'")
