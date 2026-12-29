// One repository at a time: the commands for every day, is it here already, what a branch adds again, one of what is there twice, and folders that are tangled.
// These are parts of “Your tools” and “Tidy code”. Each gives back what goes on the sheet. app.js gives it what the rest of the page uses too.

import { many, n } from "./say.js";

export function codeMode({ act, api, copy, h, query, soft, toast, watch }) {
  const leaf = (p) => p.replaceAll("\\", "/").split("/").pop();
  const day = (at) => new Date(at * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
  const head = (title, about) =>
    h("div", { className: "headline" }, h("div", {}, h("h1", {}, title), h("p", { className: "muted" }, about)));
  const taken = (what, text, said = "Copied.") =>
    h(
      "button",
      {
        onclick: act(async () => {
          await copy(text);
          toast(said);
        }),
      },
      what,
    );
  const part = (title, count, about, items, open = false) =>
    h(
      "details",
      { className: "copyset code debt", open },
      h(
        "summary",
        {},
        h("b", {}, title),
        " ",
        h("span", { className: "num muted" }, typeof count === "number" ? n(count) : count),
      ),
      about && h("p", { className: "muted" }, about),
      h("ul", { className: "places toolset" }, items),
    );
  const spot = (path, line) => h("small", { className: "muted" }, soft(path), line > 0 && `, line ${n(line)}`);
  let chosen = "",
    asking = "";

  /** Which repository, and the button that starts the work. */
  function pick(d, label, go, main, ...more) {
    if (!d.known.length) return h("p", {}, "First choose your repositories, under Start.");
    const repo = d.known.find((r) => r.path === chosen) ?? d.known.find((r) => r.path === d.found?.repo) ?? d.known[0];
    chosen = repo.path;
    const name = () =>
      label === "Look again" && d.found && chosen !== d.found.repo ? `Look at ${leaf(chosen)}` : label;
    const start = h(
      "button",
      {
        className: main ? "act" : "",
        onclick: act(async () => {
          await go(chosen);
          await watch();
        }),
      },
      name(),
    );
    return h(
      "div",
      { className: "row" },
      d.known.length > 1 &&
        h(
          "select",
          {
            "aria-label": "Repository",
            onchange: (e) => {
              chosen = e.target.value;
              start.textContent = name();
            },
          },
          d.known.map((r) => h("option", { value: r.path, selected: r === repo }, leaf(r.path))),
        ),
      ...more,
      start,
    );
  }

  // ---- the commands for every day ----

  const command = (e) =>
    h(
      "li",
      {},
      h(
        "div",
        { className: "path" },
        h("div", {}, h("code", {}, e.call)),
        e.does
          ? h("div", {}, e.does)
          : e.runs && h("small", { className: "muted" }, "Runs: ", h("code", {}, e.runs.slice(0, 160))),
        e.warns && h("div", { className: "careful" }, h("b", {}, "Careful: "), `it ${e.warns}.`),
        e.once && h("small", { className: "muted" }, `Perhaps for one job that is done. ${e.once}`),
      ),
      h(
        "button",
        {
          "aria-label": `Copy: ${e.call}`,
          onclick: act(async () => {
            await copy(e.call);
            toast("Copied.");
          }),
        },
        "Copy",
      ),
    );
  async function everyday() {
    const d = await api("everyday"),
      f = d.found,
      look = (repo) => api("everyday", { repo });
    if (!f)
      return [
        head(
          "Which commands do people need every day?",
          "A repository can have hundreds of commands. This picks about twenty, by what the documents, the checks and other commands use, and says which ones to be careful with.",
        ),
        pick(d, "Find them", look, true),
      ];
    const jobs = [...new Set(f.items.map((e) => e.job))],
      out = h("div", { className: "copies" });
    const groups = () =>
      jobs.map((job) =>
        h(
          "section",
          { className: "copyset code" },
          h("header", {}, h("h2", {}, job)),
          h("ul", { className: "places toolset" }, f.items.filter((e) => e.job === job).map(command)),
        ),
      );
    let timer,
      turn = 0;
    const seek = h("input", {
      type: "search",
      id: "every",
      placeholder: "For example: seed the database",
      oninput: () => {
        clearTimeout(timer);
        timer = setTimeout(
          act(async () => {
            const mine = ++turn,
              q = seek.value.trim(),
              got = q ? (await api(`everyday?${query({ q })}`)).found.items : null;
            if (mine === turn)
              out.replaceChildren(
                ...(got
                  ? [
                      got.length
                        ? h("ul", { className: "places toolset" }, got.map(command))
                        : h("p", {}, "No command here speaks of that."),
                    ]
                  : groups()),
              );
          }),
          250,
        );
      },
    });
    out.replaceChildren(...groups());
    const NAMES = {
      md: "Copy as a page",
      "package.json": "Copy what to add to package.json",
      make: "Copy what to add to the Makefile",
      just: "Copy what to add to the justfile",
    };
    return [
      head(
        "The commands for every day",
        `${n(f.items.length)} of the ${n(f.total)} in ${f.name}, by what people use. Seen ${day(f.at)}.`,
      ),
      pick(d, "Look again", look),
      h(
        "div",
        { className: "row" },
        taken(NAMES.md, f.files.md, "Copied. Save it as COMMANDS.md, for people and agents."),
        f.bare > 0 &&
          f.fits !== "md" &&
          taken(NAMES[f.fits], f.files[f.fits], `Copied. It gives ${many(f.bare, "script")} a command.`),
      ),
      h("div", { className: "asks" }, h("label", { htmlFor: "every" }, "Looking for another one?"), seek),
      out,
      h(
        "p",
        { className: "muted" },
        "A warning says what was found in a command and in what it starts. No warning is no promise.",
      ),
    ];
  }

  // ---- is it here already? ----

  const ANSWERS = {
    use: ["Use this one", "It seems to be here already."],
    extend: [
      "Look at these first",
      "They come close. If one does a part of it, add to that one before you write another.",
    ],
    merge: [
      "Merge first",
      "It seems to be here more than once. Keep one, add to it what you need, and let the others go.",
    ],
    new: ["Build it", "Nothing here clearly does this."],
  };
  const IDLE = { nobody: "Nobody uses it now, so check that it still works", tests: "Only tests use it now" };
  const thing = (e, note) =>
    h(
      "li",
      {},
      h(
        "div",
        { className: "path" },
        h("div", {}, h("b", {}, e.name)),
        e.does && h("div", {}, e.does),
        spot(e.path, e.line),
        h(
          "small",
          { className: "muted" },
          [
            e.n ? `${many(e.n, "file")} ${e.n === 1 ? "uses" : "use"} it` : "",
            IDLE[e.idle],
            !e.open && "other files cannot reach it yet",
          ]
            .filter(Boolean)
            .join(", "),
        ),
        e.calls?.[0] && h("small", {}, "Start it with ", h("code", {}, e.calls[0])),
        note && h("small", {}, note),
      ),
      h(
        "button",
        {
          "aria-label": `Copy where: ${e.name}`,
          onclick: act(async () => {
            await copy(`${e.path}${e.line ? `:${e.line}` : ""}`);
            toast("Copied.");
          }),
        },
        "Copy where",
      ),
    );
  async function before() {
    const d = await api("before"),
      f = d.found,
      field = h("input", {
        type: "search",
        id: "about",
        placeholder: "For example: retry a call with longer waits / backoff",
        value: asking || f?.question || "",
        oninput: () => {
          asking = field.value;
        },
        onkeydown: (e) => {
          if (e.key === "Enter") go.querySelector("button")?.click();
        },
      });
    const go = pick(d, "Is it here already?", (repo) => api("before", { repo, q: field.value }), true);
    const top = [
      head(
        "Before you write it",
        "Say what you are about to write. It looks through the functions, classes, scripts and commands of one repository and gives one answer. Say it in two or three ways, with a / between them, and it finds more.",
      ),
      h("div", { className: "asks" }, h("label", { htmlFor: "about" }, "What should it do?"), field),
      go,
    ];
    if (!f) return top;
    const [title, text] = ANSWERS[f.answer],
      first = new Set([f.keep, ...f.others].filter(Boolean).map((e) => `${e.path}:${e.line}`)),
      near = f.near
        .slice(0, 9)
        .filter((e) => !first.has(`${e.path}:${e.line}`))
        .slice(0, f.answer === "new" ? 6 : 3),
      blind = Object.entries(f.unread);
    return [
      ...top,
      h(
        "section",
        { className: "copyset code tried", role: "status" },
        h("h2", {}, title),
        h(
          "p",
          {},
          text,
          " ",
          h("span", { className: "muted" }, `You asked: “${f.question}”, in ${leaf(f.repo)}, ${day(f.at)}.`),
        ),
        f.keep &&
          h(
            "ul",
            { className: "places toolset" },
            thing(f.keep, f.lacks.length > 0 && `Not in its name or description: ${f.lacks.join(", ")}`),
            f.others.map((e) =>
              thing(
                e,
                `The same again.${e.more?.length ? ` It uses, and the first one does not: ${e.more.join(", ")}` : ""}`,
              ),
            ),
          ),
        f.answer === "new" &&
          f.where?.folder &&
          h("p", {}, "Things like it live in ", h("b", { className: "path" }, soft(f.where.folder)), "."),
      ),
      near.length > 0 &&
        part(
          f.answer === "new" ? "These come closest" : "Also close",
          near.length,
          "",
          near.map((e) => thing(e)),
          true,
        ),
      blind.length > 0 &&
        h(
          "p",
          { className: "muted" },
          `Functions were not read in ${blind.map(([k, x]) => `${k} (${n(x)})`).join(", ")}. Search those by hand.`,
        ),
    ];
  }

  // ---- what a branch adds again ----

  async function added() {
    const d = await api("new"),
      f = d.found,
      look = (repo) => api("new", { repo });
    const about =
      "It compares what is checked out with the main line that you share, and finds the functions that are new and are in the repository already, also under another name.";
    if (!f) return [head("Does your branch add something twice?", about), pick(d, "Look at my branch", look, true)];
    const row = (x) =>
      h(
        "li",
        {},
        h(
          "div",
          { className: "path" },
          h("div", {}, h("b", {}, x.name), h("small", { className: "muted" }, ` ${many(x.lines, "line")}`)),
          spot(x.path, x.line),
          x.keep != null
            ? h("small", {}, `May stay: ${x.keep}`)
            : x.also
                .slice(0, 5)
                .map((y) =>
                  h(
                    "small",
                    {},
                    "Here already: ",
                    soft(y.path),
                    `, line ${n(y.line)}`,
                    y.name !== x.name && `, as ${y.name}`,
                  ),
                ),
        ),
      );
    return [
      head(
        f.found.length
          ? `${many(f.found.length, "new function")} ${f.found.length === 1 ? "is" : "are"} here already`
          : "Nothing is there twice",
        `${many(f.looked, "new function")} in ${many(f.changed, "changed file")} of ${leaf(f.repo)}, compared with ${f.against.replace(/^refs\/(heads|remotes)\//, "")}. Seen ${day(f.at)}. Only what was committed counts.`,
      ),
      pick(d, "Look again", look),
      f.found.length > 0 &&
        h(
          "section",
          { className: "copyset code" },
          h(
            "p",
            {},
            "Use the one that is there. If one is meant to be there twice, say why in .gmst.toml, and nobody asks again.",
          ),
          h("ul", { className: "places toolset" }, f.found.map(row)),
        ),
      f.kept.length > 0 && part("With a reason to stay", f.kept.length, "", f.kept.map(row)),
      f.unread.length > 0 && h("p", { className: "muted" }, `Not read: ${f.unread.slice(0, 10).join(", ")}.`),
    ];
  }

  // ---- one of what is there twice ----

  async function fix({ ask, came }) {
    const d = await api("fix"),
      f = d.found,
      product = h("input", { type: "checkbox", checked: Boolean(f?.product) }),
      look = (repo) => api("fix", { repo, product: product.checked });
    const wide = h("label", { className: "tick" }, product, h("span", {}, "In the code of the product too"));
    if (!f)
      return [
        head(
          "One of what is there twice",
          "It finds functions that were written again, word for word, in JavaScript, TypeScript and Python, and works out one place for each. You get a plan, and nothing changes.",
        ),
        pick(d, "Make a plan", look, true, wide),
      ];
    const saves = f.fixes.reduce((a, x) => a + x.saves, 0),
      done = d.tried?.repo === f.repo && d.tried.plan === f.at,
      asked = h("div", { hidden: true }),
      attempt = h(
        "button",
        { className: done ? "" : "act", onclick: act(() => ask(f, asked, attempt, "fix")) },
        done ? "Try it again" : "Try it on a branch",
      );
    const places = (at) =>
      h(
        "details",
        {},
        h("summary", {}, `In ${many(at.length, "file")}`),
        h(
          "ul",
          { className: "plain" },
          at.map(([p, line]) => h("li", {}, soft(p), `, line ${n(line)}`)),
        ),
      );
    const todo = () =>
      `These functions in ${f.name} are there more than once. Each takes a choice, so read them first. Seen at commit ${f.commit.slice(0, 12)}.\n${f.edges.map((x) => `- [ ] ${x.name} (${x.lines} lines): it ${x.why}. ${x.at.map(([p, line]) => `${p}:${line}`).join(", ")}`).join("\n")}\n`;
    return [
      head(
        f.fixes.length === 1
          ? `${f.fixes[0].name} is there ${n(f.fixes[0].at.length)} times`
          : f.fixes.length
            ? `${n(f.fixes.length)} functions, each there more than once`
            : "Nothing that is certain",
        f.fixes.length
          ? `One of each would be ${many(saves, "line")} fewer in ${f.name}${f.more ? `, and ${n(f.more)} more after these` : ""}. This is a plan for what was committed at ${f.commit.slice(0, 8)}, and nothing was changed.`
          : `In ${f.name}, no function can be made one without a choice.`,
      ),
      pick(d, "Look again", look, false, wide),
      f.fixes.length > 0 && h("div", { className: "row" }, attempt),
      asked,
      came(d.tried, f),
      f.fixes.length > 0 &&
        h(
          "section",
          { className: "copyset code" },
          h(
            "ul",
            { className: "places toolset" },
            f.fixes.map((x) =>
              h(
                "li",
                {},
                h(
                  "div",
                  { className: "path" },
                  h(
                    "div",
                    {},
                    h("b", {}, x.name),
                    h("small", { className: "muted" }, ` ${many(x.lines, "line")}, ${n(x.saves)} fewer`),
                  ),
                  h("div", {}, `Goes to ${soft(x.keep)}${x.new ? ", a new file" : ""}`),
                  places(x.at),
                ),
              ),
            ),
          ),
        ),
      f.edges.length > 0 &&
        part(
          "These take a choice",
          f.edges.length,
          "They are there more than once too, but it cannot know for certain what you want. For you or your agent.",
          [
            h("li", {}, taken("Copy as a to-do list", todo(), "Copied as a to-do list.")),
            ...f.edges
              .slice(0, 60)
              .map((x) =>
                h(
                  "li",
                  {},
                  h(
                    "div",
                    { className: "path" },
                    h("div", {}, h("b", {}, x.name), h("small", { className: "muted" }, ` ${many(x.lines, "line")}`)),
                    h("div", {}, `It ${x.why}`),
                    places(x.at),
                  ),
                ),
              ),
            f.edges.length > 60 &&
              h(
                "li",
                {},
                h("small", { className: "muted" }, `and ${n(f.edges.length - 60)} more. The to-do list has them all.`),
              ),
          ],
          !f.fixes.length,
        ),
    ];
  }

  // ---- folders that need each other ----

  async function untangle() {
    const d = await api("untangle"),
      f = d.found,
      look = (repo) => api("untangle", { repo });
    if (!f)
      return [
        head(
          "Which folders are tangled?",
          "When two folders need each other, nobody can read, test or move one of them alone. It finds these circles in JavaScript, TypeScript, Python and Dart, and which moves of one file help most. You get a plan, and nothing changes.",
        ),
        pick(d, "Find them", look, true),
      ];
    const text = () =>
      [
        `Folders in ${f.name} that need each other. Seen at commit ${f.commit.slice(0, 12)}: ${f.wrong} of ${f.imports} imports go the wrong way.`,
        ...f.moves.map(
          (x) =>
            `- [ ] Move ${x.path} to ${x.to}/ and change who imports it. That ends ${x.ends}, and ${x.left} are left.${x.by_hand ? ` By hand, as it ${x.by_hand}.` : ""}`,
        ),
        "",
      ].join("\n");
    const title = f.circles.length
      ? `${many(f.circles.length, "circle")} of folders`
      : f.skipped?.length
        ? "No circles where it looked"
        : "No folders are tangled";
    return [
      head(
        title,
        f.circles.length
          ? `In ${f.name}, ${n(f.wrong)} of ${many(f.imports, "import")} go the wrong way${f.moves.length ? `. The moves below bring that to ${n(f.left)}` : ""}. Seen ${day(f.at)}, and nothing was changed.`
          : `${many(f.files, "file")} and ${many(f.imports, "import")} in ${f.name}.`,
      ),
      pick(d, "Look again", look),
      f.skipped?.length > 0 &&
        h(
          "p",
          { className: "stale" },
          `Not looked at, as there are too many folders in it: ${f.skipped.map((x) => x.in || "the top folder").join(", ")}.`,
        ),
      f.moves.length > 0 &&
        h(
          "section",
          { className: "copyset code" },
          h(
            "header",
            {},
            h(
              "div",
              {},
              h("h2", {}, "Moves that help most"),
              h(
                "p",
                { className: "muted" },
                "One after the other. Whether a file belongs there is for you or your agent to say.",
              ),
            ),
            taken("Copy as a to-do list", text(), "Copied as a to-do list."),
          ),
          h(
            "ol",
            { className: "places toolset" },
            f.moves.map((x) =>
              h(
                "li",
                {},
                h(
                  "div",
                  { className: "path" },
                  h("div", {}, h("b", {}, leaf(x.path)), " to ", h("b", {}, soft(`${x.to}/`))),
                  spot(x.path),
                  h(
                    "small",
                    {},
                    `Ends ${n(x.ends)}, and ${n(x.left)} are left. ${many(x.used_by, "file")} ${x.used_by === 1 ? "uses" : "use"} it, and it needs ${n(x.needs)}.`,
                  ),
                  x.part.length > 0 &&
                    h("small", {}, `Perhaps only a part of it has to go: ${x.part.slice(0, 6).join(", ")}`),
                  x.by_hand && h("small", { className: "muted" }, `To do by hand, as it ${x.by_hand}`),
                ),
              ),
            ),
          ),
        ),
      ...f.circles.map((c) =>
        part(
          `${c.in || "The top folder"}: ${c.folders.slice(0, 6).join(", ")}${c.folders.length > 6 ? " …" : ""}`,
          many(c.wrong, "import"),
          `${n(c.wrong)} of ${many(c.imports, "import")} between these go the wrong way.`,
          c.ends.map((e) =>
            h(
              "li",
              {},
              h(
                "div",
                { className: "path" },
                h("div", {}, h("b", {}, e.from), " should not need ", h("b", {}, e.to), `: ${many(e.n, "import")}`),
                e.imports.map((x) =>
                  h(
                    "small",
                    { className: "muted" },
                    soft(x.path),
                    " takes ",
                    x.names.slice(0, 3).join(", ") || "something",
                    " from ",
                    soft(x.takes),
                  ),
                ),
              ),
            ),
          ),
          f.circles.length === 1,
        ),
      ),
    ];
  }
  return { everyday, before, new: added, fix, untangle };
}
