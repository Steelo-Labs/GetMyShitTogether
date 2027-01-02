"""What is there more than once in a file of JavaScript or TypeScript. Each program of the first list is run before and after, and has to say the same."""

import json
import shutil
import subprocess

import pytest

from gmst import once_js

# Eleven lines of which no two look the same, so only the whole run can become one
LINES = "\n".join(f"  log.push({'[' * n}{']' * n});" for n in range(1, 12))
HEAD = "export const log = [];\n"


def twice(text, *what):
    """The same function two times, with another name and something changed."""
    first, second = what or ("", "")
    text = text.replace("LINES", LINES.lstrip())
    return "\n\n".join(text.replace("NAME", n).replace("WHAT", w) for n, w in (("one", first), ("two", second)))


# What goes before it, the function, what changes in it, the calls, and whether the lines become one
RUNS = {
    "names made in it come back": (
        "const make = async (x) => ({ db: x });\n",
        "async function NAME() {\n  const { db } = await make('WHAT');\n  const size = 3;\n  LINES\n  log.push(WHAT_);\n}".replace(
            "WHAT_", "db + size"
        ),
        ("rose", "tulip"),
        "await one();\nawait two();\n",
        True,
    ),
    "what the function around it has is handed over": (
        "",
        "function NAME(bed, more) {\n  log.push(bed);\n  LINES\n  log.push(more.WHAT);\n}",
        ("a", "b"),
        "one(1, { a: 2 });\ntwo(3, { b: 4 });\n",
        True,
    ),
    "a function in it can give something back": (
        "",
        "function NAME() {\n  const add = (x) => {\n    return x + 1;\n  };\n  LINES\n  log.push(add(WHAT));\n}",
        ("1", "2"),
        "one();\ntwo();\n",
        True,
    ),
    "an error is still thrown there": (
        "",
        "function NAME(x) {\n  if (x) {\n    throw Object.assign(new Error('WHAT'), {\n"
        + "".join(f"      a{n}: {n},\n" for n in range(9))
        + "    });\n  }\n  log.push(x);\n}",
        ("rose", "tulip"),
        "for (const f of [one, two]) {\n  try {\n    f(1);\n  } catch (e) {\n    log.push(e.message, e.a8);\n  }\n  f(0);\n}\n",
        True,
    ),
    "something that gets another value": (
        "",
        "function NAME() {\n  let n = 1;\n  LINES\n  n += 1;\n  log.push(WHAT);\n}",
        ("[n]", "{ n }"),
        "one();\ntwo();\n",
        None,
    ),
    "something handed over that gets another value": (
        "",
        "function NAME(n) {\n  const up = () => {\n    n++;\n  };\n  up(WHAT);\n  up();\n  LINES\n  log.push(n);\n}",
        ("1", "2"),
        "one(1);\ntwo(2);\n",
        None,
    ),
    "it ends in the middle": (
        "",
        "function NAME(n) {\n  if (n) {\n    return WHAT;\n  }\n  LINES\n  return 0;\n}",
        ("1", "2"),
        "log.push(one(1), two(0));\n",
        None,
    ),
    "a loop ends in the middle": (
        "",
        "function NAME(n) {\n  for (const x of [1, 2]) {\n    if (x === n) {\n      continue;\n    }\n    LINES\n  }\n  return WHAT;\n}",
        ("1", "2"),
        "log.push(one(1), two(0));\n",
        None,
    ),
    "this": (
        "",
        "class NAME {\n  n = WHAT;\n  go() {\n    log.push(this.n);\n    LINES\n  }\n}",
        ("1", "2"),
        "new one().go();\nnew two().go();\n",
        None,
    ),
    "a name that is made further on": (
        "",
        "function NAME() {\n  const f = () => late;\n  LINES\n  const late = WHAT;\n  log.push(f());\n}",
        ("1", "'a'"),
        "one();\ntwo();\n",
        None,
    ),
    "one name, two things": (
        "const rate = 1;\n",
        "function NAME(x) {\n  WHAT\n  {\n    log.push(rate + x);\n  }\n  LINES\n  log.push(rate);\n}",
        ("const rate = 5;", "log.push(0);"),
        "one(1);\ntwo(2);\n",
        None,
    ),
    "a text over two lines": (
        "",
        "function NAME() {\n  log.push(`a\n    b`);\n  LINES\n  return WHAT;\n}",
        ("1", "2"),
        "log.push(one(1), two(0));\n",
        None,
    ),
    "the name of a part": (
        "",
        "function NAME() {\n  const bed = {\n    'WHAT': 1,\n  };\n  LINES\n  log.push(Object.keys(bed)[0]);\n}",
        ("a-b", "c-d"),
        "one();\ntwo();\n",
        None,
    ),
    "a case": (
        "",
        "function NAME(x) {\n  switch (x) {\n    case 'WHAT':\n      log.push('hit');\n  }\n  LINES\n}",
        ("a", "b"),
        "one('a');\ntwo('a');\n",
        None,
    ),
    "a pattern": (
        "",
        "function NAME(x) {\n  log.push(/WHAT'/.test(x));\n  LINES\n}",
        ("a", "b"),
        'one("a\'");\ntwo("a\'");\n',
        None,
    ),
    "a name that is there already": (
        "const makeBed = 1;\nconst text = 2;\n",
        "function NAME() {\n  const bed = ['WHAT', makeBed, text];\n  LINES\n  log.push(bed.length, bed[0]);\n}",
        ("a 1", "b 1"),
        "one();\ntwo();\n",
        True,
    ),
    "an arrow that waits": (
        "",
        "async function NAME(rows) {\n  const got = rows.map(async (x) => await x);\n  LINES\n  log.push((await got[0]) + WHAT);\n}",
        ("1", "2"),
        "await one([1]);\nawait two([2]);\n",
        True,
    ),
    "one that gives something one by one": (
        "",
        "function* NAME() {\n  yield WHAT;\n  LINES\n  yield 3;\n}",
        ("1", "2"),
        "log.push([...one()], [...two()]);\n",
        None,
    ),
    "if and else": (
        "",
        "function NAME(x) {\n  if (x) {\n    log.push(1);\n  }\n  else {\n    log.push(2);\n  }\n  LINES\n  return WHAT;\n}",
        ("1", "2"),
        "log.push(one(0), two(1));\n",
        True,
    ),
    "no semicolons": (
        "",
        "function NAME(x) {\n  const a = x\n  const b = [a, a]\n"
        + LINES.replace(";", "")
        + "\n  log.push(b.length, 'WHAT')\n}",
        ("1", "2"),
        "one(0)\ntwo(1)\n",
        True,
    ),
    **{
        f"what it has gets another value: {way}": (
            "",
            "function NAME(n) {\n  log.push('WHAT');\n  "
            + way
            + "\n  const up = n + 1;\n  LINES\n  log.push(up, n);\n}",
            ("a", "b"),
            "one(7);\ntwo(8);\n",
            None,
        )
        for way in (
            "if (n > 5) {\n    n = 5;\n  }",
            "[n] = [3];",
            "({ n } = { n: 4 });",
            "for (n of [1, 2]);",
            "n %= 4;",
            "n >>= 1;",
            "n ??= 2;",
            "--n;",
        )
    },
    "words that no name can be": (
        "",
        "function NAME() {\n  log.push({ public: WHAT });\n  LINES\n}",
        ("true", "false"),
        "one();\ntwo();\n",
        True,
    ),
    "very small numbers": (
        "",
        "function NAME() {\n  log.push({ r: WHAT });\n  LINES\n}",
        ("1e-5", "1e-7"),
        "one();\ntwo();\n",
        None,
    ),
    "words above it that look like code": (
        "/*\n  Checks one thing.\n  And says so.\n*/",
        "function NAME() {\n  log.push(1);\n  LINES\n}",
        ("", ""),
        "one();\ntwo();\n",
        True,
    ),
}


def built(name):
    head, text, what, calls, _ = RUNS[name]
    return HEAD + head + "\n" + twice(text, *what) + "\n\n" + calls + "console.log(JSON.stringify(log));\n"


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_they_say_the_same_as_before(tmp_path):
    some = []
    for n, name in enumerate(RUNS):
        text = built(name)
        for k, x in (("before", text), ("after", once_js.merge(text, ".mjs")[0])):
            (tmp_path / f"{k}{n}.mjs").write_text(x, encoding="utf-8")
        some.append(name)
    (tmp_path / "all.mjs").write_text(
        "const said = {};\nlet now;\nconsole.log = (x) => now.push(x);\n"
        f"for (let n = 0; n < {len(some)}; n++) for (const k of ['before', 'after']) {{\n"
        "  now = said[k + n] = [];\n  try { await import(`./${k}${n}.mjs`); } catch (e) { now.push(String(e)); }\n}\n"
        "process.stdout.write(JSON.stringify(said));\n",
        encoding="utf-8",
    )
    run = subprocess.run(["node", str(tmp_path / "all.mjs")], capture_output=True, encoding="utf-8", check=True)
    said = json.loads(run.stdout)
    for n, name in enumerate(some):
        before, after = said[f"before{n}"], said[f"after{n}"]
        assert before == after and "Error" not in str(before), (
            name,
            before,
            after,
            (tmp_path / f"after{n}.mjs").read_text(),
        )


@pytest.mark.parametrize("name", RUNS)
def test_the_whole_run_becomes_one_or_what_is_in_the_way_stays(name):
    """Where something is in the way, the lines beside it can still become one. The thing itself stays twice."""
    text, whole = built(name), RUNS[name][4]
    after, done = once_js.merge(text, ".mjs")
    assert done
    line = RUNS[name][1].split("\n")[1].strip()
    first = [line.replace("WHAT", x) for x in RUNS[name][2]]
    assert sum(after.count(x) for x in set(first)) == (0 if whole and "WHAT" in line else 1 if whole else 2), after


TS = "import { log, make, useState } from './make';\n\n"


def test_typescript_gets_types_that_fit():
    text = TS + twice(
        "function NAME() {\n  const kind = 'bed';\n  const db = make({ way: 'WHAT', name: 'Bed WHAT', size: 3 });\n  LINES\n  return [db, kind];\n}",
        "GET",
        "POST",
    )
    after, done = once_js.merge(text, ".ts")
    assert "function setUp(way: 'GET' | 'POST', name: string) {" in after, after
    assert "make({ way, name, size: 3 })" in after and "return { kind, db } as const;" in after
    assert "const { kind, db } = setUp('GET', 'Bed GET');" in after and len(done[0]["at"]) == 2


def test_words_that_a_type_may_name_are_named():
    text = TS + twice("function NAME() {\n  make({ sign: 'WHAT' });\n  LINES\n}", "=", ">")
    assert "(sign: '=' | '>')" in once_js.merge(text, ".ts")[0]


def test_a_name_in_an_address_is_no_use_of_it():
    text = TS + twice(
        "function NAME() {\n  const { a, auth } = make(\n    3,\n    4,\n  );\n  LINES\n  return [a, '/api/auth/WHAT'];\n}",
        "x",
        "y",
    )
    assert "const { a } = makeA();" in once_js.merge(text, ".ts")[0]


def test_typescript_is_handed_nothing_without_a_type():
    text = TS + twice("function NAME(bed: Bed) {\n  make(bed);\n  LINES\n  return WHAT;\n}", "1", "2")
    after, _ = once_js.merge(text, ".ts")
    assert after.count("make(bed);") == 2


@pytest.mark.parametrize(
    "line, what",
    [
        ("const a = make() as 'WHAT';", ("a", "b")),
        ("const a: 'WHAT' = make();", ("a", "b")),
        ("const a = make<Pick<Bed, 'WHAT'>>();", ("a", "b")),
        ("expect(make('WHAT')).toBe(1);", ("a", "b")),
        ("expect(make()).toMatchInlineSnapshot('1');", ("", "")),
        ("vi.mock('./make');", ("", "")),
        ("await using a = make();", ("", "")),
        ("make(somewhere);", ("", "")),
        ("make(require('./WHAT'));", ("a", "b")),
        ("const a = useState('WHAT');", ("a", "b")),
        ("const a = React.useState('WHAT');", ("a", "b")),
        ("make(3); // WHAT", ("why", "another reason")),
        ("make(3); // eslint-disable-line", ("", "")),
        ("const a = <b>make</b>;", ("", "")),
    ],
)
def test_what_belongs_where_it_is_stays(line, what):
    text = TS + twice(f"function NAME() {{\n  {line}\n  LINES\n}}", *what)
    after, _ = once_js.merge(text, ".ts")
    assert sum(after.count(line.replace("WHAT", x)) for x in set(what)) == 2, after


@pytest.mark.parametrize("where", ["page.evaluate", "page.evaluate<string>", "vi.mock('./a', ", "x = worklet", ""])
def test_what_runs_somewhere_else_stays(where):
    """A page sees no function of the test that opens it."""
    begin = f"{where}{'' if where.endswith(' ') else '('}() => {{" if where else "const f = () => {\n  'use server';"
    text = TS + twice(
        f"export const NAME = () => {{\n  {begin}\n  const a = WHAT;\n  LINES\n}}{')' if where else ''};\n}};",
        "1",
        "'a'",
    )
    assert once_js.merge(text, ".ts") == (text, [])


def test_a_word_on_a_page_that_looks_like_a_text_hides_nothing():
    text = TS + twice(
        "export const NAME = () => {\n  const a = make(\n    3,\n    4,\n  );\n  LINES\n  return <p>don't {a} WHAT</p>;\n};",
        "x",
        "y",
    )
    after, done = once_js.merge(text, ".tsx")
    assert done and after.count("const { a } = setUp();") + after.count("const { a } = makeA();") == 2, after


def test_a_type_is_no_list_of_statements():
    rows = "\n".join(f"  a{n}: string;" for n in range(12))
    text = (
        TS
        + f"export type A = () => {{\n{rows}\n}};\nexport type B = () => {{\n{rows}\n}};\nexport interface C {{\n{rows}\n}}\n"
    )
    assert once_js.merge(text, ".ts") == (text, [])


def test_lines_named_are_those_of_the_text_as_it_was_and_what_somebody_keeps_stays():
    more = twice("function NAME() {\n  make('x');\n  LINES\n}").replace("log.push", "make").replace("one", "three")
    text = TS + twice("function NAME() {\n  make(1);\n  LINES\n}") + "\n\n" + more.replace("two", "four")
    after, done = once_js.merge(text, ".ts")
    lines = text.split("\n")
    assert sorted(n for x in done for n in x["at"]) == [n + 2 for n, x in enumerate(lines) if x.startswith("function ")]
    assert len(after.split("\n")) == len(lines) - sum(x["saves"] for x in done)
    assert not once_js.merge(text, ".ts", lambda name: True)[1]


LET = "let bed: Bed | undefined;\nexport const plant = (x?: Bed) => {\n  bed = x;\n};\n"


@pytest.mark.parametrize(
    "first, line, last",
    [
        ("if (!bed) return;", "make(bed.size);", "return WHAT;"),
        ("", "if (!bed) {\n    throw new Error('none');\n  }", "return [bed.size, WHAT];"),
        ("", "bed = { size: 1 };", "return [bed.size, WHAT];"),
        ("", "assertIt(bed);", "return [bed.size, WHAT];"),
        (
            "",
            "const got = make();\n  if (!got.bed) {\n    throw new Error('none');\n  }",
            "return [got.bed.size, WHAT];",
        ),
    ],
)
def test_what_typescript_learned_of_a_name_is_not_lost(first, line, last):
    """In a function of its own it is a Bed or nothing again."""
    text = TS + LET + twice(f"function NAME() {{\n  {first}\n  make(WHAT);\n  {line}\n  LINES\n  {last}\n}}", "1", "2")
    after, done = once_js.merge(text, ".ts")
    assert done and after.count(line) == 2, after


@pytest.mark.parametrize(
    "head, line, what",
    [
        ("", "// @ts-expect-error not a number\n  make('x');", ("", "")),
        ("", "// eslint-disable-next-line no-console\n  make('x');", ("", "")),
        ("function pick(x: 'a'): 1;\nfunction pick(x: 'b'): 2;\nfunction pick(x: string) {}\n", "pick('WHAT');", "ab"),
        ("", "make.on('WHAT', log);", ("open", "shut")),
    ],
)
def test_typescript_says_no_more_than_before(head, line, what):
    text = TS + head + twice(f"function NAME() {{\n  {line}\n  LINES\n}}", *what)
    after, _ = once_js.merge(text, ".ts")
    assert sum(after.count(line.replace("WHAT", x)) for x in set(what)) == 2, after


def test_what_waits_in_a_part_does_not_make_the_whole_wait():
    text = TS + twice(
        "function NAME() {\n  const a = {\n    async go(): Promise<Map<string, {}>> {\n      await make();\n    },\n  };\n  LINES\n}"
    )
    after, done = once_js.merge(text, ".ts")
    assert done and "async function" not in after and "await make" in after, after


BODY = "  go(x?: string) {\n" + LINES + "\n  }\n"


@pytest.mark.parametrize(
    "above, what",
    [
        ("@Garden({\n  size: 1,\n})\n", "export class One {\n" + BODY + BODY.replace("go", "went") + "}\n"),
        ("@Garden\n@bed.Of(1)\n", "export class One {\n" + BODY + BODY.replace("go", "went") + "}\n"),
        (
            "// Waters it\nexport function go(x: string): void;\nexport function go(x: number): void;\n",
            f"export function go(x: unknown) {{\n  if (x) {{\n{LINES}\n  }} else {{\n{LINES}\n  }}\n}}\n",
        ),
        ("/*\n  Two lines\n  of words\n*/\n", twice("function NAME() {\n  LINES\n}")),
    ],
)
def test_the_new_function_stands_above_all_that_belongs_together(above, what):
    after, done = once_js.merge(TS + above + what, ".ts")
    assert done and after.startswith(TS + "function pushSteps() {"), after
    assert above + what.split("\n")[0] in after


@pytest.mark.parametrize("first", ["/** @jest-environment jsdom */", "// @ts-nocheck", "/* eslint-disable */"])
def test_what_is_said_of_the_whole_file_stays_on_top(first):
    text = f"{first}\n" + twice("export function NAME() {\n  LINES\n}").replace("log.", "console.log.")
    after, done = once_js.merge(text, ".ts")
    assert done and after.startswith(f"{first}\nfunction "), after


def test_a_file_that_is_no_module_gets_no_new_name():
    """Every script of a page sees it."""
    assert once_js.merge(twice("function NAME() {\n  LINES\n}"), ".js")[1] == []


_STEPS = "".join(f"  water({n}, a);\n" for n in range(9))
_END = "  water('end');\n" * 4


def _twice_in(body, after, ext=".ts"):
    text = "import { water } from './water';\n\n"
    for name in ("bed", "pot"):
        text += f"export function {name}() {{\n{body}{after.replace('NAME', name)}}}\n\n"
    return once_js.merge(text, ext)


def test_a_list_that_gets_its_type_later_stays():
    body = "  const a = 1;\n" + _STEPS + "  const out = [];\n" + _END
    after = "  out.push('NAME');\n  return out;\n"
    assert "return { out }" not in _twice_in(body, after)[0]
    assert "return { out }" in _twice_in(body, after, ".js")[0]
    assert "return { out }" in _twice_in(body.replace("const out", "const out: string[]"), after)[0]


@pytest.mark.parametrize("value", ["water(0) ? 'dark' : 'light'", "(water(0) ? 1 : 2)", "water(0) || 'light'"])
def test_one_of_some_words_stays_one_of_them(value):
    """{ mode } alone says string, and what takes only 'dark' or 'light' would not take it any more."""
    text, done = _twice_in(
        f"  const a = 1;\n{_STEPS}  const mode = {value};\n{_END}", "  return paint(mode, 'NAME');\n"
    )
    assert done and "return { mode } as const;" in text, text
    text, done = _twice_in(
        f"  const a = 1;\n{_STEPS}  const mode = water('x');\n{_END}", "  return paint(mode, 'NAME');\n"
    )
    assert done and "return { mode };" in text, text


@pytest.mark.parametrize(
    "call", ["page.evaluate(NAME)", "page.evaluate<number>(NAME, 1)", "run.executeScript({ func: NAME })"]
)
@pytest.mark.parametrize("head", ["function NAME() {", "const NAME = () => {"])
def test_what_runs_in_a_page_keeps_all_that_it_needs(head, call):
    text = "import { water, page, run } from './water';\n\n"
    for name in ("bed", "pot"):
        text += f"{head}\n  const a = 1;\n{_STEPS}{_END}  return '{name}';\n}}\n\n{call}\n\n".replace("NAME", name)
    assert not once_js.merge(text, ".ts")[1]
    assert once_js.merge(text.replace("evaluate", "call").replace("executeScript", "call"), ".ts")[1]


def test_a_mock_that_waits_does_not_keep_every_function_that_waits():
    text = "import { water, vi } from './water';\n\nvi.mock('./x', async () => ({ a: await water() }));\n\n"
    for name in ("bed", "pot"):
        text += f"it('{name}', async () => {{\n  const a = 1;\n{_STEPS}{_END}  water('{name}');\n}});\n\n"
    assert once_js.merge(text, ".ts")[1]


@pytest.mark.parametrize("line", ["water(new.target);", "const f = () => {\n    return\n    a\n  };\n  water(f);"])
def test_new_target_and_a_return_that_gives_nothing_stay(line):
    assert _twice_in(f"  const a = 1;\n{_STEPS}  {line}\n{_END}", "  return 'NAME';\n")[0].count(line) == 2
