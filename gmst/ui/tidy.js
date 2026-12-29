// Tidy my code: which scripts could go into folders by what they do, and every line that would change with them. It is a plan, until you try it on a branch of its own.
// app.js gives it what the rest of the page uses too.

import { many, n } from "./say.js";

export function tidyMode({ code, act, api, area, blank, copy, h, main, soft, swap, toast, watch }) {
  const folder = (p) => p.split("/").slice(0, -1).join("/"),
    leaf = (p) => p.split("/").pop();
  const look = async (repo, moves) => {
    await api("tidy", { repo, moves });
    await watch();
  };
  const ABOUT =
    "It looks for folders full of loose scripts, and proposes folders by what they do. Then it finds every line that names a script you move, and writes the new path in it.";

  /** One line that would change, piece by piece: what goes is struck out, and what is new is marked. */
  function change([line, was, now]) {
    const cut = (t) =>
        t
          .trim()
          .split(/([/\s"'`(),;]|\.(?=\/))/)
          .filter(Boolean),
      x = cut(was),
      y = cut(now);
    if (x.length * y.length > 250_000)
      return h(
        "div",
        { className: "change" },
        h("small", { className: "muted" }, `Line ${n(line)}`),
        h("code", {}, h("del", {}, was), " ", h("ins", {}, now)),
      );
    const same = Array.from({ length: x.length + 1 }, () => new Uint16Array(y.length + 1)); // how many pieces both have from here on
    for (let i = x.length - 1; i >= 0; i--)
      for (let j = y.length - 1; j >= 0; j--)
        same[i][j] = x[i] === y[j] ? same[i + 1][j + 1] + 1 : Math.max(same[i + 1][j], same[i][j + 1]);
    const out = [],
      put = (kind, t) => {
        if (out.at(-1)?.[0] === kind) out.at(-1)[1] += t;
        else out.push([kind, t]);
      };
    for (let i = 0, j = 0; i < x.length || j < y.length;) {
      if (i < x.length && j < y.length && x[i] === y[j]) {
        put("", x[i]);
        i++;
        j++;
      } else if (j < y.length && (i === x.length || same[i][j + 1] >= same[i + 1][j])) put("ins", y[j++]);
      else put("del", x[i++]);
    }
    return h(
      "div",
      { className: "change" },
      h("small", { className: "muted" }, `Line ${n(line)}`),
      h(
        "code",
        {},
        ...out.map(([kind, t], k) =>
          kind
            ? h(kind, {}, t)
            : t.length < 130
              ? t
              : k === 0
                ? `…${t.slice(-60)}`
                : k === out.length - 1
                  ? `${t.slice(0, 60)}…`
                  : `${t.slice(0, 60)} … ${t.slice(-60)}`,
        ),
      ),
    );
  }

  function movesOf(f, on, changed) {
    const by = Map.groupBy(f.moves, (m) => folder(m.to));
    return [...by].map(([to, some]) => {
      const name = h("input", {
        type: "text",
        value: to,
        "aria-label": `Folder for ${many(some.length, "script")}`,
        spellcheck: false,
        oninput: () => {
          for (const m of some) on.get(m.from).to = `${name.value.trim().replace(/^\/+|\/+$/g, "")}/${leaf(m.from)}`;
          changed();
        },
      });
      return h(
        "div",
        { className: "copyset code" },
        h("div", { className: "row" }, name, h("span", { className: "muted" }, many(some.length, "script"))),
        h(
          "ul",
          { className: "places toolset" },
          some.map((m) =>
            h(
              "li",
              {},
              h(
                "label",
                { className: "path" },
                h(
                  "div",
                  {},
                  h("input", {
                    type: "checkbox",
                    checked: true,
                    onchange: (e) => {
                      on.get(m.from).on = e.target.checked;
                      changed();
                    },
                  }),
                  " ",
                  h("b", {}, leaf(m.from)),
                ),
                m.does && h("div", {}, m.does),
                h(
                  "small",
                  { className: "muted" },
                  "now in ",
                  soft(folder(m.from)),
                  m.why && folder(m.to) !== "" && m.why.startsWith("It may") ? `. ${m.why}` : "",
                ),
              ),
            ),
          ),
        ),
      );
    });
  }

  const VERDICTS = {
    ready: "The tests pass with the change",
    broke: "Do not use this branch",
    unsure: "It cannot tell whether this works",
    untested: "The branch is there, not tested",
    stopped: "Stopped half way",
  };
  const STATES = {
    passed: "passed",
    failed: "failed",
    slow: "took too long",
    missing: "could not start",
    shaky: "not the same each time",
    "": "did not run",
  };
  const within = (folder) => (folder ? ` in ${folder}` : "");

  /** What came of the last try. */
  function came(t, f) {
    if (!t || t.repo !== f.repo) return null;
    const place = h(
      "p",
      {},
      t.branch ? h("span", {}, "The branch ", h("b", {}, t.branch), " is in ") : "The folder is ",
      h("span", { className: "path" }, soft(t.folder)),
      ".",
    );
    const other =
      t.changed?.length > 0 &&
      h(
        "p",
        { className: "stale" },
        `While the commands ran, something else changed in your own repository: ${t.changed.join(", ")}. If that was not you, one of the commands did it.`,
      );
    if (t.plan !== f.at)
      return h(
        "details",
        { className: "copyset code debt" },
        h("summary", {}, h("b", {}, "You tried an earlier plan")),
        place,
      );
    return h(
      "div",
      { className: `copyset code tried ${t.verdict}`, role: "status" },
      h("h2", {}, VERDICTS[t.verdict]),
      h("p", {}, t.why),
      other,
      place,
      t.fixes?.length > 0 &&
        h(
          "p",
          {},
          t.fixes.length === 1
            ? "One fix on it, in a commit of its own."
            : `${n(t.fixes.length)} fixes on it, one commit for each.`,
        ),
      t.out?.length > 0 &&
        h(
          "details",
          { open: true },
          h("summary", {}, `Left out: ${n(t.out.length)}`),
          h(
            "ul",
            { className: "plain" },
            t.out.map((x, i) =>
              h("li", {}, h("b", {}, x.name), `. ${x.why}`, t.left?.[i] && h("pre", { tabIndex: 0 }, t.left[i])),
            ),
          ),
        ),
      t.steps.length > 0 &&
        h(
          "table",
          { className: "steps" },
          h(
            "thead",
            {},
            h(
              "tr",
              {},
              ["Command", "Before", "With the change"].map((x) => h("th", { scope: "col" }, x)),
            ),
          ),
          h(
            "tbody",
            {},
            t.steps.map((s) =>
              h(
                "tr",
                {},
                h("th", { scope: "row" }, h("code", {}, s.say), within(s.folder)),
                ...[s.before, s.after].map((x) => h("td", { className: x }, STATES[x])),
              ),
            ),
          ),
        ),
      ...t.steps.map(
        (s, i) =>
          t.said?.[i] &&
          h(
            "details",
            {},
            h("summary", {}, "The last lines of ", h("code", {}, s.say)),
            h("pre", { tabIndex: 0 }, t.said[i]),
          ),
      ),
      ["ready", "untested"].includes(t.verdict) &&
        h(
          "p",
          { className: "muted" },
          "A test says nothing about a script that it does not run. So look through the change, and merge it the way you always do.",
        ),
      h(
        "p",
        { className: "muted" },
        "It wrote nothing in the folder you work in, and merged or pushed nothing. The branch and its folder stay until you remove them.",
      ),
      t.branch &&
        t.show &&
        h(
          "div",
          { className: "row" },
          h(
            "button",
            {
              onclick: act(async () => {
                await copy(t.show);
                toast("Copied. Paste it in a terminal to see every changed line.");
              }),
            },
            "Copy the command that shows the change",
          ),
        ),
    );
  }

  /** Asks which tests to run, and then makes the branch. of: for which kind of plan. */
  async function ask(f, at, from, of = "tidy") {
    const { runs } = await api(`try?of=${of}`),
      on = new Set(runs.filter((r) => r.on).map((r) => r.id));
    const first = h("input", { type: "checkbox", checked: true }),
      says = h("span", {}),
      setUp = h("label", { className: "path" }, h("div", {}, first, " ", says));
    const tell = () => {
      const all = [
        ...new Set(runs.filter((r) => on.has(r.id) && r.first).map((r) => r.first.say + within(r.first.folder))),
      ];
      setUp.hidden = !all.length;
      says.replaceChildren(
        "Set up the new folder first: ",
        ...all.flatMap((x, i) => [i ? ", then " : "", h("code", {}, x)]),
      );
      start.textContent = on.size ? "Make the branch and run them" : "Make the branch without a test";
    };
    const start = h("button", {
      className: "act",
      onclick: act(async () => {
        await api(of === "fix" ? "tryfix" : "try", { repo: f.repo, runs: [...on], setup: first.checked, plan: f.id });
        await watch();
      }),
    });
    tell();
    at.replaceChildren(
      h(
        "div",
        { className: "copyset code" },
        h("h2", { tabIndex: -1 }, "Try it on a new branch"),
        h(
          "p",
          {},
          "It makes a new branch, in a new folder beside your project. The folder you work in is not touched, and nothing is merged or pushed.",
        ),
        runs.length
          ? h(
              "fieldset",
              {},
              h("legend", {}, "Run these there, before and with the change:"),
              h(
                "ul",
                { className: "places toolset" },
                runs.map((r) =>
                  h(
                    "li",
                    {},
                    h(
                      "label",
                      { className: "path" },
                      h(
                        "div",
                        {},
                        h("input", {
                          type: "checkbox",
                          checked: r.on,
                          onchange: (e) => {
                            on[e.target.checked ? "add" : "delete"](r.id);
                            tell();
                          },
                        }),
                        " ",
                        h("code", {}, r.say),
                        within(r.folder),
                      ),
                    ),
                  ),
                ),
              ),
              setUp,
            )
          : h("p", {}, "No tests were found in this repository. You still get the branch, to look at yourself."),
        runs.length > 0 &&
          h(
            "p",
            { className: "muted" },
            "They run as if you typed them, with your own accounts and settings. Pick none that changes something live.",
          ),
        h(
          "div",
          { className: "row" },
          start,
          h(
            "button",
            {
              onclick: () => {
                at.hidden = true;
                from.hidden = false;
                from.focus();
              },
            },
            "Not now",
          ),
        ),
      ),
    );
    [at.hidden, from.hidden] = [false, true];
    at.querySelector("h2").focus();
  }

  const VIEWS = { scripts: "Scripts into folders", fix: "One of what is there twice", untangle: "Tangled folders" };
  let view = "scripts";
  async function renderTidy(part) {
    if (part) view = part;
    const tabs = h(
      "nav",
      { className: "switch views", "aria-label": "Tidy code" },
      Object.entries(VIEWS).map(([id, label]) =>
        h(
          "button",
          {
            "aria-pressed": String(view === id),
            onclick: act(async () => {
              await renderTidy(id);
              main.querySelector(".views [aria-pressed=true]")?.focus();
            }),
          },
          label,
        ),
      ),
    );
    if (view !== "scripts") {
      document.title = "Tidy code · GetMyShitTogether";
      document.body.classList.remove("home");
      return main.replaceChildren(
        h("div", { className: "row workbar" }, swap(), area("tidy")),
        h("section", { className: "sheet" }, tabs, ...(await code[view]({ ask, came })).filter(Boolean)),
      );
    }
    const d = await api("tidy"),
      f = d.found && d.known.some((r) => r.path === d.found.repo) ? d.found : null;
    document.title = "Tidy code · GetMyShitTogether";
    document.body.classList.remove("home");
    const bar = (...more) => h("div", { className: "row workbar" }, swap(), area("tidy"), ...more),
      sheet = (...content) => h("section", { className: "sheet" }, tabs, ...content);
    const head = (title, about) =>
      h("div", { className: "headline" }, h("div", {}, h("h1", {}, title), h("p", { className: "muted" }, about)));
    const which =
      d.known.length > 0 &&
      h(
        "select",
        { "aria-label": "Repository" },
        d.known.map((r) =>
          h("option", { value: r.path, selected: r.path === f?.repo }, leaf(r.path.replaceAll("\\", "/"))),
        ),
      );
    const go = (label, main_) =>
      h("button", { className: main_ ? "act" : "", onclick: act(() => look(which.value)) }, label);
    if (!f) {
      return main.replaceChildren(
        bar(),
        sheet(
          head("Too many loose scripts?", `${ABOUT} You get a plan, and nothing changes.`),
          d.known.length
            ? h("div", { className: "row" }, which, go("Make a plan", true))
            : h("p", {}, "First choose your repositories, under Start."),
        ),
      );
    }
    const lines = f.edits.reduce((a, e) => a + e.lines.length, 0),
      on = new Map(f.moves.map((m) => [m.from, { on: true, to: m.to }]));
    const again = h(
      "button",
      {
        className: "act",
        hidden: true,
        onclick: act(() =>
          look(
            f.repo,
            [...on].filter(([, m]) => m.on).map(([from, m]) => ({ from, to: m.to })),
          ),
        ),
      },
      "Work out this plan",
    );
    const stale = h(
      "p",
      { className: "stale", hidden: true },
      "You changed the plan. The lines below are those of the plan before.",
    );
    const done = d.tried?.repo === f.repo && d.tried.plan === f.at,
      asked = h("div", { hidden: true }),
      attempt = h(
        "button",
        { className: done ? "" : "act", onclick: act(() => ask(f, asked, attempt)) },
        done ? "Try it again" : "Try it on a branch",
      );
    const changed = () => {
      again.hidden = ![...on.values()].some((m) => m.on);
      stale.hidden = false;
      attempt.hidden = asked.hidden = true;
    };
    const text = () =>
      [
        `Move these scripts in ${f.name}, and change every line that names them. The plan was made for commit ${f.commit.slice(0, 12)}. Run the tests before and after.`,
        "",
        ...f.moves.map((m) => `- [ ] ${m.from} → ${m.to}`),
        "",
        "Lines to change (… stands for the rest of a long line, which stays as it is):",
        ...f.edits.flatMap((e) =>
          e.lines.map(
            ([line, was, now]) => `- ${e.path}:${line}\n  - before: ${was.trim()}\n  - after:  ${now.trim()}`,
          ),
        ),
        "",
      ].join("\n");
    const held = f.held ?? f.stays.map((x) => ({ ...x, paths: [x.path] })),
      at = (x) => `${x.by}${x.line ? `, line ${n(x.line)}` : ""}`,
      most = held[0]?.by && held[0].paths.length > 4 && held[0].paths.length * 2 > f.stays.length && held[0];
    const title = f.moves.length
      ? `${many(f.moves.length, "script")} could move`
      : f.stays.length
        ? "Nothing can move safely"
        : "Nothing is crowded here";
    main.replaceChildren(
      bar(which, go("Look again")),
      sheet(
        head(
          title,
          f.moves.length
            ? `In ${f.name}, ${many(lines, "line")} in ${many(f.edits.length, "file")} would change with them. This is a plan for what was committed at ${f.commit.slice(0, 8)}, and nothing was changed.`
            : f.stays.length
              ? "Each script below is named somewhere in a way that cannot be followed for certain."
              : `No folder in ${f.name} has so many loose scripts that more folders would help.`,
        ),
        f.moves.length > 0 &&
          h(
            "div",
            { className: "row" },
            again,
            attempt,
            h(
              "button",
              {
                onclick: act(async () => {
                  await copy(text());
                  toast("Copied. Give it to whoever does the work.");
                }),
              },
              "Copy the plan",
            ),
          ),
        stale,
        asked,
        came(d.tried, f),
        ...movesOf(f, on, changed),
        f.edits.length > 0 &&
          h(
            "details",
            { className: "copyset code debt", open: true },
            h(
              "summary",
              {},
              h("b", {}, "What would change with them"),
              " ",
              h("span", { className: "num muted" }, many(lines, "line")),
            ),
            h("p", { className: "muted" }, "Only the path in the line. Documents and comments are kept right too."),
            h(
              "ul",
              { className: "places toolset" },
              f.edits.map((e) =>
                h(
                  "li",
                  {},
                  h(
                    "div",
                    { className: "path" },
                    h("b", {}, soft(e.path)),
                    ...e.lines.slice(0, 5).map(change),
                    e.lines.length > 5 &&
                      h(
                        "details",
                        {},
                        h("summary", {}, `${n(e.lines.length - 5)} more`),
                        ...e.lines.slice(5).map(change),
                      ),
                  ),
                ),
              ),
            ),
          ),
        f.moves.length > 0 &&
          f.unread?.length > 0 &&
          h(
            "p",
            { className: "muted" },
            `${many(f.unread.length, "file")} ${f.unread.length === 1 ? "was" : "were"} not read, such as ${f.unread.slice(0, 3).join(", ")}. Look yourself whether they name one of these scripts.`,
          ),
        f.stays.length > 0 &&
          h(
            "details",
            { className: "copyset code debt", open: !f.moves.length },
            h(
              "summary",
              {},
              h("b", {}, "What stays, and why"),
              " ",
              h("span", { className: "num muted" }, n(f.stays.length)),
            ),
            h(
              "p",
              { className: "muted" },
              "A script moves only when every place that names it is understood. For these, one was not.",
            ),
            most &&
              h(
                "p",
                {},
                h("b", {}, `One place holds back ${n(most.paths.length)} of them: `),
                h("span", { className: "path" }, soft(at(most))),
                ". Look at that one first. There may be more behind it.",
              ),
            h(
              "ul",
              { className: "places toolset" },
              held.map((x) =>
                h(
                  "li",
                  {},
                  h(
                    "div",
                    { className: "path" },
                    h("b", {}, x.paths.length > 1 ? many(x.paths.length, "script") : leaf(x.paths[0])),
                    h("div", {}, `${x.paths.length > 1 ? "Each" : "It"} ${x.why}`),
                    h(
                      "small",
                      { className: "muted" },
                      soft(
                        x.by
                          ? at(x)
                          : x.paths.length === 1
                            ? x.paths[0]
                            : new Set(x.paths.map(folder)).size === 1
                              ? folder(x.paths[0])
                              : "",
                      ),
                    ),
                    x.paths.length > 1 &&
                      h(
                        "details",
                        {},
                        h("summary", {}, "Which ones"),
                        h(
                          "ul",
                          { className: "plain" },
                          x.paths.map((p) => h("li", {}, soft(p))),
                        ),
                      ),
                  ),
                ),
              ),
            ),
          ),
        !f.moves.length &&
          !f.stays.length &&
          blank("Nothing to tidy", "Eight or more scripts right in one folder count as crowded."),
      ),
    );
  }
  return { renderTidy };
}
