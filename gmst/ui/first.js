// Where to begin: a first glance at this computer, and what to do first about the code of a person.

import { ago, many, n } from "./say.js";

export function firstMode({
  act,
  api,
  area,
  browse,
  forAgent,
  h,
  main,
  openPlace,
  soft,
  swap,
  toast,
  toHealth,
  toWork,
  watch,
}) {
  const nameOf = (path) => path.split(/[\\/]/).pop();
  const everything = async () => {
    await api("everything", {});
    await watch();
  };

  /** What there is to say about this computer, without a scan. It comes a moment after the page. */
  function glance() {
    const box = h(
      "div",
      { className: "glance", role: "status" },
      [0, 1, 2].map(() => h("div", { className: "find wait", "aria-hidden": "true" })),
      h("span", { className: "unseen" }, "Having a first look"),
    );
    const to = { code: () => toWork("first"), pc: toHealth, place: (go) => openPlace(go.path, true) };
    const button = (x, className) =>
      h(
        "button",
        { className, "aria-label": `${x.button}: ${x.number} ${x.title}`, onclick: act(() => to[x.go.to](x.go)) },
        x.button,
      );
    api("glance").then(
      ({ found }) => {
        if (!found.length)
          return box.replaceChildren(
            h(
              "p",
              { className: "calm" },
              h("b", {}, "Nothing stands out."),
              " Your drives have room, and nothing lies around. Open a drawer to look further.",
            ),
          );
        box.replaceChildren(
          ...found
            .slice(0, 3)
            .map((x, i) =>
              h(
                "article",
                { className: `find${i ? "" : " most"}`, style: { "--wait": `${i * 90}ms` } },
                h("b", { className: "huge num" }, x.number),
                h("h2", {}, x.title),
                h("p", {}, x.says),
                button(x, i ? "" : "pick"),
              ),
            ),
        );
        if (found.length > 3)
          box.append(
            h(
              "ul",
              { className: "also" },
              found
                .slice(3)
                .map((x) =>
                  h(
                    "li",
                    {},
                    h("span", {}, x.number !== "?" && h("b", { className: "num" }, x.number), ` ${x.title}`),
                    button(x, "quiet"),
                  ),
                ),
            ),
          );
      },
      () => box.remove(),
    );
    return box;
  }

  /** Which repositories? The ones that were found on this computer are there to tick, the last used first. */
  function setup(d, back) {
    const known = () => new Set(d.repos.map((r) => r.path.toLowerCase())),
      wrong = h("div", { className: "wrong plain-wrong", role: "alert" });
    const change = async (body) => {
      Object.assign(d, await api("repos", body));
    };
    const box = h("div", { className: "setup" }),
      nearby = h("section", { className: "nearby", hidden: true }),
      ticked = new Set();
    let found = [];
    const go = h("button", {
      className: "act",
      onclick: act(async () => {
        for (const path of ticked) await change({ add: path, only: true });
        ticked.clear();
        await everything();
      }),
    });
    const count = () => {
      const x = d.repos.filter((r) => r.on && r.there).length + ticked.size;
      go.disabled = !x;
      go.textContent = x > 1 ? `Look through these ${n(x)}` : x ? "Look through it" : "Tick one first";
    };
    const line = (r) =>
      h(
        "li",
        {},
        h(
          "label",
          { className: "tick" },
          h("input", {
            type: "checkbox",
            checked: ticked.has(r.path),
            onchange: (e) => {
              ticked[e.target.checked ? "add" : "delete"](r.path);
              count();
            },
          }),
          h(
            "span",
            { className: "path" },
            h("b", {}, r.name),
            h("br"),
            h("small", { className: "muted" }, soft(r.path), r.last > 0 && `, used ${ago(r.last)}`),
          ),
        ),
      );
    const draw = () => {
      const have = known(),
        some = found.filter((r) => !have.has(r.path.toLowerCase()));
      nearby.hidden = !some.length;
      nearby.replaceChildren(
        h("h2", {}, d.repos.length ? "Also on this computer" : "Found on this computer"),
        h("ul", { className: "repos" }, some.slice(0, 6).map(line)),
      );
      if (some.length > 6)
        nearby.append(
          h(
            "details",
            {},
            h("summary", {}, `Show ${n(some.length - 6)} more`),
            h("ul", { className: "repos" }, some.slice(6, 80).map(line)),
          ),
        );
      box.replaceChildren(
        h(
          "ul",
          { className: "repos", hidden: !d.repos.length },
          d.repos.map((r) =>
            h(
              "li",
              {},
              h(
                "label",
                { className: "tick" },
                h("input", {
                  type: "checkbox",
                  checked: r.on,
                  disabled: !r.there,
                  onchange: act(async (e) => {
                    await change({ change: [{ path: r.path, on: e.target.checked }] });
                    count();
                  }),
                }),
                h(
                  "span",
                  { className: "path" },
                  h("b", {}, nameOf(r.path)),
                  h("br"),
                  h("small", { className: "muted" }, r.there ? soft(r.path) : "Not there any more"),
                ),
              ),
              r.versions.length > 1
                ? h(
                    "select",
                    {
                      "aria-label": `Which version of ${nameOf(r.path)}`,
                      onchange: act((e) => change({ change: [{ path: r.path, version: e.target.value }] })),
                    },
                    r.versions.map((v) =>
                      h(
                        "option",
                        { value: v, selected: v === r.version },
                        v === "HEAD" ? "What is checked out here" : `What everyone has (${v})`,
                      ),
                    ),
                  )
                : h("span"),
              h(
                "button",
                {
                  className: "quiet",
                  "aria-label": `Remove the repository ${r.path} from this page`,
                  onclick: act(async () => {
                    await change({ forget: [r.path] });
                    draw();
                  }),
                },
                "Remove",
              ),
            ),
          ),
        ),
        nearby,
        h(
          "div",
          { className: "row" },
          h(
            "button",
            {
              onclick: act(() =>
                browse(
                  "",
                  act(async (path) => {
                    wrong.replaceChildren();
                    try {
                      await change({ add: path });
                      d.repos.forEach((r) => ticked.delete(r.path));
                      draw();
                    } catch (err) {
                      wrong.replaceChildren(err.message);
                    } // said here, and it stays
                  }),
                  "Choose a repository, or a folder with some in it",
                  "Add this one",
                ),
              ),
            },
            "Add another folder…",
          ),
          wrong,
        ),
        h(
          "label",
          { className: "tick" },
          h("input", {
            type: "checkbox",
            checked: d.products,
            onchange: act((e) => change({ products: e.target.checked })),
          }),
          h(
            "span",
            {},
            "Compare the code of the product too, such as its screens and services, and not only scripts, tools and tests. It takes longer.",
          ),
        ),
        h("div", { className: "row" }, go, back && h("button", { onclick: act(back) }, "Back")),
        h(
          "p",
          { className: "muted" },
          "It reads what was committed, and changes nothing. Nothing leaves this computer.",
        ),
      );
      count();
    };
    draw();
    api("near").then(
      ({ repos }) => {
        found = repos;
        if (!d.repos.length)
          for (const r of repos.slice(0, 3)) if (Date.now() / 1000 - r.last < 30 * 86400) ticked.add(r.path);
        if (box.isConnected || !box.parentNode) draw();
      },
      () => {},
    );
    return box;
  }

  /** The start of work mode: what to do first, and the way to it. */
  async function renderFirst(choose = false) {
    const [d, w] = await Promise.all([api("first"), api("repos")]);
    document.title = "Work · GetMyShitTogether";
    document.body.classList.remove("home");
    const page = (bar, ...content) =>
      main.replaceChildren(
        h("div", { className: "row workbar" }, swap(), bar),
        h("section", { className: "sheet" }, ...content),
      );
    if (!w.git)
      return page(
        null,
        h(
          "div",
          { className: "blank" },
          h("h2", {}, "This needs git"),
          h(
            "p",
            { className: "muted" },
            "Work mode reads repositories through git, and it was not found on this computer.",
          ),
        ),
      );
    if (choose || !d.at) {
      return page(
        d.at > 0 && area("first"),
        h(
          "div",
          { className: "headline" },
          h(
            "div",
            {},
            h("h1", {}, "Which code is a mess?"),
            h(
              "p",
              { className: "muted" },
              "Pick your repositories. One look finds what was written twice, what nobody uses, what can hide a mistake, and every tool you have. Then it says what to do first.",
            ),
          ),
        ),
        setup(w, d.at > 0 && (() => renderFirst())),
      );
    }
    const card = (c, i) =>
      h(
        "li",
        { className: i ? "" : "most", style: { "--wait": `${i * 80}ms` } },
        h("b", { className: "huge num" }, c.number),
        h("div", {}, h("h2", {}, c.title), h("p", { className: "muted" }, c.why)),
        h(
          "div",
          { className: "row" },
          h(
            "button",
            {
              className: i ? "" : "act",
              "aria-label": `Show me: ${c.number} ${c.title}`,
              onclick: act(() => toWork(...c.go)),
            },
            "Show me",
          ),
          forAgent(`${c.number} ${c.title}`, c.kind),
        ),
      );
    page(
      area("first"),
      h(
        "div",
        { className: "headline" },
        h(
          "div",
          {},
          h("h1", {}, d.cards.length ? "Start here" : "Nothing to point out"),
          h(
            "p",
            { className: "muted" },
            `${d.repos.map((r) => r.name).join(", ")}. Seen ${ago(d.at)}${d.files ? `, ${many(d.files, "file")} compared` : ""}.`,
          ),
        ),
        h(
          "div",
          { className: "row" },
          h("button", { onclick: act(everything) }, "Look again"),
          h("button", { onclick: act(() => renderFirst(true)) }, "Change repositories"),
        ),
      ),
      w.old &&
        !d.missing.length &&
        h(
          "div",
          { className: "stale" },
          "You changed which repositories to look at.",
          h("button", { onclick: act(everything) }, "Look again"),
        ),
      d.missing.length > 0 &&
        h(
          "div",
          { className: "stale" },
          d.missing.includes("debt")
            ? "Only the copies were looked for until now, and not what nobody uses or what can hide a mistake."
            : "What was written twice was not looked for yet.",
          h("button", { onclick: act(everything) }, "Look for all of it"),
        ),
      h("ol", { className: "begin" }, d.cards.map(card)),
      d.cards.length > 0 &&
        h(
          "section",
          { className: "handover" },
          h(
            "div",
            {},
            h("h2", {}, "Or let an agent do all of it"),
            h(
              "p",
              { className: "muted" },
              "It gets this list, and fetches one job at a time: what and where, how it was found, a draft where there is one, and a check for when it is done.",
            ),
          ),
          forAgent("everything on this page"),
        ),
    );
  }
  return { glance, renderFirst };
}
