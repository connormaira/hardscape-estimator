"use strict";
const data = JSON.parse(document.getElementById("data").textContent);
const form = document.getElementById("form");

function el(tag, props, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (k in node && k !== "list") node[k] = v; else node.setAttribute(k, v);
  }
  node.append(...kids.filter((k) => k !== null));
  return node;
}

function tellHeight(done) {
  if (window.parent !== window) {
    window.parent.postMessage({ requestFormHeight: document.documentElement.offsetHeight, done: !!done }, "*");
  }
}

function picks(name, options) {
  return el("div", { className: "picks" }, ...options.map(([value, text]) =>
    el("label", {}, el("input", { type: "radio", name, value }), text)));
}

function box(name, text, help, props, required) {
  const extra = required ? null : el("small", {}, "Optional");
  const input = props.rows ? el("textarea", { name, ...props }) : el("input", { name, ...props });
  return el("label", {}, text, help ? el("small", {}, help) : extra, input);
}

function side(key, text) {
  const cell = (unit, max) => [
    el("input", { type: "number", min: unit === "ft" ? 1 : 0, max, inputMode: "numeric", "data-key": `${key}_${unit}`, "aria-label": `${text}, ${unit === "ft" ? "feet" : "inches"}` }),
    unit];
  return el("label", {}, text, el("span", {}, ...cell("ft", 100), ...cell("in", 11)));
}

function rooms(q) {
  const list = el("div");
  const add = el("button", { type: "button", className: "quiet" }, "Add another room");
  const more = () => {
    const n = list.children.length + 1;
    const room = el("fieldset", { className: "room" },
      el("label", {}, "Room name", el("input", { "data-key": "name", placeholder: n === 1 ? "Living room" : `Room ${n}`, maxLength: 40 })),
      el("div", { className: "sides" }, side("length", "Length"), side("width", "Width")));
    if (n > 1) {
      const gone = el("button", { type: "button", className: "quiet" }, "Remove this room");
      gone.onclick = () => { room.remove(); add.hidden = false; tellHeight(); };
      room.append(gone);
    }
    list.append(room);
    add.hidden = n >= data.max_rooms;
    tellHeight();
  };
  add.onclick = more;
  more();
  const out = el("fieldset", { className: "q" }, el("legend", {}, q.text), el("small", {}, q.help), list, add);
  out.dataset.rooms = q.id;
  return out;
}

function ask(q, job) {
  const name = `${job}.${q.id}`;
  if (q.kind === "rooms") return rooms(q);
  if (q.kind === "choice") {
    return el("fieldset", { className: "q" }, el("legend", {}, q.text), q.help ? el("small", {}, q.help) : null,
      picks(name, q.options.map((o) => [o, o[0].toUpperCase() + o.slice(1)])));
  }
  if (q.kind === "count") return box(name, q.text, q.help, { type: "number", min: 0, inputMode: "numeric" }, true);
  return box(name, q.text, q.help, q.id === "details" || q.id === "what" ? { rows: 3, maxLength: 1000 } : { type: "text", maxLength: 1000 }, q.required);
}

const sections = {};
for (const job of data.jobs) {
  const s = el("fieldset", { hidden: true, disabled: true });
  s.append(el("h2", {}, job.name), ...job.questions.map((q) => ask(q, job.id)));
  sections[job.id] = s;
}
const photoHelp = el("small", {});
const photoInput = el("input", { type: "file", accept: "image/jpeg,image/png", multiple: true });
const rest = el("fieldset", { hidden: true, disabled: true },
  el("h2", {}, "About the house"), ...data.common.map((q) => ask(q, "common")),
  el("h2", {}, "Photos"),
  el("label", {}, `Up to ${data.max_photos} photos`, photoHelp, photoInput),
  el("h2", {}, "How to reach you"),
  box("name", "Your name", "", { type: "text", autocomplete: "name", maxLength: 200 }, true),
  box("email", "Email", "", { type: "email", autocomplete: "email", maxLength: 200 }, true),
  box("phone", "Phone", "", { type: "tel", autocomplete: "tel", maxLength: 200 }, false),
  box("address", "Project address", "", { type: "text", autocomplete: "street-address", maxLength: 200 }, true),
  el("label", { className: "trap", "aria-hidden": "true" }, "Website", el("input", { name: "website", tabIndex: -1, autocomplete: "off" })));
const problem = el("p", { className: "alert", role: "alert", hidden: true });
const send = el("button", { type: "submit" }, "Send request");
rest.append(problem, send);

const which = el("fieldset", { className: "q" }, el("legend", {}, "What would you like done?"),
  picks("job", data.jobs.map((j) => [j.id, j.name])));
which.onchange = (event) => {
  for (const [id, s] of Object.entries(sections)) s.hidden = s.disabled = id !== event.target.value;
  photoHelp.textContent = data.jobs.find((j) => j.id === event.target.value).photos;
  rest.hidden = rest.disabled = false;
  tellHeight();
};
form.append(which, ...Object.values(sections), rest);

const value = (name) => {
  const field = form.elements[name];
  return field ? field.value.trim() : "";
};

// Redrawing a photo makes it small and drops its hidden location data.
async function shrink(file) {
  const picture = await createImageBitmap(file);
  const scale = Math.min(1, 1600 / Math.max(picture.width, picture.height));
  const canvas = el("canvas", { width: Math.round(picture.width * scale), height: Math.round(picture.height * scale) });
  canvas.getContext("2d").drawImage(picture, 0, 0, canvas.width, canvas.height);
  const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.8));
  if (!blob) throw new Error("no image");
  return blob;
}

function fail(text) {
  problem.textContent = text;
  problem.hidden = false;
  send.disabled = false;
  send.textContent = "Send request";
  tellHeight();
  problem.scrollIntoView({ block: "center" });
}

form.onsubmit = async (event) => {
  event.preventDefault();
  problem.hidden = true;
  const job = data.jobs.find((j) => j.id === value("job"));
  if (!job) return fail("Please choose a project.");
  const answers = {};
  for (const [group, list] of [[job.id, job.questions], ["common", data.common]]) {
    for (const q of list) answers[q.id] = value(`${group}.${q.id}`);
  }
  for (const group of sections[job.id].querySelectorAll("[data-rooms]")) {
    answers[group.dataset.rooms] = [...group.querySelectorAll(".room")].map((room) =>
      Object.fromEntries([...room.querySelectorAll("input")].map((i) => [i.dataset.key, i.value.trim()])));
  }
  const body = new FormData();
  body.append("request", JSON.stringify({ job: job.id, answers, name: value("name"), email: value("email"),
    phone: value("phone"), address: value("address"), website: value("website") }));
  if (photoInput.files.length > data.max_photos) return fail(`Please choose up to ${data.max_photos} photos.`);
  send.disabled = true;
  send.textContent = "Sending…";
  try {
    for (const file of photoInput.files) body.append("photos", await shrink(file), "photo.jpg");
  } catch {
    return fail("One of the photos can't be read. Please choose JPEG or PNG photos.");
  }
  try {
    const reply = await fetch(data.post, { method: "POST", body });
    const result = await reply.json();
    if (!reply.ok) return fail(result.error || "That didn't work. Please try again.");
  } catch {
    return fail("We couldn't reach the server. Please try again in a minute.");
  }
  form.hidden = true;
  document.querySelector("h1").hidden = true;
  document.querySelector("h1 + p").hidden = true;
  const done = document.getElementById("done");
  done.hidden = false;
  done.focus();
  tellHeight(true);
};
new ResizeObserver(() => tellHeight()).observe(document.documentElement);
tellHeight();
