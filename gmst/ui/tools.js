// Your tools: every script, test, hook and command in one list that answers “do we have this already?”.
// app.js gives it what the rest of the page uses too.

import { ago as since, many, n } from "./say.js";

export function toolsMode({ code, act, api, area, blank, copy, h, main, query, soft, swap, toast, watch }) {
  const PAGE = 40;
  const KINDS = { "": "Everything", tool: "Tools", test: "Tests", hook: "Hooks", command: "Commands" };
  const ONE = { tool: "Tool", test: "Test", hook: "Hook", command: "Command" };
  const VIEWS = {
    find: "Find a tool",
    before: "Before you write it",
    everyday: "For every day",
    new: "What my branch adds",
    list: "All of them",
    look: "Worth a look",
    hooks: "Hooks",
  };
  const ui = { view: "find", q: "", word: "", kind: "", repo: "", ask: 0 };
  const sheet = (...content) => h("section", { className: "sheet" }, ...content);
  const bar = (...more) => h("div", { className: "row workbar" }, swap(), area("tools"), ...more);
  const ago = (at) => (at ? `changed ${since(at)}` : "");
  const look = async () => {
    await api("devtools", {});
    await watch();
  };

  /** Who starts it, in words a person can check. */
  function users(e) {
    const u = e.used ?? {},
      said = [];
    if (e.hooks?.length) said.push(`runs by itself: ${[...new Set(e.hooks)].slice(0, 3).join(", ")}`);
    if (u.code) said.push(`${many(u.code, "other file")} ${u.code === 1 ? "uses" : "use"} it`);
    if (u.ci) said.push("CI uses it");
    if (u.away) said.push(`${many(u.away, "file")} in another repository ${u.away === 1 ? "names" : "name"} it`);
    if (!said.length && u.test) said.push("only tests name it");
    if (!said.length && (u.docs || u.told)) said.push("only documents name it");
    if (!said.length && e.alone) said.push("no other file names it");
    return said.join("; ");
  }
  function row(e, repos, note) {
    const where = `${repos[e.repo].path}/${e.path}`,
      start = e.calls?.find((c) => c.includes(" ")) ?? "";
    return h(
      "li",
      {},
      h(
        "div",
        { className: "path" },
        h("div", {}, h("b", {}, e.name), " ", h("small", { className: "muted" }, ONE[e.kind])),
        e.does &&
          h(
            "div",
            {},
            e.by && h("small", { className: "muted" }, e.by === "made" ? "From its commits: " : "From a document: "),
            e.does,
          ),
        h("small", { className: "muted" }, `${repos[e.repo].name}: `, soft(e.path)),
        h("small", { className: "muted" }, [ago(e.last), users(e)].filter(Boolean).join(", ")),
        note && h("small", {}, note),
        start && h("small", {}, "Start it with ", h("code", {}, start)),
      ),
      h(
        "button",
        {
          "aria-label": `Copy the path: ${e.path}`,
          onclick: act(async () => {
            await copy(where);
            toast("Copied.");
          }),
        },
        "Copy the path",
      ),
    );
  }
  function long(items, make) {
    const list = h("ul", { className: "places toolset" }, items.slice(0, PAGE).map(make));
    const more = h(
      "button",
      {
        onclick: () => {
          list.append(...items.slice(list.childElementCount, list.childElementCount + PAGE).map(make));
          more.hidden = list.childElementCount >= items.length;
        },
      },
      "Show more",
    );
    more.hidden = items.length <= PAGE;
    return [list, more];
  }

  function find(d) {
    const out = h("div", { className: "copies" }),
      said = h("p", { className: "muted", role: "status" });
    const go = async () => {
      const q = ui.q.trim(),
        mine = ++ui.ask;
      if (!q) {
        out.replaceChildren();
        said.textContent = "Say what it should do, in your own words.";
        return;
      }
      if (!out.childElementCount) said.textContent = "Looking…";
      const got = await api(`ask?${query({ q, kind: ui.kind })}`);
      if (mine !== ui.ask) return;
      const best = got.meant ? got.items : got.items.filter((x) => x.fits >= Math.max(0.12, got.items[0].fits * 0.45));
      said.textContent =
        got.far && best.length
          ? "Probably not. These come closest."
          : !best.length
            ? "Nothing here says it does that. Try other words before you write a new one."
            : best.some((x, i) => i < 3 && x.fits >= 0.5)
              ? "Probably yes. The best answer is first."
              : "Perhaps. Look at these before you write a new one.";
      out.replaceChildren(...(best.length ? long(best, (e) => row(e, got.repos)) : []));
    };
    let timer;
    const field = h("input", {
      type: "search",
      id: "ask",
      placeholder: "For example: remove old test accounts",
      value: ui.q,
      oninput: (e) => {
        ui.q = e.target.value;
        clearTimeout(timer);
        timer = setTimeout(act(go), 250);
      },
      onkeydown: (e) => {
        if (e.key === "Enter") {
          clearTimeout(timer);
          act(go)();
        }
      },
    });
    act(go)();
    return [
      h(
        "div",
        { className: "headline" },
        h(
          "div",
          {},
          h("h1", {}, "Do we have this already?"),
          h(
            "p",
            { className: "muted" },
            `Ask before you write a new one. It knows ${n(d.total)} tools, tests, hooks and commands.`,
          ),
        ),
      ),
      h(
        "div",
        { className: "asks" },
        h("label", { htmlFor: "ask" }, "What should it do?"),
        field,
        kinds(() => act(go)(), "All but tests"),
      ),
      said,
      out,
    ];
  }
  const kinds = (done, all = KINDS[""]) =>
    h(
      "select",
      {
        "aria-label": "Which kind",
        onchange: (e) => {
          ui.kind = e.target.value;
          done();
        },
      },
      Object.entries(KINDS).map(([v, label]) => h("option", { value: v, selected: v === ui.kind }, v ? label : all)),
    );

  function list(d) {
    const out = h("div", { className: "copies" });
    const show = async () => {
      const got = await api(`toollist?${query({ kind: ui.kind, repo: ui.repo, q: ui.word })}`);
      out.replaceChildren(
        ...got.groups.map((g) =>
          h(
            "details",
            { className: "copyset code", open: got.groups.length === 1 || got.total <= PAGE },
            h("summary", {}, h("b", {}, g.title), " ", h("span", { className: "num muted" }, n(g.n))),
            ...long(g.items, (e) => row(e, got.repos)),
          ),
        ),
      );
      if (!got.total) out.replaceChildren(blank("Nothing like that", "Try another word, or another kind."));
    };
    let timer;
    act(show)();
    return [
      h(
        "div",
        { className: "headline" },
        h(
          "div",
          {},
          h("h1", {}, "All of them, by what they do"),
          h(
            "p",
            { className: "muted" },
            "Grouped by the work they say they do.",
            d.left > 0 && ` ${many(d.left, "file")} that a program made ${d.left === 1 ? "is" : "are"} left out.`,
            d.skipped.length > 0 &&
              ` Could not be read, perhaps because nothing was committed yet: ${d.skipped.map((r) => r.name).join(", ")}.`,
          ),
        ),
      ),
      h(
        "div",
        { className: "row" },
        h("input", {
          type: "search",
          placeholder: "Find a name or a word",
          "aria-label": "Find a name or a word",
          value: ui.word,
          oninput: (e) => {
            ui.word = e.target.value;
            clearTimeout(timer);
            timer = setTimeout(act(show), 250);
          },
        }),
        kinds(act(show)),
        d.repos.length > 1 &&
          h(
            "select",
            {
              "aria-label": "Which repository",
              onchange: act(async (e) => {
                ui.repo = e.target.value;
                await show();
              }),
            },
            h("option", { value: "" }, "All repositories"),
            d.repos.map((r, i) => h("option", { value: String(i), selected: ui.repo === String(i) }, r.name)),
          ),
      ),
      out,
    ];
  }

  function worth(d) {
    const part = (title, about, items, make) =>
      items.length > 0 &&
      h(
        "section",
        { className: "copyset code" },
        h(
          "header",
          {},
          h(
            "div",
            {},
            h("h2", {}, title, " ", h("span", { className: "num muted" }, n(items.length))),
            h("p", { className: "muted" }, about),
          ),
        ),
        ...long(items, make),
      );
    const w = d.worth,
      note = (x) =>
        h(
          "li",
          {},
          h(
            "div",
            { className: "path" },
            h("b", {}, x.name),
            h("div", {}, x.text),
            h("small", { className: "muted" }, `${d.repos[x.repo].name}: `, soft(x.path)),
          ),
        );
    const parts = [
      part(
        "Starts something that is not there",
        "Unless something else makes that file first, these fail when somebody runs them.",
        w.gone,
        note,
      ),
      part("Two commands with one name", "Which one runs depends on how you start it.", w.two, note),
      part(
        "Same name, other content",
        "Copies that went their own way. A fix in one does not reach the other.",
        w.drift,
        (g) =>
          h(
            "li",
            {},
            h(
              "div",
              { className: "path" },
              h("b", {}, g.name),
              g.items.map((e) =>
                h(
                  "small",
                  {},
                  `${d.repos[e.repo].name}: `,
                  soft(e.path),
                  h("span", { className: "muted" }, ` ${[ago(e.last), users(e)].filter(Boolean).join(", ")}`),
                ),
              ),
            ),
          ),
      ),
      part(
        "Seem to do the same job",
        "They say nearly the same about themselves. Perhaps one of them is enough.",
        w.twins,
        (g) =>
          h(
            "li",
            {},
            h(
              "div",
              { className: "path" },
              g.items.map((e, i) =>
                h(
                  "div",
                  {},
                  h("b", {}, e.name),
                  i === g.keep && h("small", {}, " used more, or newer"),
                  h("div", {}, e.does),
                  h(
                    "small",
                    { className: "muted" },
                    `${d.repos[e.repo].name}: `,
                    soft(e.path),
                    ` ${[ago(e.last), users(e)].filter(Boolean).join(", ")}`,
                  ),
                ),
              ),
            ),
          ),
      ),
      part(
        "Nothing starts these",
        "No other file in these repositories names them. Somebody may still start them by hand, or from elsewhere.",
        w.alone,
        (e) => row(e, d.repos),
      ),
    ].filter(Boolean);
    return [
      h(
        "div",
        { className: "headline" },
        h(
          "div",
          {},
          h("h1", {}, "Worth a look"),
          h("p", { className: "muted" }, "It points these out. What to do with them is up to you."),
        ),
      ),
      ...(parts.length
        ? parts
        : [blank("Nothing to point out", "No broken commands, no twins, and everything is used.")]),
    ];
  }

  function events(d) {
    return [
      h(
        "div",
        { className: "headline" },
        h(
          "div",
          {},
          h("h1", {}, "What runs by itself, and when"),
          h(
            "p",
            { className: "muted" },
            "Hooks by the moment they run at, in the order they are written. Many programs start those of one moment together.",
          ),
        ),
      ),
      ...(d.hooks.length
        ? d.hooks.map((g) =>
            h(
              "section",
              { className: "copyset code" },
              h(
                "header",
                {},
                h(
                  "div",
                  {},
                  h("h2", {}, g.event, " ", h("span", { className: "num muted" }, n(g.hooks.length))),
                  h("p", { className: "muted" }, `${d.repos[g.repo].name}: `, soft(g.file)),
                ),
              ),
              h(
                "ol",
                { className: "places toolset" },
                g.hooks.map((x) =>
                  h(
                    "li",
                    {},
                    h(
                      "div",
                      { className: "path" },
                      h("b", {}, x.name),
                      x.does && h("div", {}, x.does),
                      h("small", { className: "muted" }, x.only ? `Only for ${x.only}` : "Always"),
                      x.like && h("small", {}, `Says nearly the same as ${x.like}, and runs for the same things.`),
                    ),
                  ),
                ),
              ),
            ),
          )
        : [
            blank(
              "No hooks",
              "None of these repositories has a hook that gmst knows: Claude Code, Codex, Cursor, pre-commit, Lefthook, Husky or plain git.",
            ),
          ]),
    ];
  }

  async function renderTools(part) {
    if (part) ui.view = part;
    const d = await api("devtools"),
      tabs = h(
        "nav",
        { className: "switch views", "aria-label": "Your tools" },
        Object.entries(VIEWS).map(([id, label]) =>
          h(
            "button",
            {
              "aria-pressed": String(ui.view === id),
              onclick: act(async () => {
                await renderTools(id);
                main.querySelector(".views [aria-pressed=true]")?.focus();
              }),
            },
            label,
          ),
        ),
      );
    if (Number(ui.repo) >= d.repos.length) ui.repo = "";
    document.title = "Your tools · GetMyShitTogether";
    document.body.classList.remove("home");
    if (code[ui.view] && d.known.length)
      return main.replaceChildren(bar(), sheet(tabs, ...(await code[ui.view]()).filter(Boolean)));
    if (!d.repos.length) {
      return main.replaceChildren(
        bar(),
        sheet(
          d.known.length > 0 && tabs,
          h(
            "div",
            { className: "headline" },
            h(
              "div",
              {},
              h("h1", {}, "Do we have this already?"),
              h(
                "p",
                { className: "muted" },
                "One list of all your scripts, tests, hooks and commands: what each one does, what starts it, and when it last changed. Ask it before you write a new one.",
              ),
            ),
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
    main.replaceChildren(
      bar(h("button", { onclick: act(look) }, "Look again")),
      sheet(tabs, ...{ find, list, look: worth, hooks: events }[ui.view](d).filter(Boolean)),
    );
  }
  return { renderTools };
}
