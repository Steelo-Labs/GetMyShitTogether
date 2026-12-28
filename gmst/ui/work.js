// Work mode: what was written more than once in a few repositories. It only looks, and keeps a list of what a person wants to look into.
// app.js gives it what the rest of the page uses too.

export function workMode({ act, api, area, blank, browse, copy, dialog, h, leaf, main, mergeView, n, pairView, query, soft, swap, toast, watch }) {
  const TABS = { same: "Same code", helpers: "Could be one helper", alike: "Might do the same job", trees: "Worktrees", list: "Your list" };
  const PAGE = 30;
  const percent = (x) => `${x >= .995 ? 100 : Math.min(99, Math.round(100 * x))}%`;
  const times = (x) => (x === 1 ? "once" : x === 2 ? "twice" : `${n(x)} times`);
  const many = (x, one, more = `${one}s`) => `${n(x)} ${x === 1 ? one : more}`;
  const KINDS = { "": "Everything", tool: "Scripts and tools", test: "Tests" };
  const SORTS = { most: "Saves the most first", old: "Longest untouched first", name: "By name" };
  const work = { tab: "same", kind: "", seek: "", sort: "most", data: null, pairs: new Map() };

  const pair = pairView({ h, n, soft });
  const { merging, skyline } = mergeView({ act, api, h, many, n, query });

  const nameOf = (d, i) => { const f = d.files[i]; return (d.repos.length > 1 ? `${d.repos[f.repo].name}: ` : "") + f.path; };
  const keyOf = (d, i) => { const f = d.files[i]; return `${d.repos[f.repo].path}|${f.path}`; };

  const usedBy = (f) => { const u = f.used; return [u.ci && "CI", u.run && "the project's own commands", u.code && many(u.code, "other file"), u.away && many(u.away, "file in another repository", "files in other repositories"), u.test && f.role !== "test" && many(u.test, "test")].filter(Boolean); };
  /** Who uses it, and is it still alive? That is what a person needs to choose. */
  function facts(f) {
    const u = f.used, by = usedBy(f);
    const only = u.docs ? `Only mentioned in ${many(u.docs, "document")}` : u.data ? "Only mentioned in a list" : "No other file mentions it";
    const maybe = u.maybe && f.role !== "test" && h("div", {}, `Perhaps used: ${many(u.maybe, "file puts", "files put")} together a name that fits`);
    const years = (Date.now() / 1000 - f.last) / 86400, ago = !f.last ? "" : years < 1 ? "today" : years < 60 ? `${many(Math.round(years), "day")} ago` : years < 730 ? `${Math.round(years / 30)} months ago` : `${Math.round(years / 365)} years ago`;
    return h("div", { className: "facts" },
      by.length ? h("div", {}, `Used by ${by.join(", ")}`) : f.role === "test" ? h("div", { className: "muted" }, "A test: the test runner finds it") : !maybe && h("div", { className: "lone" }, only), !by.length && maybe,
      h("div", { className: "muted" }, `${many(f.code, "line")} of code${ago ? `, changed ${times(f.times)}, last ${ago}` : ""}`));
  }

  /** Both files next to each other. parts: [first line, last line] of each, to show only one function. */
  async function beside(d, a, b, parts) {
    const key = [a, b, ...(parts ?? []).flat()].join("|");
    if (!work.pairs.has(key)) work.pairs.set(key, api(`sides?${query({ a, b, ...(parts && { af: parts[0][0], at: parts[0][1], bf: parts[1][0], bt: parts[1][1] }) })}`).catch((e) => { work.pairs.delete(key); throw e; }));
    const got = await work.pairs.get(key);
    const box = dialog(h("div", { className: "row between" }, h("h2", {}, "Side by side"), h("button", { onclick: () => box.close() }, "Close")),
      pair(got, [a, b].map((i) => nameOf(d, i)), parts ? parts.map(([x, y]) => `Lines ${x} to ${y}`) : got.sides.map((s) => `${percent(s.share)} of it is in the other one too, apart from names`)));
    box.classList.add("duo");
  }

  /** Which of two goes on the left: always the one to keep. */
  const order = (go, a, b) => (b === go ? [b, a] : [a, b]);
  const keep = (s) => s.items[s.do.keep].file;

  /** What goes on the list for one set: a key, and a line that says what to do and names every file. */
  const keyed = (d, sort, files, name = "") => `${sort}|${name}|${files.map((i) => keyOf(d, i)).join("|")}`.slice(0, 900);
  const LINE = {
    same: (f, s) => [keyed(f, "set", s.items.map((i) => i.file)), `${s.do.say}, in ${s.items.map((i) => nameOf(f, i.file)).join(", ")}. ${s.do.steps.join(" ")}`.slice(0, 990)],
    helpers: (f, x) => [keyed(f, "helper", x.places.map((p) => p[0]), x.names.join("/")), `Make one helper of ${x.names.slice(0, 3).join(" / ")}: ${x.places.map((p) => `${nameOf(f, p[0])}:${p[2]}`).join(", ")}`],
    alike: (f, p) => [keyed(f, "pair", p.items), `Check if these do the same job, and keep one: ${p.items.map((i) => nameOf(f, i)).join(" and ")}`],
  };
  /** The one thing a person can do here: note it down. One button for each set, whatever kind it is. */
  function note(d, tab, x, what) {
    const [key, why] = LINE[tab](d.found, x);
    const b = h("button", { className: "jot", onclick: act(() => pick(d, { [key]: key in d.picks ? null : why })) });
    b.paint = () => { const on = key in d.picks; b.setAttribute("aria-pressed", String(on)); b.textContent = on ? "On your list ✓" : `Put ${what} on my list`; };
    b.paint();
    return b;
  }

  async function pick(d, set, undo = Object.fromEntries(Object.keys(set).map((k) => [k, d.picks[k] ?? null]))) {
    d.picks = (await api("workpick", { set })).picks;
    const tab = main.querySelector("[data-tab=list]");
    const had = Object.keys(set).length;
    if (had > 1 && undo) toast(`${n(had)} ${Object.values(set)[0] === null ? "removed from" : "put on"} your list.`, { back: () => pick(d, undo, null) });
    if (tab) tab.replaceChildren(...title("list", d));
    if (work.tab === "list") main.querySelector("h1").textContent = HEAD.list(d);
    for (const b of main.querySelectorAll("button.jot")) b.paint();
  }
  /** Only scripts and tools, or only tests? A set shows for every kind that is in it. */
  const filesOf = { same: (s) => s.items.map((i) => i.file), helpers: (x) => x.places.map((p) => p[0]), alike: (p) => p.items };
  const chosen = (d, tab) => {
    const f = d.found, q = work.seek.trim().toLowerCase(), of = (x) => filesOf[tab](x).map((i) => f.files[i]);
    return f[tab].filter((x) => (!work.kind || of(x).some((y) => y.role === work.kind)) && (!q || of(x).some((y) => y.path.toLowerCase().includes(q)) || x.names?.some((y) => y.toLowerCase().includes(q))));
  };
  const chosenTrees = (d) => { const q = work.seek.trim().toLowerCase(); return (d.found.trees ?? []).filter((t) => !q || `${t.path} ${t.branch}`.toLowerCase().includes(q)); };
  const sorted = (d, tab) => {
    const list = chosen(d, tab), of = (x) => filesOf[tab](x).map((i) => d.found.files[i]);
    if (work.sort === "old") return list.sort((a, b) => Math.min(...of(a).map((y) => y.last || Infinity)) - Math.min(...of(b).map((y) => y.last || Infinity)));
    return work.sort === "name" ? list.sort((a, b) => of(a)[0].path.localeCompare(of(b)[0].path)) : list;
  };
  const counted = (d) => ({ same: chosen(d, "same").length, helpers: chosen(d, "helpers").length, alike: chosen(d, "alike").length, trees: chosenTrees(d).length, list: Object.keys(d.picks).length });
  const title = (id, d) => [TABS[id], h("span", { className: "count num" }, n(counted(d)[id]))];

  /** Files that share code: what they could become, and how. */
  function sameSet(d, s) {
    const f = d.found, number = f.same.indexOf(s) + 1, first = s.items[0].file, other = s.items[1].file;
    const open = (at) => beside(f, ...order(keep(s), first, at ? s.items[at].file : other));
    const about = (at) => {
      const p = s.do.parts[at], file = f.files[s.items[at].file];
      return [h("b", { className: "path" }, leaf(file.path).replace(/[._-]/g, "$&\u200b")), h("small", { className: "muted path" }, soft(nameOf(f, s.items[at].file).slice(0, -leaf(file.path).length))),
        h("small", {}, s.do.kind === "tests" ? `${many(p.tests, "test")}, ${n(p.only)} of ${many(p.only + p.setup + p.twice, "line")} only here` : `${n(p.only)} of ${many(p.only + p.setup, "line")} only here`), facts(file)];
    };
    const brief = h("button", { className: "act", onclick: act(async () => { await copy((await api(`task?${query({ set: number })}`)).text); toast("Copied: the files, the lines, the steps, and when it is done. Give it to an agent or a colleague."); }) }, "Copy the job for an agent");
    return h("section", { className: "copyset set", id: `set-${number}` },
      merging(s, number, { open, about, name: (at) => leaf(f.files[s.items[at].file].path) }),
      h("details", { open: number === 1 }, h("summary", {}, "What to do, step by step"), h("ol", { className: "todo" }, s.do.steps.map((x) => h("li", {}, soft(x))))),
      h("div", { className: "row" }, brief, h("button", { onclick: act(() => open(0)) }, "Compare side by side"), note(d, "same", s, "this set")));
  }

  /** One function in many places. The first place is the one that others already use, if there is one. */
  function helper(d, x) {
    const f = d.found, [first] = x.places;
    return h("section", { className: "copyset code" },
      h("header", {}, h("div", {}, h("h3", { className: "path" }, x.names.slice(0, 4).join(", ")), h("span", { className: "muted" }, `${n(x.places.length)} copies in ${many(x.files, "file")}. One helper would save ${many(x.again, "line")}`)), note(d, "helpers", x, "these copies")),
      h("ol", { className: "places" }, x.places.slice(0, 12).map((p, i) => h("li", {}, h("div", {}, h("span", { className: "path" }, soft(`${nameOf(f, p[0])}:${p[2]}`)),
        h("small", { className: "muted" }, i === 0 ? (f.files[p[0]].role !== "test" && (f.files[p[0]].used.code || f.files[p[0]].used.away) ? "Others already use this file, so this one could stay" : "Compared with this one") : p[4] >= .995 ? "The same, apart from names" : `${percent(p[4])} the same, apart from names`)),
        i > 0 && h("button", { onclick: act(() => beside(f, first[0], p[0], [[first[2], first[3]], [p[2], p[3]]])), "aria-label": `Compare with line ${p[2]} of ${leaf(f.files[p[0]].path)}` }, "Compare")))),
      x.places.length > 12 && h("p", { className: "muted" }, `And ${n(x.places.length - 12)} more places.`));
  }

  /** Different code that seems to be about one thing. A question, so it says what it goes by. */
  function alike(d, p) {
    const f = d.found, [a, b] = p.items;
    const about = (...marks) => p.both.filter((w) => marks.includes(/^[→=]/.test(w) ? w[0] : "")).map((w) => h("span", {}, soft(w.replace(/^[→“=]/, ""))));
    const tests = f.files[a].role === "test", takes = about("→"), names = about("="), says = about(""), [shared, of] = p.named;
    return h("section", { className: "copyset code" }, h("header", {}, h("span", {}, tests ? "Do these test the same thing?" : "Do these do the same job?"), h("div", { className: "row" }, h("button", { onclick: act(() => beside(f, a, b)) }, "Compare"), note(d, "alike", p, "this pair"))),
      h("ul", {}, p.items.map((i) => h("li", {}, h("b", { className: "path" }, soft(nameOf(f, i))), facts(f.files[i])))),
      takes.length > 0 && h("div", {}, h("small", { className: "muted" }, "Both test"), h("div", { className: "both" }, takes)),
      names.length > 0 && h("div", {}, h("small", { className: "muted" }, `${n(shared)} of ${many(of, "test")} (${percent(shared / of)}) ${shared === 1 ? "has" : "have"} the same name in both`), h("div", { className: "both" }, names)),
      says.length > 0 && h("div", {}, h("small", { className: "muted" }, "Unusual words that both of them use"), h("div", { className: "both" }, says)));
  }

  /** The other folders a repository is checked out in, by what would be lost with them. */
  function worktrees(d) {
    const f = d.found, all = chosenTrees(d);
    if (!f.trees) return [blank("Not looked for yet", "Press Look again, and they will be here.")];
    const silent = f.silent.length > 0 && h("p", { className: "stale" }, `Git did not say which other folders these have: ${f.silent.join(", ")}.`);
    if (!all.length) return [work.seek ? blank("Nothing with that name", "No worktree here has that in its path or branch.") : silent || blank("No worktrees", "These repositories are checked out in one folder each.")];
    const row = (t) => h("li", {}, h("div", {}, h("span", { className: "path" }, soft(t.path)),
      h("small", { className: "muted" }, [f.repos[t.repo].name, t.branch || "no branch", t.last && `last used ${new Date(t.last * 1000).toLocaleDateString([], { dateStyle: "medium" })}`, t.locked && "locked by someone", t.busy && "in the middle of a rebase or merge"].filter(Boolean).join(" · "))),
    h("button", { "aria-label": `Copy its path: ${t.path}`, onclick: act(async () => { await copy(t.path); toast("Copied."); }) }, "Copy its path"));
    return [silent, h("p", {}, f.care), ...Object.entries(f.states).map(([id, text]) => {
      const some = all.filter((t) => t.state === id), rest = h("button", { onclick: () => { ol.append(...some.slice(ol.childElementCount, ol.childElementCount + PAGE).map(row)); rest.hidden = ol.childElementCount >= some.length; } }, "Show more");
      const ol = h("ol", { className: "places" }, some.slice(0, PAGE).map(row));
      rest.hidden = some.length <= PAGE;
      return some.length > 0 && h("section", { className: "copyset code" }, h("header", {}, h("span", {}, `${text}: ${n(some.length)}`)), ol, rest);
    })].filter(Boolean);
  }

  /** From a line on the list back to what it is about, if the last look still found it. */
  function shown(d, key) {
    const f = d.found, has = (tab) => f[tab].find((x) => LINE[tab](f, x)[0] === key);
    const s = has("same"), x = has("helpers"), p = has("alike");
    if (s) return () => beside(f, ...order(keep(s), s.items[0].file, s.items[1].file));
    if (x) return () => beside(f, x.places[0][0], x.places[1][0], x.places.slice(0, 2).map((q) => [q[2], q[3]]));
    return p && (() => beside(f, ...p.items));
  }

  /** What the person marked, ready to hand to a colleague or an agent. */
  function list(d) {
    const rows = Object.entries(d.picks);
    if (!rows.length) return [blank("Nothing on your list yet", "Put a set on your list, and copy the list for whoever does the work. Nothing happens to the files.")];
    const line = ([key, why]) => (/^(set|helper|pair)\|/.test(key) ? why : `${key.split("|")[1]} (${key.split("|")[0].split(/[\\/]/).pop()}): ${why}`);
    const text = () => `Look into these, and check who uses each one before anything goes:\n${rows.map((r) => `- [ ] ${line(r)}`).join("\n")}\n`;
    return [h("div", { className: "row between" }, h("p", { className: "muted grow" }, "Only a list: nothing happened to these files. Copy it as a to-do list, for yourself or for whoever does the work."),
      h("button", { className: "act", onclick: act(async () => { await copy(text()); toast("Copied as a to-do list."); }) }, "Copy the list")),
    h("ul", { className: "places" }, rows.map((r) => {
      const show = shown(d, r[0]);
      const el = h("li", {}, h("span", { className: "path" }, soft(line(r))), h("div", { className: "row" }, show && h("button", { onclick: act(show), "aria-label": `Show side by side: ${line(r).slice(0, 80)}` }, "Show"), h("button", { onclick: act(async () => { await pick(d, { [r[0]]: null }); el.remove(); }), "aria-label": `Remove from the list: ${line(r).slice(0, 80)}` }, "Remove from the list")));
      return el;
    }))];
  }

  const LEAD = {
    same: "",
    helpers: "Functions that were written again in another file. One of them could serve all.",
    alike: "Their code differs, but they test the same file or use the same unusual words. That is a guess, so look before you decide.",
    trees: "Other folders that these repositories are checked out in, and whether the last commit of each is anywhere else.",
    list: "",
  };
  const fewer = (every) => every.reduce((a, x) => a + x.do.before - x.do.after, 0);
  /** When there are more than the page has, it says so. */
  const part = (d, tab) => { const all = d.found.all?.[tab] ?? 0, here = d.found[tab].length; return !work.kind && !work.seek && all > here && `The first ${n(here)} of ${n(all)} ${tab === "helpers" ? "functions written more than once" : "pairs that may do the same job"}`; };
  const HEAD = {
    same: (d) => (fewer(chosen(d, "same")) ? `${many(fewer(chosen(d, "same")), "line")} could go` : "Nothing to put together"),
    helpers: (d) => part(d, "helpers") || `${many(chosen(d, "helpers").length, "function")} written more than once`,
    alike: (d) => part(d, "alike") || (chosen(d, "alike").length === 1 ? "1 pair may do the same job" : `${n(chosen(d, "alike").length)} pairs may do the same job`),
    trees: (d) => `${many(chosenTrees(d).length, "worktree")}`,
    list: (d) => `${many(Object.keys(d.picks).length, "thing")} to look into`,
  };

  /** The first page, and the one behind “Change”: which repositories to look at. */
  function setup(d, again) {
    const wrong = h("div", { className: "wrong plain-wrong", role: "alert" });
    const change = async (body) => { Object.assign(d, await api("repos", body)); };
    const redraw = () => { main.querySelector(".setup").replaceWith(setup(d, again)); };
    const on = d.repos.filter((r) => r.on && r.there);
    return h("div", { className: "setup" },
      d.repos.length > 0 && h("ul", { className: "repos" }, d.repos.map((r) => h("li", {},
        h("label", { className: "tick" }, h("input", { type: "checkbox", checked: r.on, disabled: !r.there, onchange: act(async (e) => { await change({ change: [{ path: r.path, on: e.target.checked }] }); redraw(); }) }),
          h("span", { className: "path" }, h("b", {}, r.path.split(/[\\/]/).pop()), h("br"), h("small", { className: "muted" }, r.there ? soft(r.path) : "Not there any more"))),
        r.versions.length > 1 ? h("select", { "aria-label": `Which version of ${leaf(r.path.replaceAll("\\", "/"))}`, onchange: act((e) => change({ change: [{ path: r.path, version: e.target.value }] })) },
          r.versions.map((v) => h("option", { value: v, selected: v === r.version }, v === "HEAD" ? "What is checked out here" : `What everyone has (${v})`))) : h("span"),
        h("button", { className: "quiet", "aria-label": `Remove the repository ${r.path} from this page`, onclick: act(async () => { await change({ forget: [r.path] }); redraw(); }) }, "Remove")))),
      h("div", { className: "row" }, h("button", { className: d.repos.length ? "" : "act", onclick: act(() => browse("", act(async (path) => {
        wrong.replaceChildren();
        try { await change({ add: path }); redraw(); } catch (err) { wrong.replaceChildren(err.message); }  // said here, and it stays
      }), "Choose a repository, or a folder with some in it", "Add this one")) }, d.repos.length ? "Add another…" : "Add a repository…"), wrong),
      h("label", { className: "tick" }, h("input", { type: "checkbox", checked: d.products, onchange: act((e) => change({ products: e.target.checked })) }), h("span", {}, "Look at the code of the product itself too, such as its screens and services. Without this, only scripts, tools and tests are compared. It takes longer.")),
      h("div", { className: "row" }, on.length > 0 && h("button", { className: "act", onclick: act(async () => { await api("work", {}); await watch(); }) }, on.length > 1 ? `Look through these ${n(on.length)}` : "Look through it"), again && h("button", { onclick: act(() => renderWork()) }, "Back")),
      h("p", { className: "muted" }, "It reads what was committed, and changes nothing. Nothing leaves this computer."));
  }

  const bar = (...more) => h("div", { className: "row workbar" }, swap(), area("code"), ...more);

  async function renderWork(choose = false) {
    const d = work.data = await api("work"), f = d.found;
    document.title = "Work · GetMyShitTogether";
    document.body.classList.remove("home");
    const sheet = (...content) => h("section", { className: "sheet" }, ...content);
    if (!d.git) return main.replaceChildren(bar(), sheet(blank("This needs git", "Work mode reads repositories through git, and it was not found on this computer.")));
    if (!f || choose) {
      return main.replaceChildren(bar(), sheet(h("div", { className: "headline" }, h("div", {}, h("h1", {}, "What was written twice?"),
        h("p", { className: "muted" }, "For repositories with too many scripts, tools and tests. It finds files that share code, functions that could be one helper, and tests that seem to test the same thing."))), setup(d, Boolean(f))));
    }
    work.pairs.clear();
    const body = h("div", { className: "copies" }), sky = h("div"), more = h("button", {}, "Show more");
    const make = { same: sameSet, helpers: helper, alike };
    const show = () => {
      for (const t of tabs.children) { const on = t.dataset.tab === work.tab; t.setAttribute("aria-selected", String(on)); t.tabIndex = on ? 0 : -1; t.replaceChildren(...title(t.dataset.tab, d)); }
      for (const b of kinds.children) b.setAttribute("aria-pressed", String(b.dataset.kind === work.kind));
      tools.hidden = work.tab === "list";
      kinds.hidden = byOrder.hidden = work.tab === "list" || work.tab === "trees";
      seek.placeholder = work.tab === "trees" ? "Find a folder or branch" : "Find a file or function";
      seek.setAttribute("aria-label", seek.placeholder);
      every.paint();
      head.textContent = HEAD[work.tab](d);
      lead.textContent = `${LEAD[work.tab]} ${work.tab === "list" ? "" : work.tab === "trees" ? "Nothing here changes one." : "Nothing here changes a file: you only make a list."}`.trim();
      sky.replaceChildren();
      if (work.tab === "list") { more.hidden = true; return body.replaceChildren(...list(d)); }
      if (work.tab === "trees") { more.hidden = true; return body.replaceChildren(...worktrees(d)); }
      const sets = sorted(d, work.tab);
      sky.replaceChildren(...(work.tab === "same" && sets.length ? [skyline(d.found.same.filter((s) => sets.includes(s)), (s) => { const at = sets.indexOf(s); while (body.childElementCount <= at) add(); const el = main.querySelector(`#set-${d.found.same.indexOf(s) + 1}`); el.scrollIntoView({ block: "start" }); el.querySelector("button")?.focus({ preventScroll: true }); })] : []));
      const add = () => { const at = body.childElementCount; body.append(...sets.slice(at, at + PAGE).map((x) => make[work.tab](d, x))); more.hidden = body.childElementCount >= sets.length; };
      body.replaceChildren();
      more.onclick = add;
      if (!sets.length) { more.hidden = true; return body.append(work.seek ? blank("Nothing with that name", "No file or function here has that in its name.") : blank("Nothing here", "Nothing of this kind was found.")); }
      add();
    };
    const tabs = h("div", { className: "tabs", role: "tablist", onkeydown: (e) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key], all = [...tabs.children];
      if (step) all[(all.indexOf(document.activeElement) + step + all.length) % all.length].focus();
    } }, Object.keys(TABS).map((id) => h("button", { role: "tab", "data-tab": id, onclick: () => { work.tab = id; show(); } }, ...title(id, d))));
    const kinds = h("div", { className: "switch", role: "group", "aria-label": "What to show" }, Object.entries(KINDS).map(([id, label]) => h("button", { "data-kind": id, onclick: () => { work.kind = id; show(); } }, label)));
    let timer;
    let byOrder;
    const seek = h("input", { type: "search", placeholder: "Find a file or function", "aria-label": "Find a file or function", value: work.seek, oninput: (e) => { work.seek = e.target.value; clearTimeout(timer); timer = setTimeout(show, 200); } });
    const tools = h("div", { className: "row" }, seek,
      byOrder = h("select", { "aria-label": "Order", onchange: (e) => { work.sort = e.target.value; show(); } }, Object.entries(SORTS).map(([id, label]) => h("option", { value: id, selected: work.sort === id }, label))));
    const lines = () => (work.tab === "list" || work.tab === "trees" ? [] : chosen(d, work.tab).map((x) => LINE[work.tab](d.found, x)));
    const every = h("button", { className: "jot", onclick: act(async () => {
      const all = lines(), off = all.every(([key]) => key in d.picks);
      await pick(d, Object.fromEntries(all.map(([key, why]) => [key, off ? null : why])));
    }) });
    every.paint = () => {
      const all = lines();
      every.hidden = all.length < 2;
      every.textContent = all.every(([key]) => key in d.picks) ? `Remove all ${n(all.length)} from my list` : `Put all ${n(all.length)} on my list`;
    };
    const head = h("h1"), lead = h("p", { className: "muted" }), c = f.counts, left = Object.entries(f.left).map(([why, x]) => `${n(x)} ${why}`).join(", ");
    const names = f.repos.map((r) => r.name);
    main.replaceChildren(bar(h("b", { className: "path", title: names.join(", ") }, names.length > 3 ? `${names.slice(0, 2).join(", ")} and ${n(names.length - 2)} more` : names.join(", ")),
      h("button", { onclick: act(async () => { await api("work", {}); await watch(); }) }, "Look again"), h("button", { onclick: act(() => renderWork(true)) }, "Change repositories")), tabs, h("section", { className: "sheet", role: "tabpanel" },
      d.old && h("div", { className: "stale" }, "You changed which repositories to look at.", h("button", { onclick: act(async () => { await api("work", {}); await watch(); }) }, "Look again")),
      h("div", { className: "headline" }, h("div", {}, head, lead)), sky, h("div", { className: "kinds" }, kinds, tools, every),
      body, h("div", {}, more),
      h("p", { className: "muted" }, `Compared: ${many(c.test ?? 0, "test file")}, ${many(c.tool ?? 0, "script or tool", "scripts and tools")}${c.product ? `, ${many(c.product, "file")} of the product` : ""} in ${f.repos.map((r) => r.name).join(", ")}, ${new Date(f.at * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}.${left ? ` Left out: ${left}.` : ""}`)));
    show();
  }
  return renderWork;
}
