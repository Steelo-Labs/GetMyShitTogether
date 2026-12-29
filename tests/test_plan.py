"""Which file goes where, and what the model may and may not do."""

import json
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from gmst import extract, judge, plan, recipe, scan
from gmst.paths import clean_folder


def test_files_land_where_a_person_would_look(drive):
    drive.put("Downloads/ACME_invoice_2023-04-01.pdf", "x")
    drive.put("Downloads/letter.txt", "Opening balance 10, closing balance 12, sort code 00-00-00")
    drive.put("Downloads/IMG_20190704_101500.jpg", "x1")
    drive.put("Downloads/setup.exe", "x2")
    drive.put("Desktop/thing.txt", "hello")
    drive.put("Desktop/save.dat", "x3")
    p = drive.look()
    assert p["Downloads/ACME_invoice_2023-04-01.pdf"] == "Documents/Finance/Invoices/2023/ACME_invoice_2023-04-01.pdf"
    assert p["Downloads/letter.txt"] == "Documents/Finance/Statements/2020/letter.txt"
    assert p["Downloads/IMG_20190704_101500.jpg"] == "Media/Photos/2019/IMG_20190704_101500.jpg"
    assert p["Downloads/setup.exe"] == "Software/Installers/setup.exe"
    assert p["Desktop/thing.txt"] == "_Review/Desktop/thing.txt"
    assert "Desktop/save.dat" not in p  # unknown type: may belong to a program


def test_an_album_keeps_its_name_and_is_never_split(drive):
    drive.put("Desktop/Skiing/a.jpg", "1", when=1_546_000_000)  # Dec 2018
    drive.put("Desktop/Skiing/b.jpg", "2", when=1_547_000_000)  # Jan 2019
    drive.put("Desktop/Skiing/c.jpg", "3", when=1_547_000_000)
    assert set(drive.look().values()) == {f"Media/Photos/2019/Skiing/{n}.jpg" for n in "abc"}


def test_two_folders_with_one_name_are_not_mixed(drive):
    drive.put("Desktop/Trip/a.jpg", "1")
    drive.put("Downloads/Trip/a.jpg", "2")
    drive.put("Media/Photos/2020/Trip/a.jpg", "3")
    assert set(drive.look().values()) == {"Media/Photos/2020/Trip (2)/a.jpg", "Media/Photos/2020/Trip (3)/a.jpg"}


def test_every_name_for_one_kind_of_media_is_one_place(drive):
    for n, p in enumerate(
        (
            "Pictures/a.jpg",
            "Photos/2020/b.jpg",
            "My Pictures/Rome 2019/c.jpg",
            "Phone backup/DCIM/d.jpg",
            "Images/e.jpg",
            "Music/Radiohead/OK Computer/1.mp3",
            "Audio/f.mp3",
            "Music and audio/g.mp3",
            "Videos/h.mp4",
            "Movies/i.mkv",
        )
    ):
        drive.put(p, f"{n}")
    p = drive.look()
    assert len(p) == 10 and {"/".join(d.split("/")[:2]) for d in p.values()} == {
        "Media/Photos",
        "Media/Videos",
        "Media/Audio",
    }
    assert p["My Pictures/Rome 2019/c.jpg"] == "Media/Photos/2019/Rome 2019/c.jpg"
    assert p["Music/Radiohead/OK Computer/1.mp3"] == "Media/Audio/Radiohead/OK Computer/1.mp3"


def test_a_folder_of_media_at_the_top_joins_the_rest(drive):
    drive.put("Rome 2019/a.jpg", "1")
    drive.put("Rome 2019/b.jpg", "2")
    drive.put("Rome 2019/c.mp4", "3")
    drive.put("Final masters/Vinyl/a.wav", "4")
    drive.put("Kitchen/plan.pdf", "5")  # more than media: a person's own order
    drive.put("Kitchen/wall.jpg", "6")
    p = drive.look()
    assert p == {
        **{f"Rome 2019/{n}": f"Media/Photos/2019/Rome 2019/{n}" for n in ("a.jpg", "b.jpg", "c.mp4")},
        "Final masters/Vinyl/a.wav": "Media/Audio/Final masters/Vinyl/a.wav",
    }


def test_a_folder_named_after_a_type_is_not_an_album(drive):
    drive.put("Downloads/Images/Rome/a.jpg", "1")
    drive.put("Downloads/Images/Other/2021/b.jpg", "2")
    drive.put("Downloads/Archives/c.zip", "3")
    drive.put("Downloads/Media-Music/Nas/d.mp3", "4")
    assert drive.look() == {
        "Downloads/Images/Rome/a.jpg": "Media/Photos/2020/Rome/a.jpg",
        "Downloads/Images/Other/2021/b.jpg": "Media/Photos/2021/b.jpg",
        "Downloads/Archives/c.zip": "Archives/c.zip",
        "Downloads/Media-Music/Nas/d.mp3": "Media/Audio/Nas/d.mp3",
    }


def test_a_copy_of_someones_computer_stays(drive):
    drive.put("Backup/Old Mac/Users/ann/Downloads/invoice 1.pdf", "1")
    assert drive.look() == {}


def test_what_a_player_or_an_app_finds_by_path_stays(drive):
    drive.put("Music/best of.m3u", "Radiohead/1.mp3")
    drive.put("Music/Radiohead/1.mp3", "1")
    drive.put("Music/loose.mp3", "2")
    drive.put("Videos/SomeApp/a.mp4", "3")
    drive.put("Videos/SomeApp/settings.dat", "4")
    drive.put("Documents/Acme/invoice 1.pdf", "5")  # a person's own order
    assert set(drive.look()) == {"Music/loose.mp3"}  # on no list


def test_the_longest_words_win(drive):
    names = {
        "FIRST WITNESS STATEMENT OF A SMITH.pdf": "Legal",
        "personal statement.docx": "Work/CV and applications",
        "2026-06-13_Statement.pdf": "Finance/Statements/2026",
        "BankStatement_1.zip": "Finance/Statements/2020",
        "Échographie.eml": "Personal/Health",
    }
    for n in names:
        drive.put(f"Downloads/{n}", n)
    assert drive.look() == {f"Downloads/{n}": f"Documents/{d}/{n}" for n, d in names.items()}


def test_a_word_in_passing_does_not_decide(drive):
    drive.put(
        "Downloads/market notes.txt", "Growth in music. " * 30 + "Your passport to new markets, with a visa card."
    )
    drive.put(
        "Downloads/mail.eml",
        "Subject: Hello\nContent-Type: text/plain\nContent-Transfer-Encoding: base64\nX-Id: cv resume cv\n\naGk=\n",
    )
    assert all(d.startswith("_Review/") for d in drive.look().values())


def test_one_case_is_one_folder(drive):
    for n in (
        "Claim QX7731904 - defendant's application.eml",
        "Judgment for claimant QX7731904.pdf",
        "bundle QX7731904.zip",
        "Fw_ QX7731904.eml",
        "scan 20260112.pdf",
        "scan 20260112 b.pdf",
        "scan 20260112 c.pdf",
    ):
        drive.put(f"Downloads/{n}", n)
    p = drive.look()
    assert sum(d.startswith("Documents/Legal/QX7731904/") for d in p.values()) == 4
    assert sum(d.startswith("_Review/") for d in p.values()) == 3  # a date is not a case


def test_one_lucky_word_does_not_decide_for_a_dozen(drive):
    drive.put("Downloads/Ref AB9912345 request for a statement.pdf", "0")
    for n in "abcdef":
        drive.put(f"Downloads/Ref AB9912345 letter {n}.pdf", f"text {n}")
    p = drive.look()
    assert sum(d.startswith("_Review/") for d in p.values()) == 6


def test_a_named_folder_beats_a_guess(drive):
    drive.put("Gran's recipes/soup.txt", "leeks")
    assert drive.look() == {}


def test_a_second_run_has_nothing_to_do(drive):
    from gmst import mover

    drive.put("Downloads/a.jpg", "1")
    drive.put("Downloads/b.mp3", "2")
    drive.put("Desktop/odd.txt", "3")
    drive.look()
    mover.apply(drive.store)
    assert drive.look() == {}


def test_companions_travel_together(drive):
    drive.put("Downloads/IMG_1.HEIC", "p")
    drive.put("Downloads/IMG_1.MOV", "live")
    drive.put("Downloads/film.mkv", "f")
    drive.put("Downloads/film.srt", "s")
    p = drive.look()
    for a, b in (("IMG_1.HEIC", "IMG_1.MOV"), ("film.mkv", "film.srt")):
        assert p[f"Downloads/{a}"].rsplit("/", 1)[0] == p[f"Downloads/{b}"].rsplit("/", 1)[0]


def test_more_companions(drive):
    for p in (
        "Heat.mkv",
        "Heat.en.srt",
        "site.rar",
        "site.r00",
        "site.r01",
        "IMG_1.CR2",
        "IMG_1.CR2.xmp",
        "._IMG_1.CR2",
        "IMG_2.jpg",
        "IMG_2.jpg.json",
    ):
        drive.put(f"Downloads/{p}", p)
    p = {k[10:]: v for k, v in drive.look().items()}
    assert len(p) == 10 and all(v.endswith("/" + k) for k, v in p.items())
    assert (
        p["Heat.en.srt"].startswith("Media/Videos/")
        and p["site.r01"].startswith("Archives/")
        and p["._IMG_1.CR2"].startswith("Media/Photos/")
    )


def test_a_copy_with_edits_beside_it_is_not_an_extra_copy(drive):
    drive.put("Media/Photos/2020/Rome/a.jpg", b"1" * 300)
    drive.put("Downloads/a.jpg", b"1" * 300)
    drive.put("Downloads/a.xmp", "my edits")
    p = drive.look()
    assert p == {"Downloads/a.jpg": "Media/Photos/2020/a.jpg", "Downloads/a.xmp": "Media/Photos/2020/a.xmp"}


def test_a_named_folder_moves_whole_or_stays(drive):
    for n in range(9):
        drive.put(f"Downloads/Radiohead/OK Computer/{n}.mp3", f"{n}")
    drive.put("Downloads/Radiohead/OK Computer/cover.jpg", "c")
    drive.put("Downloads/Kitchen/plan.pdf", "p")
    drive.put("Downloads/Kitchen/wall.jpg", "w")
    drive.put("Downloads/Kitchen/tour.mp4", "t")
    drive.put("Clients/Acme/Invoices/Q1/invoice 1.pdf", "1")
    drive.put("Clients/Beta/Scans/invoice 1.pdf", "2")
    drive.put("Downloads/Locked/a.jpg", "a")
    drive.put("Downloads/Locked/b.lnk", "b")  # must stay, so the folder does too
    p = drive.look()
    assert len(p) == 10 and all(d == "Media/Audio" + s[len("Downloads") :] for s, d in p.items())
    assert drive.look(scope="loose") == {}


def test_two_files_with_one_name_both_survive(drive):
    drive.put("Downloads/a.mp3", "1")
    drive.put("Desktop/A.mp3", "2")
    assert sorted(v.lower() for v in drive.look().values()) == ["media/audio/a (2).mp3", "media/audio/a.mp3"]


def test_choices_are_obeyed(drive):
    drive.put("Downloads/a.mp3", "1")
    drive.put("Downloads/b.txt", "2")
    drive.put("Rome/c.jpg", "3")
    with drive.store.db:
        drive.store.db.executemany(
            "INSERT INTO overrides VALUES(?,?)", [("Downloads/a.mp3", "stay"), ("Downloads/b.txt", "health")]
        )
    p = drive.look(scope="loose", review=False)
    assert p == {"Downloads/b.txt": "Documents/Personal/Health/b.txt"}


def test_a_project_in_the_way_is_not_moved_into(drive):
    drive.put("Media/Photos/2020/.git/HEAD", "x")
    drive.put("Downloads/a.jpg", "1")
    assert drive.look()["Downloads/a.jpg"] == "Media/Photos/2020 (sorted)/a.jpg"


def test_the_drive_that_runs_the_computer_is_never_planned(drive, monkeypatch):
    drive.put("Downloads/a.jpg", "1")
    monkeypatch.setattr(plan.P, "is_system_drive_root", lambda r: True)
    with pytest.raises(ValueError, match="runs the computer"):
        drive.look()


def test_readers(tmp_path):
    from pypdf import PdfWriter

    docx = tmp_path / "a.docx"
    with zipfile.ZipFile(docx, "w") as z:
        z.writestr("word/document.xml", "<w:p><w:t>Tenancy</w:t> &amp; <w:t>agreement</w:t></w:p>")
    assert "Tenancy" in extract.text(str(docx), ".docx", 99)
    w = PdfWriter()
    w.add_blank_page(100, 100)
    w.add_metadata({"/Title": "Payslip May"})
    w.write(tmp_path / "a.pdf")
    assert extract.text(str(tmp_path / "a.pdf"), ".pdf", 99) == "Payslip May"
    broken = tmp_path / "b.pdf"
    broken.write_bytes(b"not a pdf")
    assert extract.text(str(broken), ".pdf", 9) == ""


@pytest.mark.parametrize(
    "name,year",
    [
        ("IMG_20190704_1", 2019),
        ("2021 report", 2021),
        ("20230401", 2023),
        ("1080p", None),
        ("12019", None),
        ("2099 plan", None),
        ("id 20231399", None),
    ],
)
def test_year_from_a_name(name, year):
    assert extract.name_year(name) == year


@pytest.mark.parametrize(
    "typed,clean",
    [("../../Windows/x", "Windows/x"), ("a\\b", "a/b"), ("C:/x", "C/x"), ("CON/a.", "_CON/a"), ("  A : B ", "A  B")],
)
def test_folder_names_are_made_safe(typed, clean):
    if clean.lower().startswith("windows"):
        with pytest.raises(ValueError):
            clean_folder(typed)
    else:
        assert clean_folder(typed) == clean


def test_every_built_in_recipe_is_valid():
    assert len(recipe.built_in()) >= 2


@pytest.mark.parametrize("path", ["_Duplicates/x", "{year}", "..", "Windows/a"])
def test_bad_recipe_folders_are_refused(path):
    with pytest.raises(ValueError):
        recipe.validate({"folder": [{"id": "a", "path": path}]})


@pytest.mark.parametrize("fid", ["stay", "clear", "Clear", ""])
def test_a_recipe_folder_cannot_have_the_id_of_an_answer(fid):
    """“clear” as a folder would send its files to what a person set aside."""
    with pytest.raises(ValueError):
        recipe.validate({"folder": [{"id": fid, "path": "" if not fid else "Clear"}]})


def test_the_year_goes_only_where_a_recipe_says_so():
    folders = recipe.validate({"folder": [{"id": "a", "path": "YEARBOOK/{year}"}]})["folders"]
    assert folders[0]["path"] == "YEARBOOK/{year}"


@pytest.mark.parametrize(
    "url", ["http://example.com", "http://192.168.1.4:8080", "https://127.0.0.1", "http://127.0.0.1.evil.com"]
)
def test_a_model_elsewhere_is_refused(url):
    with pytest.raises(judge.ModelError):
        judge.check_local(url)


@pytest.fixture
def model():
    """A stand-in for a local model server. Set .answer to a function of the files asked about."""

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            data = json.dumps({"data": srv.models}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            srv.asked.append(body)
            if self.path == "/v1/systemone":
                data = json.dumps(srv.decide(body)).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            files = json.loads(body["messages"][1]["content"]).get("files", [])
            status, reply = srv.answer(files)
            data = json.dumps({"choices": [{"message": {"content": reply}}]}).encode()
            self.send_response(status)
            self.send_header("Location", "http://example.com/")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = HTTPServer(("127.0.0.1", 0), H)
    srv.asked, srv.models = [], []
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def ask(drive, model):
    return drive.look(model_url=f"http://127.0.0.1:{model.server_port}", model="m")


def test_the_model_places_what_the_rules_cannot(drive, model):
    drive.put("Desktop/note.txt", "The dog saw the vet")
    drive.put("Desktop/a.mp3", "x")
    model.answer = lambda files: (200, json.dumps({"files": [{"n": 0, "folder": "health", "sure": "likely"}]}))
    assert ask(drive, model)["Desktop/note.txt"] == "Documents/Personal/Health/note.txt"
    assert len(model.asked) == 1 and "a.mp3" not in json.dumps(model.asked)
    ask(drive, model)
    assert len(model.asked) == 1  # remembered


@pytest.mark.parametrize(
    "reply",
    [
        '{"files":[{"n":0,"folder":"../../Windows","sure":"certain"}]}',
        '{"files":[{"n":7,"folder":"health","sure":"certain"}]}',
        '{"files":[{"n":0,"folder":"health","sure":"guess"}]}',
    ],
)
def test_an_odd_answer_only_means_unsure(drive, model, reply):
    drive.put("Desktop/note.txt", "x")
    model.answer = lambda files: (200, reply)
    assert ask(drive, model)["Desktop/note.txt"].startswith("_Review/")


@pytest.mark.parametrize("status,reply", [(500, ""), (302, ""), (200, "I would rather chat")])
def test_a_failing_model_is_reported_and_asked_again(drive, model, status, reply):
    drive.put("Desktop/note.txt", "x")
    model.answer = lambda files: (status, reply)
    assert ask(drive, model)["Desktop/note.txt"].startswith("_Review/")
    assert plan.summary(drive.store)["problem"]
    model.answer = lambda files: (200, json.dumps({"files": [{"n": 0, "folder": "health", "sure": "certain"}]}))
    assert ask(drive, model)["Desktop/note.txt"].startswith("Documents/Personal/Health/")


def decision(**chances):
    pick = max(chances, key=chances.get)
    return {"answers": {"folder": {"type": "choice", "choice": pick, "probabilities": chances, "confidence": 0.5}}}


def test_a_decision_model_answers_with_probabilities(drive, model):
    model.models = [{"id": "m", "architecture": {"input_modalities": ["text"], "output_modalities": ["decisions"]}}]
    drive.put("Desktop/sure.txt", "x")
    drive.put("Desktop/torn.txt", "y")
    drive.put("Desktop/a.png", "z")
    model.decide = lambda b: (
        decision(health=0.9, unsure=0.1) if "sure" in b["state"]["file"] else decision(health=0.5, unsure=0.2)
    )
    p = ask(drive, model)
    assert p["Desktop/sure.txt"].startswith("Documents/Personal/Health/") and p["Desktop/torn.txt"].startswith(
        "_Review/"
    )
    assert len(model.asked) == 2 and "health" in model.asked[0]["questions"]["folder"]["criteria"]


def test_a_model_that_sees_gets_the_picture_but_not_camera_photos(drive, model):
    model.models = [
        {"id": "m", "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["decisions"]}}
    ]
    drive.put("Desktop/a.png", b"a receipt")
    drive.put("Desktop/b.jpg", b"\xff\xd8 2019:07:04 10:11:12 camera")
    model.decide = lambda b: decision(invoices=0.95, unsure=0.05)
    p = ask(drive, model)
    assert (
        p["Desktop/a.png"] == "Documents/Finance/Invoices/2020/a.png"
        and p["Desktop/b.jpg"] == "Media/Photos/2019/b.jpg"
    )
    assert [b["files"][0][:22] for b in model.asked] == ["data:image/png;base64,"]


def test_cloud_models_behind_a_local_server_are_hidden(model):
    model.models = [{"id": "gpt-oss:120b-cloud"}, {"id": "qwen:cloud"}, {"id": "qwen:9b"}]
    with pytest.raises(judge.ModelError, match="cloud"):
        judge.connect(f"http://127.0.0.1:{model.server_port}", "qwen:cloud")
    assert [m["id"] for m in judge.LocalModel(f"http://127.0.0.1:{model.server_port}", "").models()] == ["qwen:9b"]


def test_a_stop_never_loses_the_second_opinion(drive, monkeypatch):
    monkeypatch.setattr(
        judge,
        "by_meaning",
        lambda texts, *_: [judge.Verdict("health", 0.7, "it reads like other papers there")] * len(texts),
    )
    for i in range(6):
        drive.put(
            f"Downloads/scan_{i:04}.txt",
            f"Shake it well and give the child one spoon, no more than {i} times in a day.",
        )
    scan.scan(drive.store)
    for stop in ("Reading files", "Comparing with other papers"):
        at = []
        with pytest.raises(plan.Cancelled):
            plan.make(
                drive.store,
                lambda **now: at.append(now["stage"]),
                lambda: at.count(stop) > 3 or stop != "Reading files" and "Reading files" in at,
            )
    plan.make(drive.store)
    assert len(drive.moves()) == 6 and all("Health" in to for to in drive.moves().values())


def test_the_map_adds_up(drive):
    drive.put("Downloads/a.jpg", b"1" * 100)
    drive.put("Desktop/x/b.jpg", b"1" * 100)
    drive.put("code/app/.git/HEAD", b"1" * 50)
    drive.put("loose.mp3", b"2" * 30)
    drive.look()
    m = plan.treemap(drive.store)
    assert sum(t["bytes"] for t in m["tiles"]) == 280
    assert {t["now"][0] for t in m["tiles"]} == {"Downloads", "Desktop", "code", ""}
    assert {t["after"][0] for t in m["tiles"]} == {"_Duplicates", "Media", "code"}
    assert sum(t["bytes"] for t in plan.treemap(drive.store, "after", "Media/Photos")["tiles"]) == 100


def test_a_huge_project_does_not_hold_up_the_scan(drive, monkeypatch):
    drive.put("code/app/.git/HEAD", b"1" * 50)
    monkeypatch.setattr(scan, "ALL", 0)
    drive.look()
    assert [tuple(r) for r in drive.store.rows("SELECT path,why,count FROM units")] == [
        ("code/app", "git repository, bigger than shown", 0)
    ]


def test_a_cancelled_scan_leaves_the_old_index(drive):
    drive.put("Downloads/a.mp3", "1")
    drive.look()
    drive.put("Downloads/b.mp3", "2")
    with pytest.raises(scan.Cancelled):
        scan.scan(drive.store, cancelled=lambda: True)
    assert len(drive.store.rows("SELECT * FROM files")) == 1


def test_a_folder_left_alone_is_out_of_it_completely(drive):
    drive.put("Vault/Dad/Downloads/a.jpg", b"1" * 300)
    drive.put("Vault/Dad/Downloads/song.mp3", "2")
    drive.put("Downloads/a.jpg", b"1" * 300)  # the same picture, but this one is mine
    drive.put("Downloads/Trip/b.jpg", "3")
    drive.put("Downloads/Trip/Raw/c.jpg", "4")
    drive.put("Media/d.jpg", "5")
    drive.put("Dad 2/e.jpg", "6")
    assert "Vault/Dad/Downloads/song.mp3" in drive.look()
    for f in ("vault\\dad" if scan.P.WINDOWS else "Vault/Dad", "Downloads/Trip/Raw", "Media"):
        plan.leave_alone(drive.store, f)
    p = drive.look()
    assert set(p) == {"Downloads/a.jpg", "Dad 2/e.jpg"}  # Trip would be split, so it stays too
    assert all(d.startswith("Media (sorted)/Photos/") for d in p.values())  # and nothing goes in
    plan.leave_alone(drive.store, "Vault")
    assert plan.alone(drive.store) == ["Downloads/Trip/Raw", "Media", "Vault"]  # the wider one says it all
    plan.leave_alone(drive.store, str(drive.root / "Vault"), False)
    assert "Vault/Dad/Downloads/song.mp3" in drive.look()


@pytest.mark.parametrize("bad", ["", ".", "..", "../x", "none"])
def test_only_a_folder_in_here_can_be_left_alone(drive, bad):
    drive.put("a.jpg", "1")
    with pytest.raises(ValueError):
        plan.leave_alone(drive.store, bad)


def test_design_work_is_not_a_holiday_picture(drive):
    drive.put("Downloads/Images/App-UI-Screens/Frame 1.png", "1")
    drive.put("Downloads/acme logo.png", "2")
    drive.put("Downloads/beach.png", "3")
    p = drive.look()
    assert p["Downloads/Images/App-UI-Screens/Frame 1.png"] == "Media/Design/App-UI-Screens/Frame 1.png"
    assert p["Downloads/acme logo.png"] == "Media/Design/acme logo.png"
    assert p["Downloads/beach.png"] == "Media/Photos/2020/beach.png"


def test_the_plan_counts_the_files_inside_a_project_as_staying(drive):
    drive.put("code/app/.git/HEAD", "x")
    drive.put("code/app/main.py", "print()")
    drive.put("Downloads/IMG_20200102_1.jpg", "photo")
    assert len(drive.look()) == 1
    assert plan.summary(drive.store)["files"] == 3
