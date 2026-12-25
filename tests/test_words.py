"""Papers in eleven languages, and words that mean something else."""

import tomllib
from pathlib import Path

import pytest

from gmst import extract, group, judge, recipe, words

EVERYDAY = recipe.load()


def goes(name, text="", kind="document"):
    ext = "." + name.rpartition(".")[2]
    v = judge.rules(f"Downloads/{name}", ext, kind, " ".join(text.split()), EVERYDAY)
    return v.folder if v.conf >= judge.SURE else None


@pytest.mark.parametrize("name, folder", [
    ("Stromrechnung März.pdf", "invoices"), ("Einkommensteuerbescheid_2024.pdf", "tax-pay"), ("Kuendigungsschreiben.pdf", "contracts"),
    ("fiche de paie juin.pdf", "tax-pay"), ("quittance de loyer.pdf", "home"), ("nómina enero.pdf", "tax-pay"), ("estratto conto maggio.pdf", "statements"),
    ("Loonstrook april.pdf", "tax-pay"), ("huurcontract.pdf", "home"), ("carta de condução.pdf", "identity"), ("Hyresavtal lägenhet.pdf", "home"),
    ("lønseddel marts.pdf", "tax-pay"), ("førerkort.pdf", "identity"), ("umowa o pracę.pdf", "contracts"), ("WYNIKI BADAŃ.pdf", "health")])
def test_the_name_in_its_own_language(name, folder):
    assert goes(name) == folder


@pytest.mark.parametrize("text, folder", [
    ("Sehr geehrte Frau Weber, wir haben die Akte unserem Rechtsanwalt übergeben.", "legal"),
    ("Votre commande est en route. Montant réglé par carte : 47 euros.", "invoices"),
    ("2026-06-12 08:14:02 ERROR could not reach 10.0.3.14, trying again in 5s", "technical"),
    ("Date,Description,Amount 01/06/2026,GROCER 2231,-23.17 02/06/2026,ACME,2410.00", "statements")])
def test_the_text_alone_is_enough(text, folder):
    assert goes("scan_0042.txt", text) == folder


def test_a_recipe_for_dinner_is_no_passport():
    assert goes("Passport to Pasta.txt", "Boil the penne. Fry garlic in olive oil, simmer, and add a tablespoon of butter.") is None


def test_a_word_in_the_middle_of_another_does_not_count():
    assert goes("Gerechtigkeit.txt") is None  # “gerecht” is just, “gericht” a court


def test_the_words_reach_a_recipe_that_was_saved_long_ago():
    old = {"name": "Mine", "folders": [{"id": "invoices", "path": "Bills", "about": "", "kinds": ["document"], "exts": [], "words": ["invoice"], "off": False}]}
    assert judge.rules("a/Stromrechnung.pdf", ".pdf", "document", "", old).folder == "invoices"
    assert "rechnung" in group.vocabulary(old)


def test_the_file_of_words_is_in_order():
    data = tomllib.loads((Path(words.__file__).parent / "words.toml").read_text("utf-8"))
    ids = {f["id"] for f in EVERYDAY["folders"]}
    assert set(data) <= ids | {"same", "none", "shapes"} and set(data["shapes"]) <= ids and set(data["same"].values()) <= ids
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
