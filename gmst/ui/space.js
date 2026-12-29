// Room on a drive: folders that developer tools can make again. The person picks, and the tool sets them aside in one piece.
// app.js gives it what the rest of the page uses too.

import { many, n } from "./say.js";

export function spaceMode({
  act,
  api,
  area,
  blank,
  browse,
  copy,
  dialog,
  h,
  hold,
  main,
  size,
  soft,
  swap,
  toast,
  watch,
}) {
  const PAGE = 40;
  const AGES = { 0: "Any age", 30: "Untouched for a month", 90: "Untouched for 3 months", 365: "Untouched for a year" };
  const space = { data: null, picked: new Set(), seek: "", age: 0, at: 0, after: null };
  const sheet = (...content) => h("section", { className: "sheet" }, ...content);
  const bar = (...more) => h("div", { className: "row workbar" }, swap(), area("space"), ...more);
  const last = (path) => path.split(/[\\/]/).filter(Boolean).pop();
  const old = (x) =>
    x.days === null
      ? ""
      : x.days < 1
        ? "changed today"
        : x.days < 60
          ? `untouched for ${many(x.days, "day")}`
          : x.days < 730
            ? `untouched for ${n(Math.round(x.days / 30))} months`
            : `untouched for ${n(Math.round(x.days / 365))} years`;

  /** Which folders to look in. The caches of the tools themselves are always looked at. */
  function setup(d, again) {
    const wrong = h("div", { className: "wrong plain-wrong", role: "alert" });
    const redraw = () => main.querySelector(".setup").replaceWith(setup(d, again));
    const change = async (body) => {
      Object.assign(d, await api("freeplaces", body));
      redraw();
    };
    const on = d.places.filter((p) => p.on && p.there);
    return h(
      "div",
      { className: "setup" },
      d.places.length > 0 &&
        h(
          "ul",
          { className: "repos" },
          d.places.map((p) =>
            h(
              "li",
              {},
              h(
                "label",
                { className: "tick" },
                h("input", {
                  type: "checkbox",
                  checked: p.on,
                  disabled: !p.there,
                  onchange: act((e) => change({ change: [{ path: p.path, on: e.target.checked }] })),
                }),
                h(
                  "span",
                  { className: "path" },
                  h("b", {}, last(p.path)),
                  h("br"),
                  h("small", { className: "muted" }, p.there ? soft(p.path) : "Not there any more"),
                ),
              ),
              h("span"),
              h(
                "button",
                {
                  className: "quiet",
                  "aria-label": `Remove ${p.path} from this page`,
                  onclick: act(() => change({ forget: [p.path] })),
                },
                "Remove",
              ),
            ),
          ),
        ),
      h(
        "div",
        { className: "row" },
        h(
          "button",
          {
            className: d.places.length ? "" : "act",
            onclick: act(async () => {
              space.after = "discover";
              await api("discover", {});
              await watch();
            }),
          },
          "Find my projects",
        ),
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
                  } catch (err) {
                    wrong.replaceChildren(err.message);
                  }
                }),
                "Choose a folder with projects in it",
                "Add this one",
              ),
            ),
          },
          "Add a folder…",
        ),
        wrong,
      ),
      h(
        "div",
        { className: "row" },
        (on.length > 0 || d.places.length > 0) &&
          h(
            "button",
            { className: "act", onclick: act(look) },
            on.length ? `Look in ${on.length > 1 ? `these ${n(on.length)}` : "it"}` : "Look at caches only",
          ),
        again && h("button", { onclick: act(() => renderSpace()) }, "Back"),
      ),
      h(
        "p",
        { className: "muted" },
        "“Find my projects” looks for repositories on every drive. The caches of your tools are always looked at too. Looking only reads names, sizes and dates.",
      ),
    );
  }
  const look = async () => {
    space.picked.clear();
    await api("free", {});
    await watch();
  };

  /** What was set aside before and still takes room. */
  function waiting(d) {
    return (
      d.waiting.length > 0 &&
      h(
        "div",
        { className: "stale waits" },
        h(
          "div",
          {},
          h("b", {}, `${size(d.waiting.reduce((a, w) => a + w.size, 0))} is set aside and still takes room.`),
          " It comes back when you empty the folder. Until then you can put it back.",
        ),
        h(
          "ul",
          { className: "places" },
          d.waiting.map((w) =>
            h(
              "li",
              {},
              h(
                "div",
                {},
                h("span", { className: "path" }, soft(w.to)),
                h(
                  "small",
                  { className: "muted" },
                  `${many(w.folders, "folder")}, ${size(w.size)}, moved on ${new Date(w.at * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}`,
                ),
              ),
              h(
                "div",
                { className: "row" },
                h(
                  "button",
                  {
                    "aria-label": `Copy the path ${w.to}`,
                    onclick: act(async () => {
                      await copy(w.to);
                      toast("Copied.");
                    }),
                  },
                  "Copy the path",
                ),
                h(
                  "button",
                  {
                    "aria-label": `Put back ${many(w.folders, "folder")} from ${w.to}`,
                    onclick: act(async () => {
                      await api("freeback", { root: w.root, run: w.run });
                      await watch();
                    }),
                  },
                  "Put back",
                ),
              ),
            ),
          ),
        ),
      )
    );
  }

  const shown = (d) => {
    const q = space.seek.trim().toLowerCase();
    return d.found.items.filter(
      (x) =>
        (!q || `${x.path} ${x.name}`.toLowerCase().includes(q)) &&
        (!space.age || (x.days ?? 0) >= space.age || x.group === "done"),
    );
  };

  function ask(d) {
    const some = d.found.items.filter((x) => space.picked.has(x.key)),
      frees = some.reduce((a, x) => a + x.frees, 0),
      fetch = some.filter((x) => x.group === "fetch").length;
    const box = dialog(
      h(
        "div",
        { className: "stack" },
        h("h2", {}, `Set aside ${many(some.length, "folder")}?`),
        h(
          "p",
          {},
          "They go to the folder _SetAside on the same drive, each in one piece. Nothing is deleted, and you can put them back.",
        ),
        h(
          "p",
          {},
          h("b", {}, "That frees no space yet."),
          ` At least ${size(frees)} comes back when you empty that folder.`,
        ),
        fetch > 0 &&
          h(
            "p",
            {},
            `${fetch === 1 ? "One project" : `${n(fetch)} of them are packages that a project`} needs ${fetch === 1 ? "its packages installed" : "installed"} again before it runs.`,
          ),
        h(
          "div",
          { className: "row" },
          h("button", { onclick: () => box.close() }, "Cancel"),
          hold(`Hold to set ${some.length === 1 ? "it" : "them"} aside`, async () => {
            await api("setaside", { keys: some.map((x) => x.key), folders: some.length });
            box.close();
            space.picked.clear();
            await watch();
          }),
        ),
      ),
    );
  }

  async function renderSpace(choose = false) {
    const d = (space.data = await api("free")),
      f = d.found;
    document.title = "Free space · GetMyShitTogether";
    document.body.classList.remove("home");
    if (!f || choose)
      return main.replaceChildren(
        bar(),
        sheet(
          h(
            "div",
            { className: "headline" },
            h(
              "div",
              {},
              h("h1", {}, "What takes up your drive?"),
              h(
                "p",
                { className: "muted" },
                "Your tools leave a lot behind: installed packages, builds, caches and test folders. They can make most of it again. This finds it in your projects, checks that nobody uses it, and sets aside what you pick.",
              ),
            ),
          ),
          waiting(d),
          setup(d, Boolean(f)),
        ),
      );
    for (const k of space.picked) if (!f.items.some((x) => x.key === k)) space.picked.delete(k);

    const body = h("div", { className: "copies" }),
      said = h("div", { role: "status" });
    const go = h("button", { className: "act", onclick: () => ask(d) }, "Set aside…");
    const count = () => {
      const some = f.items.filter((x) => space.picked.has(x.key));
      said.replaceChildren(
        some.length
          ? h(
              "span",
              {},
              h("b", {}, many(some.length, "folder")),
              `, at least ${size(some.reduce((a, x) => a + x.frees, 0))}`,
            )
          : "Nothing chosen yet",
      );
      go.disabled = !some.length;
      for (const b of body.querySelectorAll("button.whole")) b.paint();
    };
    const row = (x) =>
      h(
        "li",
        {},
        h(
          "label",
          { className: "tick" },
          h("input", {
            type: "checkbox",
            checked: space.picked.has(x.key),
            "data-key": x.key,
            onchange: (e) => {
              space.picked[e.target.checked ? "add" : "delete"](x.key);
              count();
            },
          }),
          h(
            "span",
            { className: "path" },
            h("b", {}, x.home ? `${last(x.home)}: ${x.path.slice(x.home.length + 1) || last(x.path)}` : x.name),
            h("small", { className: "muted" }, soft(x.path)),
            h(
              "small",
              { className: "muted" },
              [x.home && x.name, old(x)].filter(Boolean).join(", "),
              ". ",
              x.about,
              x.size > x.frees * 1.1 && ` It is ${size(x.size)}, but other folders share part of it.`,
            ),
          ),
        ),
        h("b", { className: "num" }, size(x.frees)),
      );
    const show = () => {
      const some = shown(d);
      body.replaceChildren(
        ...d.sums.groups
          .map((g) => {
            const mine = some.filter((x) => x.group === g.id);
            if (!mine.length) return "";
            const list = h("ul", { className: "places rooms" }, mine.slice(0, PAGE).map(row));
            const rest = h(
              "button",
              {
                onclick: () => {
                  list.append(...mine.slice(list.childElementCount, list.childElementCount + PAGE).map(row));
                  rest.hidden = list.childElementCount >= mine.length;
                },
              },
              "Show more",
            );
            rest.hidden = mine.length <= PAGE;
            const whole = h("button", {
              className: "whole",
              onclick: () => {
                const off = mine.every((x) => space.picked.has(x.key));
                for (const x of mine) space.picked[off ? "delete" : "add"](x.key);
                for (const i of list.querySelectorAll("input")) i.checked = !off;
                count();
              },
            });
            whole.paint = () => {
              whole.textContent = mine.every((x) => space.picked.has(x.key))
                ? "Choose none"
                : mine.length === 1
                  ? "Choose it"
                  : `Choose all ${n(mine.length)}`;
              whole.setAttribute("aria-label", `${whole.textContent}: ${g.title}`);
            };
            return h(
              "section",
              { className: "copyset code" },
              h(
                "header",
                {},
                h(
                  "div",
                  {},
                  h(
                    "h2",
                    {},
                    g.title,
                    " ",
                    h("span", { className: "num muted" }, size(mine.reduce((a, x) => a + x.frees, 0))),
                  ),
                  h("p", { className: "muted" }, g.about),
                ),
                whole,
              ),
              list,
              rest,
            );
          })
          .filter(Boolean),
      );
      if (!body.childElementCount)
        body.append(
          f.items.length
            ? blank("Nothing like that", "No folder here has that in its name, or is that old.")
            : blank(
                "Nothing to set aside",
                f.left.length
                  ? "What was found may still be in use. See below why."
                  : "No old packages, builds or caches of 20 MB or more.",
              ),
        );
      count();
    };
    let timer;
    const seek = h("input", {
      type: "search",
      placeholder: "Find a folder",
      "aria-label": "Find a folder",
      value: space.seek,
      oninput: (e) => {
        space.seek = e.target.value;
        clearTimeout(timer);
        timer = setTimeout(show, 200);
      },
    });
    const ages = h(
      "select",
      {
        "aria-label": "How long untouched",
        onchange: (e) => {
          space.age = Number(e.target.value);
          show();
        },
      },
      Object.entries(AGES).map(([v, label]) => h("option", { value: v, selected: Number(v) === space.age }, label)),
    );
    main.replaceChildren(
      bar(
        h("button", { onclick: act(look) }, "Look again"),
        h("button", { onclick: act(() => renderSpace(true)) }, "Change folders"),
      ),
      sheet(
        waiting(d),
        h(
          "div",
          { className: "headline" },
          h(
            "div",
            {},
            h("h1", {}, f.items.length ? `${size(d.sums.frees)} can be made again` : "Nothing to set aside"),
            h(
              "p",
              { className: "muted" },
              `Pick what you do not need for now. ${f.sure ? "When it looked, no program was working in these, and no project had changed for a week." : "No project had changed for a week when it looked."} It checks that again before it moves anything. Looked on ${new Date(f.at * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}.`,
              d.drives.length > 0 && ` Free now: ${d.drives.map((v) => `${size(v.free)} on ${v.path}`).join(", ")}.`,
            ),
          ),
        ),
        !f.sure &&
          h(
            "p",
            { className: "stale" },
            "It cannot see which programs are running, so it will not move anything. With Python, install psutil first: pip install psutil",
          ),
        !f.all &&
          h(
            "p",
            { className: "stale" },
            "Time ran out before every folder was seen. Look in fewer folders at once to see the rest.",
          ),
        f.items.length > 0 && h("div", { className: "kinds" }, h("div", { className: "row" }, seek, ages)),
        body,
        f.left.length > 0 &&
          h(
            "details",
            { className: "leftout" },
            h("summary", {}, `Left alone, and why (${n(f.left.length)})`),
            h(
              "ul",
              { className: "places" },
              f.left
                .slice(0, 300)
                .map((x) =>
                  h(
                    "li",
                    {},
                    h("div", { className: "path" }, soft(x.path), h("small", { className: "muted" }, x.why)),
                    h("span", { className: "num" }, size(x.size)),
                  ),
                ),
            ),
          ),
        f.small[0] > 0 &&
          h(
            "p",
            { className: "muted" },
            `${many(f.small[0], "smaller one")}, ${size(f.small[1])} together, ${f.small[0] === 1 ? "is" : "are"} not on this page.`,
          ),
        f.items.length > 0 && h("div", { className: "verdict" }, said, go),
      ),
    );
    show();
  }

  /** After a job: say what came of it, and show the page again. */
  async function landed(j) {
    const r = j.result;
    if (j.name === "discover") {
      await renderSpace(true);
      if (r) toast(r.new ? `Found ${many(r.new, "new place", "new places")}.` : "No new repositories found.");
      return;
    }
    await renderSpace();
    if (!r) return;
    const left = r.skipped?.length
      ? h(
          "div",
          { className: "stale" },
          h(
            "b",
            {},
            `${many(r.skipped.length, "folder")} stayed where ${r.skipped.length === 1 ? "it was" : "they were"}`,
          ),
          h(
            "ul",
            { className: "places" },
            r.skipped
              .slice(0, 50)
              .map((s) => h("li", {}, h("div", { className: "path" }, soft(s.path), h("small", {}, s.why)))),
          ),
        )
      : null;
    if (left) main.querySelector(".sheet").prepend(left);
    if (j.name === "setaside" && r.folders)
      toast(`Set aside ${many(r.folders, "folder")}. Empty _SetAside to get the space back.`);
    if (j.name === "freeback") toast(`Put back ${many(r.folders, "folder")}.`);
  }
  return { renderSpace, landed };
}
