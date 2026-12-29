"""The shape of a file: what is caught and never heard of, what is hard to follow, and where the type is off. All code here is made up."""

import time

import pytest

from gmst import shape


def facts(text: str, ext: str = ".ts", path: str = "src/beds") -> dict:
    return shape.facts(path + ext, text, ext)


@pytest.mark.parametrize(
    "ext, text, found",
    [
        (".ts", "try { water(); } catch (e) {}", ["empty"]),
        (".ts", "try { water(); } catch {\n}", ["empty"]),
        (".ts", "try { water(); } catch (e) { /* no hose, no water */ }", []),
        (".ts", "try { water(); } catch (e) { throw e; }", []),
        (".ts", "try { water(); } catch (e) { console.log('no water'); }", ["log"]),
        (".ts", "try { water(); } catch (e) { console.log(e); }", []),
        (".ts", "try { water(); } catch { console.log('no water'); tell(429); }", []),
        (".ts", "try { water(); } catch { console.log('no water'); return false; }", ["log"]),
        (".ts", "async function f() { try { return await rain(); } catch (e) { return null; } }", ["default"]),
        (".ts", "function f(s) { try { return JSON.parse(s); } catch (e) { return null; } }", []),
        (".ts", "try { water(); } catch (e) { report(e); }", []),
        (".ts", "rain().catch(() => {});", ["empty"]),
        (".ts", "const work = rain();\nvoid work.catch(() => {});\nawait work;", []),
        (".ts", "rain().catch((e) => report(e));", []),
        (".ts", "const s = 'try { water(); } catch (e) {}';", []),
        (".ts", "// try { water(); } catch (e) {}", []),
        (".ts", "const s = `${a ? `try { x } catch (e) {}` : 'b'}`;", []),
        (".dart", "void f() { try { water(); } catch (_) {} }", ["empty"]),
        (".dart", "void f() { try { water(); } catch (e) { rethrow; } }", []),
        (".dart", "void f() { try { water(); } catch (e) { debugPrint('no water: $e'); } }", ["log"]),
        (".dart", "void f() { try { water(); } catch (e) { debugPrint('no water: $e'); report(e); } }", []),
        (".dart", "void f() { try { water(); } on NoHose catch (_) {} }", []),
        (".py", "try:\n    water()\nexcept Exception:\n    pass\n", ["empty"]),
        (".py", "try:\n    water()\nexcept Exception:\n    pass  # no hose, no water\n", []),
        (".py", "try:\n    water()\nexcept KeyError:\n    pass\n", []),
        (".py", "try:\n    water()\nexcept Exception:\n    raise\n", []),
    ],
)
def test_an_error_that_nobody_hears_of(ext, text, found):
    assert [what for _, what in facts(text, ext).get("silent", [])] == found


def test_the_line_of_it():
    assert facts("a();\ntry {\n  water();\n} catch (e) {\n}\n")["silent"] == [[4, "empty"]]


@pytest.mark.parametrize(
    "ext, text, lines",
    [
        (
            ".ts",
            "const a: any = 1;\nlet b = c as unknown as Bed;\n// any\nconst d = 'any';\nconst many = 1;\nlet e: any; // whatever the old API sends\n",
            [1, 2],
        ),
        (".dart", "dynamic bed;\nMap<String, dynamic> json = {};\nvoid f(dynamic x) {}\n", [1, 3]),
        (".py", "from typing import Any\n\ndef f(a: Any) -> int:\n    return 1\n", [3]),
        (".js", "const any = 1;\n", []),
    ],
)
def test_where_the_type_is_off(ext, text, lines):
    assert facts(text, ext).get("loose", []) == lines


def ladder(deep: int) -> str:
    return (
        "function climb(a) {\n"
        + "".join("  " * n + f"if (a > {n}) {{\n" for n in range(deep))
        + "go();\n"
        + "}\n" * deep
        + "}\n"
    )


def test_a_function_that_is_hard_to_follow():
    flat = "function pick(a) {\n" + "".join(f"  if (a === {n}) return {n};\n" for n in range(9)) + "}\n"
    assert "tangle" not in facts(flat) and "tangle" not in facts(ladder(4))  # 1 + 2 + 3 + 4
    [[line, name, lines, points]] = facts("a();\n" + ladder(8))["tangle"]
    assert (line, name, lines, points) == (2, "climb", 19, 36)
    python = "def climb(a):\n" + "".join("    " * (n + 1) + f"if a > {n}:\n" for n in range(8)) + "    " * 9 + "go()\n"
    assert facts(python, ".py")["tangle"] == [[1, "climb", 10, 36]]


def test_a_test_is_left_alone():
    assert facts("try { water(); } catch (e) {}\nconst a: any = 1;\n" + ladder(9), path="tests/beds.test") == {}


@pytest.mark.parametrize(
    "text",
    [
        "function a( {{{",
        "`${`${`",
        "'",
        "/*",
        "}" * 50,
        "try { } catch",
        "try {} catch (e) {",
        "a => {" * 200,
        "class { catch } try",
        "/[/",
        "\0\1",
        "",
    ],
)
def test_broken_code_gives_no_error(text):
    for ext in (".ts", ".dart", ".py", ".ps1", ".java", ".go", ".rb"):
        facts(text, ext)


def test_odd_code_takes_no_time():
    began = time.time()
    for text in (
        "(" * 60_000,
        "`${" * 20_000,
        "'" * 60_001,
        "/*" * 30_000,
        "if(a){" * 10_000,
        "try{}catch(e){}" * 5_000,
        "a<" * 30_000,
        "/" * 60_000,
        "a?b:" * 20_000,
        "a.catch(()=>{})\n" * 4_000,
    ):
        for ext in (".ts", ".dart"):
            facts(text, ext)
    assert time.time() - began < 25
