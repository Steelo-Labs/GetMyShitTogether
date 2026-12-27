// Code debt: what was left for later in the repositories of a person, and where it costs the most. It only looks.
// app.js gives it what the rest of the page uses too.

export function debtMode({ act, api, area, blank, copy, h, main, n, soft, swap, toast, watch }) {
  const PAGE = 15;
  const many = (x, one, more = `${one}s`) => `${n(x)} ${x === 1 ? one : more}`;
  const ago = (at) => { const d = Math.round((Date.now() / 1000 - at) / 86400); return d < 1 ? "today" : d < 60 ? `${many(d, "day")} ago` : d < 730 ? `${n(Math.round(d / 30))} months ago` : `${n(Math.round(d / 365))} years ago`; };
  const look = async () => { await api("debt", {}); await watch(); };
  const notes = (x, d, what) => x.at.slice(0, 4).map(what).concat(x.at.length > 4 ? h("small", { className: "muted" }, `and ${n(x.at.length - 4)} more in this file`) : []);

  /** Each kind: its title, what it goes by, one line about a file on the page, and one for the to-do list. */
  const KINDS = {
    done: ["Scripts that may have done their one job", "Their name or first lines point to one job, they have not changed for two months, and nothing in these repositories starts them. Somebody may still start one by hand, or from elsewhere.", "script",
      (x) => [x.does && h("div", {}, x.does), h("small", { className: "muted" }, [`${x.why}, changed ${ago(x.last)}, ${many(x.lines, "line")}`, x.docs && `${many(x.docs, "document")} ${x.docs === 1 ? "names" : "name"} it`, x.tests && `${many(x.tests, "test")} ${x.tests === 1 ? "names" : "name"} it`].filter(Boolean).join(", "))],
      (x) => `Did this do its job? Then remove it${x.tests ? ", with what only tests it" : ""}: ${x.path}`],
    off: ["Tests that are switched off", "They are left out on every computer. A test that hangs on a condition, such as the system or a setting, is not counted. “Only” is worse: then the other tests of that file are left out.", "test",
      (x, d) => notes(x, d, ([line, what, name]) => h("div", { className: "line" }, h("span", { className: "muted" }, `Line ${n(line)}: `), what === "only" && h("b", {}, "Only this one runs: "), name || "without a name")),
      (x) => x.at.map(([line, what, name]) => `${what === "only" ? "Take out the “only”, so that the others run too" : "Switch on, or remove"}: ${x.path}:${line} ${name}`.trim()).join("; ")],
    busy: ["Big files that change all the time", "Long, and changed often in the last 12 months. People work here the most, and here a mistake is made the most easily, so this is where tidying pays. At most 15 of each repository.", "file",
      (x) => h("small", { className: "muted" }, `Changed ${n(x.year)} times in the last year, ${many(x.lines, "line")}${x.deep >= 4 ? `, and much of it ${n(x.deep)} or more steps deep` : ""}`),
      (x) => `Split into parts: ${x.path} (${x.lines} lines, changed ${x.year} times in the last year)`],
    later: ["Notes for later", "Comments that begin with TODO, FIXME, HACK or XXX. Those in the files that nobody touched for the longest come first, as they are the most likely to be forgotten. TODO alone comes last.", "note",
      (x, d) => [...notes(x, d, ([line, word, says]) => h("div", { className: "line" }, h("span", { className: "muted" }, `Line ${n(line)}: `), h("b", {}, word), says && ` ${says}`)), h("small", { className: "muted" }, `The file changed ${ago(x.last)}`)],
      (x) => `Do it, or remove the note: ${x.at.map(([line, word, says]) => `${x.path}:${line} ${word} ${says}`.trim()).join("; ")}`],
    hush: ["Checks that were told to be quiet", "Comments such as eslint-disable, @ts-ignore, noqa and type: ignore. Some have a good reason. Many in one file, or one for a whole file, are worth a look.", "comment",
      (x) => h("small", { className: "muted" }, `${many(x.n, "time")}${x.whole ? ", and one is for the whole file" : ""}`),
      (x) => `See if these are still needed: ${x.path} (${x.n})`],
  };

  function row(d, id, x) {
    const repo = d.repos[x.repo];
    return h("li", {}, h("div", { className: "path" }, h("div", {}, h("b", {}, x.path.split("/").pop())), KINDS[id][3](x, d), h("small", { className: "muted" }, `${repo.name}: `, soft(x.path))),
      h("button", { "aria-label": `Copy the path: ${x.path}`, onclick: act(async () => { await copy(`${repo.path}/${x.path}`); toast("Copied."); }) }, "Copy the path"));
  }

  function section(d, id, open) {
    const [title, about, one, , task] = KINDS[id], items = d[id];
    const was = d.before && id !== "busy" ? d.count[id] - d.before.count[id] : 0;
    const list = h("ul", { className: "places toolset" }, items.slice(0, PAGE).map((x) => row(d, id, x)));
    const more = h("button", { hidden: items.length <= PAGE, onclick: () => { const at = list.childElementCount; list.append(...items.slice(at, at + PAGE).map((x) => row(d, id, x))); more.hidden = list.childElementCount >= items.length; } }, "Show more");
    const text = () => `${title}. Check each one before you change it.\n${items.map((x) => `- [ ] ${d.repos.length > 1 ? `${d.repos[x.repo].name}: ` : ""}${task(x)}`).join("\n")}\n`;
    return h("details", { className: "copyset code debt", open }, h("summary", {}, h("b", {}, title), " ", h("span", { className: "num muted" }, items.length === d.count[id] ? n(d.count[id]) : `${many(d.count[id], one)} in ${many(items.length, "file")}`),
      was !== 0 && h("small", { className: "muted" }, ` ${n(Math.abs(was))} ${was > 0 ? "more" : "fewer"} than on ${new Date(d.before.at * 1000).toLocaleDateString([], { dateStyle: "medium" })}`)),
    h("p", { className: "muted" }, about), h("div", {}, h("button", { onclick: act(async () => { await copy(text()); toast("Copied as a to-do list."); }) }, "Copy as a to-do list")), list, more);
  }

  async function renderDebt() {
    const d = await api("debt");
    document.title = "Code debt · GetMyShitTogether";
    document.body.classList.remove("home");
    const bar = (...more) => h("div", { className: "row workbar" }, swap(), area("debt"), ...more), sheet = (...content) => h("section", { className: "sheet" }, ...content);
    const head = (title, about) => h("div", { className: "headline" }, h("div", {}, h("h1", {}, title), h("p", { className: "muted" }, about)));
    if (!d.found) {
      return main.replaceChildren(bar(), sheet(head("What was left for later?", "Scripts that may have done their one job, tests that are switched off, big files that change all the time, and notes that nobody came back to. It only looks."),
        d.known.length ? h("div", { className: "row" }, h("button", { className: "act", onclick: act(look) }, `Look at ${d.known.length === 1 ? "my repository" : `my ${n(d.known.length)} repositories`}`)) : h("p", {}, "First add your repositories, under Repeated code.")));
    }
    const f = d.found, there = Object.keys(KINDS).filter((id) => f[id].length), cut = f.repos.filter((r) => r.shallow).map((r) => r.name);
    main.replaceChildren(bar(h("button", { onclick: act(look) }, "Look again")), sheet(
      head(there.length ? "What was left for later" : "Nothing was left for later", `In ${f.repos.map((r) => r.name).join(", ")}, seen ${new Date(f.at * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}. It points these out, and changes nothing. Code that was written twice is under Repeated code.`),
      f.skipped.length > 0 && h("p", { className: "stale" }, `Could not be read: ${f.skipped.join(", ")}.`),
      cut.length > 0 && h("p", { className: "stale" }, `Only a part of the history of ${cut.join(", ")} is on this computer. There, things can be older and can have changed more often than it says here.`),
      ...(there.length ? there.map((id, i) => section(f, id, i === 0)) : [blank("Nothing to point out", "None of the five things that it looks for is in these repositories.")])));
  }
  return { renderDebt };
}
