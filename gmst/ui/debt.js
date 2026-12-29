// Code debt: what to do first about the code of a person, the lists that this comes from, and what other checks found. It only looks.
// app.js gives it what the rest of the page uses too.

import { ago, many, n } from "./say.js";

export function debtMode({ act, api, area, blank, copy, forAgent, h, main, size, soft, swap, toast, watch }) {
  const PAGE = 15;
  const look = async () => {
    await api("debt", {});
    await watch();
  };
  const notes = (x, d, what) =>
    x.at
      .slice(0, 4)
      .map(what)
      .concat(x.at.length > 4 ? h("small", { className: "muted" }, `and ${n(x.at.length - 4)} more in this file`) : []);

  /** Each kind: its title, what it goes by, one line about a file on the page, and one for the to-do list. */
  const HOW = {
    empty: "nothing is done about it",
    log: "only a log hears of it",
    default: "it goes on as if all went well",
  };
  const at = (line, ...more) =>
    h("div", { className: "line" }, h("span", { className: "muted" }, `Line ${n(line)}: `), ...more);
  const long = (x) =>
    many(x.lines, "line") +
    (x.all > x.lines
      ? `, and ${n(x.all - x.lines)} more that can go with it${
          x.with?.length
            ? ` (${x.with
                .slice(0, 4)
                .map((w) => w[2] || w[0].split("/").pop())
                .join(", ")}${x.with.length > 4 ? " …" : ""})`
            : ""
        }`
      : "");
  const unused = (x) => [
    h(
      "small",
      { className: "muted" },
      [
        x.kind === "file" ? `The whole file, ${long(x)}` : `Line ${n(x.line)}, ${x.kind}, ${long(x)}`,
        `changed ${ago(x.last)}`,
      ].join(", "),
    ),
    x.also > 0 &&
      h(
        "details",
        { className: "along" },
        h("summary", {}, `${many(x.also, "thing")} that only ${x.kind === "file" ? "this file" : "it"} uses`),
        x.with
          .slice(0, 12)
          .map(([path, line, name, lines]) =>
            h(
              "div",
              { className: "line" },
              name || "The whole file",
              h("span", { className: "muted" }, ` ${path}${line ? `:${line}` : ""}, ${many(lines, "line")}`),
            ),
          ),
        x.also > 12 && h("small", { className: "muted" }, `and ${n(x.also - 12)} more`),
      ),
  ];
  const whole = (x) => `${x.path}${x.line ? `:${x.line} ${x.name}` : ""} (${long(x)})`;
  const script = (x) => x.script && h("small", { className: "muted" }, "In a script");
  const KINDS = {
    silent: [
      "Errors that nobody hears of",
      "Something can go wrong here, and the code goes on without a word. The ones that not even a log hears of come first, and the files where people work the most. A place with a comment about it is left out: somebody thought of it.",
      "place",
      (x, d) => [...notes(x, d, ([line, what]) => at(line, HOW[what])), script(x)],
      (x) =>
        `Report the error or pass it on, or say in a comment why not: ${x.path}, line ${x.at.map(([line]) => line).join(", ")}`,
    ],
    unused: [
      "Code that nobody uses",
      "No other code of these repositories gets to it, from any place where the program or a script begins. It reads TypeScript, JavaScript, Dart and Python. Code that is found by a name that is put together while it runs can be here by mistake, so build and run the tests after you remove something.",
      "thing",
      unused,
      (x) => `Not used? Then remove it: ${whole(x)}`,
    ],
    tested: [
      "Code that only tests use",
      "The tests run it, and the product does not. Either something was never connected, or it can go together with its tests. Functions that are marked or named as made for tests are left out.",
      "thing",
      unused,
      (x) => `Connect it, or remove it with its tests: ${whole(x)}`,
    ],
    offered: [
      "Code that only others could use",
      "Nobody in here uses it, and the package does not name it as what it offers. But the package is made for others to install, so somebody could bring it in by its full path. Is it not published? Then it can go.",
      "thing",
      unused,
      (x) => `Does anybody outside use it? If not, remove it: ${whole(x)}`,
    ],
    carried: [
      "What the app carries and nothing uses",
      "For React Native and Flutter: pictures, fonts and sounds that no code names, styles that nothing wears, and packages that nothing brings in. Folders of which a name is put together while the app runs are left out. A package can be there for the system alone, so look what it is for.",
      "thing",
      (x) =>
        h(
          "small",
          { className: "muted" },
          x.what === "style"
            ? `A style of ${many(x.lines, "line")}, line ${n(x.line)}`
            : x.what === "package"
              ? `A package, line ${n(x.line)}`
              : `${x.what[0].toUpperCase()}${x.what.slice(1)}, ${size(x.size)}`,
        ),
      (x) => `Not used? Then take it out: ${x.path}${x.name ? ` ${x.name}` : ""}`,
    ],
    tangle: [
      "Functions that are hard to follow",
      "Each “if”, loop and the like is a point, and more points the deeper it lies inside others. From 25 points a function is here, or from 15 when it is also longer than 150 lines.",
      "function",
      (x, d) => [
        ...notes(x, d, ([line, name, lines, points]) =>
          at(line, h("b", {}, name || "without a name"), `, ${many(lines, "line")}, ${n(points)} points`),
        ),
        script(x),
      ],
      (x) =>
        `Take apart: ${x.at.map(([line, name, lines, points]) => `${x.path}:${line} ${name} (${lines} lines, ${points} points)`).join("; ")}`,
    ],
    loose: [
      "Types that are switched off",
      "any, dynamic and the like: from there on, no check notices a wrong name or a missing value. Scripts and tests are left out.",
      "place",
      (x) =>
        h(
          "small",
          { className: "muted" },
          `${many(x.at.length, "place")}, line ${x.at.slice(0, 8).join(", ")}${x.at.length > 8 ? " …" : ""}`,
        ),
      (x) => `Say what type it really is: ${x.path}, line ${x.at.join(", ")}`,
    ],
    done: [
      "Scripts that may have done their one job",
      "Their name or first lines point to one job, they have not changed for two months, and nothing in these repositories starts them. Somebody may still start one by hand, or from elsewhere.",
      "script",
      (x) => [
        x.does && h("div", {}, x.does),
        h(
          "small",
          { className: "muted" },
          [
            `${x.why}, changed ${ago(x.last)}, ${many(x.lines, "line")}`,
            x.docs && `${many(x.docs, "document")} ${x.docs === 1 ? "names" : "name"} it`,
            x.tests && `${many(x.tests, "test")} ${x.tests === 1 ? "names" : "name"} it`,
          ]
            .filter(Boolean)
            .join(", "),
        ),
      ],
      (x) => `Did this do its job? Then remove it${x.tests ? ", with what only tests it" : ""}: ${x.path}`,
    ],
    off: [
      "Tests that are switched off",
      "They are left out on every computer. A test that hangs on a condition, such as the system or a setting, is not counted. “Only” is worse: then the other tests of that file are left out.",
      "test",
      (x, d) =>
        notes(x, d, ([line, what, name]) =>
          h(
            "div",
            { className: "line" },
            h("span", { className: "muted" }, `Line ${n(line)}: `),
            what === "only" && h("b", {}, "Only this one runs: "),
            name || "without a name",
          ),
        ),
      (x) =>
        x.at
          .map(([line, what, name]) =>
            `${what === "only" ? "Take out the “only”, so that the others run too" : "Switch on, or remove"}: ${x.path}:${line} ${name}`.trim(),
          )
          .join("; "),
    ],
    busy: [
      "Big files that change all the time",
      "Long, and changed often in the last 12 months. People work here the most, and here a mistake is made the most easily, so this is where tidying pays. At most 15 of each repository.",
      "file",
      (x) =>
        h(
          "small",
          { className: "muted" },
          `Changed ${n(x.year)} times in the last year, ${many(x.lines, "line")}${x.deep >= 4 ? `, and much of it ${n(x.deep)} or more steps deep` : ""}`,
        ),
      (x) => `Split into parts: ${x.path} (${x.lines} lines, changed ${x.year} times in the last year)`,
    ],
    later: [
      "Notes for later",
      "Comments that begin with TODO, FIXME, HACK or XXX. Those in the files that nobody touched for the longest come first, as they are the most likely to be forgotten. TODO alone comes last.",
      "note",
      (x, d) => [
        ...notes(x, d, ([line, word, says]) =>
          h(
            "div",
            { className: "line" },
            h("span", { className: "muted" }, `Line ${n(line)}: `),
            h("b", {}, word),
            says && ` ${says}`,
          ),
        ),
        h("small", { className: "muted" }, `The file changed ${ago(x.last)}`),
      ],
      (x) =>
        `Do it, or remove the note: ${x.at.map(([line, word, says]) => `${x.path}:${line} ${word} ${says}`.trim()).join("; ")}`,
    ],
    hush: [
      "Checks that were told to be quiet",
      "Comments such as eslint-disable, @ts-ignore, noqa and type: ignore. Some have a good reason. Many in one file, or one for a whole file, are worth a look.",
      "comment",
      (x) =>
        h("small", { className: "muted" }, `${many(x.n, "time")}${x.whole ? ", and one is for the whole file" : ""}`),
      (x) => `See if these are still needed: ${x.path} (${x.n})`,
    ],
  };

  function row(d, id, x) {
    const repo = d.repos[x.repo];
    return h(
      "li",
      {},
      h(
        "div",
        { className: "path" },
        h("div", {}, h("b", {}, x.name || x.path.split("/").pop())),
        KINDS[id][3](x, d),
        h("small", { className: "muted" }, `${repo.name}: `, soft(x.path)),
      ),
      h(
        "div",
        { className: "row" },
        forAgent(x.name || x.path, x.id),
        h(
          "button",
          {
            className: "quiet",
            "aria-label": `Copy the path: ${x.path}`,
            onclick: act(async () => {
              await copy(`${repo.path}/${x.path}`);
              toast("Copied.");
            }),
          },
          "Copy the path",
        ),
      ),
    );
  }

  let only = null; // the path of the one repository whose lists are shown, or all of them
  const much = (id, items) => items.reduce((sum, x) => sum + (id === "hush" ? x.n : x.at ? x.at.length : 1), 0);

  /** What a search would call unused, and why it is not: so that nobody removes it by mistake. */
  function spared(d) {
    const some = (d.spared ?? []).filter((x) => !only || d.repos[x.repo].path === only);
    return (
      some.length > 0 &&
      h(
        "details",
        {},
        h("summary", {}, `Looks unused to a search, but is in use (${n(some.length)})`),
        h(
          "ul",
          { className: "places toolset" },
          some
            .slice(0, 200)
            .map((x) =>
              h(
                "li",
                {},
                h(
                  "div",
                  { className: "path" },
                  h("div", {}, h("b", {}, x.name || x.path.split("/").pop()), `: ${x.why}`),
                  h(
                    "small",
                    { className: "muted" },
                    soft(x.path),
                    x.line > 0 && `, line ${n(x.line)}`,
                    x.by !== x.path && [". Used in ", soft(x.by)],
                  ),
                ),
              ),
            ),
        ),
      )
    );
  }

  function section(d, id) {
    const [title, about, one, , task] = KINDS[id],
      items = d[id].filter((x) => !only || d.repos[x.repo].path === only),
      count = much(id, items);
    const was = !only && d.before && id !== "busy" && id in d.before.count ? d.count[id] - d.before.count[id] : 0;
    const list = h(
      "ul",
      { className: "places toolset" },
      items.slice(0, PAGE).map((x) => row(d, id, x)),
    );
    const more = h(
      "button",
      {
        hidden: items.length <= PAGE,
        onclick: () => {
          const at = list.childElementCount;
          list.append(...items.slice(at, at + PAGE).map((x) => row(d, id, x)));
          more.hidden = list.childElementCount >= items.length;
        },
      },
      "Show more",
    );
    const text = () =>
      `${title}. Check each one before you change it.\n${items.map((x) => `- [ ] ${d.repos.length > 1 ? `${d.repos[x.repo].name}: ` : ""}${task(x)}`).join("\n")}\n`;
    return h(
      "details",
      { className: "copyset code debt", id: `debt-${id}` },
      h(
        "summary",
        {},
        h("b", {}, title),
        " ",
        h(
          "span",
          { className: "num muted" },
          items.length === count ? n(count) : `${many(count, one)} in ${many(items.length, "file")}`,
        ),
        was !== 0 &&
          h(
            "small",
            { className: "muted" },
            ` ${n(Math.abs(was))} ${was > 0 ? "more" : "fewer"} than on ${new Date(d.before.at * 1000).toLocaleDateString([], { dateStyle: "medium" })}`,
          ),
      ),
      h("p", { className: "muted" }, about),
      h(
        "div",
        { className: "row" },
        forAgent(`${title}, the first ones that fit in one pull request`, id, only ?? ""),
        h(
          "button",
          {
            onclick: act(async () => {
              await copy(text());
              toast("Copied as a to-do list.");
            }),
          },
          "Copy all as a to-do list",
        ),
      ),
      list,
      more,
      id === "unused" && spared(d),
    );
  }

  const spot = (repo, [path, line, says]) =>
    h(
      "li",
      {},
      h(
        "div",
        { className: "path" },
        h("div", {}, h("b", {}, path.split("/").pop()), line > 0 && `, line ${n(line)}`),
        says && h("div", {}, says),
        h("small", { className: "muted" }, soft(path)),
      ),
      h(
        "button",
        {
          "aria-label": `Copy the path: ${path}`,
          onclick: act(async () => {
            await copy(`${repo.path}/${path}${line ? `:${line}` : ""}`);
            toast("Copied.");
          }),
        },
        "Copy the path",
      ),
    );
  const open = (id) => {
    const it = document.getElementById(id);
    it.open = true;
    it.scrollIntoView();
    it.querySelector("summary").focus({ preventScroll: true });
  };

  /** The plan: for each repository a few steps, in the order that makes sense. */
  function plan(d, { plans, stages, text }) {
    return h(
      "section",
      { className: "copyset debt first" },
      h(
        "div",
        { className: "headline" },
        h("h2", {}, "Start here"),
        h(
          "button",
          {
            onclick: act(async () => {
              await copy(text);
              toast("Copied as a to-do list, for yourself or an agent.");
            }),
          },
          "Copy the plan",
        ),
      ),
      plans.map(({ repo, steps }) =>
        h(
          "details",
          { className: "of", open: plans.length < 3 || repo === 0 },
          h(
            "summary",
            {},
            h("b", {}, d.repos[repo].name),
            " ",
            h("span", { className: "num muted" }, steps.length ? many(steps.length, "step") : "nothing to do"),
          ),
          stages
            .map((stage, i) => [stage, steps.filter((s) => s.stage === i)])
            .filter(([, some]) => some.length)
            .map(([stage, some]) => [
              h("h3", {}, stage),
              h(
                "ol",
                { className: "todo" },
                some.map((s) =>
                  h(
                    "li",
                    {},
                    h(
                      "details",
                      {},
                      h("summary", {}, h("b", {}, s.title), h("small", { className: "muted" }, s.why)),
                      h("p", {}, s.how),
                      h(
                        "ul",
                        { className: "places toolset" },
                        s.where.map((x) => spot(d.repos[repo], x)),
                      ),
                      s.ids.length > 0 && h("div", { className: "row" }, forAgent(s.title, s.ids.join(","))),
                      s.more > 0 &&
                        h(
                          "button",
                          {
                            onclick: () => {
                              if (only && only !== d.repos[repo].path)
                                document
                                  .querySelector(".lists")
                                  .previousSibling.querySelector(".switch button")
                                  .click();
                              open(s.kind === "reports" ? "debt-reports" : `debt-${s.kind}`);
                            },
                          },
                          `See the whole list: ${n(s.more)} more`,
                        ),
                    ),
                  ),
                ),
              ),
            ]),
        ),
      ),
    );
  }

  /** What ESLint and the like said, in one place. A check without a report is never “fine”. */
  function checks(d, { here, missing }) {
    const day = (t) => new Date(t * 1000).toLocaleDateString([], { dateStyle: "medium" }),
      left = h("p", { className: "stale", hidden: true, role: "alert" });
    let of = ""; // the repository that the person chose, for a report that names no file
    const pick = h("input", {
      type: "file",
      multiple: true,
      accept: ".json,.sarif,.txt,.log",
      hidden: true,
      onchange: act(async () => {
        const bad = [],
          good = [];
        for (const f of pick.files) {
          const raw = new Uint8Array(await f.arrayBuffer()),
            text = new TextDecoder(
              raw[0] === 255 && raw[1] === 254 ? "utf-16le" : raw[0] === 254 && raw[1] === 255 ? "utf-16be" : "utf-8",
            ).decode(raw); // PowerShell writes the first one
          try {
            const got = await api("report", { name: f.name, text, at: f.lastModified / 1000, of });
            good.push(`${got.tool} for ${got.of}`);
          } catch (e) {
            bad.push(e.message);
          }
        }
        if (!bad.length) {
          await renderDebt();
          open("debt-reports");
          return toast(`Added: ${good.join(", ")}.`);
        }
        left.hidden = false;
        left.textContent = bad.join(" ");
        pick.value = "";
        if (good.length) toast(`Added: ${good.join(", ")}.`);
      }),
    });
    const found = (c) =>
      ["error", "warning", "note"]
        .filter((k) => c[k])
        .map((k) => many(c[k], k))
        .join(", ") || "Nothing found";
    const one = (r) =>
      h(
        "details",
        { className: "report" },
        h(
          "summary",
          {},
          h("b", {}, r.tool),
          d.repos.length > 1 && ` in ${d.repos[r.repo].name}`,
          h(
            "small",
            { className: "muted" },
            `${found(r.count)}${r.allowed ? `, and ${n(r.allowed)} that a comment in the code allows` : ""}${r.score != null ? `, tests notice ${r.score}% of the changes` : ""}${r.partial ? ", but it could not look at everything" : ""}. Report of ${day(r.at)}${r.gone ? `. ${many(r.gone, "finding")} in files that are not there any more` : ""}`,
          ),
        ),
        r.old &&
          h("p", { className: "muted" }, "The code changed after this report was made. Make a new one to be sure."),
        h(
          "ul",
          { className: "places toolset" },
          r.rules.slice(0, 40).map((x) =>
            h(
              "li",
              {},
              h(
                "div",
                { className: "path" },
                h(
                  "div",
                  {},
                  h("b", {}, x.rule),
                  " ",
                  h("span", { className: "num muted" }, `${x.level}, ${many(x.n, "time")} in ${many(x.files, "file")}`),
                ),
                x.says && h("div", {}, x.says),
                h(
                  "small",
                  { className: "muted" },
                  soft(
                    x.where
                      .slice(0, 3)
                      .map(([p, line]) => `${p}${line ? `:${line}` : ""}`)
                      .join(", "),
                  ),
                ),
              ),
              h(
                "button",
                {
                  "aria-label": `Copy where: ${x.rule}`,
                  onclick: act(async () => {
                    await copy(
                      `${x.rule}: ${x.says}\n${x.where.map(([p, line]) => `- [ ] ${p}${line ? `:${line}` : ""}`).join("\n")}\n`,
                    );
                    toast("Copied as a to-do list.");
                  }),
                },
                "Copy where",
              ),
            ),
          ),
        ),
        r.rules.length > 40 && h("p", { className: "muted" }, `and ${n(r.rules.length - 40)} more rules`),
        h(
          "button",
          {
            onclick: act(async () => {
              await api("report", { off: { tool: r.tool, file: r.file, repo: d.repos[r.repo].path } });
              await renderDebt();
              open("debt-reports");
            }),
          },
          "Take this report off the page",
        ),
      );
    const none = (c) =>
      h(
        "li",
        {},
        h(
          "div",
          { className: "path" },
          h(
            "div",
            {},
            h("b", {}, c.tool),
            h(
              "small",
              { className: "muted" },
              `Set up in ${d.repos[c.repo].name}${c.folder ? `, ${c.folder}` : ""}. No report here yet, so this page cannot say what it finds.`,
            ),
          ),
          h("code", {}, c.run),
        ),
        h(
          "div",
          { className: "row" },
          h(
            "button",
            {
              "aria-label": `Add its report: ${c.tool}, ${d.repos[c.repo].name}`,
              onclick: () => {
                of = d.repos[c.repo].path;
                pick.click();
              },
            },
            "Add its report",
          ),
          h(
            "button",
            {
              "aria-label": `Copy the command for ${c.tool}`,
              onclick: act(async () => {
                await copy(c.run);
                toast("Copied. Run it there, then add the file here.");
              }),
            },
            "Copy the command",
          ),
        ),
      );
    return h(
      "details",
      { className: "copyset code debt", id: "debt-reports" },
      h(
        "summary",
        {},
        h("b", {}, "Your other checks"),
        " ",
        h(
          "span",
          { className: "num muted" },
          [here.length && many(here.length, "report"), missing.length && `${n(missing.length)} without a report`]
            .filter(Boolean)
            .join(", "),
        ),
      ),
      h(
        "p",
        { className: "muted" },
        "What ESLint, TypeScript, Dart, Semgrep, Stryker, Knip, Ruff and mypy found, in one place. It does not start them. You or your build make a report, and you add the file here. Any other check that writes SARIF works too.",
      ),
      h(
        "div",
        { className: "row" },
        h(
          "button",
          {
            onclick: () => {
              of = "";
              pick.click();
            },
          },
          "Add a report",
        ),
        pick,
      ),
      left,
      here.map(one),
      missing.length > 0 && h("ul", { className: "places toolset" }, missing.map(none)),
    );
  }

  function lists(d, there) {
    if (only && !d.repos.some((r) => r.path === only)) only = null;
    const box = h("div", { className: "lists" }),
      names = [[null, "All"], ...d.repos.map((r) => [r.path, r.name])];
    const draw = () =>
      box.replaceChildren(
        ...there.filter((id) => d[id].some((x) => !only || d.repos[x.repo].path === only)).map((id) => section(d, id)),
      );
    const by = h(
      "div",
      { className: "switch", role: "group", "aria-label": "Which repository" },
      names.map(([path, name]) =>
        h(
          "button",
          {
            "aria-pressed": String(path === only),
            onclick: (e) => {
              only = path;
              for (const b of by.children) b.setAttribute("aria-pressed", String(b === e.currentTarget));
              draw();
            },
          },
          name,
        ),
      ),
    );
    draw();
    return [h("div", { className: "headline" }, h("h2", {}, "The whole lists"), d.repos.length > 1 && by), box];
  }

  async function renderDebt(kind) {
    const d = await api("debt");
    document.title = "Code debt · GetMyShitTogether";
    document.body.classList.remove("home");
    const bar = (...more) => h("div", { className: "row workbar" }, swap(), area("debt"), ...more),
      sheet = (...content) => h("section", { className: "sheet" }, ...content);
    const head = (title, about) =>
      h("div", { className: "headline" }, h("div", {}, h("h1", {}, title), h("p", { className: "muted" }, about)));
    if (!d.found) {
      return main.replaceChildren(
        bar(),
        sheet(
          head(
            "What to do first about your code?",
            "It finds errors that nobody hears of, code that nobody uses, functions that are hard to follow, tests that are switched off and more, and makes a short plan of it. It only looks.",
          ),
          d.known.length
            ? h(
                "div",
                { className: "row" },
                h(
                  "button",
                  { className: "act", onclick: act(look) },
                  `Look at ${d.known.length === 1 ? "my repository" : `my ${n(d.known.length)} repositories`}`,
                ),
              )
            : h("p", {}, "First choose your repositories, under Start."),
        ),
      );
    }
    if (kind) only = null;
    const f = d.found,
      there = Object.keys(KINDS).filter((id) => f[id]?.length),
      cut = f.repos.filter((r) => r.shallow).map((r) => r.name),
      any = there.length > 0 || d.plans.some((p) => p.steps.length);
    main.replaceChildren(
      bar(h("button", { onclick: act(look) }, "Look again")),
      sheet(
        head(
          any ? "What to do first about your code" : "Nothing to point out",
          `In ${f.repos.map((r) => r.name).join(", ")}, seen ${new Date(f.at * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}. It points these out, and changes nothing. Code that was written twice is under Repeated code.`,
        ),
        f.skipped.length > 0 && h("p", { className: "stale" }, `Could not be read: ${f.skipped.join(", ")}.`),
        cut.length > 0 &&
          h(
            "p",
            { className: "stale" },
            `Only a part of the history of ${cut.join(", ")} is on this computer. There, things can be older and can have changed more often than it says here.`,
          ),
        !f.silent &&
          h("p", { className: "stale" }, "This was seen by an earlier version. Look again, and it finds much more."),
        ...(any
          ? [plan(f, d), ...lists(f, there)]
          : [blank("Nothing to point out", "None of the things that it looks for is in these repositories.")]),
        checks(f, d.given),
      ),
    );
    if (there.includes(kind)) open(`debt-${kind}`);
  }
  return { renderDebt };
}
