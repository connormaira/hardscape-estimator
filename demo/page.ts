// Plays back conversations recorded from the real code. Nothing is sent anywhere.

interface Mark { quote: string; means: string }
interface Price {
  total: string; markup: string; sizes: string[];
  lines: { name: string; how: string; cost: string }[];
}
interface Turn {
  message: string; marks: Mark[]; read_by_ai: boolean;
  kind: "questions" | "readback" | "estimate" | "handover";
  reply: string; why: string | null; estimate: Price | null;
}
interface Run { title: string; ground: string; turns: Turn[] }

const DECISION: Record<Turn["kind"], string> = {
  questions: "No price yet. Something is missing, so it asks.",
  readback: "No price yet. Something changed, so the homeowner has to confirm it first.",
  estimate: "Every check passed, so there is a price.",
  handover: "No price. It stops and hands this to the contractor.",
};

const runs: Run[] = JSON.parse(byId("runs").textContent ?? "[]");
const picker = byId("picker"), thread = byId("thread"), live = byId("live");

function byId(id: string): HTMLElement {
  const found = document.getElementById(id);
  if (!found) throw new Error(`missing #${id}`);
  return found;
}

/** Make an element. Text always goes in as text, never as HTML. */
function el(tag: string, className = "", ...children: (Node | string)[]): HTMLElement {
  const e = document.createElement(tag);
  if (className) e.className = className;
  e.append(...children);
  return e;
}

function button(label: string, className: string, onClick: () => void): HTMLElement {
  const b = el("button", className, label);
  b.setAttribute("type", "button");
  b.addEventListener("click", onClick);
  return b;
}

/** The homeowner's message, with the words the reading used highlighted. */
function highlighted(turn: Turn): HTMLElement {
  const p = el("p", "bubble");
  const found = turn.marks
    .map((m) => ({ quote: m.quote, at: turn.message.indexOf(m.quote) }))
    .filter((m) => m.at >= 0)
    .sort((a, b) => a.at - b.at);
  let done = 0;
  for (const { quote, at } of found) {
    if (at < done) continue;
    p.append(turn.message.slice(done, at), el("mark", "", quote));
    done = at + quote.length;
  }
  p.append(turn.message.slice(done));
  return p;
}

function reading(turn: Turn): HTMLElement {
  if (!turn.read_by_ai) return el("p", "", "A plain yes. Code handles it without AI.");
  const list = el("ul", "read");
  for (const m of turn.marks) list.append(el("li", "", el("mark", "", m.quote), ` ${m.means}`));
  return turn.marks.length ? list : el("p", "", "Nothing it could use.");
}

function priceTable(price: Price): HTMLElement {
  const body = el("tbody");
  const row = (name: string, how: string, cost: string) =>
    body.append(el("tr", "", el("td", "", name, el("small", "", how)), el("td", "cost", cost)));
  for (const line of price.lines) row(line.name, line.how, line.cost);
  row("Markup", "Set by the contractor", price.markup);
  row("Total", "Invented prices", price.total);
  return el("details", "", el("summary", "", `How code got ${price.total}`),
    el("ul", "", ...price.sizes.map((s) => el("li", "", s))), el("table", "", body));
}

function showTurn(run: Run, n: number): void {
  const turn = run.turns[n];
  if (!turn) return;
  const panel = el("div", "panel", el("h3", "", "What it read"), reading(turn),
    el("h3", "", "What code decided"), el("p", `decision ${turn.kind}`, DECISION[turn.kind]));
  if (turn.why) panel.append(el("p", "why", `Reason given: ${turn.why}`));
  if (turn.estimate) panel.append(priceTable(turn.estimate));

  const draft = el("div", "draft");
  const section = el("section", "turn",
    el("div", "said", el("h3", "", `Homeowner, message ${n + 1}`), highlighted(turn)), panel, draft);
  thread.append(section);
  review(draft, turn.reply, () => next(run, n));
  live.textContent = `Message ${n + 1}. ${DECISION[turn.kind]}`;
  if (n > 0) {
    const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
    section.scrollIntoView({ behavior: calm ? "auto" : "smooth", block: "start" });
  }
}

/** The contractor's three choices for a drafted reply. */
function review(box: HTMLElement, text: string, onApprove: () => void): void {
  const approve = (final: string) => {
    box.replaceChildren(el("h3", "", "Reply, approved by you"), el("p", "bubble reply", final),
      el("p", "soft", final === text ? "The real tool saves this as a file. It can't send messages."
        : "The real tool would save your version. The homeowner's next message was recorded earlier, so it won't react to your edit."));
    onApprove();
  };
  const edit = () => {
    const area = document.createElement("textarea");
    area.value = text;
    area.rows = Math.min(16, text.split("\n").length + 2);
    area.setAttribute("aria-label", "Edit the reply");
    box.replaceChildren(el("h3", "", "Edit the reply"), area, el("div", "btns",
      button("Approve my version", "btn main", () => { if (area.value.trim()) approve(area.value.trim()); }),
      button("Cancel", "btn", () => review(box, text, onApprove))));
    area.focus();
  };
  const reject = () => {
    box.replaceChildren(el("h3", "", "Rejected"),
      el("p", "", "Nothing was saved. You'd write to the homeowner yourself."),
      el("div", "btns", button("Go back to the draft", "btn", () => review(box, text, onApprove))));
  };
  box.replaceChildren(el("h3", "", "Draft reply, waiting for you"), el("p", "bubble reply", text.trim()),
    el("div", "btns", button("Approve", "btn main", () => approve(text)),
      button("Edit", "btn", edit), button("Reject", "btn", reject)));
}

function next(run: Run, n: number): void {
  if (n + 1 < run.turns.length) { showTurn(run, n + 1); return; }
  thread.append(el("p", "end", "End of this recording. Pick another homeowner above."));
}

function start(index: number): void {
  const run = runs[index];
  if (!run) return;
  [...picker.children].forEach((b, i) => b.setAttribute("aria-pressed", String(i === index)));
  thread.replaceChildren(el("p", "soft",
    `The contractor already entered: the patio goes on ${run.ground}, and no other work at this address in the past 12 months.`));
  showTurn(run, 0);
}

runs.forEach((run, i) => picker.append(button(run.title, "pick", () => start(i))));
start(0);
