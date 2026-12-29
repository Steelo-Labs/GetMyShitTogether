// The page. No framework and no build step: edit, reload, done.
import { drawFlow } from "./flow.js";
import { layout } from "./treemap.js";
import { codeMode } from "./code.js";
import { debtMode } from "./debt.js";
import { tidyMode } from "./tidy.js";
import { firstMode } from "./first.js";
import { healthMode } from "./health.js";
import { mergeView } from "./merge.js";
import { pairView } from "./pair.js";
import { n } from "./say.js";
import { spaceMode } from "./space.js";
import { toolsMode } from "./tools.js";
import { workMode } from "./work.js";

const token = location.hash.slice(1),
  inApp = Boolean(window.inApp);
const $ = (id) => document.getElementById(id);
const main = $("main");

const KINDS = {
  document: "Documents",
  photo: "Pictures",
  video: "Video",
  audio: "Sound",
  archive: "Archives and installers",
  project: "Projects and apps, left whole",
  other: "Everything else",
  system: "System and hidden, never touched",
  unknown: "Not counted",
};
const STILL = ["project", "system", "unknown"]; // what no plan ever moves
const NOWHERE = "Not counted";
const TABS = { map: "Map", dupes: "Duplicates", clear: "Clear out", plan: "Plan", history: "History" };
/** Short names, for blocks with little room. */
const SHORT = {
  ...KINDS,
  archive: "Archives",
  project: "Projects",
  other: "Other",
  system: "System",
  unknown: "Not counted",
};
const OWN = "_own",
  DUPES = "_Duplicates",
  REVIEW = "_Review",
  CLEAR = "_SetAside",
  LOG = "_Moved",
  ASIDE = [DUPES, REVIEW, CLEAR, "_ToDelete"]; // the last one is what older versions made

/** What those folders are called on the page: their own name, without the dash that keeps them together on the drive. */
const CALLED = { [DUPES]: "Duplicates", [REVIEW]: "Review", [CLEAR]: "Set aside", _ToDelete: "Set aside before" };
const called = (name) => CALLED[name] ?? name;

const ui = { tab: "map", twins: "file", mode: "now", at: "", folder: null, find: "", state: null };

// ---- small helpers ----

/** Build an element. Text always goes in as text, so a file name can never be markup. */
function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props ?? {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "style")
      for (const [name, x] of Object.entries(v))
        name.startsWith("--") ? el.style.setProperty(name, x) : (el.style[name] = x);
    else if (k in el && k !== "list" && !k.startsWith("aria")) el[k] = v;
    else el.setAttribute(k, v);
  }
  el.append(...kids.flat(Infinity).filter((k) => k !== null && k !== undefined && k !== false));
  return el;
}

const files = (x) => `${n(x)} ${x === 1 ? "file" : "files"}`;
function size(b) {
  if (b < 1000) return `${b} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let i = -1;
  do {
    b /= 1024;
    i++;
  } while (b >= 1000 && i < 3);
  return `${b < 10 ? b.toFixed(1) : Math.round(b)} ${units[i]}`;
}
const leaf = (p) => p.slice(p.lastIndexOf("/") + 1);
const folderOf = (p) => (p.includes("/") ? p.slice(0, p.lastIndexOf("/")) : "Top folder");
/** “Media/Photos/{year}” for a person: the folder, what is added per file, and that in words. */
function nice(path) {
  const parts = path.split("/"),
    tail = [];
  while (parts.length > 1 && /^\{(year|ref)\}$/.test(parts.at(-1))) tail.unshift(parts.pop());
  return {
    base: parts.join("/"),
    tail: tail.map((t) => `/${t}`).join(""),
    by: tail.map((t) => (t === "{year}" ? "by year" : "by case number")).join(", "),
  };
}
const said = (path) => {
  const { base, by } = nice(path);
  return base + (by && `, ${by}`);
};
/** The crooked block in the logo sits straight when the files do. */
const tidy = (on) => document.body.classList.toggle("tidy", on);
/** Let long paths break after a slash. */
const soft = (p) => p.replaceAll("/", "/\u200b");
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
/** For people who asked their system for less movement. */
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
const THINGS = {
  photo: ["picture", "pictures"],
  video: ["video", "videos"],
  audio: ["sound file", "sound files"],
  document: ["document", "documents"],
  archive: ["archive", "archives"],
};
const things = (x, kind) => `${n(x)} ${(THINGS[kind] ?? ["file", "files"])[x === 1 ? 0 : 1]}`;
const swatch = (kind, dupe) =>
  h("i", { className: `key${dupe ? " dupe" : ""}`, style: { backgroundColor: `var(--${kind})` } });
/** Time that is left, once enough has passed to say so. */
function left(since, done, total) {
  const spent = (Date.now() - since) / 1000,
    s = (spent * (total - done)) / done;
  if (spent < 6 || !(s > 5) || !Number.isFinite(s)) return "";
  return s < 90
    ? `, about ${Math.max(10, Math.round(s / 10) * 10)} s left`
    : s < 5400
      ? `, about ${Math.round(s / 60)} min left`
      : `, about ${Math.round(s / 3600)} h left`;
}

let toastTimer;
/** A line at the bottom, also over a dialog. back: takes back what it speaks of. bad: something went wrong, so it stays until it is closed. */
function toast(text, { back, bad = false } = {}) {
  const el = $("toast"),
    close = () => {
      clearTimeout(toastTimer);
      el.hidePopover();
    };
  clearTimeout(toastTimer);
  if (el.matches(":popover-open")) el.hidePopover(); // so that it lies on top again
  el.showPopover();
  el.classList.toggle("bad", bad);
  el.firstElementChild.textContent = text;
  while (el.childElementCount > 1) el.lastElementChild.remove();
  if (back)
    el.append(
      h(
        "button",
        {
          onclick: act(async () => {
            close();
            await back();
          }),
        },
        "Undo",
      ),
    );
  if (back || bad)
    el.append(h("button", { className: "quiet", "aria-label": "Close this message", onclick: close }, "×"));
  if (!bad) toastTimer = setTimeout(close, back ? 12000 : 5000);
}

/** In the app the calls go straight to the tool, inside one program. Only the page in a browser needs an address. */
const door =
  inApp &&
  new Promise((ready) =>
    window.pywebview?.api?.call ? ready() : addEventListener("pywebviewready", () => ready(), { once: true }),
  );

async function api(name, body) {
  const post = body !== undefined;
  if (inApp) {
    await door;
    const [path, q] = name.split("?");
    const [code, data] = await window.pywebview.api.call(
      post ? "post" : "get",
      path,
      body ?? Object.fromEntries(new URLSearchParams(q)),
    );
    if (code !== 200) throw Object.assign(new Error(data.error), { instead: data.instead });
    return data;
  }
  let r;
  try {
    r = await fetch(`/api/${name}`, {
      method: post ? "POST" : "GET",
      headers: { "X-GMST-Token": token, "Content-Type": "application/json" },
      body: post ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error("The tool has stopped. Start it again in the terminal with “gmst”.");
  }
  const data = await r.json();
  if (!r.ok) throw Object.assign(new Error(data.error), { instead: data.instead });
  return data;
}
/** Run an action from a click and say so if it fails. */
const act = (fn) => async (e) => {
  try {
    await fn(e);
  } catch (err) {
    toast(err.message, { bad: true });
  }
};
const query = (o) => new URLSearchParams(o).toString();

/** Keep it, or set it aside? The same control for a copy, a photo, and what could go. Under it: what that means for this one. */
function decide(name, pick, away = "Set aside") {
  const says = h("small", { className: "fate" });
  const both = h(
    "div",
    { className: "switch", role: "group", "aria-label": `${name}: keep or ${away.toLowerCase()}` },
    [
      ["keep", "Keep"],
      ["aside", away],
    ].map(([id, label]) => {
      const b = h("button", { onclick: act(() => pick(id, b.getAttribute("aria-pressed") === "true")) }, label);
      b.dataset.choice = id;
      return b;
    }),
  );
  const el = h("div", { className: "decide" }, both, says);
  el.set = (choice, text) => {
    el.dataset.choice = choice ?? "";
    for (const b of both.children) b.setAttribute("aria-pressed", String(b.dataset.choice === choice));
    says.textContent =
      text ??
      (choice === "keep"
        ? "Stays where it is"
        : choice === "aside"
          ? `Goes to “${CALLED[CLEAR]}”`
          : "Undecided, so it stays");
  };
  return el;
}

/** What is on the page behind “Help”. One for the files of a person, one for code. */
function help() {
  const inWork = ui.work === "code";
  if (ui.work === "pc") {
    const d = dialog(
      h(
        "div",
        { className: "row between" },
        h("h2", {}, "How this page works"),
        h("button", { onclick: () => d.close() }, "Close"),
      ),
      h(
        "p",
        {},
        "It asks this computer how it is: the room and health of its drives, its memory, what starts with it, what was left running, updates, protection, and where a terminal finds its commands.",
      ),
      h(
        "p",
        {},
        "It only looks. It ends no program and changes no setting, and nothing leaves this computer. It notes the free room once a day, to see how fast a drive fills up.",
      ),
    );
    d.classList.add("helps");
    return;
  }
  const own = [
    ["1", "Map", "See what is in the drive, and which of it is there twice."],
    [
      "2",
      "Duplicates",
      "One copy of each file is kept. Change which one, if you like. Photos that only look the same are under “Similar photos”.",
    ],
    ["3", "Clear out", "Old installers, leftovers and folders you have not touched for years. You say what may go."],
    ["4", "Plan", "Every move, before it happens. Change what you do not like, then press “Move”."],
    ["5", "History", "Put everything back, or find where a file went."],
  ];
  const code = [
    ["1", "Same code", "Files that have a part in common. Press Compare to read both side by side."],
    ["2", "Could be one helper", "A function that was written again in other files."],
    ["3", "Might do the same job", "Different code about the same thing. This is a guess."],
    [
      "4",
      "Worktrees",
      "The other folders of a repository, and which of them end in a commit that is only on this computer.",
    ],
    ["5", "Your list", "Put there what you want to change, and copy it for whoever does the work."],
  ];
  const names = [
    [DUPES, "The same file as one that is kept, byte for byte."],
    [REVIEW, "Loose files that nothing could place with confidence."],
    [CLEAR, "Only what you set aside yourself."],
    [LOG, "A list of every move: where a file was, and where it is now."],
  ];
  const asked = inWork
    ? [
        [
          "Does it change my code?",
          "Not the folder you work in. It reads what you committed. If you try a plan of Tidy code, it makes a new branch in a new folder beside your project, and never merges or pushes. Free space moves folders that tools made, such as node_modules, and only those you pick.",
        ],
        [
          "What does the percentage mean?",
          "How much of one file is also in the other. Other names for variables and other texts do not count as a difference.",
        ],
        [
          "What does Free space do?",
          "It lists what your tools can make again, such as installed packages, builds and caches. What you pick goes to _SetAside in one piece. The space comes back when you empty that folder, and until then you can put it all back.",
        ],
        [
          "What does Your tools do?",
          "It is one list of your scripts, tests, hooks and commands. Ask it whether you have something already, before you write it again. It goes by what each one says about itself, and it starts none of them.",
        ],
        [
          "What does Tidy code do?",
          "It plans folders for loose scripts, and shows every line that would change with them. A script that is named somewhere in a way it cannot follow stays where it is. It is a plan: nothing changes until you try it on a new branch, in a folder of its own.",
        ],
        [
          "What does Code debt do?",
          "It makes a short plan of what to do first: errors that nobody hears of, code that nobody uses, functions that are hard to follow, tests that are switched off and more. The whole lists are below it. It also shows what ESLint, TypeScript, Dart, Semgrep and others found, when you add their reports. It changes nothing, and you can copy each part for whoever does the work.",
        ],
        [
          "Which one do I keep?",
          "The page says who uses each file and when it last changed. Keep the one that others use, and check before you remove the other.",
        ],
      ]
    : [
        [
          "Can it delete a file?",
          "No. It only moves files, and it never overwrites one. You empty the folders above yourself, when you are sure.",
        ],
        ["Can I take it back?", "Yes. Open History and press “Put … back”. Each file goes to the place it had."],
        [
          "What does it leave alone?",
          "Projects and apps, system folders, folders that are synced with the cloud, and folders with a name you gave them. The drive that runs the computer is not sorted as a whole.",
        ],
        ["Does anything leave this computer?", "No. There is no account and no upload."],
      ];
  const steps = inWork ? code : own,
    key = (k, what) => h("li", {}, h("kbd", {}, k), h("span", {}, what));
  const d = dialog(
    h(
      "div",
      { className: "row between" },
      h("h2", {}, inWork ? "How work mode works" : "How it works"),
      h("button", { onclick: () => d.close() }, "Close"),
    ),
    inWork &&
      h(
        "p",
        {},
        "Add a repository, or a folder with some in it. Only what was committed is read. Then there are five tabs:",
      ),
    h(
      "ol",
      { className: "guide" },
      steps.map(([, name, text]) => h("li", {}, h("b", {}, name), h("span", {}, text))),
    ),
    !inWork &&
      h(
        "div",
        {},
        h("h3", {}, "The folders it makes on your drive"),
        h(
          "dl",
          { className: "folders" },
          names.map(([name, text]) =>
            h("div", {}, h("dt", {}, CALLED[name] ?? "The list", h("code", {}, name)), h("dd", {}, text)),
          ),
        ),
      ),
    h(
      "div",
      {},
      h("h3", {}, "Good to know"),
      asked.map(([q, a]) => h("details", {}, h("summary", {}, q), h("p", { className: "muted" }, a))),
    ),
    h(
      "div",
      {},
      h("h3", {}, "Keys"),
      h(
        "ul",
        { className: "keys" },
        key("Alt 1 to 5", "Go to a tab"),
        key("Ctrl F", "Find a file, on a page with a search field"),
        key("F1", "This help"),
        key("Esc", "Close what is open"),
      ),
    ),
  );
  d.classList.add("helps");
}
addEventListener("keydown", (e) => {
  if (e.key === "F1") {
    e.preventDefault();
    if (!document.querySelector("dialog[open]")) help();
    return;
  }
  if (document.querySelector("dialog[open]") || document.body.classList.contains("busy")) return;
  const seek = main.querySelector("input[type=search]"),
    tab = e.altKey && !e.ctrlKey && main.querySelectorAll("[role=tab]")[Number(/^Digit([1-5])$/.exec(e.code)?.[1]) - 1];
  if (tab && !tab.disabled) {
    e.preventDefault();
    tab.click();
  }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "f" && seek && document.activeElement !== seek) {
    e.preventDefault();
    seek.focus();
    seek.scrollIntoView({ block: "center" });
  }
});

function dialog(...content) {
  const d = h("dialog", { onclose: () => d.remove() }, ...content);
  document.body.append(d);
  d.showModal();
  return d;
}

/** A button for moving files. It must be held for a second, so nothing moves through a slip of the hand.
 *  Screen readers and the like send a click without a press: those are asked a second time instead. */
function hold(label, go) {
  const HOLD = calm ? 700 : 1000,
    text = h("span", {}, label);
  let timer = null,
    pressed = 0,
    asked = 0;
  const run = act(async () => {
    button.disabled = true;
    try {
      await go();
    } finally {
      button.disabled = false;
    }
  });
  const press = (e) => {
    if (timer || button.disabled || (e.type === "pointerdown" ? e.button : e.repeat || ![" ", "Enter"].includes(e.key)))
      return;
    if (e.type === "keydown") e.preventDefault();
    pressed = Date.now();
    hint.textContent = "Keep it pressed…";
    button.classList.add("held");
    timer = setTimeout(() => {
      timer = null;
      release();
      run();
    }, HOLD);
  };
  const release = () => {
    hint.textContent = HINT;
    clearTimeout(timer);
    timer = null;
    button.classList.remove("held");
  };
  const button = h(
    "button",
    {
      className: "act hold",
      style: { "--hold": `${HOLD}ms` },
      onpointerdown: press,
      onkeydown: press,
      onpointerup: release,
      onpointerleave: release,
      onpointercancel: release,
      onkeyup: release,
      onblur: release,
      onclick: (e) => {
        if (e.detail || Date.now() - pressed < HOLD + 400) return;
        if (Date.now() - asked < 6000) return run();
        asked = Date.now();
        text.textContent = "Press again to go ahead";
        setTimeout(() => {
          text.textContent = label;
        }, 6000);
      },
    },
    text,
  );
  const HINT = "Press it and keep it pressed for a second",
    hint = h("small", { className: "muted holdhint", role: "status" }, HINT);
  return h("span", { className: "holder-of" }, button, hint);
}
hold.label = (el, label) => {
  el.querySelector(".act span").textContent = label;
};

// ---- the card: click anything to know more ----
//
// Pointing at something gives one line. A click opens this card, which stays until it is closed.
// It is the same card everywhere: what it is, where it goes, the biggest files, and what can be done.

let shut = null;
function card({ title, kind, dupe, line, parts = [], heading, list = [], listed, note, actions = [], from, onclose }) {
  shut?.();
  $("tip").hidden = true;
  const said = h("p", { className: "muted" }, line),
    body = h("div", { className: "stack" });
  const close = h("button", { className: "quiet x", "aria-label": "Close", onclick: () => shut?.() }, "×");
  const el = h(
    "aside",
    { className: "card", role: "dialog", "aria-label": title },
    h("header", {}, kind && swatch(kind, dupe), h("h2", { className: "path" }, soft(title)), close),
    said,
    body,
  );
  const fill = (o) =>
    body.replaceChildren(
      ...[
        o.parts?.length > 0 &&
          h(
            "div",
            {},
            h("h3", {}, o.heading),
            h(
              "ul",
              { className: "plain" },
              o.parts.map((p) =>
                h(
                  "li",
                  {},
                  p.kind ? swatch(p.kind, p.dupe) : h("i", {}),
                  h("span", { className: "path" }, soft(p.name)),
                  h("span", { className: "num" }, p.value),
                ),
              ),
            ),
          ),
        o.list?.length > 0 &&
          h(
            "div",
            {},
            h("h3", {}, o.listed ?? (o.list.length > 1 ? "The biggest" : "The file")),
            h(
              "ul",
              { className: "plain files" },
              o.list.map((f) =>
                h(
                  "li",
                  {},
                  h(
                    "span",
                    { className: "path" },
                    h("b", {}, leaf(f.path)),
                    h("small", {}, f.why ?? soft(folderOf(f.path))),
                  ),
                  h("span", { className: "num" }, size(f.size)),
                ),
              ),
            ),
          ),
        o.note && h("p", {}, o.note),
        o.actions?.length > 0 && h("div", { className: "row" }, o.actions),
      ].filter(Boolean),
    );
  fill({ parts, heading, list, listed, note, actions });
  const at = from?.getBoundingClientRect(); // never on top of what was clicked
  el.classList.toggle("west", Boolean(at) && at.left + at.width / 2 > innerWidth / 2);
  document.body.append(el);
  close.focus({ preventScroll: true });
  shut = () => {
    shut = null;
    el.remove();
    onclose?.();
    if (from?.isConnected) from.focus?.({ preventScroll: true });
  };
  return {
    fill,
    say: (text) => {
      said.textContent = text;
    },
    open: () => el.isConnected,
  };
}
addEventListener("keydown", (e) => {
  if (e.key === "Escape" && shut && !document.querySelector("dialog[open]")) shut();
});
addEventListener("pointerdown", (e) => {
  if (shut && !e.target.closest(".card, dialog, .stop, .bed, .tile, .stats button, .twins button")) shut();
});

/** Also where the clipboard of the browser is not there, as in the app. */
async function copy(text) {
  if (navigator.clipboard) return navigator.clipboard.writeText(text);
  const box = h("textarea", { value: text, style: { position: "fixed", opacity: 0 } });
  (document.querySelector("dialog[open]") ?? document.body).append(box);
  box.select();
  const done = document.execCommand("copy");
  box.remove();
  if (!done) throw new Error("That could not be copied.");
}
const whole = (rel) => ui.state.root.replace(/[\\/]$/, "") + ui.state.sep + rel.replaceAll("/", ui.state.sep);
/** The one button for whatever somebody else has to judge: it copies a job, with all that an agent or a colleague needs. what: said to people who hear the page. */
const forAgent = (what, id, of = "", main = false) =>
  h(
    "button",
    {
      className: main ? "act" : "",
      "aria-label": `Copy for my agent: ${what}`,
      onclick: act(async () => {
        await copy((await api(`brief?${query({ id, of })}`)).text);
        toast("Copied. Paste it to your agent: it says what, where, how it was found, and when it is done.");
      }),
    },
    "Copy for my agent",
  );
const copyPath = (rel) =>
  h(
    "button",
    {
      onclick: act(async () => {
        await copy(whole(rel));
        toast("Copied. Paste it in the address bar of your file manager.");
      }),
    },
    "Copy its path",
  );

/** A block of the map: what is in it, and where it goes. */
async function openBlock(b, { mode, from, into, planned }) {
  const s = ui.state.scan,
    why = [
      "The drive says this much is in use, but it is not in what was counted.",
      s.short > 0 &&
        `${n(s.short)} very big ${s.short === 1 ? "folder" : "folders"} took too long to count to the end.`,
      s.quick
        ? "It is what the drive keeps for itself, and space that small files take beyond their size."
        : `Other folders are closed to you. ${ui.state.canQuick ? "To see where it went, scan it the quick way: that counts everything. Windows asks for your permission first." : ""}`,
    ].filter(Boolean);
  const c = card({
    title: b.title,
    kind: b.kind,
    dupe: b.dupe,
    line: b.kind === "unknown" ? size(b.bytes) : `${things(b.n, b.kind)}, ${size(b.bytes)}`,
    from,
    actions:
      into && b.folder
        ? [
            h(
              "button",
              {
                onclick: () => {
                  shut?.();
                  into(b.folder);
                },
              },
              "Go into this folder",
            ),
          ]
        : b.kind === "unknown" && ui.state.canQuick && !s.quick
          ? [
              h(
                "button",
                {
                  className: "act",
                  onclick: act(async () => {
                    shut?.();
                    await api("scan", { quick: true });
                    await watch();
                  }),
                },
                "Scan the quick way",
              ),
            ]
          : [],
    note:
      b.kind === "unknown"
        ? why.join(" ")
        : b.names &&
          `Folders too small to draw: ${b.names.slice(0, 12).join(", ")}${b.names.length > 12 ? ` and ${n(b.names.length - 12)} more` : ""}.`,
  });
  if (!b.peek) return;
  const d = await api(
    `peek?${query({ mode, at: b.peek.at, kind: b.kind, dupe: planned && b.dupe ? 1 : 0, direct: b.peek.direct ? 1 : 0 })}`,
  );
  if (!c.open()) return;
  const only = d.goes.length === 1 && d.goes[0].place === null;
  c.fill({
    list: d.files,
    listed: d.why ? "The biggest in it" : b.kind === "project" ? "Stays whole" : undefined,
    note:
      b.kind === "project"
        ? `Its files refer to each other, so it stays whole${d.why ? `: ${d.why}` : ""}.`
        : b.kind === "system"
          ? `Never touched${d.why ? `: ${d.why}` : ""}.`
          : planned && only
            ? "Stays where it is."
            : null,
    heading: mode === "after" ? "Comes from" : "Goes to",
    parts:
      planned && !only
        ? d.goes.map((g) => ({ name: g.place === null ? "Stays here" : g.place || "Top folder", value: n(g.n) }))
        : [],
    actions:
      into && b.folder
        ? [
            h(
              "button",
              {
                onclick: () => {
                  shut?.();
                  into(b.folder);
                },
              },
              "Go into this folder",
            ),
          ]
        : [],
  });
}

// ---- start ----

async function openPlace(path, quick = false) {
  ui.state = await api("open", { path });
  Object.assign(ui, { work: "", tab: "map", mode: "now", at: "", folder: null, find: "" });
  if (!ui.state.scan) await api("scan", { quick });
  await refresh();
}

/** The drive that runs the computer is not sorted as a whole. These are the places on it, and beside it, that can be. */
async function instead(title) {
  const [places, data] = await Promise.all([api("places"), api("map")]),
    own = new Map();
  for (const t of data.tiles)
    if (t.now[0] && t.now[0] !== "…" && !["project", "system"].includes(t.kind))
      own.set(t.now[0], (own.get(t.now[0]) ?? 0) + t.bytes);
  const base = ui.state.root.replace(/[\\/]$/, "") + ui.state.sep;
  const others = [...own]
    .filter(([name, bytes]) => bytes > 100e6 && !/^(users|home)$/i.test(name))
    .sort((a, b) => b[1] - a[1])
    .slice(0, 6);
  const go = (path, label, about) =>
    h(
      "button",
      { onclick: act(() => openPlace(path)) },
      h("b", {}, label),
      about && h("span", { className: "num muted" }, ` ${about}`),
    );
  return h(
    "div",
    { className: "blank wide" },
    h("h2", {}, title),
    h(
      "p",
      { className: "muted" },
      "This drive runs the computer, so it is not rearranged as a whole. Choose a place that is yours: it is scanned, and then you get the plan for it.",
    ),
    h("button", { className: "act", onclick: act(() => openPlace(places.folders[0])) }, "Sort my user folder"),
    places.folders.length > 1 &&
      h(
        "div",
        { className: "row chips" },
        places.folders.slice(1).map((f) => go(f, f.split(/[\\/]/).pop())),
      ),
    others.length > 0 &&
      h(
        "div",
        { className: "row chips" },
        others.map(([name, bytes]) => go(base + name, base + name, size(bytes))),
      ),
    places.drives.some((d) => !d.system) &&
      h(
        "div",
        { className: "row chips" },
        places.drives
          .filter((d) => !d.system)
          .map((d) =>
            h(
              "button",
              { onclick: act(() => openPlace(d.path, d.quick)) },
              h("b", {}, d.path),
              h("span", { className: "num muted" }, ` ${size(d.used)}`),
            ),
          ),
      ),
  );
}

/** Three sides of one tool: the files of a person, the scripts, tools and tests of a developer, and the computer under them. */
const swap = () =>
  h(
    "div",
    { className: "switch modes", role: "group", "aria-label": "What to tidy" },
    [
      ["", "Personal files"],
      ["code", "Work: code"],
      ["pc", "This computer"],
    ].map(([work, label]) =>
      h(
        "button",
        {
          "aria-pressed": String((ui.work || "") === work),
          onclick: act(async () => {
            if ((ui.work || "") === work) return;
            ui.work = work;
            await (work === "pc" ? renderHealth(true) : work ? renderWork() : start());
            main.querySelector(".modes [aria-pressed=true]")?.focus();
          }),
        },
        label,
      ),
    ),
  );

async function start() {
  ui.work = "";
  $("where").hidden = true;
  tidy(false);
  document.title = "GetMyShitTogether";
  document.body.classList.add("home");
  const places = await api("places");
  const typed = h("input", {
    type: "text",
    placeholder: "Or type a folder, such as D:\\Old laptop",
    "aria-label": "Folder to sort",
    className: "grow",
    spellcheck: false,
  });
  const quick = h("input", { type: "checkbox", checked: true }),
    wrong = h("div", { className: "wrong", role: "alert" });
  const go = (path) =>
      openPlace(
        path,
        places.drives.some((d) => d.quick && d.path.toLowerCase() === path.toLowerCase()) && quick.checked,
      ),
    open = act(go);
  const name = (f) => (f === places.folders[0] ? "Your user folder" : f.split(/[\\/]/).pop());
  main.replaceChildren(
    h(
      "section",
      { className: "start" },
      h(
        "div",
        { className: "hero" },
        h(
          "div",
          {},
          h("div", { className: "row" }, swap(), h("button", { className: "quiet", onclick: help }, "Help")),
          h("h1", {}, "Let’s see the damage"),
          h(
            "p",
            { className: "lead" },
            "A first glance at this computer. Nothing was opened and nothing was moved. Begin with what bothers you the most.",
          ),
        ),
        h("div", {}, $("logo").content.cloneNode(true)),
      ),
      ui.state?.scan &&
        ui.state.root &&
        h(
          "div",
          { className: "row chips" },
          h(
            "button",
            {
              onclick: act(async () => {
                await refresh();
              }),
            },
            `← Back to ${ui.state.root}`,
          ),
        ),
      glance(),
      h(
        "div",
        {},
        h("h2", {}, "Or open a drawer yourself"),
        h(
          "p",
          { className: "lead" },
          "You get a map of what is in it, a list of the duplicates, and a plan for where everything could go.",
        ),
      ),
      h(
        "div",
        { className: "cabinet" },
        places.drives.map((d) => {
          const part = d.used / d.total;
          return h(
            "button",
            { className: "drawer", onclick: () => open(d.path) },
            h(
              "span",
              { className: "label" },
              h("span", { className: "holder" }, d.path),
              h("span", { className: "num" }, `${size(d.total - d.used)} free`),
            ),
            h(
              "span",
              { className: "meter" },
              h("i", { className: part > 0.9 ? "full" : "", style: { width: `${100 * part}%` } }),
            ),
            h("span", { className: "num muted" }, `${size(d.used)} of ${size(d.total)} used`),
            d.system &&
              h("span", { className: "muted" }, "This computer runs from it, so nothing on it is moved. You can look."),
            h("span", { className: "pull" }, "Open"),
          );
        }),
      ),
      h(
        "div",
        { className: "row chips" },
        h("button", { className: "pick", onclick: act(() => browse("", open)) }, "Choose a folder…"),
        places.folders.map((f) =>
          h(
            "button",
            { onclick: () => open(f), "aria-label": name(f) === f.split(/[\\/]/).pop() ? f : `${name(f)}: ${f}` },
            name(f),
          ),
        ),
      ),
      !inApp &&
        h(
          "form",
          {
            className: "row",
            onsubmit: act(async (e) => {
              e.preventDefault();
              wrong.textContent = "";
              // Said right under the field, and it stays there until the next try.
              try {
                await go(typed.value.trim());
              } catch (err) {
                wrong.replaceChildren(
                  err.message,
                  " ",
                  ...(err.instead
                    ? [
                        h(
                          "button",
                          { type: "button", onclick: act(() => browse(err.instead, open)) },
                          `Look in ${err.instead}`,
                        ),
                      ]
                    : ["Choose another folder."]),
                );
                typed.focus();
              }
            }),
          },
          typed,
          h("button", { type: "submit" }, "Open"),
          wrong,
        ),
      places.drives.some((d) => d.quick) &&
        h(
          "label",
          { className: "quick" },
          quick,
          h(
            "span",
            {},
            h("b", {}, "Faster scan of a whole drive."),
            " Windows will ask you to allow it. The tool then reads the drive’s own list of files, and changes nothing.",
          ),
        ),
      h(
        "div",
        { className: "promise" },
        h("p", {}, h("b", {}, "Nothing is deleted"), "Extra copies go to one folder for you to review."),
        h("p", {}, h("b", {}, "Nothing moves until you say so"), "And every move can be put back."),
        h("p", {}, h("b", {}, "Nothing leaves this computer"), "No account, no upload."),
      ),
    ),
  );
}

async function browse(from, open, title = "Choose a folder", label = "Open this folder") {
  if (inApp) {
    // the window of the system itself
    const path = await window.pywebview.api.folder(from || "");
    return path ? open(path) : undefined;
  }
  const list = h("div", { className: "list" });
  const here = h("p", { className: "path" });
  const choose = h("button", { className: "act" }, label);
  const d = dialog(
    h(
      "div",
      { className: "stack" },
      h("h2", {}, title),
      here,
      list,
      h("div", { className: "end" }, h("button", { onclick: () => d.close() }, "Cancel"), choose),
    ),
  );
  const go = act(async (path) => {
    const b = await api(`browse?${query({ path: path || "" })}`);
    here.textContent = b.path;
    choose.onclick = () => {
      d.close();
      open(b.path);
    };
    list.replaceChildren(
      ...(b.parent ? [h("button", { onclick: () => go(b.parent) }, "↑ Up one folder")] : []),
      ...b.folders.map((f) => h("button", { onclick: () => go(b.path.replace(/[\\/]$/, "") + ui.state.sep + f) }, f)),
    );
    list.scrollTop = 0;
  });
  await go(from);
}

// ---- jobs ----

const VERBS = {
  scan: "Looking through everything",
  plan: "Working out the plan",
  apply: "Moving files",
  undo: "Putting files back",
  suggest: "Asking the local model",
  alike: "Looking at your photos",
  mess: "Looking for dev mess",
  everything: "Reading your code",
  work: "Reading your code",
  tools: "Making a list of your tools",
  free: "Looking for what can be made again",
  discover: "Looking for your projects",
  setaside: "Setting aside",
  freeback: "Putting back",
  debt: "Reading your code",
  tidy: "Working out the plan",
  try: "Trying it on a branch",
  health: "Looking at this computer",
  everyday: "Looking which commands people use",
  before: "Looking whether it is here already",
  new: "Looking at what your branch adds",
  fix: "Looking for what was written again",
  tryfix: "Trying it on a branch",
  untangle: "Looking for folders that need each other",
};
/** The jobs of work mode, and the screen that shows what came of each: [the area, the part of it]. */
const AT = {
  everything: ["first"],
  work: ["code"],
  tools: ["tools"],
  debt: ["debt"],
  tidy: ["tidy", "scripts"],
  try: ["tidy", "scripts"],
  everyday: ["tools", "everyday"],
  before: ["tools", "before"],
  new: ["tools", "new"],
  fix: ["tidy", "fix"],
  tryfix: ["tidy", "fix"],
  untangle: ["tidy", "untangle"],
};
const SPACE = ["free", "discover", "setaside", "freeback"];

async function watch() {
  shut?.();
  $("tip").hidden = true;
  document.body.classList.remove("home");
  document.body.classList.add("busy");
  scrollTo(0, 0);
  tidy(false);
  ui.state ??= await api("state");
  $("where").hidden = ui.work || !ui.state.root;
  $("root").textContent = ui.state.root ?? "";
  let view = null;
  try {
    for (;;) {
      const j = await api("job");
      if (j.trip && !view?.trip) view = await moveView(j);
      view ??= j.name === "scan" ? scanView() : plainView();
      view.update(j);
      const landed = j.trip && j.result;
      if (landed || j.state !== "running") {
        await view.end?.(j);
        return await finished(j);
      }
      await wait(250);
    }
  } finally {
    document.body.classList.remove("busy");
  }
}
const stopButton = () => {
  const stop = h(
    "button",
    {
      onclick: act(async () => {
        stop.disabled = true;
        stop.textContent = "Stopping…";
        await api("cancel", {});
      }),
    },
    "Stop",
  );
  return stop;
};
const READING = /^Reading scans/;
/** Reading takes long on a drive full of pictures. This makes the plan without the rest. */
const skipButton = () => {
  const skip = h(
    "button",
    {
      hidden: true,
      onclick: act(async () => {
        skip.disabled = true;
        skip.textContent = "Finishing…";
        ui.skipped = true;
        await api("enough", {});
      }),
    },
    "Skip the rest of the reading",
  );
  return skip;
};

/** For short jobs: a stage, a bar and a way out. */
function plainView() {
  const stage = h("h1"),
    skip = skipButton(),
    at = h("p", { className: "at muted" }),
    count = h("p", { className: "num", role: "status" });
  const fill = h("i"),
    bar = h("div", { className: "bar", role: "progressbar", "aria-label": "Progress" }, fill);
  main.replaceChildren(
    h(
      "section",
      { className: "sheet" },
      h(
        "div",
        { className: "job" },
        h("div", { className: "blocks", "aria-hidden": "true" }, h("i"), h("i"), h("i"), h("i")),
        stage,
        bar,
        count,
        at,
        h("div", {}, skip, " ", stopButton()),
      ),
    ),
  );
  return {
    update(j) {
      stage.textContent = VERBS[j.name] ?? j.name;
      const part = j.total ? j.done / j.total : null;
      bar.classList.toggle("open", part === null);
      fill.style.width = part === null ? "" : `${100 * part}%`;
      count.textContent = j.total
        ? `${j.stage}: ${n(j.done)} of ${n(j.total)}${j.name === "alike" || READING.test(j.stage) ? left(j.began * 1000, j.done, j.total) : ""}`
        : j.stage;
      at.textContent = j.at ?? "";
      skip.hidden = !READING.test(j.stage);
    },
  };
}

const idOf = (t) => [...t.now, ...(t.after ?? []), t.kind, t.dupe].join("|");
/** The map with the copies found so far hatched: each one is taken out of the block it lies in. */
function hatch(tiles, copies) {
  const at = new Map(),
    key = (now, kind) => `${now.join("/")}|${kind}`;
  for (const t of tiles) {
    const k = key(t.now, t.kind),
      same = at.get(k);
    if (same) {
      same.bytes += t.bytes;
      same.n += t.n;
    } else at.set(k, { now: t.now, kind: t.kind, dupe: false, bytes: t.bytes, n: t.n });
  }
  const out = [];
  for (const c of copies) {
    const from = at.get(key(c.now, c.kind)) ?? at.get(key([c.now[0], "…", ""], "other"));
    if (!from) continue;
    from.bytes -= c.bytes;
    from.n -= c.n;
    out.push({ ...c, now: from.now, dupe: true });
  }
  return [...at.values(), ...out].filter((t) => t.bytes > 0);
}

/** The scan. Everything that is known so far is on the screen: the map as it grows, then a first plan, then each copy as it is found. */
function scanView() {
  const step = (title, text) => {
    const line = h("p", { className: "num muted" }, text),
      fill = h("i");
    return { line, fill, el: h("li", {}, h("b", {}, title), line, h("div", { className: "bar" }, fill)) };
  };
  const canPlan = ui.state.canPlan !== false;
  const look = step("Look at everything", "Starting"),
    first = step("Make a first plan", "Next"),
    twins = step("Find extra copies", canPlan ? "After that" : "Next");
  const steps = canPlan ? [look, first, twins] : [look, twins];
  const skip = skipButton(),
    title = h("h1", { className: "num" }, "Opening the drawer"),
    at = h("p", { className: "at muted" });
  const box = h("div", { className: "map live" }),
    crumbs = h("div", { className: "crumbs", hidden: true });
  const wait_ = h("div", { className: "blank ask" });
  const part = (name) => {
    const body = h("div", { className: "stack" }),
      el = h("section", { hidden: true }, h("h2", {}, name), body);
    return { el, body };
  };
  const found = part("Extra copies so far"),
    plan = part("Where things would go"),
    maybe = part("You may not need"),
    kinds = part("What is in it");
  const rail = h("aside", { className: "rail" }, found.el, plan.el, maybe.el, kinds.el);
  main.replaceChildren(
    h(
      "section",
      { className: "sheet enter scan" },
      h("div", { className: "headline" }, h("div", { className: "grow" }, title, at), skip, stopButton()),
      h(
        "ol",
        { className: "steps" },
        steps.map((s) => s.el),
      ),
      crumbs,
      h("div", { className: "watching" }, box, rail),
    ),
  );
  let on = -1,
    since = 0,
    drawn = 0,
    tiles = null,
    base = null,
    real = false,
    inside = "",
    early = false,
    now = "",
    said = "",
    told = "";
  const gone = new Set();
  /** With the drive's own list the map is there before the folders were gone through: those still to come are pale. */
  const mark = () => {
    for (const el of box.children) {
      const top = el.dataset.top,
        pale = early && now && !gone.has(top) && top !== now;
      el.classList.toggle("later", pale);
      el.classList.toggle("here", on === 0 && top === now && top !== "" && el.classList.contains("group"));
    }
  };
  const draw = () => {
    if (tiles) {
      drawMap(box, tiles, { mode: "now", at: inside, into: real ? into : null, click: real });
      mark();
    }
  };
  const kindsNow = () => {
    const sum = new Map();
    for (const t of tiles) sum.set(t.kind, (sum.get(t.kind) ?? 0) + t.bytes);
    kinds.el.hidden = false;
    kinds.body.replaceChildren(
      h(
        "ul",
        { className: "plain" },
        [...sum]
          .sort((a, b) => b[1] - a[1])
          .map(([k, b]) => h("li", {}, swatch(k), h("span", {}, KINDS[k]), h("span", { className: "num" }, size(b)))),
      ),
    );
  };
  // Reading for copies can take long on a big drive. The map can be walked through in the meantime.
  const into = act(async (to) => {
    base = (await api(`map?${query({ mode: "now", at: to })}`)).tiles;
    inside = to;
    tiles = to ? base : hatch(base, hatched);
    crumbs.hidden = !to;
    crumbs.replaceChildren(
      h("button", { className: "quiet", onclick: () => into("") }, "Whole place"),
      h("span", { className: "muted" }, "/"),
      h("b", { style: { padding: "0 8px" } }, soft(to)),
    );
    draw();
  });
  let hatched = [];
  const eye = new ResizeObserver(() => (box.isConnected ? draw() : eye.disconnect()));
  eye.observe(box);
  const seen = { files: 0, bytes: 0, same: 0, sameBytes: 0 };
  const known = new Set();
  const copies = (j) => {
    const list = j.copies ?? [];
    found.el.hidden = !list.length;
    found.body.replaceChildren(
      h(
        "ul",
        { className: "plain twins" },
        list.slice(0, 7).map((g) => {
          const fresh = !known.has(g.keep),
            extra = (p) => ({ path: p, size: g.size, why: `extra, in ${soft(folderOf(p))}` });
          known.add(g.keep);
          return h(
            "li",
            { className: fresh ? "fresh" : "" },
            h(
              "button",
              {
                onclick: (e) =>
                  card({
                    title: leaf(g.keep),
                    kind: g.kind,
                    dupe: true,
                    from: e.currentTarget,
                    line: `${n(g.n)} extra ${g.n === 1 ? "copy" : "copies"}, ${size(g.waste)}`,
                    listed: "The same file",
                    list: [
                      { path: g.keep, size: g.size, why: `stays, in ${soft(folderOf(g.keep)) || "the top folder"}` },
                      ...g.extra.map(extra),
                    ],
                    note: "You can choose another one to keep when the scan is done.",
                  }),
              },
              swatch(g.kind, true),
              h(
                "span",
                { className: "path" },
                h("b", {}, leaf(g.keep)),
                h(
                  "small",
                  {},
                  `also in ${soft(folderOf(g.extra[0])) || "the top folder"}${g.n > 1 ? ` and ${n(g.n - 1)} more` : ""}`,
                ),
              ),
              h("span", { className: "num" }, size(g.waste)),
            ),
          );
        }),
      ),
      list.length > 7 && h("p", { className: "muted" }, "The biggest are on top."),
    );
  };
  const draft = (d) => {
    plan.el.hidden = !d.places.length;
    plan.body.replaceChildren(
      h(
        "ul",
        { className: "plain twins" },
        d.places
          .slice(0, 6)
          .map((p) =>
            h(
              "li",
              {},
              h(
                "button",
                {
                  disabled: !p.one,
                  onclick: (e) =>
                    card({
                      title: groupName(p.name),
                      from: e.currentTarget,
                      line: `${files(p.n)}, ${size(p.bytes)}`,
                      listed: "For example",
                      list: [
                        {
                          path: p.one.src,
                          size: p.bytes / p.n,
                          why: `from ${soft(folderOf(p.one.src)) || "the top folder"} to ${soft(folderOf(p.one.dst))}: ${p.one.why}`,
                        },
                      ],
                      note: "This is a first plan. You read and change it before anything moves.",
                    }),
                },
                h("i", { className: "arrow", "aria-hidden": "true" }, "→"),
                h("span", { className: "path" }, h("b", {}, groupName(p.name))),
                h("span", { className: "num" }, files(p.n)),
              ),
            ),
          ),
      ),
    );
    maybe.el.hidden = !d.maybe.length;
    maybe.body.replaceChildren(
      h(
        "ul",
        { className: "plain two" },
        d.maybe.map((m) => h("li", {}, h("span", {}, m.title), h("span", { className: "num" }, size(m.bytes)))),
      ),
    );
  };
  return {
    update(j) {
      for (const k in seen) seen[k] = j[k] ?? seen[k];
      const phase = j.step ?? 0,
        next = phase === 0 ? 0 : canPlan ? Math.min(phase, 2) : 1;
      if (next !== on || j.stage !== said) since = Date.now();
      said = j.stage;
      if (next !== on) {
        on = next;
        steps.forEach((s, i) => {
          s.el.className = i < on ? "done" : i === on ? "on" : "";
        });
      }
      if (/^Waiting/.test(j.stage)) {
        if (!wait_.isConnected) {
          wait_.replaceChildren(
            h("h2", {}, "Say yes in the Windows window"),
            h(
              "p",
              { className: "muted" },
              "It may be behind this one, or blinking in the taskbar. If you say no, the folders are opened one by one: slower, with the same result.",
            ),
          );
          box.append(wait_);
        }
      } else wait_.remove();
      if (seen.files) title.textContent = files(seen.files);
      at.textContent = j.at ? soft(j.at) : "";
      const share = j.total ? Math.min(1, j.done / j.total) : null,
        bar = steps[on];
      bar.el.classList.toggle("open", share === null);
      bar.fill.style.width = share === null ? "" : `${100 * share}%`;
      const pct = share === null ? "" : `${Math.floor(100 * share)}%${left(since, j.done, j.total)}`;
      early ||= /own list/.test(j.stage) && Boolean(j.found);
      look.line.textContent = on
        ? `${size(seen.bytes)} in all`
        : /^Waiting/.test(j.stage)
          ? "Waiting for your yes"
          : j.total
            ? `${/own list/.test(j.stage) ? "Reading the drive’s list" : "Going through each folder"}: ${pct}`
            : seen.files
              ? `${size(seen.bytes)} so far`
              : "Starting";
      if (canPlan && on >= 1)
        first.line.textContent = j.draft
          ? `${files(j.draft.moves)} ${j.draft.moves === 1 ? "has" : "have"} a better place`
          : j.total
            ? `${n(j.done)} of ${n(j.total)} read`
            : "Working it out";
      if (phase >= 2)
        twins.line.textContent =
          (seen.same ? `${n(seen.same)} so far, ${size(seen.sameBytes)}` : "None so far") +
          (phase === 2 && pct
            ? `. ${/^Reading/.test(j.stage) ? "Full check" : "Quick look"}: ${pct}`
            : phase === 3
              ? READING.test(j.stage)
                ? `. ${j.stage}: ${pct}`
                : ". Finishing the plan"
              : "");
      skip.hidden = !READING.test(j.stage);
      document.title = `${share !== null ? `${Math.round(100 * share)}% · ` : ""}Looking · GetMyShitTogether`;
      if (j.draft && told !== "draft") {
        told = "draft";
        draft(j.draft);
      }
      if (on === 0 && j.top && j.top !== now) {
        gone.add(now);
        now = j.top;
        mark();
      }
      if (on && !real) {
        real = true;
        early = false;
        into("").then(() => {
          box.classList.remove("live");
          kindsNow();
        });
      } else if (!on && j.found && Date.now() - drawn > 1000) {
        drawn = Date.now();
        tiles = j.found;
        draw();
        kindsNow();
      }
      if (
        real &&
        phase >= 2 &&
        j.hatched &&
        Date.now() - drawn > 1500 &&
        JSON.stringify(j.hatched) !== JSON.stringify(hatched)
      ) {
        drawn = Date.now();
        hatched = j.hatched;
        copies(j);
        if (!inside && base) {
          tiles = hatch(base, hatched);
          draw();
        }
      }
    },
  };
}

/** The move: what goes where, while it goes. */
async function moveView() {
  const trip = await api("trip"),
    back = trip.back,
    total = trip.lanes.reduce((a, l) => a + l.n, 0);
  const title = h("h1", { className: "num" }),
    at = h("p", { className: "at muted" }),
    stayed = h("span", { className: "muted num" });
  const fill = h("i"),
    box = h("div", { className: "flow" }),
    stop = stopButton(),
    side = h(
      "div",
      { className: "row" },
      h(
        "span",
        {},
        back
          ? "You can stop at any time and go on later."
          : "You can stop at any time. What has moved can be put back.",
      ),
      stop,
    );
  const kinds = [...new Set(trip.lanes.map((l) => l.kind))];
  main.replaceChildren(
    h(
      "section",
      { className: "sheet enter" },
      h("div", { className: "headline" }, h("div", { className: "grow" }, title, at), side),
      h("div", { className: "bar", role: "progressbar", "aria-label": back ? "Files put back" : "Files moved" }, fill),
      box,
      h(
        "div",
        { className: "legend" },
        Object.keys(KINDS)
          .filter((k) => kinds.includes(k))
          .map((k) => h("span", {}, swatch(k), KINDS[k])),
        stayed,
      ),
    ),
  );
  let last = {},
    live = null;
  const sum = (what, list) => what.lanes.reduce((a, l) => a + (list?.[l.i] ?? 0), 0);
  const of = (what) => what.lanes.reduce((a, l) => a + l.n, 0);
  const line = (what) => {
    const done = sum(what, last.arrived),
      all = of(what),
      still = sum(what, last.stayed),
      kind = what.lanes.length === 1 ? what.lanes[0].kind : "";
    return `${done >= all ? `All ${things(all, kind)}` : `${n(done)} of ${things(all, kind)}`} ${what.from !== undefined && what.to === undefined ? "gone from here" : "arrived"}${still ? `, ${n(still)} stayed` : ""}`;
  };
  const name = (what) =>
    [what.from, what.to]
      .filter((x) => x !== undefined)
      .map(groupName)
      .join(" → ");
  const flow = drawFlow(box, trip.lanes, {
    calm,
    row: (r, end) => {
      const cut = groupName(r).lastIndexOf("/");
      return h(
        "button",
        { "aria-label": `${end === "from" ? "From" : "To"} ${groupName(r)}` },
        h(
          "span",
          { className: "name" },
          cut > 0 && h("small", {}, groupName(r).slice(0, cut + 1)),
          h("b", {}, groupName(r).slice(cut + 1)),
        ),
        h("span", { className: "num" }),
      );
    },
    tick: (x) => {
      title.textContent = `${n(x)} of ${files(total)} ${back ? "back" : "moved"}`;
      fill.style.width = `${(100 * x) / (total || 1)}%`;
    },
    hover: (e, what) => tip(e, name(what), line(what)),
    leave: () => {
      $("tip").hidden = true;
    },
    pick: (what, el) => {
      const rows = new Map(),
        other = what.to === undefined ? "to" : "from";
      for (const l of what.lanes) {
        const r = rows.get(l[other]) ?? { n: 0, kind: l.kind, most: 0 };
        if (l.n > r.most) Object.assign(r, { most: l.n, kind: l.kind });
        r.n += l.n;
        rows.set(l[other], r);
      }
      const one = what.from !== undefined && what.to !== undefined;
      const c = card({
        title: name(what),
        kind: one ? what.lanes[0].kind : null,
        line: line(what),
        from: el,
        onclose: () => {
          live = null;
          flow.hold(null);
        },
        heading: other === "to" ? "Goes to" : "Comes from",
        parts: one
          ? []
          : [...rows]
              .sort((a, b) => b[1].n - a[1].n)
              .slice(0, 8)
              .map(([k, r]) => ({ name: groupName(k), kind: r.kind, value: n(r.n) })),
        list: what.lanes
          .flatMap((l) => l.files)
          .sort((a, b) => b.size - a.size)
          .slice(0, 5)
          .map((f) => ({
            path: f.src,
            size: f.size,
            why: other === "from" ? `from ${soft(folderOf(f.src))}` : `to ${soft(folderOf(f.dst))}`,
          })),
      });
      flow.hold(what);
      live = () => c.say(line(what));
    },
  });
  return {
    trip: true,
    update(j) {
      last = j;
      flow.set(j.arrived ?? [], j.stayed ?? []);
      const still = (j.stayed ?? []).reduce((a, x) => a + x, 0);
      stayed.textContent = still ? `${files(still)} stayed where ${still === 1 ? "it was" : "they were"}` : "";
      at.textContent = j.to ? `${soft(leaf(j.at))} → ${soft(folderOf(j.to))}` : "";
      document.title = `${total ? Math.floor((100 * (j.done ?? total)) / total) : 100}% · ${back ? "Putting back" : "Moving"} · GetMyShitTogether`;
      live?.();
    },
    async end(j) {
      stop.remove();
      if (j.state === "failed") return;
      await flow.settle();
      if (!j.result?.stopped && !j.result?.skippedCount) tidy(!back);
      await wait(calm ? 0 : 700);
      while (shut) await wait(200); // someone is reading a card
    },
  };
}

async function finished(j) {
  ui.state = await api("state");
  if (j.state === "failed") {
    toast(j.error, { bad: true });
    if (j.trip) ui.tab = "history";
  }
  if (j.state === "cancelled")
    toast(ui.state.scan ? "Stopped. Nothing was moved. This is what was found so far." : "Stopped. Nothing was moved.");
  if (ui.skipped && j.state === "done")
    toast("This is the plan without the rest. To read them later, turn it on again under “How to sort”.");
  ui.skipped = false;
  if (j.result && (j.name === "apply" || j.name === "undo")) return result(j);
  if (j.state === "done" && j.name === "suggest") {
    await render();
    return ideas(j.result.ideas);
  }
  if (SPACE.includes(j.name)) {
    ui.area = "space";
    return landed(j);
  }
  if (j.name === "health") return renderHealth(false, j.state === "done" ? j.result : null);
  if (AT[j.name]) {
    ui.area = AT[j.name][0];
    return renderWork(AT[j.name][1]);
  }
  if (!ui.state.scan) return start();
  await render();
}

/** Count up to a number, for the moment it is worth looking at. */
function rise(el, to) {
  if (calm || document.hidden || !to) {
    el.textContent = n(to);
    return;
  }
  const t0 = performance.now(),
    go = (t) => {
      const p = Math.min(1, (t - t0) / 1100);
      el.textContent = n(Math.round(to * (1 - (1 - p) ** 3)));
      if (p < 1) requestAnimationFrame(go);
    };
  requestAnimationFrame(go);
}

/** One or two things that changed, in words. Only for a move that went to plan. */
function changes(f) {
  const out = [],
    [kind, [was, is]] = Object.entries(f.spread)
      .filter(([k]) => k !== "other" && k !== "archive")
      .sort((a, b) => b[1][0] - b[1][1] - (a[1][0] - a[1][1]))[0] ?? ["", [0, 0]];
  if (was > 2 && is < was)
    out.push([
      `Your ${THINGS[kind][1]} were in `,
      h("b", {}, n(was)),
      " places. Now they are in ",
      h("b", {}, n(is)),
      ".",
    ]);
  const e = f.emptied;
  if (e && e.before >= 10 && e.after < e.before / 4)
    out.push([
      `${e.folder || "The top folder"} had `,
      h("b", {}, n(e.before)),
      " files. Now it has ",
      h("b", {}, e.after ? n(e.after) : "none"),
      ".",
    ]);
  return out;
}

async function result(j) {
  const r = j.result,
    moved = j.name === "apply",
    all = !r.stopped && !r.skippedCount,
    trip = await api("trip");
  ui.counts = {}; // what was to do is done
  const tiles = all ? trip.tiles : null,
    f = trip.facts;
  const map = h("div", { className: "map final still" }),
    hint = h("p", { className: "muted checking" }, "Checking the result…");
  // A plan that was not carried out in full must not be drawn as if it were. Then only the drive itself is shown.
  let mode = tiles ? (moved ? "now" : "after") : "now",
    shown = tiles,
    ready = false;
  const last = tiles ? (moved ? "after" : "now") : "now";
  const draw = () =>
    shown && drawMap(map, shown, { mode, click: ready && mode === last, look: "now", route: moved && Boolean(tiles) });
  const flip = (to) => {
    mode = to;
    for (const b of flips.children) b.setAttribute("aria-pressed", String(b.dataset.mode === to));
    map.classList.remove("still");
    draw();
  };
  const flips = h(
    "div",
    { className: "switch", role: "group", "aria-label": "Compare" },
    (moved
      ? [
          ["now", "Before"],
          ["after", "After"],
        ]
      : [
          ["after", "Before"],
          ["now", "Now"],
        ]
    ).map(([id, label]) => {
      const b = h("button", { "aria-pressed": String(id === mode), onclick: () => flip(id) }, label);
      b.dataset.mode = id;
      return b;
    }),
  );
  const undo =
    moved &&
    r.moved > 0 &&
    h(
      "button",
      { disabled: true, onclick: () => confirmUndo({ run: r.run, undoable: r.moved }) },
      "Put everything back…",
    );
  const agents =
    r.moved > 0 &&
    h("button", { className: "quiet", onclick: (e) => logCard(e.currentTarget) }, "Where did it all go?");
  const next = h(
    "button",
    {
      className: "act",
      disabled: true,
      onclick: act(async () => {
        Object.assign(ui, { tab: "map", mode: "now", at: "" });
        if (ready) return render();
        await api("scan", {});
        await watch();
      }),
    },
    moved ? "Explore the new map" : "See the map",
  );
  const words = (text) =>
    h(
      "h1",
      { className: "stamp", "aria-label": text },
      text
        .split(" ")
        .map((w, i) =>
          h(
            "span",
            { "aria-hidden": "true", className: w === "shit" ? "pink" : "", style: { animationDelay: `${i * 90}ms` } },
            w,
          ),
        ),
    );
  const inPlace = (to) =>
    trip.lanes
      .filter((l) => l.to === to)
      .flatMap((l) => l.files)
      .sort((a, b) => b.size - a.size)
      .slice(0, 5)
      .map((x) => ({ path: x.dst, size: x.size, why: `was in ${soft(folderOf(x.src))}` }));
  const stats =
    moved &&
    all &&
    f &&
    [
      f.filed > 0 && [
        f.filed,
        "filed",
        (el) => {
          const rows = new Map();
          for (const l of trip.lanes)
            if (!ASIDE.includes(l.to)) rows.set(l.to, { n: (rows.get(l.to)?.n ?? 0) + l.n, kind: l.kind });
          card({
            title: files(f.filed) + " filed",
            line: "Each one in the folder the plan gave it.",
            heading: "Now in",
            from: el,
            parts: [...rows]
              .sort((a, b) => b[1].n - a[1].n)
              .map(([k, x]) => ({ name: groupName(k), kind: x.kind, value: n(x.n) })),
          });
        },
      ],
      f.dupes > 0 && [
        f.dupes,
        `extra ${f.dupes === 1 ? "copy" : "copies"}, ${size(f.dupeBytes)}`,
        (el) =>
          card({
            title: called(DUPES),
            line: `In the folder ${DUPES}: ${files(f.dupes)}, ${size(f.dupeBytes)}. One of each stayed in its place.`,
            from: el,
            list: inPlace(DUPES),
            note: "Look through them when you like. What you delete there is space you get back. A list in the folder names the copy that was kept.",
            actions: [copyPath(DUPES)],
          }),
      ],
      f.review > 0 && [
        f.review,
        "to review",
        (el) =>
          card({
            title: called(REVIEW),
            line: `In the folder ${REVIEW}: ${files(f.review)} that nothing could place with confidence.`,
            from: el,
            list: inPlace(REVIEW),
            note: "They kept the path they had, so you can sort them by hand.",
            actions: [copyPath(REVIEW)],
          }),
      ],
      f.clear > 0 && [
        f.clear,
        `set aside, ${size(f.clearBytes)}`,
        (el) =>
          card({
            title: called(CLEAR),
            line: `In the folder ${CLEAR}: ${files(f.clear)}, ${size(f.clearBytes)}. Only what you set aside.`,
            from: el,
            list: inPlace(CLEAR),
            note: "Still on the drive. Delete them there yourself when you are sure, and you have the space back.",
            actions: [copyPath(CLEAR)],
          }),
      ],
      [0, "deleted"],
    ].filter(Boolean);
  frame(
    h(
      "div",
      { className: "headline" },
      h(
        "div",
        {},
        all
          ? words(moved ? "Your shit is together." : "Everything is back.")
          : h("h1", {}, `${files(r.moved)} ${moved ? "moved" : "put back"}`),
        moved && all && f
          ? changes(f).map((c, i) =>
              h("p", { className: "change", style: { animationDelay: `${0.5 + i * 0.25}s` } }, c),
            )
          : h(
              "p",
              { className: "muted" },
              r.stopped
                ? `You stopped it part of the way. What was done so far stays done${moved ? ", and can be put back" : ""}.`
                : r.skippedCount
                  ? `${files(r.skippedCount)} stayed where ${r.skippedCount === 1 ? "it was" : "they were"}. The list below says why.`
                  : `${files(r.moved)} in the place ${r.moved === 1 ? "it" : "they"} had.`,
            ),
      ),
      h("div", { className: "row" }, agents, undo, next),
    ),
    h(
      "div",
      { className: "row between" },
      stats
        ? h(
            "div",
            { className: "stats" },
            stats.map(([x, what, open]) => {
              const num = h("b", { className: "num" }, "0");
              setTimeout(() => rise(num, x), 350);
              return open
                ? h("button", { onclick: (e) => open(e.currentTarget) }, num, h("span", {}, what))
                : h("div", {}, num, h("span", {}, what));
            }),
          )
        : h("span"),
      h("div", { className: "row" }, hint, tiles && flips),
    ),
    map,
    r.skippedCount > 0 &&
      h(
        "div",
        {},
        h("h2", {}, `${files(r.skippedCount)} stayed`),
        h(
          "div",
          { className: "scroll" },
          h(
            "table",
            {},
            h("thead", {}, h("tr", {}, h("th", {}, "File"), h("th", {}, "Why"))),
            h(
              "tbody",
              {},
              r.skipped.map((s) => h("tr", {}, h("td", { className: "path" }, soft(s.path)), h("td", {}, s.why))),
            ),
          ),
        ),
      ),
    r.emptyCount > 0 &&
      h(
        "details",
        {},
        h("summary", {}, `${n(r.emptyCount)} ${r.emptyCount === 1 ? "folder is" : "folders are"} empty now`),
        h(
          "p",
          { className: "muted" },
          "They were left in place. Remove them yourself if you like, but then do that after you are sure you will not put things back.",
        ),
        h(
          "ul",
          {},
          r.empty.map((p) => h("li", { className: "path" }, soft(p))),
        ),
      ),
  );
  for (const t of main.querySelectorAll("[role=tab]")) t.setAttribute("aria-selected", "false"); // this page is none of them
  tidy(moved && all);
  scrollTo(0, 0);
  const eye = new ResizeObserver(() => {
    if (!map.isConnected) return eye.disconnect();
    map.classList.add("still");
    draw();
  });
  eye.observe(map);
  if (tiles)
    setTimeout(
      () => {
        if (map.isConnected && mode !== last) flip(last);
      },
      calm ? 0 : 1100,
    );
  // The files are in place. The index still has to be made to match, and until then nothing else may start.
  const doors = [undo, next, ...main.querySelectorAll(".tabs button"), $("rescan"), $("home"), $("another")].filter(
    Boolean,
  );
  for (const b of doors) b.disabled = true;
  try {
    while ((await api("job")).state === "running") await wait(300);
    ui.state = await api("state");
    if (!tiles && ui.state.scan) {
      shown = (await api("map?mode=now")).tiles;
    }
    ready = Boolean(ui.state.scan);
    if (map.isConnected) draw();
  } finally {
    for (const b of doors) b.disabled = false;
    hint.remove();
  }
}

// ---- frame ----

function frame(...content) {
  document.body.classList.remove("home");
  tidy(ui.tab === "map" && ui.mode === "after");
  $("where").hidden = false;
  $("root").textContent = ui.state.root;
  document.title = `${ui.state.root} · GetMyShitTogether`;
  const tabs = h(
    "div",
    {
      className: "tabs",
      role: "tablist",
      onkeydown: (e) => {
        const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
        if (!step) return;
        const all = [...tabs.children],
          next = all[(all.indexOf(document.activeElement) + step + all.length) % all.length];
        next.focus();
      },
    },
    Object.entries(TABS).map(([id, label]) =>
      h(
        "button",
        {
          role: "tab",
          "data-tab": id,
          "aria-selected": String(ui.tab === id),
          tabIndex: ui.tab === id ? 0 : -1,
          onclick: act(async () => {
            if (id === "plan") return toPlan();
            ui.tab = id;
            await render();
          }),
        },
        label,
        ui.counts?.[id] && h("span", { className: "count num" }, ui.counts[id]),
      ),
    ),
  );
  main.replaceChildren(
    tabs,
    h("section", { className: "sheet", role: "tabpanel", "aria-label": TABS[ui.tab] }, ...content),
  );
}

/** What there is to do on each tab, on the tab itself. */
function count(id, text) {
  (ui.counts ??= {})[id] = text;
  const tab = main.querySelector(`[data-tab=${id}]`);
  if (tab) tab.replaceChildren(TABS[id], ...(text ? [h("span", { className: "count num" }, text)] : []));
}
/** The line at the bottom of a page: how it stands, and where to go from here. */
const verdict = (said, ...go) => h("div", { className: "verdict" }, said, h("div", { className: "row" }, go));
const toTab = (id, label, main) =>
  h(
    "button",
    {
      className: main ? "act" : "",
      onclick: act(async () => {
        ui.tab = id;
        await render();
        scrollTo(0, 0);
      }),
    },
    label,
  );

const blank = (title, text, ...more) =>
  h("div", { className: "blank" }, h("h2", {}, title), h("p", { className: "muted" }, text), ...more);

/** Whoever opens the plan sees one with their latest answers in it. */
async function toPlan(folder = ui.folder) {
  ui.tab = "plan";
  ui.folder = folder;
  if (!ui.state.canPlan || !(await api("plan")).stale) return render();
  await api("replan", {});
  await watch();
}

async function render() {
  shut?.();
  $("tip").hidden = true;
  await { map: renderMap, dupes: renderDupes, clear: renderClear, plan: renderPlan, history: renderHistory }[ui.tab]();
}

async function refresh() {
  ui.state = await api("state");
  if (ui.state.job.state === "running") {
    const name = ui.state.job.name;
    ui.work = name === "health" ? "pc" : name in AT || SPACE.includes(name) ? "code" : "";
    return watch();
  }
  if (!ui.state.root) return start();
  if (!ui.state.scan) return start();
  await render();
}

// ---- map ----

async function renderMap() {
  const s = ui.state.scan;
  if (!s.files) return frame(blank("Nothing in here", "This folder has no files that can be shown."));
  const [data, plan, units, spare] = await Promise.all([
    api(`map?${query({ mode: ui.mode, at: ui.at })}`),
    api("plan"),
    api("units"),
    api("clear?most=1"),
  ]);
  const maybe = spare.groups.reduce((a, g) => a + g.bytes, 0) - spare.keep.bytes;
  const canPlan = ui.state.canPlan;
  ui.counts = canPlan
    ? {
        dupes: plan.dupes.n > 0 && n(plan.dupes.n),
        clear: maybe > 0 && size(maybe),
        plan: plan.moves > 0 && n(plan.moves),
      }
    : {};
  const rest = !ui.at && !ui.state.old && ui.state.uncounted > Math.max(1e9, s.bytes / 100) ? ui.state.uncounted : 0; // so that the map is as big as the drive
  if (rest)
    data.tiles.push({
      now: [NOWHERE, "", ""],
      after: [NOWHERE, "", ""],
      kind: "unknown",
      dupe: false,
      bytes: rest,
      n: 0,
    });
  const box = h("div", { className: "map still" });
  const about = h("p", { className: "muted" });
  const say = () => {
    about.textContent =
      ui.mode === "after"
        ? "This is how it would look. Nothing has moved yet."
        : `${plan.moves && canPlan ? `${files(s.files)}, ` : ""}${size(s.bytes)}. ${plan.dupes.n ? `${size(plan.dupes.bytes)} of it is extra copies, shown with stripes. ` : canPlan ? "No extra copies found. " : ""}` +
          (s.units ? `${n(s.units)} ${s.units === 1 ? "project stays" : "projects and apps stay"} whole.` : "") +
          (s.closedBytes > 1e6 ? ` ${size(s.closedBytes)} is system or hidden, never touched.` : "") +
          (rest ? ` ${size(rest)} was not counted: click that block to see why.` : "") +
          (s.unreadable ? ` ${n(s.unreadable)} places could not be read.` : "") +
          " Point at a block for its name.";
  };
  const flip = act(async (mode) => {
    if (mode === ui.mode) return;
    ui.mode = mode;
    tidy(mode === "after");
    if (ui.at) {
      ui.at = "";
      return renderMap();
    }
    for (const b of modes.children) b.setAttribute("aria-pressed", String(b.dataset.mode === mode));
    say();
    box.classList.remove("still");
    draw();
  });
  const modes = h(
    "div",
    { className: "switch", role: "group", "aria-label": "Show the drive" },
    [
      ["now", "Now"],
      ["after", "After"],
    ].map(([id, label]) => {
      const b = h(
        "button",
        { "aria-pressed": String(ui.mode === id), disabled: !plan.planned || !canPlan, onclick: () => flip(id) },
        label,
      );
      b.dataset.mode = id;
      return b;
    }),
  );
  const into = act(async (at) => {
    ui.at = at;
    await renderMap();
  });
  const parts = ui.at ? ui.at.split("/") : [];
  const crumbs = h(
    "nav",
    { className: "crumbs", "aria-label": "Where the map is" },
    parts.length > 0 && h("button", { className: "quiet", onclick: () => into("") }, "Whole place"),
    parts.map((p, i) => [
      h("span", { className: "muted" }, "/"),
      i === parts.length - 1
        ? h("b", { style: { padding: "0 8px" } }, p)
        : h("button", { className: "quiet", onclick: () => into(parts.slice(0, i + 1).join("/")) }, p),
    ]),
  );
  const kept = plan.alone.find((f) => f === "." || `${ui.at}/`.toLowerCase().startsWith(`${f}/`.toLowerCase()));
  const kinds = Object.keys(KINDS).filter((k) => data.tiles.some((t) => t.kind === k));
  const draw = () =>
    drawMap(box, data.tiles, {
      mode: ui.mode,
      at: ui.at,
      into,
      click: true,
      route: plan.planned && !ui.at,
      planned: plan.planned,
    });
  say();
  frame(
    h(
      "div",
      { className: "headline" },
      h(
        "div",
        {},
        h(
          "h1",
          {},
          plan.moves && canPlan
            ? `${n(plan.moves)} of ${files(s.files)} ${plan.moves === 1 ? "has" : "have"} a better place`
            : files(s.files),
        ),
        about,
      ),
      h(
        "div",
        { className: "row" },
        canPlan &&
          maybe > 50e6 &&
          !ui.at &&
          h(
            "button",
            {
              onclick: act(async () => {
                ui.tab = "clear";
                await render();
              }),
            },
            `Look at ${size(maybe)} you may not need`,
          ),
        canPlan ? modes : null,
        !canPlan && h("button", { className: "act", onclick: act(() => toPlan()) }, "Sort a part of it"),
        canPlan && plan.moves > 0 && h("button", { className: "act", onclick: act(() => toPlan()) }, "Read the plan"),
      ),
    ),
    ui.state.old &&
      h(
        "div",
        { className: "stale" },
        "This scan is from an older version, which left the system and hidden folders off the map and did not look inside projects.",
        h(
          "button",
          {
            className: "act",
            onclick: act(async () => {
              await api("scan", {});
              await watch();
            }),
          },
          "Scan again",
        ),
      ),
    ui.at &&
      h(
        "div",
        { className: "row", style: { justifyContent: "space-between" } },
        crumbs,
        canPlan &&
          ui.mode === "now" &&
          !ASIDE.includes(parts[0]) &&
          !data.tiles.every((t) => STILL.includes(t.kind)) &&
          (kept
            ? h(
                "div",
                { className: "row" },
                h(
                  "span",
                  { className: "muted" },
                  ui.at.toLowerCase() === kept.toLowerCase()
                    ? "Left alone. Nothing in here moves."
                    : `Left alone, with all of ${kept}.`,
                ),
                h("button", { onclick: act(() => leave(kept, false)) }, "Sort it after all"),
              )
            : h("button", { onclick: act(() => leave(ui.at)) }, "Leave this folder alone")),
      ),
    h(
      "div",
      { className: "legend" },
      kinds.map((k) => h("span", {}, h("i", { className: "key", style: { background: `var(--${k})` } }), KINDS[k])),
      data.tiles.some((t) => t.dupe) &&
        h(
          "span",
          {},
          h("i", { className: "key dupe", style: { backgroundColor: "var(--other)" } }),
          "Stripes: extra copies",
        ),
    ),
    box,
    h(
      "p",
      { className: "muted" },
      "The bigger the block, the more room it takes. Click a block to see what is in it, or a name to go into that folder.",
    ),
    h("details", {}, h("summary", {}, "Show as a list"), tileTable(data.tiles, into)),
    units.units.length > 0 &&
      h(
        "details",
        {},
        h("summary", {}, "What stays whole, and why"),
        h(
          "div",
          { className: "scroll" },
          h(
            "table",
            {},
            h(
              "thead",
              {},
              h(
                "tr",
                {},
                h("th", {}, "Folder"),
                h("th", {}, "Why"),
                h("th", { className: "r" }, "Files"),
                h("th", { className: "r" }, "Size"),
              ),
            ),
            h(
              "tbody",
              {},
              units.units.map((u) =>
                h(
                  "tr",
                  {},
                  h("td", { className: "path" }, soft(u.path)),
                  h("td", {}, u.why),
                  h("td", { className: "r num" }, n(u.count)),
                  h("td", { className: "r num" }, size(u.size)),
                ),
              ),
            ),
          ),
        ),
      ),
  );
  draw();
  requestAnimationFrame(() => box.classList.remove("still"));
  resize.disconnect();
  resize.observe(box);
  resize.draw = () => {
    box.classList.add("still");
    draw();
  };
}
const resize = new ResizeObserver(() => resize.draw?.());

function tileTable(tiles, into) {
  const groups = new Map();
  for (const t of tiles) {
    const name = t[ui.mode][0],
      g = groups.get(name) ?? { n: 0, bytes: 0 };
    g.n += t.n;
    g.bytes += t.bytes;
    groups.set(name, g);
  }
  return h(
    "div",
    { className: "scroll" },
    h(
      "table",
      {},
      h(
        "thead",
        {},
        h("tr", {}, h("th", {}, "Folder"), h("th", { className: "r" }, "Files"), h("th", { className: "r" }, "Size")),
      ),
      h(
        "tbody",
        {},
        [...groups]
          .sort((a, b) => b[1].bytes - a[1].bytes)
          .map(([name, g]) =>
            h(
              "tr",
              {},
              h(
                "td",
                {},
                name && name !== "…" && name !== NOWHERE
                  ? h(
                      "button",
                      {
                        className: "quiet",
                        style: { padding: 0, minHeight: 0 },
                        onclick: () => into((ui.at ? ui.at + "/" : "") + name),
                      },
                      groupName(name),
                    )
                  : groupName(name),
              ),
              h("td", { className: "r num" }, n(g.n)),
              h("td", { className: "r num" }, size(g.bytes)),
            ),
          ),
      ),
    ),
  );
}
const groupName = (g) => (g === "" ? "Loose files" : g === "…" ? "The rest" : called(g));
/** Does a label fit in a block? A cut-off word helps nobody. */
const fits = (label, w, px = 7.4) => label.length * px + 18 <= w;

/** click: blocks open the card. route: the blocks know both places, so the tip can name the other one.
 *  look: the state of the drive to look a block up in, if not the one that is drawn. */
function drawMap(
  box,
  tiles,
  { mode, at = "", into = null, click = false, route = false, planned = false, look = mode },
) {
  const W = box.clientWidth,
    H = box.clientHeight;
  if (!W || !H) return;
  const old = new Map([...box.children].map((c) => [c.dataset.key, c]));
  const place = (el, r) =>
    Object.assign(el.style, {
      transform: `translate(${r.x}px,${r.y}px)`,
      width: `${Math.max(0, r.w)}px`,
      height: `${Math.max(0, r.h)}px`,
    });
  const keep = new Set();
  const groups = new Map();
  tiles.forEach((t) => {
    const g = t[mode][0];
    if (!groups.has(g)) groups.set(g, { name: g, bytes: 0, n: 0, tiles: [] });
    const group = groups.get(g);
    group.bytes += t.bytes;
    group.n += t.n;
    group.tiles.push({ ...t, i: idOf(t) });
  });
  const total = [...groups.values()].reduce((a, g) => a + g.bytes, 0);
  // Folders too small to read share one block. The rest are drawn large enough for a name.
  const small = [...groups.values()]
    .sort((a, b) => b.bytes - a.bytes)
    .filter((g, i) => g.bytes < total / (g.name ? 150 : 1000) && g.name[0] !== "_" && (groups.size < 40 || i >= 16));
  if (small.length > 1) {
    for (const g of small) groups.delete(g.name);
    const g = groups.get("…") ?? { name: "…", bytes: 0, n: 0, tiles: [] };
    g.names = small.map((s) => groupName(s.name));
    for (const s of small) {
      g.bytes += s.bytes;
      g.n += s.n;
      g.tiles.push(...s.tiles);
    }
    groups.set("…", g);
  }
  const list = [...groups.values()],
    least = 11000 / (W * H);
  for (const { item: g, ...r } of layout(list, (x) => Math.max(x.bytes, total * Math.min(least, 0.5 / list.length)), {
    x: 0,
    y: 0,
    w: W,
    h: H,
  })) {
    const canOpen = Boolean(into && g.name && g.name !== "…" && g.name !== NOWHERE);
    const key = `g:${g.name}`;
    keep.add(key);
    let el = old.get(key);
    if (!el) {
      el = h("div", { className: "group" }, h("button", {}));
      el.dataset.key = key;
      el.style.opacity = 0;
      box.prepend(el);
      requestAnimationFrame(() => {
        el.style.opacity = 1;
      });
    }
    el.dataset.top = g.name;
    const roomy = r.h > 40 && r.w > 44,
      gap = 3;
    const head = el.firstChild;
    head.hidden = !roomy;
    head.disabled = !canOpen;
    head.classList.toggle("tight", !fits(groupName(g.name), r.w, 8.4));
    head.replaceChildren(
      groupName(g.name),
      fits(groupName(g.name) + size(g.bytes), r.w, 8.4) ? h("span", { className: "num" }, size(g.bytes)) : "",
    );
    head.onclick = () => into((at ? at + "/" : "") + g.name);
    const top = roomy ? 27 : 0;
    place(el, { x: r.x + gap / 2, y: r.y + gap / 2, w: r.w - gap, h: r.h - gap });
    const pad = roomy ? 4 : 0;
    const inner = { x: r.x + gap / 2 + pad, y: r.y + gap / 2 + top, w: r.w - gap - 2 * pad, h: r.h - gap - top - pad };
    for (const { item: t, name, cell, first, ...q } of nest(g, inner)) {
      const where = t[mode].filter((x) => x && x !== "…");
      const paint = (key, r, bytes, label, extra = "") => {
        keep.add(key);
        let tile = old.get(key);
        if (!tile) {
          tile = h("div", { "aria-hidden": "true" }, h("b"), h("span", { className: "num" }));
          tile.dataset.key = key;
          box.append(tile);
        }
        tile.dataset.top = g.name;
        const w = r.w - 2,
          hh = r.h - 2;
        tile.className = `tile${t.dupe ? " dupe" : ""}${click ? " open" : ""}${extra}`;
        Object.assign(tile.style, {
          backgroundColor: `var(--${t.kind})`,
          color: `var(--on-${t.kind})`,
          padding: w < 24 || hh < 18 ? 0 : "",
        });
        tile.children[0].textContent = label;
        tile.children[1].textContent = size(bytes);
        tile.children[0].hidden = !label || !fits(label, w) || hh < 28;
        tile.children[1].hidden = tile.children[0].hidden || !fits(size(bytes), w) || hh < 48;
        place(tile, { x: r.x + 1, y: r.y + 1, w, h: hh });
        const folder = canOpen ? [at, ...where].filter(Boolean).join("/") : "";
        const title =
          g.name === "…"
            ? groupName("…")
            : [at, cell.peek?.at ?? where.join("/")].filter(Boolean).join("/") || groupName("");
        tile.onclick = click
          ? act(() =>
              openBlock(
                {
                  title,
                  folder,
                  kind: t.kind,
                  dupe: t.dupe,
                  n: cell.n,
                  bytes: cell.bytes,
                  names: g.names,
                  peek: cell.peek && { ...cell.peek, at: [at, cell.peek.at].filter(Boolean).join("/") },
                },
                { mode: look, into, planned, from: tile },
              ),
            )
          : null;
        tile.ondblclick = folder
          ? () => {
              shut?.();
              into(folder);
            }
          : null;
        tile.onpointermove = (e) =>
          tip(
            e,
            title,
            `${t.dupe ? `${n(cell.n)} extra ${cell.n === 1 ? "copy" : "copies"}` : things(cell.n, t.kind)}, ${size(cell.bytes)}`,
            route && !STILL.includes(t.kind) ? other(cell.tiles) : "",
          );
        tile.onpointerleave = () => {
          $("tip").hidden = true;
        };
      };
      const whole = cell.pieces === 1;
      paint(
        `t:${t.i}`,
        whole ? q : { x: q.x + 0.6, y: q.y + 0.6, w: q.w - 1.2, h: q.h - 1.2 },
        t.bytes,
        whole ? name : "",
      );
      // Files that come from many places and end in one are one block: it covers its pieces once they have landed.
      if (first && !whole) paint(`c:${mode}:${at}/${g.name}/${cell.key}`, cell, cell.bytes, name, " cover");
    }
  }
  for (const [k, el] of old) if (!keep.has(k)) el.remove();

  /** Where a block goes, or where it came from. */
  function other(list) {
    const far = mode === "now" ? "after" : "now",
      name = (t, m) =>
        t[m]
          .slice(0, ASIDE.includes(t[m][0]) ? 1 : 2)
          .filter((x) => x && x !== "…")
          .join("/") || "Top folder";
    if (list.every((t) => name(t, "now") === name(t, "after"))) return "Stays here";
    const places = [...new Set(list.map((t) => name(t, far)))];
    return `${mode === "now" ? "Goes to" : "From"} ${places.length === 1 ? places[0] : `${places.length} places`}`;
  }

  /** The tiles of a group, gathered by the folder they are in. A folder with room for it gets a heading. */
  function nest(g, inner) {
    const subs = new Map(),
      third = (t) => `${t[mode][2]}|${t.kind}|${t.dupe}`;
    const count = (list, key) => new Set(list.map(key)).size;
    // No room for the folders inside: then one block for each kind of file.
    const flat =
      g.name === "…" || (inner.w * inner.h) / count(g.tiles, (t) => `${t[mode][1]}|${t.kind}|${t.dupe}`) < 3600;
    for (const t of g.tiles) {
      const s = flat ? "" : t[mode][1];
      if (!subs.has(s)) subs.set(s, { name: s, bytes: 0, tiles: [] });
      subs.get(s).bytes += t.bytes;
      subs.get(s).tiles.push(t);
    }
    return layout([...subs.values()], (s) => s.bytes, inner).flatMap(({ item: s, ...r }) => {
      const label = s.name === "…" ? "Many small things" : s.name;
      const deep = !flat && (r.w * r.h) / count(s.tiles, third) >= 2600;
      const headed = s.name && deep && count(s.tiles, third) > 1 && r.w > 90 && r.h > 64;
      if (headed) {
        const key = `s:${g.name}/${s.name}`;
        keep.add(key);
        let el = old.get(key);
        if (!el) {
          el = h("div", { className: "sub" }, h("button", {}));
          el.dataset.key = key;
          el.style.opacity = 0;
          box.append(el);
          requestAnimationFrame(() => {
            el.style.opacity = 1;
          });
        }
        el.dataset.top = g.name;
        el.firstChild.replaceChildren(label, h("span", { className: "num" }, size(s.bytes)));
        el.firstChild.onclick = () => into?.([at, g.name, s.name].filter(Boolean).join("/"));
        place(el, { x: r.x + 1, y: r.y + 1, w: r.w - 2, h: r.h - 2 });
        r = { x: r.x + 3, y: r.y + 25, w: r.w - 6, h: r.h - 28 };
      }
      const cells = new Map();
      for (const t of s.tiles) {
        const key = deep ? third(t) : `|${t.kind}|${t.dupe}`;
        if (!cells.has(key)) cells.set(key, { key: `${s.name}/${key}`, tiles: [], bytes: 0, n: 0 });
        const c = cells.get(key);
        c.tiles.push(t);
        c.bytes += t.bytes;
        c.n += t.n;
      }
      return layout([...cells.values()], (c) => c.bytes, r).flatMap(({ item: c, ...q }) => {
        const cell = {
            ...q,
            key: c.key,
            bytes: c.bytes,
            n: c.n,
            pieces: c.tiles.length,
            tiles: c.tiles,
            peek: peekAt(g, s, flat, deep ? c.tiles[0][mode][2] : null),
          },
          inside = deep ? c.tiles[0][mode][2] : "";
        return layout(c.tiles, (t) => t.bytes, q).map(({ item, ...piece }, i) => ({
          item,
          ...piece,
          cell,
          first: i === 0,
          name: (headed ? inside : (cells.size > 1 && inside) || label) || SHORT[item.kind],
        }));
      });
    });
  }
}

/** Which files a block stands for: all under a folder, or only those directly in it. */
function peekAt(g, s, flat, third) {
  if (g.name === "…" || s.name === "…" || g.name === NOWHERE) return null;
  if (!g.name) return { at: "", direct: true };
  if (flat) return { at: g.name, direct: false };
  if (!s.name) return { at: g.name, direct: true };
  if (third === null) return { at: `${g.name}/${s.name}`, direct: false };
  return third ? { at: `${g.name}/${s.name}/${third}`, direct: false } : { at: `${g.name}/${s.name}`, direct: true };
}

function tip(e, title, text, more) {
  const t = $("tip");
  t.replaceChildren(...[h("b", {}, title), h("br"), text, more && h("br"), more].filter(Boolean));
  t.hidden = false;
  const r = t.getBoundingClientRect();
  t.style.transform = `translate(${Math.max(8, Math.min(e.clientX + 14, innerWidth - r.width - 8))}px,${e.clientY + 18 + r.height > innerHeight ? e.clientY - r.height - 12 : e.clientY + 18}px)`;
}

// ---- duplicates ----

/** Two questions on one page: the same file twice, and photos that only look the same. */
const twinsSwitch = () =>
  h(
    "div",
    { className: "switch", role: "group", "aria-label": "What to compare" },
    [
      ["file", "Same file"],
      ["look", "Similar photos"],
    ].map(([id, label]) =>
      h(
        "button",
        {
          "aria-pressed": String(ui.twins === id),
          onclick: act(async () => {
            ui.twins = id;
            await render();
          }),
        },
        label,
      ),
    ),
  );

async function renderDupes() {
  if (ui.twins === "look") return renderAlike();
  const ask = (offset = 0) => api(`dupes?${query({ offset, find: ui.seek ?? "" })}`);
  const d = await ask(),
    canPlan = ui.state.canPlan,
    only = !d.copies && d.also > 0,
    s = ui.state.scan;
  const rest = (s.whole ?? 0) + (s.closed ?? 0) || s.files - d.looked;
  const scope =
    rest > d.looked / 10
      ? ` ${files(d.looked)} of your own were compared. The other ${n(rest)} are in projects, apps and system folders, where copies are normal.`
      : "";
  if (!d.all)
    return frame(
      h("div", {}, twinsSwitch()),
      blank("No duplicates", `Every file that was compared is the only one of its kind.${scope}`),
    );
  const list = h("div", { className: "copies" }),
    more = h("button", {}, "Show more"),
    none = h("p", { className: "muted", role: "status" });
  const said = h("p", { className: "num", role: "status" }),
    see = h("button", { onclick: act(() => toPlan(DUPES)) }, "See them in the plan");
  const say = (x) => {
    said.replaceChildren(
      h(
        "b",
        {},
        x.n
          ? `${n(x.n)} extra ${x.n === 1 ? "copy moves" : "copies move"} out with the plan, ${size(x.bytes)}`
          : "Every copy stays",
      ),
      h("span", { className: "muted" }, " · one of each stays"),
    );
    see.hidden = !x.n;
    count("dupes", x.n > 0 && n(x.n));
  };
  const now = { ...d.aside },
    changed = (by, bytes) => {
      now.n += by;
      now.bytes += bytes;
      say(now);
    };
  const add = (page, fresh) => {
    if (fresh) list.replaceChildren();
    list.append(...page.groups.map((g) => copySet(g, changed)));
    more.hidden = list.children.length >= page.total;
    none.textContent = page.total ? "" : "No copy has that in its name or folder.";
  };
  more.onclick = act(async () => add(await ask(list.children.length)));
  let timer;
  const seek = h("input", {
    type: "search",
    placeholder: "Find a copy or a folder",
    "aria-label": "Find a copy, by its name or folder",
    value: ui.seek ?? "",
    oninput: (e) => {
      ui.seek = e.target.value;
      clearTimeout(timer);
      timer = setTimeout(
        act(async () => add(await ask(), true)),
        250,
      );
    },
  });
  const rule =
    canPlan &&
    d.places.length > 0 &&
    h(
      "select",
      {
        "aria-label": "Keep the copies in this folder",
        onchange: act(async (e) => {
          const folder = e.target.value;
          if (!folder) return;
          const { before } = await api("keepin", { folder });
          await renderDupes();
          toast(`${n(before.sets)} ${before.sets === 1 ? "set keeps" : "sets keep"} the copy in ${folder}.`, {
            back: async () => {
              await api("keepers", { before });
              await renderDupes();
            },
          });
        }),
      },
      h("option", { value: "" }, "Choose a folder…"),
      d.places.map((x) => h("option", { value: x.folder }, `${x.folder} (${n(x.n)})`)),
    );
  frame(
    h("div", {}, twinsSwitch()),
    h(
      "div",
      { className: "headline" },
      h(
        "div",
        {},
        h(
          "h1",
          {},
          only
            ? `${n(d.also)} ${d.also === 1 ? "copy" : "copies"}, ${size(d.alsoBytes)}`
            : `${n(d.copies)} extra ${d.copies === 1 ? "copy" : "copies"}, ${size(d.waste)}`,
        ),
        h(
          "p",
          { className: "muted" },
          `${!canPlan ? "This drive runs the computer, so here you can only look." : only ? "They are all in folders with a name, so they stay unless you move them out." : `Exactly the same file, more than once, so one of each is enough and the choice is made for you. Change what you like. The others go to the folder ${DUPES} on your drive and you empty that yourself.${d.also ? ` ${n(d.also)} more ${d.also === 1 ? "copy stays, as it is in a folder" : "copies stay, as they are in folders"} with a name.` : ""}`}${scope}`,
        ),
      ),
      !canPlan && h("button", { className: "act", onclick: act(() => toPlan()) }, "Sort a part of it"),
    ),
    h(
      "div",
      { className: "row between tools" },
      rule ? h("label", { className: "row" }, h("span", {}, "Always keep the one in"), rule) : h("span"),
      seek,
    ),
    none,
    list,
    h("div", {}, more),
    canPlan && verdict(said, see, toTab("clear", "Next: Clear out", true)),
  );
  add(d);
  say(now);
}

/** What is in a file, when it comes into view. The copies of a set are the same, so one picture will do. */
const eye = new IntersectionObserver(
  (seen) => {
    for (const s of seen)
      if (s.isIntersecting) {
        eye.unobserve(s.target);
        s.target.show();
      }
  },
  { rootMargin: "400px" },
);
function preview(g) {
  const ext = (leaf(g.keep).match(/\.([^.]{1,5})$/)?.[1] ?? "file").toUpperCase();
  const sheet = h("b", { style: { background: `var(--${g.kind})`, color: `var(--on-${g.kind})` } }, ext);
  const look = h(
    "button",
    {
      className: "look",
      disabled: true,
      "aria-label": `See ${leaf(g.keep)} bigger`,
      onclick: act(async () => {
        await api(`picture?${query({ path: g.keep, side: 1400, asked: 1 })}`); // says so when there is none
        bigger({ items: [{ path: g.keep, size: g.size }] }, 0);
      }),
    },
    sheet,
  );
  if (!["photo", "video", "document"].includes(g.kind)) return look;
  if (/^(MP4|MOV|M4V|MKV|AVI|WMV|WEBM|PDF|DOCX|XLSX|PPTX)$/.test(ext) && /Windows/.test(navigator.userAgent)) {
    look.disabled = false;
    look.title = "Click to see what is in it";
  }
  look.show = () =>
    api(`picture?${query({ path: g.keep })}`).then(
      (p) => {
        look.replaceChildren(h("img", { alt: "", src: p.src }));
        look.disabled = false;
      },
      () => {},
    );
  eye.observe(look);
  return look;
}

function copySet(g, changed) {
  const all = [g.keep, ...g.extra, ...g.also],
    canPlan = ui.state.canPlan;
  let first = g.keep,
    kept = new Set([g.keep, ...g.also, ...g.stay]);
  const rows = all.map((p) => {
    const el = h(
      "div",
      { className: "copy" },
      h("span", { className: "path" }, soft(p)),
      canPlan &&
        decide(
          p,
          (to) => {
            const next = new Set(kept);
            if (to === "keep") next.add(p);
            else next.delete(p);
            if (!next.size) next.add(all.find((x) => x !== p)); // one always stays: then it is the next one
            return save(next);
          },
          "Move out",
        ),
    );
    el.paint = () =>
      canPlan &&
      el.lastChild.set(
        kept.has(p) ? "keep" : "aside",
        !kept.has(p)
          ? `Goes to “${CALLED[DUPES]}”`
          : p === first
            ? "Stays: the one to keep"
            : g.also.includes(p)
              ? "Stays: a folder with a name"
              : "Stays too",
      );
    return el;
  });
  const save = async (next) => {
    const keep = [...(next.has(first) ? [first] : []), ...[...next].filter((p) => p !== first)],
      before = all.length - kept.size;
    await api("keep", { group: all, keep });
    [first] = keep;
    kept = next;
    paint();
    changed(all.length - kept.size - before, (all.length - kept.size - before) * g.size);
  };
  let was = null;
  const every =
    canPlan &&
    h("button", {
      onclick: act(async () => {
        const back = was;
        was = back ? null : new Set(kept);
        await save(back ?? new Set(all));
      }),
    });
  const paint = () => {
    for (const r of rows) r.paint();
    if (kept.size < all.length) was = null;
    if (every) {
      every.hidden = kept.size === all.length && !was;
      every.textContent = was ? "Take that back" : all.length === 2 ? "Keep both" : `Keep all ${all.length}`;
    }
  };
  paint();
  return h(
    "section",
    { className: "copyset", "aria-label": leaf(g.keep) },
    h(
      "div",
      { className: "pair" },
      preview(g),
      h(
        "div",
        {},
        h(
          "header",
          {},
          h("span", { className: "path" }, leaf(g.keep)),
          h(
            "span",
            { className: "row num muted", style: { fontWeight: 400, whiteSpace: "nowrap" } },
            `${all.length} × ${size(g.size)}`,
            every,
          ),
        ),
        rows,
      ),
    ),
  );
}

/** Photos that look the same. The tool shows them side by side and has no opinion, apart from which one is the biggest. */
async function renderAlike() {
  const d = await api("alike"),
    top = h("div", {}, twinsSwitch());
  if (!d.ready)
    return frame(
      top,
      blank(
        "One part is missing",
        'To look at photos the tool needs a reader for pictures. Install it with: pip install "getmyshittogether[photos,scans]", then start the tool again.',
      ),
    );
  if (!d.photos)
    return frame(
      top,
      blank(
        "No photos to compare",
        "Photos in projects, in synced folders and in folders you left alone are not looked at.",
      ),
    );
  const search = (label, main) =>
    h(
      "button",
      {
        className: main ? "act" : "",
        onclick: act(async () => {
          await api("alike", { films: ui.films === true });
          await watch();
        }),
      },
      label,
    );
  const withFilms =
    d.films > 1 &&
    d.newFilms > 0 &&
    h(
      "label",
      { className: "tick" },
      h("input", {
        type: "checkbox",
        checked: ui.films === true,
        onchange: (e) => {
          ui.films = e.target.checked;
        },
      }),
      h("span", {}, `Look at the films too (${n(d.films)}). This takes longer, and it finds about half of the copies.`),
    );
  const unread = d.unread > 0 && ` ${things(d.unread, "photo")} from an iPhone (HEIC) cannot be read here.`;
  if (!d.last)
    return frame(
      top,
      blank(
        "Find photos that look the same",
        `A smaller copy, one that a chat app saved again, or several shots of one moment. Every photo has to be opened once: ${n(d.photos)} here, ${size(d.newBytes)}.${d.new > 5000 ? " On a hard disk that can take an hour or more. You can stop at any time and go on later." : ""}${unread || ""}`,
        h("div", { className: "stack" }, withFilms, search("Look at the photos", true)),
      ),
    );
  const again =
    (d.new > 0 || withFilms) &&
    h(
      "div",
      { className: "stale" },
      h(
        "div",
        { className: "stack grow" },
        d.new > 0 && h("span", {}, `${n(d.new)} ${d.new === 1 ? "photo was" : "photos were"} not looked at yet.`),
        withFilms,
      ),
      search(d.new > 0 ? "Look at the rest" : "Look again"),
    );
  if (!d.total)
    return frame(
      top,
      again,
      blank(
        "No two photos look the same",
        `${n(d.last.photos)} photos${d.last.films ? ` and ${n(d.last.films)} films` : ""} were compared.${unread || ""}`,
      ),
    );

  const said = h("p", { className: "num", role: "status" }),
    go = h("button", { onclick: act(() => toPlan(CLEAR)) }, "See them in the plan");
  const say = (now) => {
    said.replaceChildren(
      h("b", {}, now.discard.n ? `${n(now.discard.n)} set aside, ${size(now.discard.bytes)}` : "Nothing set aside yet"),
      h(
        "span",
        { className: "muted" },
        ` · ${n(now.open)} ${now.open === 1 ? "set undecided, so it stays" : "sets undecided, so they stay"}`,
      ),
    );
    go.hidden = !now.discard.n;
  };
  const now = { discard: d.discard, open: d.open };
  const shots = (g) => {
    const total = () => {
      const out = g.items.filter((i) => i.choice === "discard");
      return {
        n: out.length,
        bytes: out.reduce((a, i) => a + i.size, 0),
        open: g.items.some((i) => !i.choice) ? 1 : 0,
      };
    };
    // Pressed again, the answer is taken back. One of them always stays.
    const pick = async (item, to, again) => {
      const kept = g.items.filter((i) => i.choice === "keep"),
        others = (list) => list.filter((i) => i !== item);
      if (again && (to === "aside" || kept.length === 1)) return answer(null);
      if (to === "keep") return answer(again ? others(kept) : [...kept, item]);
      const rest = others(kept.length ? kept : g.items);
      await answer(rest.length ? rest : others(g.items).slice(0, 1));
    };
    const answer = async (keep) => {
      const before = total();
      await api("pick", { group: g.items.map((i) => i.path), keep: keep && keep.map((i) => i.path) });
      for (const i of g.items) i.choice = keep ? (keep.includes(i) ? "keep" : "discard") : null;
      const after = total();
      now.discard = { n: now.discard.n + after.n - before.n, bytes: now.discard.bytes + after.bytes - before.bytes };
      now.open += after.open - before.open;
      paint();
      say(now);
    };
    const tiles = g.items.map((i, at) => {
      const img = h("img", { alt: "", width: i.w, height: i.h, decoding: "async" });
      img.show = () =>
        api(`picture?${query({ path: i.path })}`).then(
          (p) => {
            img.src = p.src;
          },
          () => {
            img.replaceWith(h("span", { className: "nopic muted" }, "Cannot be shown"));
          },
        );
      eye.observe(img);
      const use = decide(leaf(i.path), (to, again) => pick(i, to, again));
      const el = h(
        "li",
        {},
        h(
          "button",
          { className: "look", "aria-label": `See ${leaf(i.path)} bigger`, onclick: () => bigger(g, at) },
          img,
        ),
        h(
          "div",
          {},
          h("b", { className: "num" }, `${i.w} × ${i.h}`),
          h("span", { className: "num muted" }, ` · ${size(i.size)}`),
          at === 0 && g.items.some((o) => o.w * o.h < i.w * i.h) && h("span", { className: "muted" }, " · the biggest"),
          i.crop && h("span", { className: "muted" }, " · a part of the first one"),
        ),
        h("small", { className: "path muted" }, soft(i.path)),
        use,
      );
      el.paint = () => {
        el.dataset.choice = i.choice ?? "";
        use.set(i.choice === "discard" ? "aside" : i.choice);
      };
      return el;
    });
    const all = h("button", {
      onclick: act(async () => answer(g.items.every((i) => i.choice === "keep") ? null : g.items)),
    });
    const paint = () => {
      tiles.forEach((t) => t.paint());
      all.textContent = g.items.every((i) => i.choice === "keep")
        ? "Take that back"
        : g.items.length === 2
          ? "Keep both"
          : `Keep all ${g.items.length}`;
    };
    paint();
    return h(
      "section",
      { className: "copyset shots" },
      h(
        "header",
        {},
        h(
          "span",
          {},
          g.film
            ? `Films of the same length, ${long(g.ms)}`
            : g.moment
              ? `Taken ${apart(g.apart)} apart`
              : g.items.some((i) => i.crop)
                ? "Look the same, and one is cropped"
                : "Look the same",
          h(
            "span",
            { className: "muted hint" },
            g.items.length === 2
              ? "If you keep one, the other is set aside"
              : "If you keep one, the others are set aside",
          ),
        ),
        all,
      ),
      h("ul", {}, tiles),
    );
  };
  const list = h("div", { className: "copies" }),
    more = h("button", {}, "Show more");
  const add = (page) => {
    list.append(...page.groups.map(shots));
    more.hidden = list.children.length >= page.total;
  };
  more.onclick = act(async () => add(await api(`alike?offset=${list.children.length}`)));
  frame(
    top,
    h(
      "div",
      { className: "headline" },
      h(
        "div",
        {},
        h(
          "h1",
          {},
          `${n(d.total)} ${d.total === 1 ? "set" : "sets"} of similar photos${d.last.films ? " and films" : ""}`,
        ),
        h(
          "p",
          { className: "muted" },
          `They look the same but are not the same file, so nothing is chosen for you: look before you choose. What you set aside goes to the folder ${CLEAR} on your drive when you carry out the plan. A set you did not decide on stays.${unread || ""}`,
        ),
      ),
    ),
    again,
    list,
    h("div", {}, more),
    verdict(said, go, toTab("clear", "Next: Clear out", true)),
  );
  add(d);
  say(now);
}
const long = (ms) => {
  const s = Math.round(ms / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};
const apart = (s) =>
  s < 120
    ? `${s} ${s === 1 ? "second" : "seconds"}`
    : s < 7200
      ? `${Math.round(s / 60)} minutes`
      : s < 172800
        ? `${Math.round(s / 3600)} hours`
        : `${n(Math.round(s / 86400))} days`;

/** One photo at a time, in the same place: small differences show best when one replaces the other. */
function bigger(g, at) {
  const img = h("img", { alt: "" }),
    what = h("p", { className: "num" }),
    where = h("p", { className: "path muted" }),
    got = {};
  const show = act(async (to) => {
    at = (to + g.items.length) % g.items.length;
    const i = g.items[at],
      asked = at;
    what.textContent = [g.items.length > 1 && `${at + 1} of ${g.items.length}`, i.w && `${i.w} × ${i.h}`, size(i.size)]
      .filter(Boolean)
      .join(" · ");
    where.textContent = soft(i.path);
    const src = (got[at] ??= (await api(`picture?${query({ path: i.path, side: 1400, asked: 1 })}`)).src);
    if (asked === at) {
      img.src = src;
      img.alt = leaf(i.path);
    }
  });
  const d = dialog(
    img,
    h(
      "div",
      { className: "row between" },
      h("div", { className: "grow" }, what, where),
      h(
        "div",
        { className: "row" },
        g.items.length > 1 && [
          h("button", { onclick: () => show(at - 1), "aria-label": "The one before" }, "←"),
          h("button", { onclick: () => show(at + 1), "aria-label": "The next one" }, "→"),
        ],
        h("button", { onclick: () => d.close() }, "Close"),
      ),
    ),
  );
  d.classList.add("lightbox");
  d.addEventListener("keydown", (e) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (step) show(at + step);
  });
  show(at);
}

// ---- clear out ----

/** What developer programs left behind. Only shown: the person clears it, with the program's own command or by hand. */
async function messPart() {
  const { here, free, last: d } = await api("mess");
  if (!here) return null;
  const look = (label, cls) =>
    h(
      "button",
      {
        className: cls ?? "",
        onclick: act(async () => {
          await api("mess", {});
          await watch();
        }),
      },
      label,
    );
  const room = free !== null && h("span", { className: "num" }, `${size(free)} is free on this drive.`);
  if (!d)
    return h(
      "section",
      { className: "mess" },
      h(
        "div",
        { className: "row between" },
        h(
          "div",
          { className: "grow" },
          h("h2", {}, "Dev mess"),
          h(
            "p",
            { className: "muted" },
            "Caches, old downloads and test folders that developer programs left in hidden places. It only looks in places it knows, and changes nothing. ",
            room,
          ),
        ),
        look("Look for dev mess", "act"),
      ),
    );
  const much = (x) => `${x.whole ? "" : "at least "}${size(x.size)}`;
  const row = (x) =>
    h(
      "li",
      {},
      h(
        "div",
        {},
        h("b", {}, x.name),
        h("small", {}, x.why ?? x.about),
        !x.why && [
          x.moved && h("small", {}, `Your settings now point to ${x.moved}, so this looks like an old copy.`),
          x.folders > 0 &&
            h(
              "small",
              {},
              `${n(x.folders)} ${x.folders === 1 ? "folder" : "folders"} in there with a name that begins with “garbage-”. Delete only ${x.folders === 1 ? "that one" : "those"}.`,
            ),
          x.when && h("small", {}, `${x.when}.`),
        ],
        h("small", { className: "path" }, x.path),
        x.command && h("code", { className: "path" }, x.command),
      ),
      h("span", { className: "num" }, much(x)),
      !x.why &&
        h(
          "div",
          { className: "row do" },
          x.command &&
            h(
              "button",
              {
                "aria-label": `Copy the command for ${x.name}`,
                onclick: act(async () => {
                  await copy(x.command);
                  toast("Copied. Paste it in a terminal to clear this folder.");
                }),
              },
              "Copy command",
            ),
          h(
            "button",
            {
              "aria-label": `Copy the path of ${x.name}`,
              onclick: act(async () => {
                await copy(x.path);
                toast("Copied. Paste it in the address bar of your file manager.");
              }),
            },
            "Copy path",
          ),
        ),
    );
  const all = d.groups.flatMap((g) => g.items),
    top = all.reduce((a, b) => (b.size > (a?.size ?? 0) ? b : a), null);
  return h(
    "section",
    { className: "mess" },
    h(
      "div",
      { className: "row between" },
      h(
        "div",
        { className: "grow" },
        h(
          "h2",
          {},
          d.n ? `${all.every((x) => x.whole) ? "" : "At least "}${size(d.bytes)} of dev mess` : "No dev mess to clear",
        ),
        h(
          "p",
          { className: "muted" },
          d.n > 1 && top.size > d.bytes * 0.4 && `Short on time? “${top.name}” alone is ${much(top)}. `,
          room,
        ),
        d.n > 0 &&
          h(
            "p",
            { className: "muted" },
            "Nothing here is cleared for you. Run the command where there is one, or open the folder and delete what the line says. Then check again.",
          ),
      ),
      look("Check again"),
    ),
    d.groups.map((g) =>
      h(
        "div",
        { className: "kindof" },
        h("h3", {}, g.title, h("span", { className: "num muted" }, ` ${size(g.bytes)}`)),
        h("p", { className: "muted" }, g.about),
        h("ul", { className: "plain messes" }, g.items.map(row)),
      ),
    ),
    d.left.length > 0 &&
      h(
        "details",
        {},
        h("summary", {}, `Left out, and why (${n(d.left.length)})`),
        h("ul", { className: "plain messes" }, d.left.map(row)),
      ),
  );
}

/** Things that could go. Every one is a question, and without an answer it stays. */
async function renderClear() {
  const mess = await messPart(),
    stack = (...kids) => frame(...kids.filter(Boolean));
  if (!ui.state.canPlan)
    return stack(mess, await instead(mess ? "Clear out your own files" : "Where do you want to clear out?"));
  const d = await api("clear");
  if (!d.groups.length)
    return stack(
      mess,
      blank(
        mess ? "Nothing else to clear out" : "Nothing to clear out",
        "No leftovers, no old installers and no big things you left years ago.",
      ),
    );
  const total = d.groups.reduce((a, g) => ({ n: a.n + g.n, bytes: a.bytes + g.bytes }), { n: 0, bytes: 0 });
  const said = h("p", { className: "num", role: "status" }),
    go = h("button", { onclick: act(() => toPlan(CLEAR)) }, "See them in the plan");
  const say = (now) => {
    said.replaceChildren(
      h("b", {}, now.discard.n ? `${n(now.discard.n)} set aside, ${size(now.discard.bytes)}` : "Nothing set aside yet"),
      h(
        "span",
        { className: "muted" },
        ` · ${n(now.keep.n)} to keep · ${n(total.n - now.discard.n - now.keep.n)} undecided, so ${total.n - now.discard.n - now.keep.n === 1 ? "it stays" : "they stay"}`,
      ),
    );
    go.hidden = !now.discard.n;
  };
  const choose = async (body, choice) => {
    const { before } = await api("choose", { ...body, choice });
    say(await api("clear?most=0"));
    return before;
  };
  const row = (g, x) => {
    const set = (choice) => {
      x.choice = choice;
      el.dataset.choice = choice ?? "";
      pick.set(choice === "discard" ? "aside" : choice);
    };
    const pick = decide(leaf(x.path), async (to, again) => {
      const next = again ? null : to === "aside" ? "discard" : "keep";
      await choose({ paths: x.paths ?? [x.path] }, next);
      set(next);
    });
    const el = h(
      "li",
      {},
      h(
        "button",
        {
          className: "quiet what",
          onclick: (e) =>
            card({
              title: x.path,
              line: `${x.whole ? `A folder with ${files(x.n)}` : "One file"}, ${size(x.size)}. ${x.why}.`,
              from: e.currentTarget,
              note: g.about,
              actions: [copyPath(x.path)],
            }),
        },
        h("b", { className: "path" }, soft(leaf(x.path))),
        h("small", { className: "muted path" }, soft(folderOf(x.path))),
        h("small", {}, x.why, x.whole && `, ${files(x.n)}`),
      ),
      h("span", { className: "num" }, size(x.size)),
      pick,
    );
    el.set = set;
    set(x.choice);
    return el;
  };
  const group = (g) => {
    const list = h(
      "ul",
      { className: "plain offers" },
      g.items.map((x) => row(g, x)),
    );
    const more = h(
      "button",
      {
        hidden: g.items.length >= g.n,
        onclick: act(async () => {
          const all = (await api("clear?most=5000")).groups.find((x) => x.id === g.id);
          list.replaceChildren(...all.items.map((x) => row(g, x)));
          more.hidden = true;
        }),
      },
      `Show all ${n(g.n)}`,
    );
    const all = (choice, label) =>
      h(
        "button",
        {
          onclick: act(async () => {
            const was = [...list.children].map((el) => el.dataset.choice || null),
              before = await choose({ group: g.id }, choice);
            for (const el of list.children) el.set(choice);
            toast(`${g.title}: ${choice === "keep" ? "all" : "all set"} ${choice === "keep" ? "kept" : "aside"}.`, {
              back: async () => {
                await api("choose", { restore: before });
                say(await api("clear?most=0"));
                [...list.children].forEach((el, i) => el.set(was[i] ?? null));
              },
            });
          }),
        },
        label,
      );
    return h(
      "section",
      { className: "offer" },
      h(
        "div",
        { className: "row between" },
        h(
          "div",
          {},
          h("h2", {}, g.title, h("span", { className: "num muted" }, ` ${size(g.bytes)}`)),
          h("p", { className: "muted" }, g.about),
        ),
        g.n > 1 &&
          h(
            "div",
            { className: "row" },
            all("keep", `Keep all ${n(g.n)}`),
            g.quick && all("discard", `Set all ${n(g.n)} aside`),
          ),
      ),
      list,
      more,
    );
  };
  frame(
    h(
      "div",
      { className: "headline" },
      h(
        "div",
        {},
        h("h1", {}, `${size(total.bytes)} you may not need`),
        h(
          "p",
          { className: "muted" },
          `You decide. What you set aside goes to the folder ${CLEAR} on your drive when you carry out the plan, and you empty that folder yourself. The tool deletes nothing.`,
        ),
      ),
    ),
    mess ?? "",
    d.groups.map(group),
    verdict(said, go, h("button", { className: "act", onclick: act(() => toPlan()) }, "Next: the plan")),
  );
  say(d);
}

// ---- plan ----

async function staleBar() {
  const { stale } = await api("plan");
  return h(
    "div",
    { id: "stale", className: "stale", hidden: !stale },
    "Your changes are not in the plan yet.",
    h(
      "button",
      {
        onclick: act(async () => {
          await api("replan", {});
          await watch();
        }),
      },
      "Update the plan",
    ),
  );
}
/** Leave a whole folder alone, or stop doing so, and work the plan out again. */
async function leave(path, on = true) {
  await api("alone", { path, on });
  await api("replan", {});
  await watch();
}
async function showStale() {
  const bar = $("stale");
  if (bar) bar.hidden = false;
  const go = $("go");
  if (go) go.disabled = true;
}

async function renderPlan() {
  if (!ui.state.canPlan) return frame(await instead("What do you want to sort?"));
  const p = await api("plan");
  count("plan", p.moves > 0 && n(p.moves));
  count("dupes", p.dupes.n > 0 && n(p.dupes.n));
  const shown = p.folders.filter((f) => f.n || f.off || f.id === ui.folder);
  const filled = [
    ...shown.map((f) => f.id),
    p.own.n && OWN,
    p.dupes.n && DUPES,
    p.review.n && REVIEW,
    p.clear.n && CLEAR,
  ].filter(Boolean);
  if (!filled.includes(ui.folder))
    ui.folder = [...p.folders].sort((a, b) => b.n - a.n).find((f) => f.n)?.id ?? filled[0] ?? null;
  const saveRecipe = async (folders) => {
    await api("recipe", { name: p.recipe, folders });
    await showStale();
  };
  const right = h("div", { style: { minWidth: 0 } });
  const shelf = h("nav", { className: "shelf", "aria-label": "Folders in the plan" });
  const slot = (id, label, c, kind, f) => {
    const by = f ? nice(f.path).by : id === OWN ? "" : `folder ${id}`;
    const row = h(
      "button",
      {
        className: `slot${f?.off ? " off" : ""}`,
        "aria-current": String(ui.folder === id),
        onclick: act(async () => {
          ui.folder = id;
          ui.find = "";
          for (const s of shelf.querySelectorAll(".slot")) s.setAttribute("aria-current", String(s === row));
          await showMoves(right, p, saveRecipe);
          if (right.offsetTop > shelf.offsetTop + 40 || right.getBoundingClientRect().top < 0)
            right.scrollIntoView({ block: "start" });
        }),
      },
      h("i", { className: `key${id === DUPES ? " dupe" : ""}`, style: { backgroundColor: `var(--${kind})` } }),
      h("span", {}, h("b", {}, label), by && h("span", { className: "by muted" }, by)),
      h("span", { className: "num" }, c.n ? n(c.n) : f?.off ? "Off" : "0"),
    );
    return row;
  };
  const tops = new Map();
  for (const f of shown) {
    const top = f.path.split("/")[0];
    tops.set(top, [...(tops.get(top) ?? []), f]);
  }
  for (const [top, list] of tops) {
    shelf.append(
      h("h3", {}, top),
      ...list.map((f) =>
        slot(f.id, nice(f.path).base.split("/").slice(1).join(" / ") || "All of them", f, kindOf(f), f),
      ),
    );
  }
  if (p.own.n) shelf.append(h("h3", {}, "Your own folders"), slot(OWN, "Folders you already have", p.own, "document"));
  if (p.dupes.n || p.review.n || p.clear.n) shelf.append(h("h3", {}, "For you to look through later"));
  if (p.dupes.n) shelf.append(slot(DUPES, called(DUPES), p.dupes, "other"));
  if (p.review.n) shelf.append(slot(REVIEW, called(REVIEW), p.review, "other"));
  if (p.clear.n) shelf.append(slot(CLEAR, called(CLEAR), p.clear, "other"));

  frame(
    h(
      "div",
      { className: "headline" },
      h(
        "div",
        {},
        h("h1", {}, p.moves ? `${files(p.moves)} to move` : "Everything is in its place"),
        h(
          "p",
          { className: "muted" },
          p.moves
            ? `${n(p.files - p.moves)} stay where they are. Pick a folder to see what goes in it, and why.`
            : "The plan has nothing to move.",
        ),
        p.taught > 0 &&
          h(
            "p",
            { className: "muted" },
            `${files(p.taught)} ${p.taught === 1 ? "follows" : "follow"} what you chose before.`,
          ),
      ),
      p.moves > 0 &&
        h(
          "button",
          { id: "go", className: "act", disabled: p.stale, onclick: () => confirmMove(p) },
          `Move ${files(p.moves)}…`,
        ),
    ),
    await staleBar(),
    p.problem && h("p", { className: "note bad" }, p.problem),
    h(
      "div",
      { className: "row alone" },
      p.alone.length > 0 && h("span", { className: "muted" }, "Left alone:"),
      p.alone.map((f) =>
        h(
          "button",
          { title: "Sort it after all", "aria-label": `Sort ${f} after all`, onclick: act(() => leave(f, false)) },
          h("span", { className: "path" }, f === "." ? "all of this folder" : soft(f)),
          " ×",
        ),
      ),
      h(
        "button",
        {
          onclick: act(() =>
            browse(ui.state.root, (path) => act(() => leave(path))(), "Leave a folder alone", "Leave this one alone"),
          ),
        },
        "Leave a folder alone…",
      ),
      h("button", { onclick: () => addFolder(p, saveRecipe) }, "Add a folder…"),
    ),
    h(
      "details",
      {
        ontoggle: act(async (e) => {
          if (!e.target.open || e.target.children.length > 1) return;
          const wait = h("p", { className: "muted" }, "Looking for local models…");
          e.target.append(wait);
          try {
            wait.replaceWith(await options(p));
          } catch (err) {
            wait.remove();
            throw err;
          }
        }),
      },
      h("summary", {}, "How to sort"),
    ),
    filled.length > 0 && h("div", { className: "plan" }, shelf, right),
  );
  tidy(!p.moves && !p.stale);
  if (ui.folder) await showMoves(right, p, saveRecipe);
}

/** The kind of file a folder is mostly for: its colour on the map. */
const kindOf = (f) =>
  f.kinds[0] ?? (/exe|msi|dmg|zip/.test(f.exts) ? "archive" : /psd|raw|cr2|svg/.test(f.exts) ? "photo" : "document");

async function showMoves(box, p, saveRecipe) {
  const f = p.folders.find((x) => x.id === ui.folder);
  const list = h("div", { className: "moves" }),
    more = h("button", { hidden: true }, "Show more"),
    found = h("span", { className: "muted num" });
  const within = h("div", {}),
    many = h("div", { className: "row many" });
  /** One answer for all that is shown, also for what is further down. */
  const showMany = (total) => {
    if (total < 2 || [DUPES, CLEAR].includes(ui.folder)) return many.replaceChildren();
    const to = h(
      "select",
      {
        "aria-label": `Where all ${n(total)} go`,
        onchange: act(async () => {
          if (!to.value) return;
          const label = to.selectedOptions[0].textContent,
            { before } = await api("override", {
              every: { folder: ui.folder, find: ui.find, group: group ?? "" },
              folder: to.value === "planned" ? null : to.value,
            });
          await showStale();
          toast(`${files(before.length)}: ${label}. Press “Update the plan” when you are done.`, {
            back: async () => {
              await api("override", { restore: before });
              await load();
            },
          });
          to.value = "";
        }),
      },
      h("option", { value: "" }, "Choose…"),
      h("option", { value: "planned" }, "As planned"),
      h("option", { value: "stay" }, "Leave them where they are"),
      h("option", { value: "clear" }, "Set them aside"),
      p.folders.map((x) => h("option", { value: x.id }, said(x.path))),
    );
    many.replaceChildren(h("label", { className: "row" }, h("span", {}, `Change all ${n(total)} at once:`), to));
  };
  let group = null;
  /** The folders within this one. Pick one to see only its files, and to name it. */
  const showGroups = (list) => {
    if (!list.length) return within.replaceChildren();
    const g = list.find((x) => x.key === group),
      all = list.reduce((a, x) => a + x.n, 0);
    const chip = (key, name, count) =>
      h(
        "button",
        {
          "aria-pressed": String(key === group),
          className: "fold",
          onclick: act(async () => {
            group = key;
            await load();
          }),
        },
        h("span", { className: "path" }, name),
        h("small", { className: "num" }, n(count)),
      );
    const most =
      ui.allSubs === ui.folder || list.length < 15 ? list : [...new Set([...list.slice(0, 12), ...(g ? [g] : [])])];
    const name =
      g &&
      !g.own &&
      h("input", {
        type: "text",
        maxLength: 48,
        value: g.by === "flat" ? "" : g.certain ? g.name.slice(g.plain.length).trim() : g.name,
        placeholder: g.certain ? "What was it?" : g.plain,
        "aria-label": `Name for ${g.plain}`,
        onkeydown: (e) => {
          if (e.key === "Enter") save.click();
        },
      });
    const tell = (body) =>
      act(async () => {
        await api("group", { key: g.key, ...body() });
        await showStale();
        await load();
        toast("Saved. When you are done, press “Update the plan” at the top.");
      });
    const save = g && h("button", { onclick: tell(() => ({ name: name.value })) }, "Save the name");
    within.replaceChildren(
      h("h3", {}, g?.own || list[0].own ? "Which folder" : "Folders within it"),
      h(
        "div",
        { className: "subs" },
        chip(null, "All", Math.max(all, f?.n ?? all)),
        most.map((x) => chip(x.key, x.own ? soft(x.folder) : x.name, x.n)),
        most.length < list.length &&
          h(
            "button",
            {
              className: "quiet",
              onclick: () => {
                ui.allSubs = ui.folder;
                showGroups(list);
              },
            },
            `${n(list.length - most.length)} more`,
          ),
      ),
      ...(!name
        ? []
        : [
            h(
              "div",
              { className: "row naming" },
              g.certain && h("b", {}, g.plain),
              name,
              save,
              h(
                "button",
                { className: "quiet", onclick: tell(() => ({ flat: g.by !== "flat" })) },
                g.by === "flat" ? "Give it a folder after all" : "No folder of its own",
              ),
              g.by === "model" && h("small", { className: "muted" }, "The model on this computer suggested this name."),
              g.by === "flat" && h("small", { className: "muted" }, "These files go straight into the folder above."),
            ),
          ]),
    );
  };
  const load = async (offset = 0) => {
    const d = await api(`moves?${query({ folder: ui.folder, find: ui.find, offset, group: group ?? "" })}`);
    if (!offset) {
      showGroups(d.groups);
      showMany(d.total);
    }
    if (!offset)
      list.replaceChildren(
        h("div", { className: "move cols" }, h("span", {}, "Now"), h("span", {}, "After"), h("span", {}, "Change")),
      );
    list.append(...d.moves.map((m) => moveRow(m, p)));
    more.hidden = list.children.length - 1 >= d.total;
    found.textContent = d.total ? "" : ui.find ? "No file has that in its name." : "No files.";
  };
  more.onclick = act(() => load(list.children.length - 1));
  let timer;
  box.replaceChildren(
    h(
      "div",
      { className: "row", style: { justifyContent: "space-between" } },
      h(
        "div",
        { className: "title grow" },
        f
          ? h("input", {
              type: "text",
              value: nice(f.path).base,
              spellcheck: false,
              title: "Click to rename",
              "aria-label": `Folder name for ${f.about || f.path}`,
              onchange: act(async (e) => {
                const before = f.path;
                try {
                  f.path = e.target.value + nice(before).tail;
                  await saveRecipe(p.folders);
                } catch (err) {
                  f.path = before;
                  e.target.value = nice(before).base;
                  throw err;
                }
                await renderPlan();
              }),
            })
          : h("h2", {}, ui.folder === OWN ? "Folders you already have" : called(ui.folder)),
      ),
      f &&
        h(
          "button",
          {
            onclick: () => {
              const name = box.querySelector(".title input");
              name.focus();
              name.select();
            },
          },
          "Rename this folder",
        ),
      h("input", {
        type: "search",
        placeholder: "Find a file",
        "aria-label": "Find a file in this folder",
        value: ui.find,
        oninput: (e) => {
          ui.find = e.target.value;
          clearTimeout(timer);
          timer = setTimeout(
            act(() => load()),
            250,
          );
        },
      }),
    ),
    h(
      "p",
      { className: "muted" },
      ui.folder === DUPES
        ? `They go to the folder ${DUPES}, with the path they had. The copy that stays is named beside each one. Look through it later and empty it yourself: the tool never does.`
        : ui.folder === CLEAR
          ? `What you said may go. It waits in the folder ${CLEAR} with the path it had, until you empty that yourself.`
          : ui.folder === REVIEW
            ? `Loose files that nothing could place with confidence. They go to the folder ${REVIEW} with the path they had, so you can sort them by hand.`
            : ui.folder === OWN
              ? "Papers that belong in a folder you made yourself: it has the name of a client or subject, or files with the same case number."
              : `${f.about || "Files for this folder"}. The least certain are first.`,
    ),
    h(
      "div",
      { className: "ticks" },
      f && [
        h(
          "label",
          { className: "tick" },
          h("input", {
            type: "checkbox",
            checked: !f.off,
            onchange: act(async (e) => {
              f.off = !e.target.checked;
              await saveRecipe(p.folders);
              await renderPlan();
            }),
          }),
          "Move files into this folder",
        ),
        h(
          "label",
          { className: "tick" },
          h("input", {
            type: "checkbox",
            checked: f.path.includes("{year}"),
            onchange: act(async (e) => {
              f.path = e.target.checked
                ? `${f.path}/{year}`
                : f.path
                    .split("/")
                    .map((x) => x.replace("{year}", "").trim())
                    .filter(Boolean)
                    .join("/");
              await saveRecipe(p.folders);
              await renderPlan();
            }),
          }),
          "A folder for each year",
        ),
      ],
    ),
    within,
    many,
    list,
    found,
    h("div", { style: { marginTop: "14px" } }, more),
  );
  await load();
}

function moveRow(m, p) {
  const pick = h(
    "select",
    {
      "aria-label": `Where ${leaf(m.src)} goes`,
      onchange: act(async () => {
        await api("override", { paths: [m.src], folder: pick.value || null });
        await showStale();
      }),
    },
    h("option", { value: "" }, "As planned"),
    h("option", { value: "stay" }, "Leave it here"),
    m.job !== "dupe" && !m.whole && h("option", { value: "clear" }, "Set it aside"),
    !["dupe", "clear"].includes(m.job) && p.folders.map((f) => h("option", { value: f.id }, said(f.path))),
  );
  const shaky = m.conf < 0.8 && m.job !== "dupe";
  if (m.job === "clear") pick.hidden = true; // answered under Clear out
  return h(
    "div",
    { className: "move" },
    h(
      "div",
      { className: "from path" },
      soft(m.src),
      h("small", { className: "num" }, m.whole ? `A folder with ${files(m.n)}, ` : "", size(m.size)),
    ),
    h(
      "div",
      { className: "to path" },
      soft(folderOf(m.dst)) + "/",
      h("b", {}, leaf(m.dst)),
      h(
        "small",
        { className: shaky ? "shaky" : "" },
        m.keeper ? `Same as ${soft(m.keeper)}` : `${shaky && m.job === "tidy" ? "Not certain: " : ""}${m.why}`,
      ),
    ),
    pick,
  );
}

function confirmMove(p) {
  const list = [
    [
      "tidy",
      p.moves - p.dupes.n - p.review.n - p.clear.n,
      (x) => `${files(x)} into ${p.folders.filter((f) => f.n).length} folders${p.own.n ? " and your own" : ""}`,
    ],
    [
      "dupe",
      p.dupes.n,
      (x) => `${n(x)} extra ${x === 1 ? "copy" : "copies"} into “${CALLED[DUPES]}”. One of each stays`,
    ],
    ["clear", p.clear.n, (x) => `${files(x)} into “${CALLED[CLEAR]}”`],
    [
      "review",
      p.review.n,
      (x) =>
        `${n(x)} ${x === 1 ? "file" : "files"} into “${CALLED[REVIEW]}”, as nothing could place ${x === 1 ? "it" : "them"}`,
    ],
  ]
    .filter(([, x]) => x > 0)
    .map(([id, x, say]) => ({
      id,
      n: x,
      label: say(x),
      box: h("input", { type: "checkbox", checked: true, onchange: () => count() }),
    }));
  const chosen = () => list.filter((x) => x.box.checked),
    sum = () => chosen().reduce((a, x) => a + x.n, 0);
  const go = hold("", async () => {
    await api("apply", { plan: p.id, files: sum(), parts: chosen().map((x) => x.id) });
    d.close();
    await watch();
  });
  const count = () => {
    hold.label(go, sum() ? `Hold to move ${files(sum())}` : "Nothing chosen");
    go.querySelector(".act").disabled = !sum();
  };
  const d = dialog(
    h(
      "div",
      { className: "stack" },
      h("h2", {}, `Move ${files(p.moves)}?`),
      h(
        "div",
        { className: "ticks" },
        list.map((x) => h("label", { className: "tick" }, x.box, x.label)),
      ),
      list.length > 1 && h("p", { className: "muted" }, "Take away a tick, and those files stay where they are."),
      h(
        "p",
        {},
        "Nothing is deleted or overwritten. You can put everything back from History. Programs that remember a file by its old place, such as a list of recent files, will not find it there.",
      ),
      h("div", { className: "end" }, h("button", { onclick: () => d.close() }, "Not yet"), go),
    ),
  );
  count();
}

/** Putting files back moves them too, so it asks as well. */
function confirmUndo(r) {
  const d = dialog(
    h(
      "div",
      { className: "stack" },
      h("h2", {}, `Put ${files(r.undoable)} back?`),
      h(
        "p",
        {},
        "Each one goes back to the place it had before. If something else has its name there now, it stays where it is and is listed.",
      ),
      h(
        "div",
        { className: "end" },
        h("button", { onclick: () => d.close() }, "Not now"),
        hold(`Hold to put ${files(r.undoable)} back`, async () => {
          await api("undo", { run: r.run, files: r.undoable });
          d.close();
          await watch();
        }),
      ),
    ),
  );
}

/** The lists on the drive, and a note that tells an agent how to use them. */
function logCard(from) {
  const note = `Files in ${ui.state.root} were sorted with GetMyShitTogether. If a file or folder is not where you expect it, run: gmst where "<old path or part of the name>" --json. Without that command, search the .tsv files in ${whole(LOG)}, newest first: each line has the old path and the new one. Do not delete anything in ${ASIDE.join(", ")} without asking me.`;
  card({
    title: LOG,
    line: "A list on the drive itself: every file, where it was and where it is now.",
    from,
    note: "Do you work with AI agents? Give them this note, and they find what they were working on.",
    actions: [
      h(
        "button",
        {
          onclick: act(async () => {
            await copy(note);
            toast("Copied. Paste it in the instructions of your agent.");
          }),
        },
        "Copy the note for agents",
      ),
      copyPath(LOG),
    ],
  });
}

async function options(p) {
  const tools = await api("tools"),
    s = p.settings;
  const set = (change) =>
    act(async () => {
      Object.assign(s, change());
      await api("settings", s);
      if (share) share.disabled = !s.learn;
      await showStale();
    });
  let share = null;
  const tick = (key, label, on = true, off = false, disabled = false) => {
    const box = h("input", {
      type: "checkbox",
      checked: s[key] === on,
      disabled,
      onchange: () => set(() => ({ [key]: box.checked ? on : off }))(),
    });
    if (key === "share") share = box;
    return h("label", { className: "tick" }, box, h("span", {}, label));
  };
  const models = tools.servers.flatMap((x) =>
    x.models.map((m) => ({
      url: x.url,
      model: m.id,
      decides: m.decides,
      label: `${m.id.split(/[\\/]/).pop()} (${x.name}${m.sees ? ", sees pictures" : ""})`,
    })),
  );
  if (s.model_url && !models.some((m) => m.url === s.model_url && m.model === s.model))
    models.push({ url: s.model_url, model: s.model, label: `${s.model} (not running)` });
  const model = h(
    "select",
    {
      id: "model",
      onchange: () =>
        set(() => {
          const m = models[model.value] ?? { url: "", model: "" };
          suggest.disabled = !m.url || m.decides;
          return { model_url: m.url, model: m.model };
        })(),
    },
    h("option", { value: "" }, "None"),
    models.map((m, i) => h("option", { value: i, selected: m.url === s.model_url && m.model === s.model }, m.label)),
  );
  const suggest = h(
    "button",
    {
      disabled: !s.model_url || models.find((m) => m.model === s.model)?.decides,
      onclick: act(async () => {
        await api("suggest", {});
        await watch();
      }),
    },
    "Suggest folders",
  );
  const recipe = h(
    "select",
    {
      id: "recipe",
      onchange: act(async () => {
        if (recipe.value) {
          await api("recipe", { id: recipe.value });
          await api("replan", {});
          await watch();
        }
      }),
    },
    h("option", { value: "" }, `${p.recipe} (in use)`),
    tools.recipes.map((r) => h("option", { value: r.id }, `Start over with ${r.name}: ${r.about}`)),
  );
  return h(
    "div",
    { className: "options" },
    h("div", { className: "row" }, h("label", { htmlFor: "recipe" }, "Recipe"), recipe),
    tick("scope", "Only sort loose files. Leave folders with a name where they are, also in Downloads", "loose", "all"),
    tick("split", "Make folders within folders: days for photos, names for papers, and the folders you already have"),
    tick("learn", "Learn from the files I place by hand: others like them go to the same folder"),
    tick("share", "Share what I teach it between my drives. It stays on this computer", true, false, !s.learn),
    tick("dupes", `Gather extra copies in ${DUPES}`),
    tick("review", `Gather loose files nobody can place in ${REVIEW}`),
    tick(
      "scans",
      tools.reads.scans
        ? "Read what is on scans and photos of papers, on this computer. The first time this takes a while"
        : "Read what is on scans and photos of papers. Needs the Python version with its [scans] extra: see the README",
      true,
      false,
      !tools.reads.scans,
    ),
    h("div", { className: "row" }, h("label", { htmlFor: "model" }, "Local model for the hard ones"), model, suggest),
    !models.length &&
      h(
        "p",
        { className: "muted" },
        "No model is running on this computer. Start Ollama, LM Studio or llama.cpp to use one. Everything else works without it.",
      ),
  );
}

function addFolder(p, saveRecipe) {
  const path = h("input", { type: "text", required: true, placeholder: "Hobbies/Chess" });
  const yearly = h("input", { type: "checkbox" });
  const words = h("input", { type: "text", placeholder: "chess, opening, tournament" });
  const d = dialog(
    h(
      "form",
      {
        onsubmit: (e) => {
          e.preventDefault();
          act(async () => {
            const id = `my-${Date.now().toString(36)}`;
            await saveRecipe([
              {
                id,
                path: path.value + (yearly.checked ? "/{year}" : ""),
                about: path.value,
                words: words.value.split(","),
                kinds: [],
              },
              ...p.folders,
            ]);
            d.close();
            ui.folder = id;
            await api("replan", {});
            await watch();
          })();
        },
      },
      h("h2", {}, "Add a folder"),
      h("label", { className: "field" }, "Folder", path),
      h("label", { className: "field" }, "Words that mean a file belongs there, with commas between", words),
      h("label", { className: "tick" }, yearly, "A folder for each year"),
      h(
        "div",
        { className: "end" },
        h("button", { type: "button", onclick: () => d.close() }, "Cancel"),
        h("button", { className: "act", type: "submit" }, "Add it"),
      ),
    ),
  );
}

async function ideas(list) {
  if (!list.length) return toast("The model had no folders to add.");
  const p = await api("plan");
  const boxes = list.map(() => h("input", { type: "checkbox", checked: true }));
  const d = dialog(
    h(
      "div",
      { className: "stack" },
      h("h2", {}, "Folders the model suggests"),
      list.map((f, i) =>
        h(
          "label",
          { className: "tick" },
          boxes[i],
          h("span", {}, h("b", {}, f.path), h("br"), h("span", { className: "muted" }, f.about)),
        ),
      ),
      h(
        "div",
        { className: "end" },
        h("button", { onclick: () => d.close() }, "None of these"),
        h(
          "button",
          {
            className: "act",
            onclick: act(async () => {
              const have = new Set(p.folders.map((f) => f.id));
              const chosen = list
                .filter((_, i) => boxes[i].checked)
                .map((f) => ({ ...f, id: have.has(f.id) ? `${f.id}-2` : f.id }));
              d.close();
              if (!chosen.length) return;
              await api("recipe", { name: p.recipe, folders: [...chosen, ...p.folders] });
              ui.tab = "plan";
              await api("replan", {});
              await watch();
            }),
          },
          "Add the ticked ones",
        ),
      ),
    ),
  );
}

// ---- history ----

async function renderHistory() {
  const [{ runs }, { files: changed, elsewhere }] = await Promise.all([api("runs"), api("changed")]);
  const found = h("ul", { className: "plain found", role: "status" });
  let timer,
    last = 0;
  const look = act(async (q) => {
    const me = ++last,
      d = q.trim().length > 1 ? await api(`where?${query({ q })}`) : { found: null };
    if (me !== last) return;
    found.replaceChildren(
      ...(d.found ?? []).map((x) =>
        h(
          "li",
          {},
          h(
            "span",
            { className: "path" },
            h("b", {}, x.path.replaceAll("\\", "\\\u200b")),
            h(
              "small",
              { className: "muted" },
              x.was ? `was ${x.was.replaceAll("\\", "\\\u200b")}` : "has not moved",
              !x.exists && ". Not there any more",
            ),
          ),
          h(
            "button",
            {
              onclick: act(async () => {
                await copy(x.path);
                toast("Copied. Paste it in the address bar of your file manager.");
              }),
            },
            "Copy its path",
          ),
        ),
      ),
    );
    if (d.found && !d.found.length)
      found.replaceChildren(h("li", { className: "muted" }, "Nothing has that name, now or before."));
  });
  frame(
    h(
      "div",
      { className: "headline" },
      h(
        "div",
        {},
        h("h1", {}, "What was moved"),
        h(
          "p",
          { className: "muted" },
          "Every move is written down before it happens, so it can be put back at any time.",
        ),
      ),
      runs.length > 0 &&
        h("button", { className: "quiet", onclick: (e) => logCard(e.currentTarget) }, "How to find a file later"),
    ),
    h("input", {
      type: "search",
      className: "seek",
      placeholder: "Where is…? An old path, or part of a name",
      "aria-label": "Find a file or folder, also by the place it had",
      oninput: (e) => {
        clearTimeout(timer);
        timer = setTimeout(() => look(e.target.value), 250);
      },
    }),
    found,
    runs.length
      ? h(
          "div",
          { className: "scroll" },
          h(
            "table",
            {},
            h(
              "thead",
              {},
              h(
                "tr",
                {},
                h("th", {}, "When"),
                h("th", { className: "r" }, "Moved"),
                h("th", { className: "r" }, "Did not move"),
                h("th", {}, ""),
              ),
            ),
            h(
              "tbody",
              {},
              runs.map((r) =>
                h(
                  "tr",
                  {},
                  h(
                    "td",
                    {},
                    new Date(r.at * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }),
                    !r.finished && h("div", { className: "muted" }, "Was interrupted"),
                  ),
                  h("td", { className: "r num" }, `${files(r.moved)}, ${size(r.bytes)}`),
                  h("td", { className: "r num" }, n(r.skipped)),
                  h(
                    "td",
                    { className: "r" },
                    r.undoable
                      ? h("button", { onclick: () => confirmUndo(r) }, `Put ${files(r.undoable)} back…`)
                      : h("span", { className: "muted" }, "All put back"),
                  ),
                ),
              ),
            ),
          ),
        )
      : blank("Nothing yet", "When you carry out a plan, it is listed here with a button to put everything back."),
    changed.length > 0 &&
      h(
        "details",
        {},
        h("summary", {}, `Files you decided on yourself (${n(changed.length)})`),
        h(
          "p",
          { className: "muted" },
          "New files like these go to the same folder. Forget one, and the tool forgets what it learned from it.",
        ),
        h(
          "table",
          {},
          h(
            "tbody",
            {},
            changed.map((c) => {
              const row = h(
                "tr",
                {},
                h("td", { className: "path" }, soft(c.path)),
                h("td", {}, c.folder === "stay" ? "Stays where it is" : c.folder),
                h(
                  "td",
                  { className: "r" },
                  h(
                    "button",
                    {
                      className: "quiet",
                      onclick: act(async () => {
                        await api("override", { paths: [c.path], folder: null });
                        row.remove();
                      }),
                    },
                    "Forget this",
                  ),
                ),
              );
              return row;
            }),
          ),
        ),
      ),
    elsewhere.length > 0 &&
      h(
        "details",
        {},
        h("summary", {}, `What it learned on your other drives (${n(elsewhere.length)})`),
        h(
          "p",
          { className: "muted" },
          "New files like these go to the same folder here too, unless you teach it something else on this drive.",
        ),
        h(
          "table",
          {},
          h(
            "tbody",
            {},
            elsewhere.map((c) => {
              const row = h(
                "tr",
                {},
                h("td", { className: "path" }, soft(c.path), h("div", { className: "muted" }, `on ${c.drive}`)),
                h("td", {}, c.place),
                h(
                  "td",
                  { className: "r" },
                  h(
                    "button",
                    {
                      className: "quiet",
                      "aria-label": `Forget what ${leaf(c.path)} taught`,
                      onclick: act(async () => {
                        await api("forget", { root: c.root, path: c.path });
                        row.remove();
                      }),
                    },
                    "Forget this",
                  ),
                ),
              );
              return row;
            }),
          ),
        ),
      ),
  );
}

// ---- go ----

/** What to look at in work mode. */
const area = (now) =>
  h(
    "div",
    { className: "switch areas", role: "group", "aria-label": "What to look at" },
    [
      ["first", "Start"],
      ["code", "Repeated code"],
      ["tools", "Your tools"],
      ["debt", "Code debt"],
      ["tidy", "Tidy code"],
      ["space", "Free space"],
    ].map(([id, label]) =>
      h(
        "button",
        {
          "aria-pressed": String(id === now),
          onclick: act(async () => {
            if (id === now) return;
            ui.area = id;
            await renderWork();
            main.querySelector(".areas [aria-pressed=true]")?.focus();
          }),
        },
        label,
      ),
    ),
  );
const renderCode = workMode({
  act,
  api,
  area,
  blank,
  copy,
  dialog,
  forAgent,
  h,
  leaf,
  main,
  mergeView,
  pairView,
  query,
  soft,
  swap,
  toast,
  toWork: (...to) => toWork(...to),
  watch,
});
const { renderSpace, landed } = spaceMode({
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
});
const { renderHealth } = healthMode({ act, api, blank, h, main, openPlace, swap, watch });
const code = codeMode({ act, api, copy, h, query, soft, toast, watch });
const { renderTools } = toolsMode({ code, act, api, area, blank, copy, h, main, query, soft, swap, toast, watch });
const { renderDebt } = debtMode({ act, api, area, blank, copy, forAgent, h, main, soft, swap, toast, watch });
const { renderTidy } = tidyMode({ code, act, api, area, blank, copy, h, main, soft, swap, toast, watch });
const { glance, renderFirst } = firstMode({
  act,
  api,
  area,
  browse,
  copy,
  forAgent,
  h,
  main,
  openPlace,
  soft,
  swap,
  toast,
  toHealth: () => {
    ui.work = "pc";
    return renderHealth(true);
  },
  toWork: (...to) => toWork(...to),
  watch,
});
const renderWork = (part) =>
  (
    ({ code: renderCode, space: renderSpace, tools: renderTools, debt: renderDebt, tidy: renderTidy })[ui.area] ??
    (() => renderFirst())
  )(part);
/** To a place in work mode, and a part of it. */
const toWork = async (where, part) => {
  ui.work = "code";
  ui.area = where;
  await renderWork(part);
  scrollTo(0, 0);
  if (part && where === "debt") document.getElementById(`debt-${part}`)?.scrollIntoView();
};

$("home").onclick = act(async (e) => {
  e.preventDefault();
  if ((await api("state")).job.state === "running") return toast("Wait for the current job to finish, or stop it.");
  await start();
});
$("another").onclick = act(() => start());
$("help").onclick = help;
$("rescan").onclick = act(async () => {
  await api("scan", {});
  Object.assign(ui, { mode: "now", at: "" });
  await watch();
});
window.closingSoon = () => toast("Finishing the current file, then the window closes.");
if (!token && !inApp)
  main.replaceChildren(
    blank(
      "Open the link from the terminal",
      "This page only answers to the full address that “gmst” prints when it starts.",
    ),
  );
else refresh().catch((e) => main.replaceChildren(blank("Not connected", e.message)));
