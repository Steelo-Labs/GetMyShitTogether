// This computer: its drives, memory, and what starts and runs. It only says what it sees, and what a person can do.
// app.js gives it what the rest of the page uses too.

export function healthMode({ act, api, blank, h, main, openPlace, swap, watch }) {
  const LEVELS = {
    act: ["Do this now", "now"],
    look: ["Worth a look", "soon"],
    good: ["Fine", "fine"],
    unknown: ["Could not be told", "unknown"],
  };
  let seen = false; // whether this window has looked: what an earlier one saw may be from before a restart
  const look = async () => {
    await api("health", {});
    await watch();
  };

  function card(x) {
    const long =
      x.more.length > 0 &&
      h(
        "details",
        {},
        h("summary", {}, `Show ${x.more.length === 1 ? "it" : `all ${x.more.length}`}`),
        h(
          "ul",
          { className: "facts" },
          x.more.map((m) => h("li", {}, m)),
        ),
      );
    const drive = x.go === "map" && x.title.match(/^[A-Z]:/)?.[0];
    return h(
      "li",
      {},
      h("small", { className: "muted" }, x.area),
      h(
        "div",
        {},
        h("b", {}, x.title),
        x.says && h("div", {}, x.says),
        x.todo && h("div", { className: "todo" }, x.todo),
        long,
      ),
      drive
        ? h(
            "button",
            { "aria-label": `Open it: ${drive}\\`, onclick: act(() => openPlace(`${drive}\\`, true)) },
            "Open it",
          )
        : h("span"),
    );
  }

  /** opened: a person came here. fresh: what the look that just ended found, as a full drive may not keep it. After a look that was stopped or failed it does not start another one by itself. */
  async function renderHealth(opened = false, fresh = null) {
    document.body.classList.remove("home");
    document.title = "This computer";
    const d = fresh || (await api("health"));
    if (fresh) seen = true;
    if (opened && (!seen || Date.now() / 1000 - d.at > 600)) {
      seen = true;
      return look();
    }
    const top = h(
      "div",
      { className: "row workbar" },
      swap(),
      h("button", { onclick: act(look) }, d.found ? "Look again" : "Look"),
    );
    if (!d.found)
      return main.replaceChildren(
        top,
        h(
          "section",
          { className: "sheet health" },
          blank("Not looked yet", "Press “Look” to see how this computer is doing."),
        ),
      );
    const by = (level) => d.found.filter((x) => x.level === level),
      now = by("act"),
      soon = by("look"),
      dark = by("unknown");
    const ago = Math.round((Date.now() / 1000 - d.at) / 60);
    main.replaceChildren(
      top,
      h(
        "section",
        { className: "sheet health" },
        h(
          "div",
          { className: "headline" },
          h(
            "div",
            {},
            h(
              "h1",
              {},
              now.length
                ? `${now.length === 1 ? "One thing needs" : `${now.length} things need`} you now`
                : soon.length
                  ? "Nothing urgent"
                  : dark.length
                    ? "Nothing wrong in what could be seen"
                    : "This computer is fine",
            ),
            h(
              "p",
              { className: "muted" },
              `Seen ${ago < 1 ? "just now" : ago < 120 ? `${ago} minute${ago === 1 ? "" : "s"} ago` : new Date(d.at * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}. ${dark.length ? `Could not be told: ${[...new Set(dark.map((x) => x.area.toLowerCase()))].join(", ")}. ` : ""}This page only looks. It ends no program and changes no setting.`,
            ),
          ),
        ),
        !d.found.length && blank("Nothing could be read", "This system does not tell."),
        ["act", "look", "good", "unknown"]
          .filter((l) => by(l).length)
          .map((l) => {
            const list = h("ul", { className: `findings ${LEVELS[l][1]}` }, by(l).map(card)),
              head = [LEVELS[l][0], " ", h("span", { className: "num muted" }, String(by(l).length))];
            return l === "act" || l === "look"
              ? h("section", {}, h("h2", {}, head), list)
              : h(
                  "details",
                  { className: "rest", open: !now.length && !soon.length },
                  h("summary", {}, h("b", {}, head)),
                  list,
                );
          }),
      ),
    );
  }
  return { renderHealth };
}
