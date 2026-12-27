// This computer: its drives, memory, and what starts and runs. It only says what it sees, and what a person can do.
// app.js gives it what the rest of the page uses too.

export function healthMode({ act, api, blank, h, main, openPlace, swap, watch }) {
  const LEVELS = { act: ["Do this now", "now"], look: ["Worth a look", "soon"], good: ["Fine", "fine"], unknown: ["Could not be told", "unknown"] };
  const look = async () => { await api("health", {}); await watch(); };

  function card(x) {
    const long = x.more.length > 0 && h("details", {}, h("summary", {}, `Show ${x.more.length === 1 ? "it" : `all ${x.more.length}`}`), h("ul", { className: "facts" }, x.more.map((m) => h("li", {}, m))));
    const drive = x.go === "map" && x.title.match(/^[A-Z]:/)?.[0];
    return h("li", {}, h("small", { className: "muted" }, x.area), h("div", {}, h("b", {}, x.title), x.says && h("div", {}, x.says), x.todo && h("div", { className: "todo" }, x.todo), long),
      drive ? h("button", { "aria-label": `Open it: ${drive}\\`, onclick: act(() => openPlace(`${drive}\\`, true)) }, "Open it") : h("span"));
  }

  async function renderHealth() {
    document.body.classList.remove("home");
    document.title = "This computer";
    const d = await api("health");
    if (!d.found) return look();
    const by = (level) => d.found.filter((x) => x.level === level), now = by("act"), soon = by("look");
    const ago = Math.round((Date.now() / 1000 - d.at) / 60);
    main.replaceChildren(h("div", { className: "row workbar" }, swap(), h("button", { onclick: act(look) }, "Look again")),
      h("section", { className: "sheet health" },
        h("div", { className: "headline" }, h("div", {}, h("h1", {}, now.length ? `${now.length === 1 ? "One thing needs" : `${now.length} things need`} you now` : soon.length ? "Nothing urgent" : "This computer is fine"),
          h("p", { className: "muted" }, `Seen ${ago < 1 ? "just now" : ago < 120 ? `${ago} minute${ago === 1 ? "" : "s"} ago` : new Date(d.at * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}. This page only looks. It ends no program and changes no setting.`))),
        !d.found.length && blank("Nothing could be read", "This system does not tell."),
        ["act", "look", "good", "unknown"].filter((l) => by(l).length).map((l) => {
          const list = h("ul", { className: `findings ${LEVELS[l][1]}` }, by(l).map(card)), head = [LEVELS[l][0], " ", h("span", { className: "num muted" }, String(by(l).length))];
          return l === "act" || l === "look" ? h("section", {}, h("h2", {}, head), list) : h("details", { className: "rest", open: !now.length && !soon.length && l === "good" }, h("summary", {}, h("b", {}, head)), list);
        })));
  }
  return { renderHealth };
}
