"""What the form asks, in fixed wording, and which answers need a person.

Nothing here knows about prices. `stop` maps an answer to the reason the
contractor sees; the homeowner never sees it.
"""
from __future__ import annotations

from dataclasses import dataclass, field

YES, NO, UNSURE = "yes", "no", "not sure"
MAX_ROOMS = 12


@dataclass(frozen=True)
class Q:
    id: str
    text: str
    kind: str                       # "choice", "count", "text" or "rooms"
    options: tuple[str, ...] = ()
    required: bool = True
    help: str = ""
    stop: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Job:
    id: str
    name: str
    photos: str                     # what to photograph
    questions: tuple[Q, ...]


def yes_no(id: str, text: str, reason: str = "", help: str = "") -> Q:
    """With a reason, both "yes" and "not sure" go to a person."""
    stop = {YES: reason, UNSURE: f"not sure: {reason}"} if reason else {}
    return Q(id, text, "choice", (YES, NO, UNSURE), help=help, stop=stop)


COMMON = (
    Q("built", "When was the house built?", "choice",
      ("before 1978", "1978 to 1999", "2000 or later", UNSURE),
      stop={"before 1978": "built before 1978: check lead paint and old-material rules",
            UNSURE: "age of the house unknown: check lead paint and old-material rules"}),
    Q("below", "What is under this room?", "choice",
      ("concrete slab", "crawlspace", "basement or another room", UNSURE)),
    yes_no("water", "Any leaks, stains, soft spots or musty smells there?",
           "possible water damage"),
    yes_no("moving", "Will any walls, drains, gas lines or wiring need to move?",
           "walls, drains, gas or wiring may move"),
    yes_no("started", "Has work already started, or is this an insurance claim?",
           "work has started, or there is an insurance claim"),
    Q("materials", "Who will buy the materials?", "choice",
      ("the contractor", "I will", UNSURE)),
    Q("timing", "When would you like it done?", "choice",
      ("as soon as possible", "in 1 to 3 months", "in 3 to 6 months", "just planning")),
    Q("budget", "Is there a figure you need to stay under?", "text", required=False,
      help="You can skip this. It helps us suggest what fits. It does not set the price."),
    Q("details", "Anything else we should know?", "text", required=False),
)

JOBS = {j.id: j for j in (
    Job("flooring", "Flooring", "Each room from a corner, the doorways, any stairs, and any damage.", (
        Q("product", "What floor would you like?", "choice",
          ("vinyl plank", "laminate", "hardwood", "carpet", UNSURE),
          stop={"hardwood": "hardwood isn't priced yet", "carpet": "carpet isn't priced yet",
                UNSURE: "the floor type isn't chosen"}),
        Q("rooms", "How big is each room?", "rooms", help="A tape measure is close enough for now."),
        Q("current", "What floor is there now?", "choice",
          ("bare subfloor or concrete", "carpet", "vinyl plank or laminate", "sheet vinyl or old tile squares",
           "ceramic or stone tile", "hardwood", UNSURE),
          stop={"sheet vinyl or old tile squares": "old vinyl may contain asbestos; don't disturb it before testing",
                "ceramic or stone tile": "tile removal isn't priced yet",
                "hardwood": "covering or removing hardwood isn't priced yet",
                UNSURE: "the current floor is unknown"}),
        yes_no("layers", "Is there more than one layer of old floor?", "more than one layer of old floor"),
        yes_no("bounce", "Does the floor bounce, dip or slope?", "the floor may bounce, dip or slope"),
        Q("doorways", "How many doorways does the new floor meet?", "count"),
        Q("steps", "How many stair steps need the new floor?", "count", help="Enter 0 for none."),
        Q("appliances", "How many appliances or toilets sit on this floor?", "count"),
        Q("furnished", "How many rooms have furniture we would need to move?", "count"),
    )),
    Job("walls_closets", "Accent wall or closet", "The whole wall or closet straight on, both ends, and every outlet.", (
        Q("which", "Which one?", "choice", ("accent wall", "closet", "both")),
        Q("size", "About how wide, tall and deep is it?", "text", help="For example: 12 ft wide, 8 ft tall."),
        Q("style", "What do you have in mind?", "text", help="For example: board and batten, or two rods and five shelves."),
        Q("outlets", "How many outlets and switches are on the wall?", "count"),
        yes_no("surface", "Is there brick, stone, plaster or a fireplace there?", "brick, stone, plaster or a fireplace"),
    )),
    Job("tile", "Tile floor or backsplash", "The full area, the edges, outlets, and any cracked or loose tile.", (
        Q("where", "Where does the tile go?", "choice", ("floor", "kitchen backsplash", "other wall")),
        Q("size", "About how big is the area?", "text", help="For example: 8 ft by 10 ft."),
        Q("tile", "What size and kind of tile?", "text", help="\"Not sure yet\" is fine."),
        Q("current", "What is on that surface now?", "text"),
        yes_no("match", "Are we matching or patching old tile?", "matching or patching old tile"),
    )),
    Job("vanity", "Bathroom vanity", "The whole vanity, under the sink with a tape measure showing the drain, and the shutoff valves.", (
        Q("old_size", "How wide is the vanity now, in inches?", "count"),
        Q("new_size", "How wide should the new one be, in inches?", "count", help="Enter the same number to keep the size."),
        Q("sinks", "How many sinks, now and after?", "text", help="For example: one now, two after."),
        Q("top", "Does it need a new top and faucet?", "choice", ("both", "top only", "faucet only", "neither", UNSURE)),
        yes_no("wall_hung", "Will the new one hang on the wall?", "a wall-hung vanity needs framing checked"),
    )),
    Job("shower", "Shower", "The full shower, the drain, the valve, the floor edges, and the ceiling below.", (
        Q("now", "What is there now?", "choice", ("shower", "tub", "tub with a shower", "nothing yet"),
          stop={"tub": "changing a tub to a shower", "tub with a shower": "may change a tub to a shower",
                "nothing yet": "a new shower where there was none"}),
        Q("finish", "What kind of walls?", "choice", ("wall panels", "tile", UNSURE),
          stop={"tile": "tiled shower: waterproofing needs a visit"}),
        Q("size", "About how wide, deep and tall is it?", "text"),
        Q("extras", "Any glass door, niche, bench or grab bars?", "text", required=False),
        yes_no("curbless", "Do you want no step at the entry?", "no-step entry may need the floor framing changed"),
    )),
    Job("bathroom", "Full bathroom", "The view from the door, every wall, under the sink, the shower, the toilet base, and the ceiling below.", (
        Q("size", "About how big is the room?", "text"),
        Q("replace", "What should be replaced?", "text", help="For example: everything except the tub."),
        Q("only", "Is it the only bathroom in the house?", "choice", (YES, NO)),
        yes_no("layout", "Will anything change places?", "the layout may change"),
    )),
    Job("kitchen", "Kitchen", "Each wall, the ceiling, the floor, under the sink, and the range.", (
        Q("scope", "Which is closest?", "choice",
          ("refresh: keep the cabinets", "replace everything in place", "change the layout", UNSURE),
          stop={"change the layout": "the layout changes"}),
        Q("cabinets", "About how many cabinet doors and drawers are there?", "count"),
        Q("counters", "What counters would you like?", "text", help="\"Not sure yet\" is fine."),
        Q("range", "Is the range gas or electric?", "choice", ("gas", "electric", UNSURE)),
        Q("appliances", "Which appliances are new or moving?", "text", help="\"None\" is fine."),
    )),
    Job("other", "Something else", "The whole area, from a few sides.", (
        Q("what", "What would you like done?", "text"),
    )),
)}


class BadAnswer(ValueError):
    """The message is shown to the homeowner."""


def _whole(raw: object, low: int, high: int, what: str) -> int:
    if isinstance(raw, bool) or not isinstance(raw, (int, str)) or not str(raw).strip().isdecimal():
        raise BadAnswer(f"Please enter a whole number for: {what}")
    n = int(str(raw).strip()[:9])
    if not low <= n <= high:
        raise BadAnswer(f"Please check this number: {what}")
    return n


def _rooms(raw: object, what: str) -> list[dict]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_ROOMS:
        raise BadAnswer(f"Please add between 1 and {MAX_ROOMS} rooms.")
    rooms = []
    for i, r in enumerate(raw, 1):
        if not isinstance(r, dict):
            raise BadAnswer(what)
        name = str(r.get("name") or "").strip()[:40] or f"Room {i}"
        sizes = {}
        for side in ("length", "width"):
            feet = _whole(r.get(f"{side}_ft", ""), 1, 100, f"{name}, {side} in feet")
            inches = _whole(r.get(f"{side}_in") or 0, 0, 11, f"{name}, {side} in inches")
            sizes[side] = feet * 12 + inches
        rooms.append({"name": name, "length_in": sizes["length"], "width_in": sizes["width"]})
    return rooms


def clean(job: Job, raw: object) -> dict:
    """The answers we asked for, checked. Anything else is dropped."""
    if not isinstance(raw, dict):
        raise BadAnswer("Please fill in the form.")
    out: dict = {}
    for q in (*job.questions, *COMMON):
        value = raw.get(q.id)
        if value in (None, "", []):
            if q.required:
                raise BadAnswer(f"Please answer: {q.text}")
            continue
        if q.kind == "rooms":
            out[q.id] = _rooms(value, q.text)
        elif q.kind == "count":
            out[q.id] = _whole(value, 0, 999, q.text)
        elif not isinstance(value, str):
            raise BadAnswer(f"Please answer: {q.text}")
        elif q.kind == "choice":
            if value not in q.options:
                raise BadAnswer(f"Please pick one: {q.text}")
            out[q.id] = value
        else:
            text = value.strip()[:1000]
            if q.required and not text:
                raise BadAnswer(f"Please answer: {q.text}")
            out[q.id] = text
    return out


def reasons(job: Job, answers: dict, photos: int) -> list[str]:
    """Why a person has to look first. Empty means no answer raised a concern."""
    found = [q.stop[answers[q.id]] for q in (*job.questions, *COMMON)
             if isinstance(answers.get(q.id), str) and answers[q.id] in q.stop]
    if not photos:
        found.append("no photos were sent")
    return found


def readable(job: Job, answers: dict) -> list[tuple[str, str]]:
    out = []
    for q in (*job.questions, *COMMON):
        if q.id in answers:
            value = answers[q.id]
            if q.kind == "rooms":
                value = "; ".join(f"{r['name']}: {feet(r['length_in'])} x {feet(r['width_in'])}" for r in value)
            out.append((q.text, str(value)))
    return out


def feet(inches: int) -> str:
    return f"{inches // 12} ft" + (f" {inches % 12} in" if inches % 12 else "")
