// What copied code could become, as a picture that moves: the part that is the same leaves every file and becomes one.

import { many, n } from "./say.js";

const NS = "http://www.w3.org/2000/svg";
const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const KIND = { s: "setup", t: "alike", w: "twice" };

export function mergeView({ act, api, h, query }) {
  const svg = (tag, attrs, ...kids) => {
    const el = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
    el.append(...kids);
    return el;
  };

  /** Count from one number to the other, in the time that the picture takes. */
  function count(el, from, to, said) {
    const began = performance.now(),
      long = calm() ? 0 : 1100,
      me = (el.run = {});
    const step = (now) => {
      if (el.run !== me) return;
      const x = long ? Math.min(1, (now - began) / long) : 1,
        soft = 1 - (1 - x) ** 3;
      el.textContent = said(Math.round(from + (to - from) * soft));
      if (x < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
    setTimeout(() => {
      if (el.run === me) {
        el.run = null;
        el.textContent = said(to);
      }
    }, long + 100); // a page in the background draws nothing
  }

  /** A file as small as a stamp. Each line knows where it goes when the part that is the same has left. */
  function stamp(rows, gone) {
    let left = 0;
    const lines = rows
      .map(([inset, long, kind], y) => {
        const goes = gone(kind);
        const el =
          long &&
          svg("rect", {
            x: Math.min(60, inset * 1.6),
            y: y * 3,
            width: Math.max(3, Math.min(98 - Math.min(60, inset * 1.6), long * 0.95)),
            height: 2,
            class: `${KIND[kind] ?? "own"}${goes ? " goes" : ""}`,
            style: `--up:${(left - y) * 3}px;--wait:${y * 7}ms`,
          });
        if (!goes) left++;
        return el;
      })
      .filter(Boolean);
    return svg(
      "svg",
      { viewBox: `0 0 100 ${Math.max(64, rows.length) * 3}`, preserveAspectRatio: "none", "aria-hidden": "true" },
      ...lines,
    );
  }

  const seen = new IntersectionObserver(
    (list) => {
      for (const e of list)
        if (e.isIntersecting) {
          seen.unobserve(e.target);
          e.target.show();
        }
    },
    { threshold: 0.35 },
  );

  /** The files of a set on the left, what they share on the right, and a switch between now and then. */
  function merging(s, number, { open, about, name }) {
    const d = s.do,
      less = d.before - d.after,
      tests = d.kind === "tests",
      some = s.items.slice(0, 6);
    const stays = (at) => !tests && at === d.keep,
      leaves = (at) => !tests && d.whole.includes(at);
    const goes = (at) => (kind) => (tests ? kind === "s" || kind === "w" : (!stays(at) && kind !== "") || leaves(at));
    const total = h("b", { className: "num" }, n(d.before)),
      one = h("div", { className: "one", "aria-hidden": "true" });
    const files = some.map((_, at) =>
      h(
        "li",
        { className: leaves(at) ? "leaves" : "" },
        h("button", {
          className: "look",
          "aria-label": `See ${name(at)} side by side with another one`,
          onclick: act(() => open(at)),
        }),
        about(at),
      ),
    );
    const box = h(
      "div",
      { className: "merge" },
      h("ul", {}, files),
      less > 0 && h("div", { className: "into", "aria-hidden": "true" }, "→"),
      less > 0 &&
        h(
          "div",
          { className: "result" },
          one,
          h("b", {}, tests ? "One set-up" : d.whole.length === s.items.length - 1 ? name(d.keep) : "One helper"),
          h(
            "small",
            {},
            tests
              ? `${many(d.parts[0].setup, "line")}, used by all of them`
              : d.whole.length === s.items.length - 1
                ? d.parts.some((p) => p.own?.length || p.differ?.length)
                  ? "if it takes over what differs"
                  : "does it all"
                : "used by all of them",
          ),
        ),
    );
    const turn = (then) => {
      box.classList.toggle("then", then);
      for (const b of sides.children) b.setAttribute("aria-pressed", String((b.dataset.then === "1") === then));
      count(total, then ? d.before : d.after, then ? d.after : d.before, n);
    };
    const sides = h(
      "div",
      { className: "switch small", role: "group", "aria-label": "Show it as it is, or as it could be" },
      [
        ["", "Now"],
        ["1", "Could be"],
      ].map(([then, label]) =>
        h("button", { "data-then": then, "aria-pressed": String(!then), onclick: () => turn(then === "1") }, label),
      ),
    );
    box.show = async () => {
      let got;
      try {
        got = (await api(`shapes?${query({ set: number })}`)).shapes;
      } catch {
        return files.forEach((f) => f.firstChild.append(h("span", { className: "muted" }, "Cannot be shown")));
      }
      files.forEach((f, at) => f.firstChild.append(stamp(got[at], goes(at))));
      if (less <= 0) return;
      // What is left over is drawn from the file that it comes from.
      const shared = (f) => f.filter((r) => r[2] === "s").length,
        from = tests ? got.reduce((a, f) => (shared(f) > shared(a) ? f : a)) : got[d.keep],
        part = d.whole?.length === s.items.length - 1 ? from : from.filter((r) => (tests ? r[2] === "s" : r[2] !== ""));
      one.append(stamp(part, () => false));
      setTimeout(
        () => {
          if (box.isConnected) turn(true);
        },
        calm() ? 0 : 700,
      );
    };
    seen.observe(box);
    return h(
      "div",
      { className: "stack" },
      h(
        "header",
        {},
        h(
          "div",
          {},
          h("h3", {}, d.say),
          h(
            "span",
            { className: "muted" },
            `${many(s.items.length, "file")}${some.length < s.items.length ? `, the first ${n(some.length)} here` : ""}`,
          ),
        ),
        less > 0 &&
          h(
            "div",
            { className: "tally" },
            h("b", { className: "big num" }, `−${n(less)}`),
            h(
              "span",
              { className: "num" },
              " lines ",
              h("small", { className: "muted" }, total, ` of ${n(d.before)} left`),
            ),
            sides,
          ),
      ),
      box,
    );
  }

  /** All sets at once: a bar for each, as high as it is long. What could go falls away. */
  function skyline(sets, go) {
    const some = [...sets].sort((a, b) => b.do.before - a.do.before).slice(0, 160),
      top = Math.sqrt(some[0].do.before);
    const less = sets.reduce((a, s) => a + s.do.before - s.do.after, 0),
      all = sets.reduce((a, s) => a + s.do.before, 0);
    const tests = sets.reduce((a, s) => a + (s.do.tests ?? 0), 0),
      twice = sets.reduce((a, s) => a + (s.do.twice?.length ?? 0), 0);
    const total = h("b", { className: "num" }, n(all));
    const bars = h(
      "div",
      { className: "bars" },
      some.map((s, i) =>
        h(
          "button",
          {
            title: `${s.do.say}. ${n(s.do.before - s.do.after)} lines fewer`,
            "aria-label": `${s.do.say}: ${n(s.do.before - s.do.after)} lines fewer. Go to it`,
            tabIndex: i ? -1 : 0,
            style: {
              "--high": `${Math.max(4, (100 * Math.sqrt(s.do.before)) / top)}%`,
              "--part": `${(100 * (s.do.before - s.do.after)) / s.do.before}%`,
              "--wait": `${i * 6}ms`,
            },
            onclick: () => go(s),
          },
          h("i"),
        ),
      ),
    );
    bars.onkeydown = (e) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key],
        every = [...bars.children];
      if (step) {
        e.preventDefault();
        every[(every.indexOf(document.activeElement) + step + every.length) % every.length].focus();
      }
    };
    const el = h(
      "section",
      { className: "skyline" },
      h(
        "div",
        { className: "says" },
        h(
          "div",
          {},
          h("b", { className: "huge num" }, total),
          h("span", { className: "muted" }, `lines in ${many(sets.length, "set")} of files that share code`),
        ),
        tests > 0 &&
          h(
            "div",
            {},
            h("b", { className: "huge num" }, n(tests - twice)),
            h(
              "span",
              { className: "muted" },
              twice ? `tests stay. Only ${n(twice)} go, as they are there twice` : "tests stay. Not one is lost",
            ),
          ),
      ),
      bars,
    );
    el.show = () => {
      el.classList.add("then");
      if (less) count(total, all, all - less, n);
    };
    if (less) seen.observe(el);
    return el;
  }
  return { merging, skyline };
}
