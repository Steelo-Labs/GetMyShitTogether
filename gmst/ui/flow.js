// The move, drawn while it happens: folders on the left empty into folders on the right.
// Every number and every ribbon follows the files that have really arrived.

const NS = "http://www.w3.org/2000/svg";
const svg = (tag, attrs = {}) => {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  return el;
};
const STRIP = 12,
  GAP = 8;

/**
 * lanes: [{from, to, kind, n, bytes}] in the order they will run.
 * row(name, side) builds the button for a folder; it needs a child with class "num".
 * hover(event, what) and pick(what, element) get {from, to, lanes}: one folder, or one ribbon.
 */
export function drawFlow(box, lanes, { calm, row, hover, leave, pick, tick }) {
  const total = lanes.reduce((a, l) => a + l.n, 0) || 1;
  const all = lanes.map((l, i) => ({
    ...l,
    i,
    done: 0,
    stayed: 0,
    shown: 0,
    sent: 0,
    blocks: Math.min(l.n, Math.max(3, Math.round((90 * l.n) / total))),
  }));
  const art = svg("svg", { "aria-hidden": "true" }),
    paint = document.createElement("canvas"),
    ctx = paint.getContext("2d");
  const ends = (side) => {
    const rows = new Map();
    for (const l of all) {
      if (!rows.has(l[side])) rows.set(l[side], { name: l[side], side, n: 0, lanes: [] });
      const r = rows.get(l[side]);
      r.n += l.n;
      r.lanes.push(l);
    }
    const last = (r) => r.name === "…";
    // On the right in the order they fill, so the picture runs from top to bottom.
    return [...rows.values()].sort((a, b) => last(a) - last(b) || (side === "from" ? b.n - a.n : 0));
  };
  const left = ends("from"),
    right = ends("to");
  box.replaceChildren(art, paint);

  for (const l of all) {
    l.bed = svg("path", { class: "bed" });
    l.run = svg("path", { class: "run" });
    l.out = svg("rect", { width: STRIP, class: "end" });
    l.in = svg("rect", { width: STRIP, class: "end" });
    l.outBed = svg("rect", { width: STRIP, class: "endbed" });
    l.inBed = svg("rect", { width: STRIP, class: "endbed" });
    for (const el of [l.bed, l.run, l.out, l.in, l.outBed, l.inBed]) el.style.fill = `var(--${l.kind})`;
    listen(l.bed, { from: l.from, to: l.to, lanes: [l] });
    art.append(l.bed, l.run, l.outBed, l.inBed, l.out, l.in);
  }
  for (const r of [...left, ...right]) {
    r.el = row(r.name, r.side);
    r.num = r.el.querySelector(".num");
    r.el.classList.add("stop", r.side);
    listen(r.el, { [r.side]: r.name, lanes: r.lanes });
    box.append(r.el);
  }

  function listen(el, what) {
    el.addEventListener("pointermove", (e) => {
      light(what);
      hover(e, what);
    });
    el.addEventListener("pointerleave", () => {
      light(held);
      leave();
    });
    el.addEventListener("focus", () => light(what));
    el.addEventListener("blur", () => light(held));
    el.addEventListener("click", () => {
      hold(what);
      pick(what, el);
    });
  }
  let held = null,
    lit;
  /** Show one route and let the rest step back. */
  function light(what) {
    if (what === lit) return;
    lit = what;
    box.classList.toggle("lit", Boolean(what));
    for (const l of all)
      for (const el of [l.bed, l.run, l.out, l.in, l.outBed, l.inBed])
        el.classList.toggle("on", Boolean(what?.lanes.includes(l)));
    for (const r of [...left, ...right])
      r.el.classList.toggle("on", Boolean(what?.lanes.some((l) => r.lanes.includes(l))));
  }
  const hold = (what) => {
    held = what;
    light(what);
  };

  let W = 0,
    H = 0,
    colour = {};
  function place() {
    W = box.clientWidth;
    H = box.clientHeight;
    if (!W || !H) return;
    const dpr = devicePixelRatio || 1,
      side = Math.max(96, Math.min(250, W * 0.24)),
      x0 = side + STRIP,
      x1 = W - side - STRIP;
    art.setAttribute("viewBox", `0 0 ${W} ${H}`);
    paint.width = W * dpr;
    paint.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const css = getComputedStyle(box);
    for (const l of all) colour[l.kind] ??= css.getPropertyValue(`--${l.kind}`).trim();
    for (const rows of [left, right]) {
      const free = Math.min(H - GAP * (rows.length - 1), 130 * Math.max(left.length, right.length)),
        least = Math.min(30, free / rows.length);
      let y = (H - free - GAP * (rows.length - 1)) / 2; // two or three files do not need the whole height
      for (const r of rows) {
        r.y = y;
        r.h = least + ((free - least * rows.length) * r.n) / total;
        y += r.h + GAP;
        Object.assign(r.el.style, { top: `${r.y}px`, height: `${r.h}px`, width: `${side - 12}px` });
      }
    }
    // Inside a folder the ribbons lie in the order of their other end, so they cross as little as they can.
    for (const [rows, others, key] of [
      [left, right, "a"],
      [right, left, "b"],
    ]) {
      const rank = new Map(others.map((r, i) => [r.name, i])),
        far = key === "a" ? "to" : "from";
      for (const r of rows) {
        let y = r.y;
        for (const l of [...r.lanes].sort((p, q) => rank.get(p[far]) - rank.get(q[far]) || p.i - q.i)) {
          const h = (r.h * l.n) / r.n;
          l[key] = { y, h };
          y += h;
        }
      }
    }
    for (const l of all) {
      const m = (x0 + x1) / 2,
        { a, b } = l,
        ah = Math.max(1, a.h - 0.6),
        bh = Math.max(1, b.h - 0.6);
      Object.assign(l, { x0, x1 });
      const d = `M${x0} ${a.y}C${m} ${a.y} ${m} ${b.y} ${x1} ${b.y}V${b.y + bh}C${m} ${b.y + bh} ${m} ${a.y + ah} ${x0} ${a.y + ah}Z`;
      l.bed.setAttribute("d", d);
      l.run.setAttribute("d", d);
      for (const [el, x, e, h] of [
        [l.outBed, x0 - STRIP, a, ah],
        [l.inBed, x1, b, bh],
        [l.out, x0 - STRIP, a, ah],
        [l.in, x1, b, bh],
      ]) {
        el.setAttribute("x", x);
        el.setAttribute("y", e.y);
        el.setAttribute("height", h);
      }
    }
    show();
  }

  /** Bring the picture in line with what each lane shows. */
  function show() {
    let sum = 0;
    for (const l of all) {
      const part = l.shown / l.n;
      sum += l.shown;
      if (l.drawn === part || !l.a) continue;
      l.drawn = part;
      l.run.style.clipPath = `inset(0 ${100 * (1 - part)}% 0 0)`;
      l.out.style.transform = `scaleY(${1 - part})`;
      l.in.style.transform = `scaleY(${part})`;
    }
    for (const r of [...left, ...right]) {
      const here = Math.floor(r.lanes.reduce((a, l) => a + l.shown, 0) + 0.001),
        value = r.side === "from" ? r.n - here : here;
      if (r.value === value) continue;
      r.value = value;
      r.num.textContent = r.side === "from" && !value ? "✓" : value.toLocaleString();
      r.el.classList.toggle("live", here > 0);
      r.el.classList.toggle("over", here >= r.n);
    }
    tick(Math.floor(sum + 0.001));
  }

  // ---- the files on their way ----
  let flying = [],
    last = 0,
    frame = 0,
    waiting = [];
  const smooth = (t) => t * t * (3 - 2 * t);
  const lag = () => all.reduce((a, l) => a + l.done - l.shown, 0);

  function step(now) {
    const dt = Math.min(0.05, (now - last) / 1000 || 0.016);
    last = now;
    // The picture stays a moment behind the files, and never more than about two seconds.
    let go = Math.max(2, Math.min(lag() / 0.3, total / 2)) * dt;
    for (const l of all) {
      if (go <= 0) break;
      const by = Math.min(go, l.done - l.shown);
      if (by <= 0) continue;
      l.shown += by;
      if (l.done - l.shown < 0.001) l.shown = l.done;
      go -= by;
      while (l.sent < Math.floor((l.shown / l.n) * l.blocks + 0.001)) {
        l.sent++;
        if (flying.length < 160)
          flying.push({
            l,
            at: now,
            life: 800 + Math.random() * 500,
            u: 0.1 + Math.random() * 0.8,
            big: 7 + Math.random() * 7,
            turn: (Math.random() - 0.5) * 5,
          });
      }
    }
    show();
    ctx.clearRect(0, 0, W, H);
    flying = flying.filter((f) => now - f.at < f.life);
    for (const f of flying) {
      const t = Math.max(0, (now - f.at) / f.life),
        { l } = f,
        e = smooth(t);
      const x = l.x0 + (l.x1 - l.x0) * t;
      const y = (l.a.y + l.a.h * f.u) * (1 - e) + (l.b.y + l.b.h * f.u) * e;
      ctx.save();
      ctx.globalAlpha = Math.min(1, t * 8) * (lit && !lit.lanes.includes(l) ? 0.15 : 1);
      ctx.translate(x, y);
      ctx.rotate(f.turn * (1 - t) ** 2); // tumbled when it leaves, straight when it lands
      ctx.fillStyle = colour[l.kind];
      ctx.beginPath();
      ctx.roundRect(-f.big / 2, -f.big / 2, f.big, f.big, 2);
      ctx.fill();
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = colour.edge ??= getComputedStyle(box).getPropertyValue("--sheet").trim();
      ctx.stroke();
      ctx.restore();
    }
    if (lag() > 0 || flying.length) frame = requestAnimationFrame(step);
    else {
      frame = 0;
      rest();
    }
  }
  const rest = () => {
    for (const done of waiting.splice(0)) done();
  };
  function wake() {
    if (calm || document.hidden) {
      for (const l of all) {
        l.shown = l.done;
        l.sent = l.blocks;
      }
      show();
      return rest();
    }
    if (!frame) {
      last = performance.now();
      frame = requestAnimationFrame(step);
    }
  }

  const eye = new ResizeObserver(() => (box.isConnected ? place() : eye.disconnect()));
  eye.observe(box);
  place();
  return {
    hold,
    /** arrived and stayed: how many files of each lane did so. */
    set(arrived, stayed) {
      all.forEach((l, i) => {
        l.done = arrived[i] ?? l.done;
        l.stayed = stayed[i] ?? l.stayed;
      });
      wake();
    },
    /** Resolves when the picture has caught up. A hidden tab does not draw, so there is a time limit. */
    settle: () =>
      new Promise((done) => {
        waiting.push(done);
        setTimeout(done, 4500);
        wake();
      }),
  };
}
