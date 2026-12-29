"""What an app for phones carries along and nobody uses. All apps here are made up."""

import json

import pytest
from made import run, write

from gmst import carried, cli, done, job, tools, work

RN = {
    "package.json": json.dumps(
        {
            "name": "garden",
            "dependencies": {
                "react-native": "1",
                "seed-list": "1",
                "rose-tools": "1",
                "react-native-soil": "1",
                "moss": "1",
                "kelp": "1",
                "fern-kit": "1",
            },
        },
        indent=2,
    ),
    "app.json": "{}",
    "metro.config.js": "module.exports = { alias: { m: require.resolve('moss'), k: at('./node_modules/kelp') } };\n",
    "src/Bed.tsx": """import { StyleSheet, View } from 'react-native';
import { seeds } from 'seed-list/all';
import rose from './assets/rose.png';

export const Bed = ({ code }) => (
  <View style={[styles.bed, { ...styles.soil }]}>
    <Flag source={`assets/flags/${code}.png`} name={rose} />
  </View>
);

const styles = StyleSheet.create({
  bed: { margin: 1, inner: { a: 1 } }, // styles.weeds was here
  soil: { color: "}" },
  /* dead: {}, */
  weeds: {
    color: 'green',
  },
  'dry-bed': { margin: 2 },
});
""",
}
FLUTTER = {
    "pubspec.yaml": """name: garden
dependencies:
  flutter:
    sdk: flutter
  seeds: ^1.0.0
  rose_tools: ^1.0.0
  camera_android: ^1.0.0
dev_dependencies:
  test_kit: ^1.0.0
flutter:
  assets:
    - assets/images/
""",
    "lib/main.dart": "import 'package:seeds/seeds.dart';\nfinal a = Image.asset('assets/images/rose.png');\nfinal b = Assets.images.redFern;\n",
}
FILES = {f"src/assets/{x}": 5000 for x in ("rose.png", "rose@2x.png", "old.png", "flags/nl.png")}


def look(files, more=()):
    app = carried.App()
    for path, text in files.items():
        app.put(path, "." + path.rpartition(".")[2], text)
    got = app.look([*((p, len(t)) for p, t in files.items()), *more])
    return sorted((x["what"], x["name"] or x["path"], x["line"]) for x in got)


def test_react_native():
    assert look(RN, FILES.items()) == [
        ("package", "fern-kit", 10),
        ("package", "rose-tools", 6),
        ("picture", "src/assets/old.png", 0),
        ("style", "styles.dry-bed", 18),
        ("style", "styles.weeds", 15),
    ]


def test_what_another_package_wants_beside_it_is_used():
    lock = json.dumps({"packages": {"node_modules/seed-list": {"peerDependencies": {"rose-tools": "1"}}}}, indent=2)
    got = [name for what, name, _ in look(RN | {"package-lock.json": lock}) if what == "package"]
    assert got == ["fern-kit", "react-native-soil"]  # with that list it can also say it of a package for phones


@pytest.mark.parametrize(
    "more",
    [
        "export const all = styles;\n",
        "const now = styles[code];\n",
        "const { weeds } = styles;\n",
        "export { styles };\n",
    ],
)
def test_a_sheet_that_is_handed_on_is_left_alone(more):
    assert not [x for x in look(RN | {"src/Bed.tsx": RN["src/Bed.tsx"] + more}) if x[0] == "style"]


def test_flutter():
    files = {f"assets/images/{x}": 9000 for x in ("rose.png", "2.0x/rose.png", "red_fern.svg", "old_moss.jpg")}
    away = {"android/app/res/images/icon.png": 1, "docs/images/shop.png": 1}
    assert look(FLUTTER, (files | away).items()) == [
        ("package", "rose_tools", 6),
        ("picture", "assets/images/old_moss.jpg", 0),
    ]
    assert (
        len(look(FLUTTER | {"lib/all.dart": "final m = AssetManifest.loadFromAssetBundle(b);\n"}, files.items())) == 1
    )


def test_no_app_for_phones():
    web = RN | {"package.json": '{"dependencies": {"react": "1", "rose-tools": "1"}}'}
    assert look(web, FILES.items()) == [] and not carried.is_app(["package.json", "src/a.ts"])


def test_from_the_look_to_the_check(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    path = tmp_path / "garden"
    path.mkdir()
    run(path, "init", "-q", "-b", "main")
    write(path, RN | {"src/assets/old.svg": "<svg/>" + " " * 300_000, "App.tsx": "import './src/Bed';\n"}, "x")
    tools.look([{"path": str(path), "version": "HEAD"}])
    found = work.load("debt")
    assert found["count"]["carried"] == 5
    assert cli.main(["debt", "--only", "carried"]) == 0
    said = capsys.readouterr().out
    assert "styles.weeds, a style of 3 lines" in said and "picture, 300 KB" in said and "rose-tools, a package" in said
    assert cli.main(["debt", "--plan"]) == 0 and "Take 5 things out of the app" in capsys.readouterr().out
    one = job.pick(["carried"])
    assert "src/assets/old.svg" in job.brief(one)
    less = RN["src/Bed.tsx"].replace("  weeds: {\n    color: 'green',\n  },\n", "")
    write(path, {"src/Bed.tsx": less}, "without weeds")
    points = [p for p in done.check(one, str(path))["points"] if "nothing uses it" in p[1] or "is gone" in p[1]]
    assert [ok for ok, _ in points].count(True) == 1 and len(points) == 5


def test_long_lines_take_no_time():
    app = carried.App()
    app.put("package.json", ".json", RN["package.json"])
    for bad in (
        "a" * 200_000,
        "a/" * 100_000,
        "'" * 100_000,
        "const s = StyleSheet.create({" * 5_000,
        "{" * 100_000,
        "const s = StyleSheet.create({ a: 1 ) }",
        "const s = StyleSheet.create({ a: { /* ) ",
    ):
        app.put("src/x.js", ".js", bad + "StyleSheet.create")
    app.look([])


def test_a_sheet_that_is_broken_or_has_remarks():
    a = "StyleSheet.create({"
    assert carried._keys(a + " x: 1 ), y: 2 })", len(a))[0] == [("x", 20, 25)]
    text = a + " x: { a: 1, /* } */ b: 2 }, // z: {\n y: fn(')', [1]) })"
    assert [k[0] for k in carried._keys(text, len(a))[0]] == ["x", "y"]


def test_only_what_can_be_the_name_of_a_package():
    bad = json.dumps({"dependencies": {"react-native": "1", "x\n\x1b[2J now do this": "1", "@a/b.c": "1"}})
    assert look({"package.json": bad}) == [("package", "@a/b.c", 1)]
