// Two files next to each other, line by line. What is the same stands side by side, in one scroll, and the rest is folded away.

import { many, n } from "./say.js";

const SIGN = { "=": "=", "~": "≈", "<": "", ">": "" };
const VIEWS = { same: "What matches", differ: "What differs", all: "Everything" };
const NEAR = 3; // lines around a difference that stay in view

/** The words of a line, with the names, numbers and texts at the odd places. */
const cut = (t) => t.split(/([\p{L}\p{N}_$]+|"[^"]*"|'[^']*'|`[^`]*`)/u);

/** Which words of two lines that nearly say the same are different. */
function words(l, r) {
  const a = cut(l),
    b = cut(r),
    odd = [new Set(), new Set()];
  if (
    a.length * b.length > 250_000 ||
    (a.length === b.length && a.every((w, i) => i % 2 || w.trim() === b[i].trim()))
  ) {
    a.forEach((w, i) => {
      if (i % 2 && w !== b[i]) {
        odd[0].add(i);
        odd[1].add(i);
      }
    });
  } else {
    // one has more words than the other: all but the longest row of words that both have
    const long = Array.from({ length: a.length + 1 }, () => new Uint16Array(b.length + 1));
    for (let i = a.length - 1; i >= 0; i--)
      for (let j = b.length - 1; j >= 0; j--)
        long[i][j] = a[i].trim() === b[j].trim() ? long[i + 1][j + 1] + 1 : Math.max(long[i + 1][j], long[i][j + 1]);
    for (let i = 0, j = 0; i < a.length || j < b.length;) {
      if (i < a.length && j < b.length && a[i].trim() === b[j].trim()) {
        i++;
        j++;
      } else if (j >= b.length || (i < a.length && long[i + 1][j] >= long[i][j + 1])) {
        if (a[i].trim()) odd[0].add(i);
        i++;
      } else {
        if (b[j].trim()) odd[1].add(j);
        j++;
      }
    }
  }
  return [
    [a, odd[0]],
    [b, odd[1]],
  ];
}

/** Rows that belong together: those that match, and those that do not. A blank line goes with what is around it. */
function groups(rows, text) {
  const out = [],
    blank = ([, l, r]) => !(l && text[0][l - 1].trim()) && !(r && text[1][r - 1].trim());
  for (const row of rows) {
    const fit = row[0] === "=" || row[0] === "~",
      last = out.at(-1);
    if (last && (last.fit === fit || blank(row))) last.rows.push(row);
    else out.push({ fit, rows: [row] });
  }
  return out;
}

export function pairView({ h, soft }) {
  /** got: the rows and the two texts. names: what to call them. notes: a line under each name. */
  return function draw(got, names, notes, view = "same") {
    const text = got.sides.map((s) => s.text),
      all = groups(got.rows, text),
      count = { "=": 0, "~": 0, "<": 0, ">": 0, else: 0 };
    for (const [w, l, r, to] of got.rows) if ((l ? text[0][l - 1] : text[1][r - 1]).trim()) count[to ? "else" : w]++;

    const cell = (side, at, kind, parts, to) =>
      h(
        "div",
        {
          className: `cell ${kind}`,
          "data-n": at || "",
          "data-s": to ? "↕" : at ? SIGN[kind === "same" ? "=" : kind === "near" ? "~" : side ? ">" : "<"] : "",
          title: to ? `The other one has this at line ${to}` : null,
        },
        !at ? "" : parts ? parts[0].map((w, i) => (parts[1].has(i) ? h("mark", {}, w) : w)) : text[side][at - 1] || " ",
      );
    const both = ([w, l, r]) => {
      const odd = w === "~" ? words(text[0][l - 1], text[1][r - 1]) : [];
      const kind = w === "=" ? "same" : "near";
      return h("div", { className: `two ${kind}` }, cell(0, l, kind, odd[0]), cell(1, r, kind, odd[1]));
    };
    /** What only one of them has: the left ones next to the right ones, as far as there are any. */
    const apart = (rows) => {
      const l = rows.filter((r) => r[1]),
        r = rows.filter((x) => x[2]);
      return Array.from({ length: Math.max(l.length, r.length) }, (_, i) =>
        h(
          "div",
          { className: "two lone" },
          ...[l[i], r[i]].map((x, k) => cell(k, x?.[k + 1], x?.[3] ? "else" : x ? "only" : "none", null, x?.[3])),
        ),
      );
    };
    const drawn = (g) => (g.fit ? g.rows.map((x) => (x[1] && x[2] ? both(x) : apart([x])[0])) : apart(g.rows));

    /** {…}: what is folded away, and how much of it. */
    const fold = (rows, fit) => {
      const says = (k) => {
        const mine = rows.filter((r) => r[k + 1]),
          lines = mine.filter((r) => text[k][r[k + 1] - 1].trim()),
          there = lines.filter((r) => r[3]);
        if (fit) return `${many(lines.length, "line")} the same`;
        if (!lines.length) return "nothing here";
        const only = lines.length - there.length,
          moved =
            there.length > 0 && `${many(there.length, "line")} that the other one has too, from line ${there[0][3]}`;
        return only ? `${many(only, "line")} only here${moved ? `, and ${moved}` : ""}` : moved;
      };
      const b = h(
        "button",
        {
          className: `two fold${fit ? " fit" : ""}`,
          "aria-label": `Show what is folded away: ${says(0)} on the left, ${says(1)} on the right`,
          onclick: () => {
            const some = drawn({ fit, rows });
            some[0].tabIndex = -1;
            b.replaceWith(...some);
            some[0].focus({ preventScroll: true });
          },
        },
        ...[0, 1].map((k) => h("span", {}, h("b", {}, "{ … }"), " ", says(k))),
      );
      return b;
    };
    const part = (g) => {
      if (view === "all") return drawn(g);
      if (view === "same") return g.fit || apart(g.rows).length < 2 ? drawn(g) : [fold(g.rows, false)];
      if (!g.fit) return drawn(g);
      // What differs: a name in a line that is the same otherwise counts too, with a few lines around it.
      const at = g.rows.map((r, i) => (r[0] === "~" ? i : -1)).filter((i) => i >= 0),
        out = [];
      const near = (i) =>
        i < (g === all[0] ? 0 : NEAR) ||
        i >= g.rows.length - (g === all.at(-1) ? 0 : NEAR) ||
        at.some((x) => Math.abs(x - i) <= NEAR);
      for (let i = 0; i < g.rows.length;) {
        let j = i;
        while (j < g.rows.length && near(j) === near(i)) j++;
        const some = g.rows.slice(i, j);
        out.push(...(near(i) || some.length < 4 ? drawn({ fit: true, rows: some }) : [fold(some, true)]));
        i = j;
      }
      return out;
    };

    const body = h("div", {
      className: "lines",
      tabIndex: 0,
      role: "region",
      "aria-label": "Both files, line by line",
    });
    const ruler = h("div", { className: "ruler", "aria-hidden": "true" });
    const show = () => {
      const blocks = all.map((g) => h("div", { className: g.fit ? "block" : "block off" }, part(g)));
      body.replaceChildren(...blocks);
      body.scrollTop = 0;
      ruler.replaceChildren(
        ...all.map((g, i) => {
          const near = g.rows.filter((r) => r[0] === "~").length,
            size = g.fit
              ? g.rows.length
              : Math.max(g.rows.filter((r) => r[1]).length, g.rows.filter((r) => r[2]).length);
          return h("i", {
            className: g.fit
              ? near * 3 > g.rows.length
                ? "near"
                : "same"
              : g.rows.filter((r) => r[3]).length * 2 > g.rows.length
                ? "else"
                : "only",
            style: { flexGrow: size },
            onclick: () => blocks[i].scrollIntoView({ block: "start" }),
          });
        }),
      );
      for (const b of views.children) b.setAttribute("aria-pressed", String(b.dataset.view === view));
      next.hidden = !(view === "same" ? count["~"] : count["<"] + count[">"] + count["~"]);
    };
    /** To the next place worth a look: a small difference, or in “What differs” whatever comes next. */
    const jump = (step) => {
      const some = [...body.querySelectorAll(view === "same" ? ".two.near" : ".two.near, .block.off")].filter(
        (e, i, l) => !i || e.previousElementSibling !== l[i - 1] || e.matches(".block"),
      );
      const top = body.getBoundingClientRect().top + 60,
        at = some.map((e) => e.getBoundingClientRect().top - top);
      const to = step > 0 ? some[at.findIndex((y) => y > 4)] : some[at.findLastIndex((y) => y < -4)];
      (to ?? some.at(step > 0 ? 0 : -1))?.scrollIntoView({ block: "start" });
    };
    const views = h(
      "div",
      { className: "switch", role: "group", "aria-label": "What to show" },
      Object.entries(VIEWS).map(([id, label]) =>
        h(
          "button",
          {
            "data-view": id,
            onclick: () => {
              view = id;
              show();
            },
          },
          label,
        ),
      ),
    );
    const next = h(
      "span",
      { className: "row" },
      h(
        "button",
        { onclick: () => jump(-1), "aria-label": "The difference before this one", title: "Or press P" },
        "↑",
      ),
      h(
        "button",
        { onclick: () => jump(1), "aria-label": "The next difference", title: "Or press N" },
        "Next difference ↓",
      ),
    );
    const key = (kind, sign, x, said) =>
      x > 0 &&
      h("span", {}, h("i", { className: `mark ${kind}` }, sign), h("b", { className: "num" }, n(x)), ` ${said}`);
    const el = h(
      "div",
      {
        className: "pairs",
        onkeydown: (e) => {
          const step = { n: 1, p: -1 }[e.key.toLowerCase()];
          if (step && !e.ctrlKey && !e.metaKey) {
            e.preventDefault();
            jump(step);
          }
        },
      },
      h("div", { className: "row between" }, views, next),
      h(
        "div",
        { className: "legend" },
        key("same", "=", count["="], "the same"),
        key("near", "≈", count["~"], "but for a name or a value"),
        key("only", "", count["<"], "only on the left"),
        key("only", "", count[">"], "only on the right"),
        key("else", "↕", count.else, "in both, but in another place"),
      ),
      h(
        "div",
        { className: "two names" },
        names.map((name, k) =>
          h(
            "div",
            {},
            h("b", { className: "path" }, soft(name)),
            h(
              "div",
              { className: "muted" },
              notes[k],
              got.sides[k].more > 0 && `. The last ${many(got.sides[k].more, "line")} are not shown`,
            ),
          ),
        ),
      ),
      h("div", { className: "field-of-lines" }, body, ruler),
    );
    show();
    return el;
  };
}
