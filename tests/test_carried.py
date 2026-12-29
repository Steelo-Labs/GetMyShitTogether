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
LOCK = {"package-lock.json": '{"lockfileVersion": 3, "packages": {}}'}
FILES = {f"src/assets/{x}": 5000 for x in ("rose.png", "rose@2x.png", "old.png", "flags/nl.png")}


def look(files, more=()):
    app = carried.App()
    for path, text in files.items():
        app.put(path, "." + path.rpartition(".")[2], text)
    got = app.look([*((p, len(t)) for p, t in files.items()), *more])
    return sorted((x["what"], x["name"] or x["path"], x["line"]) for x in got)


def test_react_native():
    assert look(RN | LOCK, FILES.items()) == [
        ("package", "fern-kit", 10),
        ("package", "react-native-soil", 7),
        ("package", "rose-tools", 6),
        ("picture", "src/assets/old.png", 0),
        ("style", "styles.dry-bed", 18),
        ("style", "styles.weeds", 15),
    ]


def test_what_another_package_wants_beside_it_is_used():
    lock = json.dumps(
        {"lockfileVersion": 3, "packages": {"node_modules/seed-list": {"peerDependencies": {"rose-tools": "1"}}}},
        indent=2,
    )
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
    write(path, RN | LOCK | {"src/assets/old.svg": "<svg/>" + " " * 300_000, "App.tsx": "import './src/Bed';\n"}, "x")
    tools.look([{"path": str(path), "version": "HEAD"}])
    found = work.load("debt")
    assert found["count"]["carried"] == 6
    assert cli.main(["debt", "--only", "carried"]) == 0
    said = capsys.readouterr().out
    assert "styles.weeds, a style of 3 lines" in said and "picture, 300 KB" in said and "rose-tools, a package" in said
    assert cli.main(["debt", "--plan"]) == 0 and "Take 6 things out of the app" in capsys.readouterr().out
    one = job.pick(["carried"])
    assert "src/assets/old.svg" in job.brief(one)
    less = RN["src/Bed.tsx"].replace("  weeds: {\n    color: 'green',\n  },\n", "")
    write(path, {"src/Bed.tsx": less}, "without weeds")
    points = [p for p in done.check(one, str(path))["points"] if "nothing uses it" in p[1] or "is gone" in p[1]]
    assert [ok for ok, _ in points].count(True) == 1 and len(points) == 6
    two = [(x, job._of("carried", found, x)[0]) for x in found["carried"] if x["what"] == "package"][:2]
    assert two[0][1] != two[1][1]
    for x, its in two:  # each has its own job, and only that one is kept by its line
        said = job.brief(job.pick([its]))
        assert f"package.json:{x['name']}" in said and len(job.pick([its])["items"]) == 1


@pytest.mark.parametrize(
    ("path", "text", "sure"),
    [
        ("yarn.lock", '# yarn lockfile v1\n\n\nseed-list@1:\n  version "1"\n', False),
        ("package-lock.json", '{"lockfileVersion": 1, "requires": true, "dependencies": {}}', False),
        (
            "yarn.lock",
            '__metadata:\n  version: 8\n\n"seed-list@npm:1":\n  peerDependencies:\n    moss: "*"\n    rose-tools: "*"\n',
            True,
        ),
        (
            "bun.lock",
            '{\n  "lockfileVersion": 1,\n  "workspaces": {},\n  "packages": { "a": ["a", "", { "peerDependencies": { "moss": "*", "rose-tools": "*" } }] }\n}',
            True,
        ),
        ("other/package-lock.json", '{"lockfileVersion": 3}', False),
    ],
)
def test_a_package_is_only_named_when_the_list_says_who_wants_it(path, text, sure):
    got = [name for what, name, _ in look(RN | {path: text}) if what == "package"]
    assert got == (["fern-kit", "react-native-soil"] if sure else [])


def test_flutter_packages_that_no_code_names():
    more = "  intl: 1\n  flutter_localizations:\n    sdk: flutter\n  media_kit_libs_video: 1\n  camera_android_camerax: 1\n"
    app = FLUTTER["pubspec.yaml"].replace("dev_dependencies:", more + "dev_dependencies:")
    assert [x[1] for x in look(FLUTTER | {"pubspec.yaml": app}) if x[0] == "package"] == ["rose_tools"]


def test_a_picture_with_signs_in_its_name():
    names = ("Frame 12.png", "logo (1).png", "icon+add.png", "red bed.png", "old bed.png")
    code = "a = require('./assets/Frame 12.png'); b = require('./assets/logo (1).png'); c = require('./assets/icon+add.png'); d = 'red bed';\n"
    got = look(RN | {"src/a.ts": code}, [(f"src/assets/{x}", 9) for x in names])
    assert [x[1] for x in got if x[0] == "picture"] == ["src/assets/old bed.png"]


@pytest.mark.parametrize(
    ("app", "path", "code", "file"),
    [
        (
            RN,
            "src/a.ts",
            "const DIR = 'assets/flags/';\nconst at = (c) => `${DIR}${c}.png`;\n",
            "src/assets/flags/be.png",
        ),
        (
            FLUTTER,
            "lib/a.dart",
            "const _base = 'assets/images';\nfinal a = '$_base/$code.png';\n",
            "assets/images/be.png",
        ),
    ],
)
def test_a_folder_that_has_a_name_of_its_own(app, path, code, file):
    assert ("picture", file, 0) not in look(app | {path: code, "src/Bed.tsx": ""}, [(file, 9)])
    assert ("picture", file, 0) in look(
        app | {path: "import x from './assets/images';\n", "src/Bed.tsx": ""}, [(file, 9)]
    )


def test_a_style_whose_name_is_put_together():
    more = "const now = styles['btn_' + s];\n"
    assert not [x for x in look(RN | {"src/Bed.tsx": RN["src/Bed.tsx"] + more}) if x[0] == "style"]


def test_long_lines_take_no_time():
    app = carried.App()
    app.put("package.json", ".json", RN["package.json"])
    for bad in (
        "a" * 200_000,
        "a/" * 100_000,
        "'" * 100_000,
        "const s = StyleSheet.create({" * 5_000,
        "const s = StyleSheet.create({\n" * 5_000,
        "{" * 100_000,
        "'a b" * 50_000,
        ".png" * 50_000,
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
    assert look({"package.json": bad} | LOCK) == [("package", "@a/b.c", 1)]
