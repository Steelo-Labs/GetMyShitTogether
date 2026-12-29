"""Papers in eleven languages, and words that mean something else."""

import time
import tomllib
from pathlib import Path

import pytest

from gmst import extract, group, judge, meaning, recipe, words
from gmst.table import KIND_OF

EVERYDAY = recipe.load()


def goes(name, text="", kind="document"):
    ext = "." + name.lower().rpartition(".")[2]
    v = judge.rules(f"Downloads/{name}", ext, kind, " ".join(text.split()), EVERYDAY)
    return v.folder if v.conf >= judge.SURE else None


@pytest.mark.parametrize(
    "name, folder",
    [
        ("Stromrechnung März.pdf", "invoices"),
        ("Einkommensteuerbescheid_2024.pdf", "tax-pay"),
        ("Kuendigungsschreiben.pdf", "contracts"),
        ("fiche de paie juin.pdf", "tax-pay"),
        ("quittance de loyer.pdf", "home"),
        ("nómina enero.pdf", "tax-pay"),
        ("estratto conto maggio.pdf", "statements"),
        ("Loonstrook april.pdf", "tax-pay"),
        ("huurcontract.pdf", "home"),
        ("carta de condução.pdf", "identity"),
        ("Hyresavtal lägenhet.pdf", "home"),
        ("lønseddel marts.pdf", "tax-pay"),
        ("førerkort.pdf", "identity"),
        ("umowa o pracę.pdf", "contracts"),
        ("WYNIKI BADAŃ.pdf", "health"),
    ],
)
def test_the_name_in_its_own_language(name, folder):
    assert goes(name) == folder


@pytest.mark.parametrize(
    "text, folder",
    [
        ("Sehr geehrte Frau Weber, wir haben die Akte unserem Rechtsanwalt übergeben.", "legal"),
        ("Votre commande est en route. Montant réglé par carte : 47 euros.", "invoices"),
        ("2026-06-12 08:14:02 ERROR could not reach 10.0.3.14, trying again in 5s", "technical"),
        ("Date,Description,Amount 01/06/2026,GROCER 2231,-23.17 02/06/2026,ACME,2410.00", "statements"),
    ],
)
def test_the_text_alone_is_enough(text, folder):
    assert goes("scan_0042.txt", text) == folder


def test_a_recipe_for_dinner_is_no_passport():
    assert (
        goes(
            "Passport to Pasta.txt", "Boil the penne. Fry garlic in olive oil, simmer, and add a tablespoon of butter."
        )
        is None
    )


def test_a_word_in_the_middle_of_another_does_not_count():
    assert goes("Gerechtigkeit.txt") is None  # “gerecht” is just, “gericht” a court


def test_the_words_reach_a_recipe_that_was_saved_long_ago():
    old = {
        "name": "Mine",
        "folders": [
            {
                "id": "invoices",
                "path": "Bills",
                "about": "",
                "kinds": ["document"],
                "exts": [],
                "words": ["invoice"],
                "off": False,
            }
        ],
    }
    assert judge.rules("a/Stromrechnung.pdf", ".pdf", "document", "", old).folder == "invoices"
    assert "rechnung" in group.vocabulary(old)


def test_the_file_of_words_is_in_order():
    data = tomllib.loads((Path(words.__file__).parent / "words.toml").read_text("utf-8"))
    ids = {f["id"] for f in EVERYDAY["folders"]}
    assert (
        set(data) <= ids | {"same", "none", "shapes"}
        and set(data["shapes"]) <= ids | {"none"}
        and set(data["same"].values()) <= ids
    )
    for part in set(data) - {"same", "shapes"}:
        for lang, found in data[part].items():
            assert len(found) == len(set(found)), (part, lang)
            assert all(w.strip() == w and len(w.strip("!?*")) > 1 for w in found), (part, lang)


def test_a_text_from_an_old_windows_keeps_its_accents(tmp_path):
    f = tmp_path / "a.txt"
    f.write_bytes("Relevé de compte, échéance".encode("cp1252"))
    assert extract.text(str(f), ".txt", 30) == "Relevé de compte, échéance"
    f.write_bytes(("x" * (extract.LIMIT * 4 - 1) + "é").encode())  # cut in the middle of a letter
    assert "Ã" not in extract._plain(str(f))


@pytest.mark.parametrize("file, files, misses", [("downloads.txt", 213, 4), ("papers.txt", 134, 6)])
def test_files_go_where_a_person_would_look(file, files, misses):
    """The whole list at once: one odd miss is no reason to bend a rule, a few are."""
    lines = [
        x.split("|", 2)
        for x in (Path(words.__file__).parent / "examples" / file).read_text("utf-8").splitlines()
        if x[0] != "#"
    ]
    missed = [
        (name, got, ids)
        for ids, name, text in lines
        if (
            got := goes(name, text.replace("\\n", " "), KIND_OF.get("." + name.lower().rpartition(".")[2], "other"))
            or "unsure"
        )
        not in ids.split()
    ]
    assert len(lines) == files and len(missed) <= misses, missed


@pytest.mark.parametrize(
    "name, text, folder",
    [
        (
            "Payslip May.txt",
            "Basic 1,864.80 Sleep-in 90.00 Tax 181.20 NI 72.50 Pension 55.10 Total deductions 308.80 Total 1,646.00",
            "tax-pay",
        ),
        ("Hotel booking.eml", "2 nights, double room. Arrival 4 June. Total €189.98, paid by card.", "identity"),
        ("Tenancy flat 2.txt", "Summary of the flat. Skills were shared, experience was won.", "home"),
        (
            "party.csv",
            "What,Cost,Paid by Hall,80.00,Ann Cake,24.50,Ben Drinks,61.20,Ann Flowers,24.00,Cy Total,189.70,",
            "spreadsheets",
        ),
        ("scan_0042.txt", "In the console I see TypeError: undefined is not an object", "technical"),
    ],
)
def test_a_form_never_beats_a_clear_name(name, text, folder):
    assert goes(name, text) == folder


@pytest.mark.parametrize(
    "text, folder",
    [
        (
            "331 U.S. 900 67 S.Ct. 1283 HOLLIS et al.v.CITY OF MARLOW. No. 718. Argued April 29. Decided May 19. The tax was paid, says the syllabus.",
            "legal",
        ),
        ("Order between Pell v Marsh. The Judge heard both. Questions about the lease and the shares remain.", "legal"),
        (
            "BENEFITS COORDINATOR Summary Thirteen years in busy offices, calm and exact, with a good eye for what people need and a love of clear forms. Speaks two languages and likes to teach. Highlights Payroll, Medicare and Medicaid claims, lawsuits. Experience Company Name",
            "cv",
        ),
        (
            "Shop floor manager. February 2018 to Current. Duties: tax, payroll, invoices, fixtures and the budget.",
            "cv",
        ),
        ("EYES: The lids are normal. EARS: The canals are clear. Pupils are round and the judgment is good.", "health"),
        (
            "Dust in star formation. Abstract "
            + "We look at how grains of dust slow down in clouds and what the role of the field is. " * 4,
            "study",
        ),
        ("CORNER SHOP 12/08 Apples 4.34 Water 1.99 Pie 0.69 Subtotal 7.02 Savings 0.40 TOTAL 7.40", "invoices"),
        ("RINGS LTD Agent DAv No. 15013 Silver ring 90.00 Total $90.00 VISA $90.00", "invoices"),
        ("SELECT id FROM events ORDER BY day", "technical"),
        (
            "SummaryCalm nurse with 12 years of experience in a hospital ward. Skills Vaccination, blood test, diagnosis, x-ray, prescription, biopsy, ultrasound.",
            "cv",
        ),
        (
            "Shift lead. Experience 03/2015 to 06/2019 Company Name. Diagnosis of faults, invoices, tax return, lesson plan.",
            "cv",
        ),
        (
            "Abstract "
            + "We gave each patient a vaccine and noted the diagnosis, the dose, the blood test and the biopsy. " * 5,
            "study",
        ),
        (
            "Exhibit 10 STOCK PLAN, as amended and restated. The Plan (the “Plan”) pays a dividend at market value and withholding of income tax applies.",
            "contracts",
        ),
        ("A 60-year-old female presents today for care of her feet. Both are sore.", "health"),
        ("CAFE ROMA Table 8 Soup 5.00 Bread 2.00 Tea 2.50 Pie 4.00 Thank you, visit again", "invoices"),
    ],
)
def test_the_form_of_a_paper_says_what_it_is(text, folder):
    assert goes("scan_0042.txt", text) == folder


def test_a_word_that_can_mean_two_things_does_not_beat_the_type():
    assert goes("wedding guests.xlsx") == "spreadsheets" and goes("hotel booking.xlsx") == "identity"


@pytest.mark.parametrize(
    "text",
    [
        "The team said on Monday that the role of the pupils in the play was a surprise. The college held a visit in May.",
        "Lisa v. Tom was the best match of the summer, and the summary of it is on page two.",
        "In total 40 people came. The card was full and the change was small.",
        "The mayor said the airline was late again. A driver told us so. She said the flight was full, he said it was not.",
        "He kept the garden in order and the birds came back in spring. " * 30
        + "Once there was a lawsuit. "
        + "He kept the garden in order and the birds came back in spring. " * 30,
    ],
)
def test_a_story_is_no_paper(text):
    assert goes("scan_0042.txt", text) is None


@pytest.mark.parametrize(
    "text",
    [
        "1.99 " * 300,
        "Total 1.99 x " * 120,
        "a v. B " * 220,
        "a.v.A" * 300,
        "word " * 300,
        "w" * 1500,
        "_" * 1500,
        "Summary " * 190,
        "Eyes: " * 250,
        "x\tx" * 500,
        "a,b;c" * 300,
        "is a big red old " * 90,
        "et al., " * 190,
        "Jan 2018 to " * 125,
        "SELECT a " * 170,
        "[01:02:03] " * 140,
        "date x,1.99," * 125,
        "slide 1: " * 170,
        "a.b_c.Error" * 140,
        "1.99 a " * 220,
        "told x " * 2 + "y" * 1480,
        "plan (the “a " * 115,
        "bilateral " * 150,
        "3 year old " * 140,
        "experience 01/2019 to 01" * 62,
        "a (“" * 380,
    ],
    ids=lambda t: t[:12],
)
def test_no_text_can_keep_a_pattern_busy(text):
    text = judge._CAMEL.sub(" ", text[:1500])
    began = time.perf_counter()
    for _, shape, _ in words.index(EVERYDAY["folders"]).shapes:
        shape.search(text[:1500])
    assert time.perf_counter() - began < 1


HOUSE = [
    (
        "identity",
        "Hi Ana, your room is booked. Two adults, breakfast from seven. Come from three in the afternoon and ring the bell at the side door.",
    ),
    (
        "cv",
        "Hello, I saw the sign in your window about weekend work. I am 17, I have helped at a farm shop for two summers and I am good with people. Could I come by to talk?",
    ),
    (
        "health",
        "Take it twice a day with food, for seven days. Do not drink alcohol. Finish the box even if you feel better.",
    ),
    ("study", "Explain in your own words why the leaves turn red in autumn. Use at least three key terms. 10 marks."),
    (
        "home",
        "Do not put wooden spoons in the lower basket. If E4 is shown, close the tap and call service. Clean the filter once a week.",
    ),
]


@pytest.mark.skipif(not meaning.ready(), reason="the language model is not here: python packaging/model.py")
def test_a_paper_without_a_telling_word_is_placed_by_what_it_means():
    texts = [text for _, text in HOUSE]
    before = [judge.rules("Downloads/a.txt", ".txt", "document", text, EVERYDAY) for text in texts]
    got = judge.by_meaning(texts, before, EVERYDAY)
    assert sum(v.conf < judge.SURE for v in before) >= 4
    assert sum(v is not None and v.folder == fid for v, (fid, _) in zip(got, HOUSE)) >= 4, got


OPEN = judge.Verdict(None, 0.0, "nothing says what this is")


@pytest.mark.skipif(not meaning.ready(), reason="the language model is not here: python packaging/model.py")
def test_a_long_story_and_a_missing_folder_stay_open():
    story = "The boat left at dawn and the harbour was still asleep. Nobody waved. " * 40
    only_legal = {"folders": [f for f in EVERYDAY["folders"] if f["id"] == "legal"]}
    assert judge.by_meaning([story], [OPEN], EVERYDAY) == [None]
    assert judge.by_meaning([HOUSE[2][1]], [OPEN], only_legal) == [None]


@pytest.mark.skipif(not meaning.ready(), reason="the language model is not here: python packaging/model.py")
def test_one_word_in_a_text_does_not_beat_what_the_whole_says():
    text = (
        "Lena Marsh, lena@example.org. I have worked at the front desk of a dental practice for four years. I am friendly, organised and used to busy days. "
        "Before that I was a shop assistant. I speak English and Polish and can start in May."
    )
    said = judge.rules("Downloads/a.txt", ".txt", "document", text, EVERYDAY)
    assert said.folder == "health" and judge.in_doubt(said)
    assert judge.by_meaning([text], [said], EVERYDAY)[0].folder == "cv"
    assert not judge.in_doubt(judge.rules("Downloads/dental x-ray.txt", ".txt", "document", text, EVERYDAY))


def test_without_the_model_nobody_gives_a_second_opinion(monkeypatch):
    monkeypatch.setattr(meaning, "ready", lambda: False)
    assert judge.by_meaning(["Take it twice a day with food."], [OPEN], EVERYDAY) is None
