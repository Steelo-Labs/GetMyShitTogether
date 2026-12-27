// Tidy my code: which scripts could go into folders by what they do, and every line that would change with them. It is a plan.
// app.js gives it what the rest of the page uses too.

export function tidyMode({ act, api, area, blank, copy, h, main, n, soft, swap, toast, watch }) {
  const many = (x, one, more = `${one}s`) => `${n(x)} ${x === 1 ? one : more}`;
  const folder = (p) => p.split("/").slice(0, -1).join("/"), leaf = (p) => p.split("/").pop();
  const look = async (repo, moves) => { await api("tidy", { repo, moves }); await watch(); };
  const ABOUT = "It looks for folders full of loose scripts, and proposes folders by what they do. Then it finds every line that names a script you move, and writes the new path in it.";

  /** One line that would change, piece by piece: what goes is struck out, and what is new is marked. */
  function change([line, was, now]) {
    const cut = (t) => t.trim().split(/([/\s"'`(),;]|\.(?=\/))/).filter(Boolean), x = cut(was), y = cut(now);
    if (x.length * y.length > 250_000) return h("div", { className: "change" }, h("small", { className: "muted" }, `Line ${n(line)}`), h("code", {}, h("del", {}, was), " ", h("ins", {}, now)));
    const same = Array.from({ length: x.length + 1 }, () => new Uint16Array(y.length + 1));  // how many pieces both have from here on
    for (let i = x.length - 1; i >= 0; i--) for (let j = y.length - 1; j >= 0; j--) same[i][j] = x[i] === y[j] ? same[i + 1][j + 1] + 1 : Math.max(same[i + 1][j], same[i][j + 1]);
    const out = [], put = (kind, t) => { if (out.at(-1)?.[0] === kind) out.at(-1)[1] += t; else out.push([kind, t]); };
    for (let i = 0, j = 0; i < x.length || j < y.length;) {
      if (i < x.length && j < y.length && x[i] === y[j]) { put("", x[i]); i++; j++; }
      else if (j < y.length && (i === x.length || same[i][j + 1] >= same[i + 1][j])) put("ins", y[j++]);
      else put("del", x[i++]);
    }
    return h("div", { className: "change" }, h("small", { className: "muted" }, `Line ${n(line)}`), h("code", {}, ...out.map(([kind, t], k) =>
      (kind ? h(kind, {}, t) : t.length < 130 ? t : k === 0 ? `…${t.slice(-60)}` : k === out.length - 1 ? `${t.slice(0, 60)}…` : `${t.slice(0, 60)} … ${t.slice(-60)}`))));
  }

  function movesOf(f, on, changed) {
    const by = Map.groupBy(f.moves, (m) => folder(m.to));
    return [...by].map(([to, some]) => {
      const name = h("input", { type: "text", value: to, "aria-label": `Folder for ${many(some.length, "script")}`, spellcheck: false, oninput: () => { for (const m of some) on.get(m.from).to = `${name.value.trim().replace(/^\/+|\/+$/g, "")}/${leaf(m.from)}`; changed(); } });
      return h("div", { className: "copyset code" }, h("div", { className: "row" }, name, h("span", { className: "muted" }, many(some.length, "script"))),
        h("ul", { className: "places toolset" }, some.map((m) => h("li", {}, h("label", { className: "path" },
          h("div", {}, h("input", { type: "checkbox", checked: true, onchange: (e) => { on.get(m.from).on = e.target.checked; changed(); } }), " ", h("b", {}, leaf(m.from))),
          m.does && h("div", {}, m.does), h("small", { className: "muted" }, "now in ", soft(folder(m.from)), m.why && folder(m.to) !== "" && m.why.startsWith("It may") ? `. ${m.why}` : ""))))));
    });
  }

  async function renderTidy() {
    const d = await api("tidy"), f = d.found && d.known.some((r) => r.path === d.found.repo) ? d.found : null;
    document.title = "Tidy code · GetMyShitTogether";
    document.body.classList.remove("home");
    const bar = (...more) => h("div", { className: "row workbar" }, swap(), area("tidy"), ...more), sheet = (...content) => h("section", { className: "sheet" }, ...content);
    const head = (title, about) => h("div", { className: "headline" }, h("div", {}, h("h1", {}, title), h("p", { className: "muted" }, about)));
    const which = d.known.length > 0 && h("select", { "aria-label": "Repository" }, d.known.map((r) => h("option", { value: r.path, selected: r.path === f?.repo }, leaf(r.path.replaceAll("\\", "/")))));
    const go = (label, main_) => h("button", { className: main_ ? "act" : "", onclick: act(() => look(which.value)) }, label);
    if (!f) {
      return main.replaceChildren(bar(), sheet(head("Too many loose scripts?", `${ABOUT} You get a plan, and nothing changes.`),
        d.known.length ? h("div", { className: "row" }, which, go("Make a plan", true)) : h("p", {}, "First add your repositories, under Repeated code.")));
    }
    const lines = f.edits.reduce((a, e) => a + e.lines.length, 0), on = new Map(f.moves.map((m) => [m.from, { on: true, to: m.to }]));
    const again = h("button", { className: "act", hidden: true, onclick: act(() => look(f.repo, [...on].filter(([, m]) => m.on).map(([from, m]) => ({ from, to: m.to })))) }, "Work out this plan");
    const stale = h("p", { className: "stale", hidden: true }, "You changed the plan. The lines below are those of the plan before.");
    const changed = () => { again.hidden = ![...on.values()].some((m) => m.on); stale.hidden = false; };
    const text = () => [`Move these scripts in ${f.name}, and change every line that names them. The plan was made for commit ${f.commit.slice(0, 12)}. Run the tests before and after.`, "",
      ...f.moves.map((m) => `- [ ] ${m.from} → ${m.to}`), "", "Lines to change (… stands for the rest of a long line, which stays as it is):", ...f.edits.flatMap((e) => e.lines.map(([line, was, now]) => `- ${e.path}:${line}\n  - before: ${was.trim()}\n  - after:  ${now.trim()}`)), ""].join("\n");
    const title = f.moves.length ? `${many(f.moves.length, "script")} could move` : f.stays.length ? "Nothing can move safely" : "Nothing is crowded here";
    main.replaceChildren(bar(which, go("Look again")), sheet(
      head(title, f.moves.length ? `In ${f.name}, ${many(lines, "line")} in ${many(f.edits.length, "file")} would change with them. This is a plan for what was committed at ${f.commit.slice(0, 8)}, and nothing was changed.`
        : f.stays.length ? "Each script below is named somewhere in a way that cannot be followed for certain." : `No folder in ${f.name} has so many loose scripts that more folders would help.`),
      f.moves.length > 0 && h("div", { className: "row" }, again, h("button", { onclick: act(async () => { await copy(text()); toast("Copied. Give it to whoever does the work."); }) }, "Copy the plan")), stale,
      ...movesOf(f, on, changed),
      f.edits.length > 0 && h("details", { className: "copyset code debt", open: true }, h("summary", {}, h("b", {}, "What would change with them"), " ", h("span", { className: "num muted" }, many(lines, "line"))),
        h("p", { className: "muted" }, "Only the path in the line. Documents and comments are kept right too."),
        h("ul", { className: "places toolset" }, f.edits.map((e) => h("li", {}, h("div", { className: "path" }, h("b", {}, soft(e.path)), ...e.lines.slice(0, 5).map(change),
          e.lines.length > 5 && h("details", {}, h("summary", {}, `${n(e.lines.length - 5)} more`), ...e.lines.slice(5).map(change))))))),
      f.moves.length > 0 && f.unread?.length > 0 && h("p", { className: "muted" }, `${many(f.unread.length, "file")} ${f.unread.length === 1 ? "was" : "were"} not read, such as ${f.unread.slice(0, 3).join(", ")}. Look yourself whether they name one of these scripts.`),
      f.stays.length > 0 && h("details", { className: "copyset code debt", open: !f.moves.length }, h("summary", {}, h("b", {}, "What stays, and why"), " ", h("span", { className: "num muted" }, n(f.stays.length))),
        h("p", { className: "muted" }, "A script moves only when every place that names it is understood. For these, one was not."),
        h("ul", { className: "places toolset" }, f.stays.map((x) => h("li", {}, h("div", { className: "path" }, h("b", {}, leaf(x.path)), h("div", {}, `It ${x.why}`), h("small", { className: "muted" }, soft(x.by ? `${x.by}${x.line ? `, line ${n(x.line)}` : ""}` : x.path))))))),
      !f.moves.length && !f.stays.length && blank("Nothing to tidy", "Eight or more scripts right in one folder count as crowded.")));
  }
  return { renderTidy };
}
