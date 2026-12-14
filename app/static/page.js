const $ = (id) => document.getElementById(id);
const messages = JSON.parse($("messages").textContent);
const say = (key, values = {}) => messages[key].replace(/\{(\w+)\}/g, (_, name) => values[name]);
const still = matchMedia("(prefers-reduced-motion: reduce)");
const wide = matchMedia("(min-width: 60rem)");
const clamp = (x, low, high) => Math.min(high, Math.max(low, x));

const MINUS = "−";
const signed = (x) => `${x < 0 ? MINUS : "+"}${Math.abs(x).toFixed(0)}%`;
const percent = (share) => (share * 100).toFixed(1).replace("-", MINUS);

function draw(tag, attributes = {}, text) {
  const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
  if (text !== undefined) element.textContent = text;
  return element;
}
const place = (element, x, y, angle = 0) =>
  element.setAttribute(
    "transform",
    `translate(${x.toFixed(2)} ${y.toFixed(2)}) rotate(${angle.toFixed(2)})`,
  );

/* The road. One day is DAY units long and one percent of return is RISE units high.
   Returns are added up, not compounded. The height at the end is then exactly what the
   optimizer maximises: the average daily return times the number of days. */

const DAY = 14;
const RISE = 9;
const BEFORE = 130; // flat days in front of the first one
const AFTER = 90;
const FINISH = 506;

let days = []; // a row of ten returns for each day, in percent
let months = []; // [day, "Apr 2023"]
let heights = []; // the road as it is drawn now, flat ends included
let layers = new Array(10).fill(0); // the cake as it is drawn now, in percent

function roadFor(weights) {
  const road = new Array(BEFORE + days.length + AFTER).fill(0);
  let height = 0;
  for (let i = BEFORE; i < road.length; i++) {
    const row = days[i - BEFORE];
    if (row) height += row.reduce((sum, value, k) => sum + value * weights[k], 0);
    road[i] = height;
  }
  return road;
}

/** Height of the road at a distance from the first day, both in units. */
function roadAt(x) {
  const at = clamp(x / DAY + BEFORE, 0, heights.length - 1.001);
  const i = Math.floor(at);
  return (heights[i] + (heights[i + 1] - heights[i]) * (at - i)) * RISE;
}

const WHEELS = [-95, 110];
const RADIUS = 25;

/** Height of the axle when the wheel rests on the road. */
function axleAt(x) {
  let top = -Infinity;
  for (let d = -RADIUS; d <= RADIUS; d += 2.5) {
    top = Math.max(top, roadAt(x + d) + Math.sqrt(RADIUS ** 2 - d ** 2));
  }
  return top + 5;
}

/** The camera follows the average of the road, so that the bumps stay visible. */
function cameraAt(day) {
  let sum = 0;
  for (let d = -28; d <= 28; d += 2) sum += roadAt((day + d) * DAY);
  return sum / 29;
}

/* What stands along the road */

const random = ((seed) => () => (seed = (seed * 16807) % 2147483647) / 2147483647)(7);
const TREES = [
  [136, "<path class='trunk' d='M0 30V-60'/><circle class='leaf-1' cy='-92' r='44'/><circle class='leaf-2' cx='-9' cy='-101' r='29'/>"],
  [190, "<path class='trunk' d='M0 30V-30'/><path class='leaf-1' d='M0 -190Q44 -80 26 -24H-26Q-44 -80 0 -190Z'/><path class='leaf-2' d='M0 -190Q-44 -80 -26 -24H-4Z'/>"],
  [102, "<path class='trunk' d='M0 30V-40'/><circle class='leaf-2' cx='-22' cy='-58' r='30'/><circle class='leaf-1' cx='20' cy='-66' r='36'/><circle class='leaf-3' cx='10' cy='-78' r='6'/><circle class='leaf-3' cx='-24' cy='-60' r='6'/><circle class='leaf-3' cx='34' cy='-50' r='6'/>"],
];
const roadside = []; // [element, distance, height]
const dates = []; // the same, only the months

function plant() {
  for (let day = 14; day < 500; day += 9 + random() * 20) {
    const tree = draw("g");
    const size = 0.75 + random() * 0.5;
    const sized = draw("g", { transform: `scale(${size.toFixed(2)})` });
    const [height, drawing] = TREES[Math.floor(random() * 3)];
    sized.innerHTML = drawing; // one of the fixed drawings above
    tree.append(sized);
    $("trees").append(tree);
    roadside.push([tree, day * DAY, height * size]);
  }
  for (let day = 40; day < 490; day += 50) {
    const sign = draw("g");
    sign.append(
      draw("path", { class: "post", d: "M0 4V-74" }),
      draw("path", { class: "cream", d: "M-40 -112H40V-72H-40Z" }),
      draw("text", { class: "height", y: -85 }),
    );
    $("signs").append(sign);
    roadside.push([sign, day * DAY, 112]);
  }
  for (const [day, name] of months) {
    const label = draw("text", { class: "month", y: 46 }, name);
    $("dates").append(label);
    dates.push([label, day * DAY]);
    roadside.push([label, day * DAY, 0]);
  }
  roadside.push([$("bakery"), 20, 190], [$("party"), FINISH * DAY + 40, 0]);
}

/** Hills that repeat after `width`, drawn twice so that they can scroll for ever. */
function hills(id, width, height, waves) {
  let line = "M0 900";
  for (let x = 0; x <= 2 * width; x += 20) {
    const turn = (x / width) * 2 * Math.PI;
    const y = waves.reduce((sum, [times, tall, shift]) => sum + tall * Math.sin(turn * times + shift), height);
    line += `L${x} ${(-y).toFixed(1)}`;
  }
  $(id).append(draw("path", { class: `hill-${id}`, d: `${line}V900Z` }));
  return width;
}
const FAR = hills("far", 1900, 170, [[2, 46, 0], [5, 20, 1], [3, 24, 2]]);
const NEAR = hills("near", 2300, 60, [[3, 34, 1], [7, 12, 0]]);

function pave() {
  const points = heights.map((h, i) => `${(i - BEFORE) * DAY} ${(-h * RISE).toFixed(1)}`).join("L");
  $("lane").setAttribute("d", `M${points}`);
  $("soil").setAttribute("d", `M${points}V1400H${-BEFORE * DAY}V1400Z`);
  for (const [element, x] of roadside) {
    place(element, x, -roadAt(x));
    const text = element.querySelector(".height");
    if (!text) continue;
    const height = Math.round(roadAt(x) / RISE);
    text.textContent = height ? signed(height) : "0%";
    text.classList.toggle("below", height < 0);
  }
}

/* The cake. The layers keep their order, A at the bottom. Moving a slider then makes them
   swell and shrink, and nothing jumps. */

const LETTERS = [..."ABCDEFGHIJ"];
const DARK_LETTER = new Set([1, 3, 4, 6, 7, 8, 9]); // on the pale flavours
const TALL = 2.15; // units for one percent
const DECK = -58;
const MIDDLE = -57;

const parts = LETTERS.map((_, i) => {
  const group = draw("g");
  const sponge = draw("rect", { class: `k${i}`, x: -75, width: 150, rx: 5 });
  const cream = draw("rect", { class: "cream", x: -77, width: 154, rx: 2.5 });
  const text = draw("text", { class: `layer-text ${DARK_LETTER.has(i) ? "dark" : "light"}` });
  group.append(sponge, cream, text);
  return { group, sponge, cream, text };
});
const gap = draw("g");
gap.append(
  draw("rect", { class: "missing", x: -74, width: 148, rx: 5 }),
  draw("text", { class: "missing-text" }, say("missing")),
);
const icing = draw("g");
icing.innerHTML =
  "<path class='rose' d='M-79 2V-9Q-79 -17 -70 -17H70Q79 -17 79 -9V6Q74 20 66 8Q58 -1 50 8Q42 26 33 9Q24 -1 14 8Q6 18 -3 8Q-12 -1 -22 9Q-30 30 -40 9Q-48 -1 -57 8Q-70 18 -79 2Z'/>" +
  "<path class='stem' d='M2 -38Q4 -54 18 -58'/><circle class='red' cy='-28' r='12'/><circle class='white' cx='-4' cy='-32' r='3'/>";
$("cake").append(gap, ...parts.map((part) => part.group), icing);

let sway = 0;
let swaySpeed = 0;
let lean = 0; // a cake on an impossible road is about to fall

/** How far the cake has moved sideways, and turned, at a height above the deck. */
function bend(height) {
  const share = height / 215;
  return [MIDDLE + (sway + lean) * share ** 1.5 * 26, (sway + lean) * share * 7];
}

function stack() {
  let tall = 0;
  parts.forEach(({ group, sponge, cream, text }, i) => {
    const height = layers[i] * TALL;
    const visible = height > 0.8;
    group.setAttribute("visibility", visible ? "visible" : "hidden");
    if (!visible) return;
    const [x, angle] = bend(tall + height / 2);
    place(group, x, DECK - tall, angle);
    sponge.setAttribute("y", -height);
    sponge.setAttribute("height", height);
    const filling = Math.min(5, height / 2);
    cream.setAttribute("y", -filling);
    cream.setAttribute("height", filling);
    text.setAttribute("y", -height / 2 + 4);
    text.textContent = height > 19 ? `${LETTERS[i]} ${Math.round(layers[i])}%` : "";
    tall += height;
  });
  const missing = 100 * TALL - tall;
  const incomplete = ride.incomplete && missing > 2;
  gap.setAttribute("visibility", incomplete ? "visible" : "hidden");
  icing.setAttribute("visibility", incomplete ? "hidden" : "visible");
  if (incomplete) {
    const [outline, label] = gap.children;
    place(gap, MIDDLE, DECK - tall);
    outline.setAttribute("y", -missing);
    outline.setAttribute("height", missing);
    label.setAttribute("y", -missing / 2 + 6);
  } else {
    const [x, angle] = bend(tall);
    place(icing, x, DECK - tall, angle);
  }
}

/* The ride: wheels on the road, a body on springs, and a cake that sways on the body */

const ride = { day: 0, driving: false, blocked: false, incomplete: false, seen: true };
let body = null;

function wheels() {
  const x = ride.day * DAY;
  const [rear, front] = WHEELS.map((offset) => axleAt(x + offset));
  const angle = Math.atan2(rear - front, WHEELS[1] - WHEELS[0]);
  return { rear, front, height: (rear + front) / 2, angle };
}

function settle() {
  const { height, angle } = wheels();
  body = { height, angle, rising: 0, turning: 0 };
}

const STEP = 1 / 120;
const DAYS_PER_SECOND = 19;

function advance() {
  if (ride.driving) ride.day = Math.min(FINISH, ride.day + DAYS_PER_SECOND * STEP);
  const target = wheels();
  const before = body.turning;
  body.rising += ((target.height - body.height) * 260 - body.rising * 17) * STEP;
  body.turning += ((target.angle - body.angle) * 260 - body.turning * 17) * STEP;
  // The springs give way, but the wheels never come through the deck.
  body.height = clamp(body.height + body.rising * STEP, target.height - 7, target.height + 12);
  body.angle += body.turning * STEP;
  const push = (body.turning - before) / STEP;
  swaySpeed += (-push * 0.75 - sway * 70 - swaySpeed * 4.5) * STEP;
  sway = clamp(sway + swaySpeed * STEP, -1.5, 1.5);
}

let view = { scale: 1, x: 0, y: 0, depth: 0, lead: { right: 0, bottom: 0 } }; // depth: the soil below the truck

function measure() {
  $("stage").style.setProperty("--buried", `${$("ground").offsetHeight}px`);
  const { width, height, top } = $("view").getBoundingClientRect();
  const large = wide.matches;
  const scale = large ? clamp(height / 690, 0.8, 1.35) : clamp(width / 560, 0.62, 0.95);
  // Where the introduction ends. On a phone it stands above the picture.
  const text = $("lead").getBoundingClientRect();
  const lead = { right: text.right + 16, bottom: text.bottom - top + 6 };
  const depth = (large ? 112 : 70) * scale;
  view = { scale, x: width * (large ? (width < 1200 ? 0.75 : 0.7) : 0.4), y: height - depth, depth, lead };
  $("sun").setAttribute("r", large ? 150 * scale : 90);
  $("sun").setAttribute("cx", width * (large ? 0.86 : 0.8));
  $("sun").setAttribute("cy", large ? height * 0.36 : 100);
}

function paint() {
  const { scale, x, y, lead } = view;
  const distance = ride.day * DAY;
  const camera = cameraAt(ride.day);
  const base = `translate(${x} ${y}) scale(${scale})`;
  $("world").setAttribute("transform", `${base} translate(${-distance} ${camera})`);
  $("truck").setAttribute("transform", `${base} translate(0 ${camera})`);
  $("barrier").setAttribute("transform", `${base} translate(250 ${camera - roadAt(distance + 250) + 2})`);
  // The controls would cut a month in half where the road runs low.
  for (const [label, at] of dates) {
    const low = (camera - roadAt(at) + 54) * scale > view.depth;
    label.setAttribute("visibility", low ? "hidden" : "visible");
  }
  // On a low screen a tree could stand in the introduction.
  for (const [element, at, height] of roadside) {
    if (!height) continue;
    const nearText = x + (at - distance - (element.id ? 410 : 50)) * scale < lead.right;
    const top = y + (camera - roadAt(at) - height) * scale;
    element.classList.toggle("away", nearText && top < lead.bottom);
  }
  // Distant hills move less, also when the road climbs.
  $("far").setAttribute("transform", `translate(${-((distance * 0.08) % FAR) * scale} ${y + camera * 0.1 * scale}) scale(${scale})`);
  $("near").setAttribute("transform", `translate(${-((distance * 0.28) % NEAR) * scale} ${y + camera * 0.22 * scale}) scale(${scale})`);

  const { rear, front } = wheels();
  const turn = ((distance / RADIUS) * 180) / Math.PI;
  place($("rear"), WHEELS[0], -rear, turn % 360);
  place($("front"), WHEELS[1], -front, turn % 360);
  const tilt = (body.angle * 180) / Math.PI;
  $("body").setAttribute("transform", `translate(0 ${18 - body.height}) rotate(${tilt} ${(WHEELS[0] + WHEELS[1]) / 2} 0)`);
  stack();
}

/* One loop for everything that moves. It stops when nothing does. */

let running = false;
let last = 0;
let rest = 0;
let change = null; // from one cake to the next

function frame(now) {
  const passed = Math.min(0.05, Math.max(0, now - last) / 1000);
  last = now;
  if (change) {
    const t = clamp((now - change.start) / 650, 0, 1);
    const ease = 1 - (1 - t) ** 3;
    const mix = (from, to) => from + (to - from) * ease;
    heights = change.to.road.map((to, i) => mix(change.from.road[i], to));
    layers = change.to.layers.map((to, i) => mix(change.from.layers[i], to));
    lean = mix(change.from.lean, change.to.lean);
    if (t === 1) change = null;
    pave();
  }
  for (rest += passed; rest >= STEP; rest -= STEP) advance();
  if (ride.driving && ride.day >= FINISH) setDriving(false);
  paint();
  const moving = Math.abs(swaySpeed) + Math.abs(body.turning) + Math.abs(body.rising) / 50 > 0.02;
  running = ride.seen && (ride.driving || change !== null || moving);
  if (running) requestAnimationFrame(frame);
}

function wake() {
  if (running || !body) return;
  running = true;
  last = performance.now();
  requestAnimationFrame(frame);
}

let wanted = !still.matches; // whether the visitor wants the truck to move

function setDriving(driving) {
  ride.driving = driving && !ride.blocked;
  $("stage").classList.toggle("driving", ride.driving);
  const button = $("drive");
  button.hidden = ride.blocked || still.matches;
  button.textContent = say(ride.driving ? "stop" : ride.day >= FINISH ? "again" : "drive");
  wake();
}

$("drive").addEventListener("click", () => {
  wanted = !ride.driving;
  if (wanted && ride.day >= FINISH) {
    ride.day = 0;
    settle();
  }
  setDriving(wanted);
});

new IntersectionObserver(([entry]) => {
  ride.seen = entry.isIntersecting;
  if (ride.seen) wake();
}).observe($("scene"));

const resized = new ResizeObserver(() => {
  measure();
  if (body) paint();
  if (current) chart();
});

/* The order */

const risk = $("risk");
const layer = $("layer");
const answers = new Map();
let current = null; // the answer for the chosen layer limit
let widest = null; // the answer for the highest one

async function portfolios(limit) {
  if (!answers.has(limit)) {
    const response = await fetch(`/sample-portfolios?layer=${limit}`);
    if (!response.ok) throw new Error(`status ${response.status}`);
    answers.set(limit, await response.json());
  }
  return answers.get(limit);
}

async function order() {
  for (const input of [risk, layer]) {
    const text = say("percent", { value: input.value });
    $(`${input.id}-value`).textContent = text;
    input.setAttribute("aria-valuetext", text);
    $(`order-${input.id}`).textContent = (input.value / 100).toFixed(2);
  }
  const limit = Number(layer.value);
  try {
    const answer = await portfolios(limit);
    if (limit !== Number(layer.value)) return; // the visitor has moved on
    current = answer;
  } catch {
    $("result").textContent = say("unreachable");
    $("why").textContent = "";
    return;
  }
  serve();
}

function serve() {
  const { by_risk: best, calmest, lowest_volatility: lowest } = current;
  const values = { risk: Number(risk.value), layer: Number(layer.value) };
  const cake = best[values.risk];
  const incomplete = lowest === null;
  let shown = cake;

  if (incomplete) {
    values.share = values.layer * 10;
    tell("too_thin", "too_thin_why", values);
    refuse(values.share, "too_thin_fix", layer, 10);
    shown = { weights: LETTERS.map(() => values.layer / 100) };
  } else if (!cake) {
    values.lowest = percent(calmest.volatility);
    tell("too_calm", "too_calm_why", values);
    refuse(values.lowest, "too_calm_fix", risk, Math.min(...Object.keys(best)));
    shown = calmest;
  } else {
    values.climb = percent(cake.expected_return);
    values.shake = percent(cake.volatility);
    const spare = values.risk / 100 - cake.volatility > 0.004;
    const reason = values.layer === 10 ? "only" : spare ? "spare" : "best";
    tell(cake.expected_return < 0 ? "falls" : "climbs", reason, values);
  }
  ride.incomplete = incomplete;
  ride.blocked = !cake;
  $("rescue").hidden = Boolean(cake);
  $("barrier").setAttribute("visibility", cake ? "hidden" : "visible");

  // The striped part of a slider is what cannot be ordered at the moment.
  const part = (value, input) => clamp((value - input.min) / (input.max - input.min), 0, 1);
  $("risk-no").style.setProperty("--no", incomplete ? 1 : part(lowest * 100, risk));
  $("layer-no").style.setProperty("--no", part(9, layer));

  listLayers(shown.weights);
  show(roadFor(shown.weights), shown.weights.map((weight) => weight * 100), cake || incomplete ? 0 : 1.9);
  chart();
}

function tell(verdict, why, values) {
  $("result").textContent = say(verdict, values);
  $("why").textContent = say(why, values);
}

function refuse(sign, fix, input, value) {
  $("barrier-text").textContent = say("percent", { value: sign });
  $("rescue").textContent = say(fix, { value });
  $("rescue").onclick = () => {
    input.value = value;
    input.focus({ preventScroll: true }); // the button is about to disappear
    order();
  };
}

function listLayers(weights) {
  const items = weights.map((weight, i) => {
    const item = document.createElement("li");
    const swatch = draw("svg", { viewBox: "0 0 27 18", "aria-hidden": "true" });
    swatch.append(draw("rect", { class: `k${i}`, width: 27, height: 18, rx: 4 }));
    item.append(swatch, `${LETTERS[i]} ${percent(weight)}%`);
    return item;
  });
  $("recipe").replaceChildren(...items.filter((_, i) => weights[i] >= 0.0005));
}

function show(road, cake, tipped) {
  if (still.matches || !heights.length) {
    [heights, layers, lean] = [road, cake, tipped];
    pave();
    settle();
    measure();
    paint();
  } else {
    change = {
      start: performance.now(),
      from: { road: heights, layers, lean },
      to: { road, layers: cake, lean: tipped },
    };
  }
  setDriving(wanted && ride.day < FINISH);
}

$("controls").addEventListener("input", order);
$("controls").addEventListener("submit", (event) => event.preventDefault());

// The track of the first slider is a road that gets rougher to the right.
$("wave").setAttribute(
  "d",
  `M${Array.from({ length: 201 }, (_, i) => `${i * 2} ${(22 + Math.sin(i * 0.66) * (0.6 + (i / 200) ** 1.4 * 19)).toFixed(1)}`).join("L")}`,
);

/* The map */

const EDGES = { left: 5, right: 35, bottom: -27, top: 9 }; // percent

function chart() {
  const svg = $("map");
  const { width, height } = $("chart").getBoundingClientRect();
  if (!widest || !width) return;
  const foot = height - 30; // the sheet ends here, the numbers stand below
  const X = (x) => 12 + ((x - EDGES.left) / (EDGES.right - EDGES.left)) * (width - 24);
  const Y = (y) => 74 + ((EDGES.top - y) / (EDGES.top - EDGES.bottom)) * (foot - 102);
  const add = (tag, attributes, text) => svg.append(draw(tag, attributes, text));
  const curve = ({ calmest, by_risk: best }) =>
    calmest
      ? [calmest, ...Object.values(best)].map((p) => [X(p.volatility * 100), Y(p.expected_return * 100)])
      : [];
  const join = (points) => points.map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`).join("L");

  svg.replaceChildren();
  add("rect", { class: "sheet", width, height: foot });
  const line = curve(current);
  if (line.length) {
    const [startX, startY] = line[0];
    add("path", { class: "possible", d: `M${startX} ${foot}V${startY}L${join(line)}L${width} ${line.at(-1)[1]}V${foot}Z` });
  }
  add("path", { class: "zero", d: `M8 ${Y(0)}H${width - 8}` });
  for (const y of [5, 0, -10, -20]) {
    add("text", { class: "tick from", x: 10, y: Y(y) - 6 }, y ? signed(y) : "0%");
  }
  for (const x of [10, 15, 20, 25, 30]) {
    add("text", { class: "tick", x: X(x), y: height - 8 }, `${x}%`);
  }
  add("text", { class: "axis from", x: 10, y: 22 }, say("map_y"));
  add("text", { class: `axis to ${line.length ? "on-land" : ""}`, x: width - 12, y: foot - 12 }, say("map_x"));
  add("text", { class: "empty to", x: width - 12, y: 26 }, say("map_empty"));
  add("path", { class: "widest", d: `M${join(curve(widest))}` });
  if (line.length) add("path", { class: "frontier", d: `M${join(line)}` });

  widest.alone.forEach(([volatility, climb], k) => {
    const [x, y] = [volatility * 100, climb * 100];
    const beyond = y < EDGES.bottom;
    const [cx, cy] = [X(x), beyond ? foot - 50 : Y(y)];
    add("circle", { class: `k${k}`, cx, cy, r: 16 });
    add("text", { class: `letter ${DARK_LETTER.has(k) ? "dark" : "light"}`, x: cx, y: cy + 6 }, LETTERS[k]);
    if (beyond) add("text", { class: "tick to on-land", x: cx - 22, y: cy + 6 }, signed(y));
  });

  const mine = current.by_risk[risk.value];
  if (!mine) return;
  const [x, y] = [X(mine.volatility * 100), Y(mine.expected_return * 100)];
  const long = say("map_you").length * 9 + 24;
  add("path", { class: "pole-edge", d: `M${x} ${y}V${y - 60}` });
  add("path", { class: "pole", d: `M${x} ${y}V${y - 60}` });
  add("path", { class: "red", d: `M${x} ${y - 62}h${long}l-10 15l10 15h${-long}Z` });
  add("text", { class: "flag-text", x: x + long / 2 - 4, y: y - 41 }, say("map_you"));
  add("circle", { class: "red", cx: x, cy: y, r: 8 });
}

/* Start */

async function start() {
  const [csv, all] = await Promise.all([
    fetch("/example_returns.csv").then((response) => response.text()),
    portfolios(Number(layer.max)),
    document.fonts.ready,
  ]);
  const rows = csv.trim().split(/\r?\n/).slice(1).map((row) => row.split(","));
  days = rows.map((row) => row.slice(1).map((value) => Number(value) * 100));
  const name = new Intl.DateTimeFormat(document.documentElement.lang, {
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
  months = rows
    .map(([date], day) => [day, name.format(new Date(`${date}T00:00:00Z`))])
    .filter(([day]) => day % 21 === 10);
  widest = all;
  ride.day = still.matches ? FINISH : 0;
  plant();
  await order();
  $("stage").classList.add("ready");
  resized.observe($("stage"));
}

start().catch(() => {
  $("result").textContent = say("unreachable");
});
