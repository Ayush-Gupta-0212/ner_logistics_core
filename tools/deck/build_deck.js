// Builds docs/presentation/NER-Control-Tower.pptx from the demo screenshots.
//
//   backend\.venv\Scripts\python.exe tools\deck\prepare_images.py   (after scripts\demo_screenshots.py)
//   node tools\deck\build_deck.js
//
// Visual language: the app's own road-status colours (teal open, amber restricted, rose blocked) as dots and
// pills, real screenshots in a dark "screen" frame, dark slides for the title / demo / close, light elsewhere.

const path = require("path");
const pptxgen = require("pptxgenjs");
const { applyTheme } = require("./apply_theme.js");

const OUT = path.resolve(__dirname, "../../docs/presentation/NER-Control-Tower.pptx");
const IMG = (name) => path.join(__dirname, "img", `${name}.jpg`);
const TESTS = process.env.DECK_TESTS || "48";

const THEME = {
  name: "NER Control Tower",
  headFontFace: "Segoe UI Semibold",
  bodyFontFace: "Segoe UI",
  colors: {
    dk1: "0F172A", lt1: "FFFFFF", dk2: "0B1220", lt2: "EEF2F6",
    accent1: "0E7490", accent2: "14B8A6", accent3: "F59E0B", accent4: "E11D48", accent5: "64748B", accent6: "22D3EE",
    hlink: "0E7490", folHlink: "64748B",
  },
};
const HEX = THEME.colors;

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5 in
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "NER Logistics Control Tower";
pres.subject = "Live road status, rerouting and disruption risk for North-East India's hill highways";
const C = pres.SchemeColor;
const S = pres.shapes;
const HEAD = "+mj-lt"; // theme heading font, for big numbers

const STATUS = { open: C.accent2, restricted: C.accent3, blocked: C.accent4 };

// ---------------------------------------------------------------- layouts
const titlePh = (color) => ({
  placeholder: {
    options: { name: "title", type: "title", x: 0.6, y: 0.42, w: 12.1, h: 0.85, fontSize: 34, bold: true, color, align: "left", valign: "middle", margin: 0 },
    text: "",
  },
});
const footer = (color) => ({ text: { text: "NER Logistics Control Tower", options: { x: 0.6, y: 6.98, w: 6, h: 0.3, fontSize: 10, color, margin: 0 } } });
const number = (color) => ({ x: 12.15, y: 6.98, w: 0.55, h: 0.3, fontSize: 10, color, align: "right" });

pres.defineSlideMaster({ title: "COVER_DARK", background: { color: C.text2 }, objects: [] });
pres.defineSlideMaster({ title: "CONTENT_LIGHT", background: { color: C.background1 }, objects: [titlePh(C.text1), footer(C.accent5)], slideNumber: number(C.accent5) });
pres.defineSlideMaster({ title: "CONTENT_DARK", background: { color: C.text2 }, objects: [titlePh(C.background1), footer(C.accent5)], slideNumber: number(C.accent5) });

// ---------------------------------------------------------------- building blocks
function screen(slide, img, x, y, w, h, { dark = false, name = "screenshot", alt = "" } = {}) {
  slide.addShape(S.ROUNDED_RECTANGLE, {
    x: x - 0.07, y: y - 0.07, w: w + 0.14, h: h + 0.14, rectRadius: 0.09,
    fill: { color: C.text2 }, line: { color: dark ? "243247" : HEX.dk2, width: 1 },
    shadow: { type: "outer", color: "000000", blur: 14, offset: 5, angle: 90, opacity: dark ? 0.55 : 0.3 },
    objectName: `${name} frame`,
  });
  slide.addImage({ path: img, x, y, w, h, altText: alt, objectName: name });
}

function dotRow(slide, x, y, w, color, head, body, { dark = false, h = 1.05, size = 17 } = {}) {
  slide.addShape(S.OVAL, { x, y: y + 0.09, w: 0.2, h: 0.2, fill: { color }, line: { type: "none" }, objectName: `${head} marker` });
  slide.addText(
    [
      { text: head, options: { bold: true, fontSize: size, color: dark ? C.background1 : C.text1, breakLine: true } },
      { text: body, options: { fontSize: size - 3, color: dark ? C.background2 : C.accent5 } },
    ],
    { x: x + 0.38, y, w: w - 0.38, h, margin: 0, valign: "top", paraSpaceAfter: 3, isTextBox: true, objectName: head },
  );
}

function stat(slide, x, y, w, value, label, { color = C.accent1, dark = false, size = 44, labelSize = 14 } = {}) {
  slide.addText(value, { x, y, w, h: size / 52, fontSize: size, bold: true, fontFace: HEAD, color, margin: 0, valign: "bottom", isTextBox: true, objectName: `stat ${value}` });
  slide.addText(label, { x, y: y + size / 52 + 0.05, w, h: 0.62, fontSize: labelSize, color: dark ? C.background2 : C.accent5, margin: 0, valign: "top", isTextBox: true, objectName: `stat label ${value}` });
}

function pill(slide, x, y, w, text, fill, { h = 0.34, size = 10, color = C.text2 } = {}) {
  slide.addShape(S.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: h / 2, fill: { color: fill }, line: { type: "none" }, objectName: `${text} pill` });
  slide.addText(text, { x, y, w, h, fontSize: size, bold: true, color, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: `${text} pill text` });
}

function card(slide, x, y, w, h, { fill = C.background2, name = "card" } = {}) {
  slide.addShape(S.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.12, fill: { color: fill }, line: { type: "none" }, objectName: name });
}

function caption(slide, text, x, y, w, { dark = false } = {}) {
  slide.addText(text, { x, y, w, h: 0.32, fontSize: 11, italic: true, color: dark ? C.background2 : C.accent5, margin: 0, isTextBox: true, objectName: "caption" });
}

// ---------------------------------------------------------------- 1. cover
pres.addSection({ title: "Introduction" });
{
  const s = pres.addSlide({ masterName: "COVER_DARK", sectionTitle: "Introduction" });
  s.addImage({ path: IMG("hero"), x: 6.9, y: 0, w: 6.433, h: 7.5, sizing: { type: "cover", w: 6.433, h: 7.5 }, altText: "NH-10 corridor on a dark terrain map, with a blocked section in red and rerouted trucks", objectName: "hero" });
  s.addText("INT253 · DJANGO PROJECT", { x: 0.7, y: 1.45, w: 5.8, h: 0.35, fontSize: 12, bold: true, charSpacing: 3, color: C.accent6, margin: 0, isTextBox: true, objectName: "eyebrow" });
  s.addText("NER Logistics Control Tower", { x: 0.7, y: 1.85, w: 5.9, h: 1.85, fontSize: 46, bold: true, fontFace: HEAD, color: C.background1, margin: 0, valign: "top", isTextBox: true, objectName: "cover title" });
  s.addText("Live road status, instant rerouting and disruption risk for North-East India's hill highways", { x: 0.7, y: 3.8, w: 5.7, h: 1.0, fontSize: 18, color: C.background2, margin: 0, valign: "top", isTextBox: true, objectName: "cover subtitle" });
  pill(s, 0.7, 5.05, 1.05, "OPEN", STATUS.open);
  pill(s, 1.9, 5.05, 1.55, "RESTRICTED", STATUS.restricted);
  pill(s, 3.6, 5.05, 1.25, "BLOCKED", STATUS.blocked, { color: C.background1 });
  s.addText("Problem statement SIH26002 · Ministry of Development of North Eastern Region", { x: 0.7, y: 6.2, w: 5.9, h: 0.3, fontSize: 11, color: C.accent5, margin: 0, isTextBox: true, objectName: "context" });
  s.addText("Your name · Registration number", { x: 0.7, y: 6.6, w: 5.9, h: 0.35, fontSize: 13, color: C.background2, margin: 0, isTextBox: true, objectName: "presenter" });
  s.addNotes("Introduce yourself. One sentence: this is a control tower for the hill highways of North-East India that shows which roads are open, reroutes trucks the moment a road closes, and warns when a section is likely to fail. Built with Django, PostGIS and React. Then move to the problem.");
}

// ---------------------------------------------------------------- 2. problem
{
  const s = pres.addSlide({ masterName: "CONTENT_LIGHT", sectionTitle: "Introduction" });
  s.addText("A closed hill road goes unseen for hours", { placeholder: "title" });
  dotRow(s, 0.6, 1.75, 6.3, STATUS.blocked, "Monsoon landslides cut the lifelines", "NH-10 to Sikkim and NH-6 / NH-27 to the Barak valley run through landslide-prone gorges.", { h: 1.15 });
  dotRow(s, 0.6, 3.15, 6.3, STATUS.restricted, "Road status travels by phone", "Calls and WhatsApp messages: late, unverified and scattered across departments.", { h: 1.15 });
  dotRow(s, 0.6, 4.55, 6.3, STATUS.open, "Trucks find out at the block", "Fuel, rice and medicine wait, and nobody knows the legal detour for a heavy truck.", { h: 1.15 });
  card(s, 7.55, 1.6, 5.15, 4.75, { name: "stats card" });
  stat(s, 7.95, 1.85, 4.4, "89 km", "Sevoke to Gangtok on NH-10: 3.9 h by truck");
  stat(s, 7.95, 3.3, 4.4, "+84 km", "Detour via NH-717A when the Teesta gorge closes", { color: C.accent4 });
  stat(s, 7.95, 4.75, 4.4, "8.1 h", "Trip time on that detour, if the driver even knows it", { color: C.accent3 });
  caption(s, "Computed by this project on the OpenStreetMap road network.", 7.55, 6.45, 5.15);
  s.addNotes("The North-East depends on a few hill highways. NH-10 is Sikkim's main road link; NH-6 and NH-27 connect Guwahati to Silchar. Every monsoon, landslides close them. Today the information moves by phone calls, so trucks drive up to the block and wait. The numbers on the right come from our own network analysis: closing the Teesta gorge turns an 89 km trip into a 174 km detour.");
}

// ---------------------------------------------------------------- 3. solution
pres.addSection({ title: "The system" });
{
  const s = pres.addSlide({ masterName: "CONTENT_LIGHT", sectionTitle: "The system" });
  s.addText("One live screen for roads, trucks and risk", { placeholder: "title" });
  screen(s, IMG("03-scenario-start"), 0.6, 1.6, 7.3, 4.106, { name: "control tower", alt: "Control Tower: map of NH-10 with trucks, KPI strip, alert feed and route planner" });
  caption(s, "The Control Tower at the start of the demo: 16 simulated convoys on NH-10.", 0.6, 5.9, 7.3);
  dotRow(s, 8.4, 1.6, 4.35, STATUS.open, "Live road status", "Every change is an event; the newest observation wins, even when it syncs late.");
  dotRow(s, 8.4, 2.75, 4.35, C.accent1, "Instant rerouting", "Only the affected trucks, from their next junction, within weight limits.");
  dotRow(s, 8.4, 3.9, 4.35, STATUS.restricted, "Disruption risk", "Rain and terrain give each section a score, with plain-language reasons.");
  dotRow(s, 8.4, 5.05, 4.35, C.accent5, "Live fleet", "Convoys move on real roads; dead zones show last-seen positions.");
  s.addNotes("This is the whole product on one screen. Top: live KPIs. Left: alerts. Right: details and the route planner. The map shows every section coloured by status, and the glow is disruption risk. Four ideas: status is an event log, rerouting is instant and vehicle-aware, risk is explained, and the fleet is live.");
}

// ---------------------------------------------------------------- 4. demo storyline
{
  const s = pres.addSlide({ masterName: "CONTENT_DARK", sectionTitle: "The system" });
  s.addText("Live demo: Monsoon Night on NH-10", { placeholder: "title" });
  const steps = [
    ["Evening traffic", "16 convoys on NH-10, every section open", STATUS.open],
    ["Heavy-rain alert", "Gorge sections flagged HIGH, Melli – Rangpo among them", STATUS.restricted],
    ["First field report", "Landslide at Melli: unverified, so the road stays open", STATUS.restricted],
    ["Second officer confirms", "Verified, road closed; about 10 trucks rerouted in under a second", STATUS.blocked],
    ["10 t Bailey bridge", "Heavy trucks reroute or hold at a staging point", STATUS.restricted],
    ["One lane cleared", "Held trucks resume; detours dropped, about 20 h saved", STATUS.restricted],
    ["Road reopened", "Disruption cleared, every section open", STATUS.open],
  ];
  const x0 = 0.7, step = 1.78, cy = 2.1, d = 0.58;
  s.addShape(S.LINE, { x: x0 + d / 2, y: cy + d / 2, w: step * (steps.length - 1), h: 0, line: { color: "334155", width: 2 }, objectName: "timeline" });
  steps.forEach(([title, text, color], i) => {
    const x = x0 + i * step;
    s.addShape(S.OVAL, { x, y: cy, w: d, h: d, fill: { color }, line: { color: HEX.dk2, width: 3 }, objectName: `step ${i + 1}` });
    s.addText(String(i + 1), { x, y: cy, w: d, h: d, fontSize: 16, bold: true, fontFace: HEAD, color: color === STATUS.blocked ? C.background1 : C.text2, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: `step ${i + 1} number` });
    s.addText(
      [
        { text: title, options: { bold: true, fontSize: 14, color: C.background1, breakLine: true } },
        { text, options: { fontSize: 12, color: C.background2 } },
      ],
      { x: x - 0.05, y: cy + 0.8, w: 1.68, h: 2.3, margin: 0, valign: "top", paraSpaceAfter: 4, isTextBox: true, objectName: `step ${i + 1} text` },
    );
  });
  card(s, 0.6, 5.35, 12.1, 0.95, { fill: "162133", name: "keys card" });
  s.addText(
    [
      { text: "Presenter keys   ", options: { bold: true, color: C.accent6 } },
      { text: "N next step  ·  R reset  ·  1 / 2 / 3 cameras  ·  T 3D terrain  ·  P projector theme  ·  ? about", options: { color: C.background1 } },
    ],
    { x: 0.95, y: 5.35, w: 11.5, h: 0.95, fontSize: 15, valign: "middle", margin: 0, isTextBox: true, objectName: "keys" },
  );
  s.addNotes("Switch to the browser now. Sign in as control room, choose Monsoon Night on NH-10 and press Start, then N for each step. Talk over each step using this timeline. If anything goes wrong, press R to reset and continue from the slides that follow, which show each step.");
}

// ---------------------------------------------------------------- 5. landslide
{
  const s = pres.addSlide({ masterName: "CONTENT_DARK", sectionTitle: "The system" });
  s.addText("Landslide: every affected truck rerouted in < 1 s", { placeholder: "title" });
  screen(s, IMG("05-landslide-reroute"), 0.6, 1.55, 8.4, 4.725, { dark: true, name: "landslide", alt: "Melli to Rangpo section blocked in red; alert feed lists the rerouted trucks" });
  stat(s, 9.55, 1.55, 3.2, "< 1 s", "to reroute every affected truck (9 or 10, depending on where they are)", { color: C.accent6, dark: true, size: 40 });
  stat(s, 9.55, 3.15, 3.2, "0", "trucks left without a route", { color: C.accent2, dark: true, size: 40 });
  stat(s, 9.55, 4.75, 3.2, "6–8 h", "of driving to the block and back, avoided", { color: C.accent3, dark: true, size: 40 });
  s.addNotes("The second officer's report verifies the landslide and closes Melli to Rangpo. Only the trucks whose remaining route crosses that section are rerouted, starting from their next junction so nobody U-turns mid-road. Trucks already inside the closed stretch back out the way they came. The alert feed shows each truck and its extra time.");
}

// ---------------------------------------------------------------- 6. bridge
{
  const s = pres.addSlide({ masterName: "CONTENT_LIGHT", sectionTitle: "The system" });
  s.addText("Vehicle-aware routes around a 10 t bridge", { placeholder: "title" });
  screen(s, IMG("06-bridge-limit"), 0.6, 1.6, 7.6, 4.275, { name: "bridge limit", alt: "Bailey bridge limited to 10 t: heavy trucks holding, lighter trucks rerouted" });
  caption(s, "Step 4: three heavy trucks hold near Melli – Rangpo; lighter trucks continue on NH-717A.", 0.6, 6.05, 7.6);
  dotRow(s, 8.7, 1.6, 4.05, STATUS.restricted, "Bridge limits from OSM and inspectors", "A 25 t tanker is never sent over a 10 t Bailey bridge.", { h: 1.25 });
  dotRow(s, 8.7, 3.0, 4.05, STATUS.blocked, "No legal road? Hold, with a reason", "The truck waits at the nearest staging point instead of driving into a dead end.", { h: 1.25 });
  dotRow(s, 8.7, 4.4, 4.05, STATUS.open, "Roads reopen, trucks come back", "Held trucks resume and detours are dropped automatically.", { h: 1.25 });
  s.addNotes("The detour has a weak Bailey bridge. The same request gives different answers for different vehicles: light trucks keep using the detour, heavy trucks get another route or hold at a staging point, with the reason shown. When a lane reopens, held trucks resume and trucks on long detours switch back.");
}

// ---------------------------------------------------------------- 7. risk
{
  const s = pres.addSlide({ masterName: "CONTENT_LIGHT", sectionTitle: "The system" });
  s.addText("Risk is flagged early, with its reasons", { placeholder: "title" });
  card(s, 0.6, 1.6, 5.0, 2.0, { name: "results card" });
  stat(s, 0.9, 1.72, 2.1, "24%", "of landslide days caught by the trained model", { size: 36, labelSize: 12 });
  stat(s, 3.15, 1.72, 2.2, "6%", "by the hand-set formula, same alert budget", { size: 36, labelSize: 12, color: C.accent5 });
  s.addText("Flagging the top 3% of section-days, on 2015–2017 (years the model never saw).", { x: 0.9, y: 3.08, w: 4.5, h: 0.4, fontSize: 11, italic: true, color: C.accent5, margin: 0, isTextBox: true, objectName: "results note" });
  dotRow(s, 0.6, 3.85, 5.0, C.accent1, "Trained on 11 years", "611 dated landslides (NASA catalog) and daily rainfall (ERA5), 2007–2017.", { h: 1.0, size: 16 });
  dotRow(s, 0.6, 4.85, 5.0, STATUS.restricted, "Explains every score", "Rain in 72 h and 30 days, forecast, slope, bends, relief, past slides nearby.", { h: 1.0, size: 16 });
  dotRow(s, 0.6, 5.85, 5.0, STATUS.blocked, "Advisory only", "A high score warns the control room; it never closes a road.", { h: 0.9, size: 16 });
  screen(s, IMG("04-heavy-rain-risk"), 6.05, 1.6, 6.7, 3.77, { name: "risk map", alt: "Gorge sections glowing with high disruption risk after heavy rain" });
  screen(s, IMG("panel-risk"), 10.45, 3.55, 2.0, 3.05, { name: "risk panel", alt: "Section panel: HIGH risk with its top reasons" });
  s.addNotes("The risk score comes from a trained model. We matched 611 dated landslides from NASA's Global Landslide Catalog to our road sections, with 11 years of daily rainfall, and trained gradient-boosted trees that can only push risk up with more rain. We tested on 2015 to 2017, years it never saw. Flagging the top 3% of days, it catches 24% of landslide days, against 6% for our hand-set formula and 3% for random. Absolute numbers are modest because the labels are thin, and the model card says so. Every score shows its reasons, and it never closes a road by itself.");
}

// ---------------------------------------------------------------- 7a. accessibility
{
  const s = pres.addSlide({ masterName: "CONTENT_DARK", sectionTitle: "The system" });
  s.addText("Who is cut off from a hospital, right now", { placeholder: "title" });
  screen(s, IMG("14-accessibility"), 0.6, 1.55, 8.4, 4.725, { dark: true, name: "accessibility", alt: "Villages and health facilities on the map, with one hospital's 90-minute reach" });
  stat(s, 9.55, 1.5, 3.2, "969", "villages and health facilities from OpenStreetMap, snapped to the roads", { color: C.accent6, dark: true, size: 40 });
  stat(s, 9.55, 3.1, 3.2, "~70 ms", "to recompute every village's drive time to a hospital after a status change", { color: C.accent2, dark: true, size: 40 });
  s.addText("Villages turn amber when the trip gets much longer and red when no road reaches a hospital. Isochrones show who a hospital can still reach within 90 minutes.", { x: 9.55, y: 4.75, w: 3.2, h: 1.6, fontSize: 13, color: C.background2, margin: 0, valign: "top", isTextBox: true, objectName: "access note" });
  s.addNotes("This answers the question in the project's title: accessibility. Villages and health facilities come from OpenStreetMap. After every road status change, a multi-source shortest-path search on the same in-memory graph gives every village its drive time to the nearest hospital, normally and now, in about 70 ms. The KPI at the top counts villages cut off and villages facing a much longer trip. Click a hospital to see who it can reach within 90 minutes, before and after a closure.");
}

// ---------------------------------------------------------------- 7b. field app
{
  const s = pres.addSlide({ masterName: "CONTENT_LIGHT", sectionTitle: "The system" });
  s.addText("Field reports work without signal", { placeholder: "title" });
  const phones = [
    ["field-02-report-offline", "1  Report offline"],
    ["field-03-queued", "2  Queued offline"],
    ["field-05-verified", "3  Synced, then verified"],
  ];
  const ph = 4.55, pw = ph * (412 / 915), gap = 0.32;
  phones.forEach(([img, label], i) => {
    const x = 0.75 + i * (pw + gap);
    screen(s, IMG(img), x, 1.55, pw, ph, { name: `phone ${i + 1}`, alt: label });
    s.addText(label, { x, y: 6.25, w: pw, h: 0.35, fontSize: 13, bold: true, color: C.text1, align: "center", margin: 0, isTextBox: true, objectName: `phone ${i + 1} label` });
  });
  const x = 7.85, w = 4.9;
  dotRow(s, x, 1.55, w, STATUS.open, "Three taps, no signal needed", "Type, photo, place (GPS or map). Saved on the phone until a network appears.", { h: 1.15, size: 16 });
  dotRow(s, x, 2.8, w, C.accent1, "Sent exactly once", "Each report carries its own ID, so a retried or replayed sync never makes a duplicate.", { h: 1.15, size: 16 });
  dotRow(s, x, 4.05, w, STATUS.restricted, "Late news can't overwrite newer news", "Status follows when a report was observed, not when it arrived; phone clocks are corrected.", { h: 1.15, size: 16 });
  dotRow(s, x, 5.3, w, C.accent5, "English and Hindi", "Officers and drivers choose their language; driver alerts arrive in it.", { h: 1.0, size: 16 });
  s.addNotes("This is the field app at /field, an installable web app. An officer at the slide has no signal: they pick the type, take a photo and mark the place, and the report waits on the phone. When a bar of signal appears, it syncs by itself, exactly once, because every report has its own ID. Status follows the time of observation, so a report that arrives hours late can't reopen or re-close a road against newer information. Our end-to-end test turns the network off, closes and reopens the app, and checks all of this.");
}

// ---------------------------------------------------------------- 7c. governance in action
{
  const s = pres.addSlide({ masterName: "CONTENT_DARK", sectionTitle: "The system" });
  s.addText("One report waits. Two close the road.", { placeholder: "title" });
  screen(s, IMG("ct-disruption-panel"), 0.6, 1.55, 8.4, 4.725, { dark: true, name: "incident panel", alt: "Control Tower incident panel: landslide on Melli to Rangpo, verified by two independent reports, 75% confidence" });
  stat(s, 9.55, 1.5, 3.2, "1", "officer report: control room alerted, road stays open", { color: C.accent3, dark: true, size: 40 });
  stat(s, 9.55, 3.1, 3.2, "2", "independent officers: verified, road closed, trucks rerouted", { color: C.accent4, dark: true, size: 40 });
  s.addText("Photos are checked for time, place and copies of another reporter's photo. Reopening is always a control-room decision.", { x: 9.55, y: 4.85, w: 3.2, h: 1.4, fontSize: 13, color: C.background2, margin: 0, valign: "top", isTextBox: true, objectName: "photo checks" });
  s.addNotes("One unverified report should never close a national highway, so a single report only alerts the control room. When a second, independent officer reports the same section, confidence crosses the line and the disruption is verified automatically, the road closes and trucks reroute. The control room can also verify, clear or dismiss by hand. A photo adds weight only if its time and place match the report, and a copy of someone else's photo doesn't count as independent.");
}

// ---------------------------------------------------------------- 8. architecture
pres.addSection({ title: "How it is built" });
{
  const s = pres.addSlide({ masterName: "CONTENT_LIGHT", sectionTitle: "How it is built" });
  s.addText("How the pieces fit together", { placeholder: "title" });
  const layers = [
    ["Clients", [["Control Tower", "React 19 · MapLibre GL"], ["Field & driver app", "Offline PWA · English / Hindi"]]],
    ["Django 5.2 · ASGI", [["REST API", "DRF + OpenAPI docs"], ["WebSockets", "Channels, sequence numbers"], ["Domain services", "status · routing · access"]]],
    ["Background", [["Fleet simulator", "SimClock · convoys · scenarios"], ["Celery worker + beat", "weather · trained risk model"]]],
    ["Data", [["PostgreSQL + PostGIS", "pgRouting · 85k segments"], ["Redis (Memurai)", "channel layer · broker · cache"], ["Routing graphs", "in memory · SciPy"]]],
  ];
  const top = 1.55, rowH = 1.05, gap = 0.3, x0 = 2.45, x1 = 10.6;
  layers.forEach(([label, boxes], r) => {
    const y = top + r * (rowH + gap);
    s.addText(label, { x: 0.6, y, w: 1.7, h: rowH, fontSize: 14, bold: true, color: r === 1 ? C.accent1 : C.text1, valign: "middle", margin: 0, isTextBox: true, objectName: `${label} label` });
    const bw = (x1 - x0 - 0.2 * (boxes.length - 1)) / boxes.length;
    boxes.forEach(([head, sub], i) => {
      const x = x0 + i * (bw + 0.2);
      const main = r === 1;
      s.addShape(S.ROUNDED_RECTANGLE, { x, y, w: bw, h: rowH, rectRadius: 0.1, fill: { color: main ? C.accent1 : C.background2 }, line: { type: "none" }, objectName: `${head} box` });
      s.addText(
        [
          { text: head, options: { bold: true, fontSize: 15, color: main ? C.background1 : C.text1, breakLine: true } },
          { text: sub, options: { fontSize: 12, color: main ? C.background2 : C.accent5 } },
        ],
        { x: x + 0.2, y, w: bw - 0.4, h: rowH, valign: "middle", margin: 0, isTextBox: true, objectName: `${head} text` },
      );
    });
    if (r < layers.length - 1) {
      s.addShape(S.LINE, { x: (x0 + x1) / 2, y: y + rowH + 0.03, w: 0, h: gap - 0.06, line: { color: HEX.accent5, width: 1.5, beginArrowType: "triangle", endArrowType: "triangle" }, objectName: `link ${r}` });
    }
  });
  card(s, 10.95, 1.55, 1.75, 5.25, { name: "inputs card" });
  s.addText(
    [
      { text: "Open data in", options: { bold: true, fontSize: 15, color: C.text1, breakLine: true } },
      { text: "OpenStreetMap roads", options: { fontSize: 12, color: C.accent5, breakLine: true } },
      { text: "Copernicus terrain", options: { fontSize: 12, color: C.accent5, breakLine: true } },
      { text: "Open-Meteo weather", options: { fontSize: 12, color: C.accent5 } },
    ],
    { x: 11.15, y: 1.55, w: 1.45, h: 5.25, valign: "middle", margin: 0, paraSpaceAfter: 14, isTextBox: true, objectName: "inputs" },
  );
  s.addNotes("Four layers. The browser talks to Django over REST for queries and a WebSocket for live events. Django runs on Uvicorn as an ASGI app, so the same process serves HTTP and WebSockets through Channels. Long-running work is outside the request cycle: a simulator process moves trucks, and Celery fetches weather and scores risk every hour. PostgreSQL with PostGIS stores the road network; Redis carries live events and Celery jobs. Routing runs on in-memory graphs built from the database.");
}

// ---------------------------------------------------------------- 9. django
{
  const s = pres.addSlide({ masterName: "CONTENT_LIGHT", sectionTitle: "How it is built" });
  s.addText("What Django does here", { placeholder: "title" });
  const apps = [
    ["gis_network", "GeoDjango models, network build, routing"],
    ["telemetry", "Trips, fleet simulator, scenario engine"],
    ["incidents", "Field reports, disruptions, verification"],
    ["risk_engine", "Weather ingestion and risk scoring"],
    ["accounts", "Custom User with roles, JWT sign-in"],
    ["accessibility", "Villages, hospitals, who is cut off"],
  ];
  const cw = 3.3, ch = 1.32;
  apps.forEach(([name, text], i) => {
    const x = 0.6 + (i % 2) * (cw + 0.25), y = 1.6 + Math.floor(i / 2) * (ch + 0.22);
    card(s, x, y, cw, ch, { name: `${name} card` });
    s.addText(
      [
        { text: `apps.${name}`, options: { bold: true, fontSize: 15, fontFace: "Consolas", color: C.accent1, breakLine: true } },
        { text, options: { fontSize: 13, color: C.text1 } },
      ],
      { x: x + 0.22, y, w: cw - 0.44, h: ch, valign: "middle", margin: 0, paraSpaceAfter: 3, isTextBox: true, objectName: `${name} text` },
    );
  });
  screen(s, IMG("13-api-docs"), 7.75, 1.6, 4.95, 2.785, { name: "api docs", alt: "Swagger UI listing the project's REST endpoints" });
  dotRow(s, 7.75, 4.65, 4.95, C.accent1, "REST + live events", "DRF with OpenAPI docs; Channels pushes changes over WebSockets.", { h: 0.85, size: 15 });
  dotRow(s, 7.75, 5.55, 4.95, STATUS.open, `${TESTS} automated tests`, "pytest + Hypothesis; management commands build, check and benchmark.", { h: 0.85, size: 15 });
  s.addNotes("Six Django apps, each with one job. GeoDjango gives spatial fields and indexes. DRF serves the API and drf-spectacular documents it at /api/docs. Channels handles WebSockets, Celery beat runs hourly jobs, and management commands build the road network, check it, benchmark routing and run the simulator. A custom User model carries roles: control room, field officer, driver.");
}

// ---------------------------------------------------------------- 9a. one click through every layer
const MONO = "Consolas";
{
  const s = pres.addSlide({ masterName: "CONTENT_LIGHT", sectionTitle: "How it is built" });
  s.addText("One click, through every layer", { placeholder: "title" });
  const rows = [
    ["Browser", "POST /api/network/sections/12/status/", "React sends {status: BLOCKED} with the JWT access token"],
    ["URLconf", "config/urls.py → gis_network/urls.py", "path() maps the URL to the view function"],
    ["DRF view", "gis_network/api.py · set_section_status", "@api_view · @permission_classes([IsControlRoom]) · serializer"],
    ["Service", "gis_network/services.py · apply_status_event", "@transaction.atomic · append StatusEvent · select_for_update"],
    ["After commit", "core/realtime.py · publish_on_commit", "transaction.on_commit → numbered event to Redis"],
    ["Channels", "core/consumers.py · ControlTowerConsumer", "every open browser gets it; the section turns red"],
    ["Simulator", "telemetry/simulator.py · check_status", "reroutes only trucks whose road ahead closed"],
  ];
  const y0 = 1.5, rh = 0.7;
  rows.forEach(([title, path, detail], i) => {
    const y = y0 + i * rh;
    s.addShape(S.OVAL, { x: 0.6, y: y + 0.13, w: 0.42, h: 0.42, fill: { color: C.accent1 }, line: { type: "none" }, objectName: `flow ${i + 1}` });
    s.addText(String(i + 1), { x: 0.6, y: y + 0.13, w: 0.42, h: 0.42, fontSize: 13, bold: true, color: C.background1, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: `flow ${i + 1} number` });
    s.addText(title, { x: 1.2, y, w: 1.75, h: rh, fontSize: 15, bold: true, color: C.text1, valign: "middle", margin: 0, isTextBox: true, objectName: `flow ${i + 1} title` });
    s.addText(
      [
        { text: path, options: { fontFace: MONO, fontSize: 12, color: C.accent1, breakLine: true } },
        { text: detail, options: { fontSize: 12, color: C.accent5 } },
      ],
      { x: 3.0, y, w: 5.9, h: rh, valign: "middle", margin: 0, isTextBox: true, objectName: `flow ${i + 1} detail` },
    );
    if (i < rows.length - 1) {
      s.addShape(S.LINE, { x: 0.81, y: y + 0.55, w: 0, h: rh - 0.42, line: { color: "CBD5E1", width: 1.5 }, objectName: `flow link ${i + 1}` });
    }
  });
  card(s, 9.25, 1.5, 3.5, 4.9, { name: "callers card" });
  s.addText(
    [
      { text: "Same service, four callers", options: { bold: true, fontSize: 15, color: C.text1, breakLine: true } },
      { text: "REST API", options: { bullet: true, fontSize: 13, color: C.text1, breakLine: true } },
      { text: "Django admin (save_model)", options: { bullet: true, fontSize: 13, color: C.text1, breakLine: true } },
      { text: "Verified field reports", options: { bullet: true, fontSize: 13, color: C.text1, breakLine: true } },
      { text: "Demo scenario", options: { bullet: true, fontSize: 13, color: C.text1, breakLine: true } },
      { text: "No path can skip the rules.", options: { fontSize: 12, italic: true, color: C.accent5, breakLine: true } },
      { text: " ", options: { fontSize: 8, breakLine: true } },
      { text: "Errors are HTTP codes", options: { bold: true, fontSize: 15, color: C.text1, breakLine: true } },
      { text: "401 no token · 403 not control room · 400 bad input · 404 unknown section", options: { fontSize: 13, color: C.accent5 } },
    ],
    { x: 9.5, y: 1.7, w: 3.05, h: 4.5, valign: "top", margin: 0, paraSpaceAfter: 5, isTextBox: true, objectName: "callers" },
  );
  s.addNotes("This is what happens inside Django when the control room clicks Block. The URLconf sends the request to a DRF view. DRF reads the JWT, our IsControlRoom permission class rejects anyone else with 403, and a serializer validates the body. The view then calls one service function, apply_status_event. In one database transaction it appends a StatusEvent, locks the section row with select_for_update so two reports at the same moment queue up, and recomputes the current status. Only after the commit, through transaction.on_commit, is the event published to Redis; Channels consumers push it to every open browser. The simulator, a separate process, sees the change and reroutes only the affected trucks. The API, the admin, verified field reports and the scenario all call this same service, so nothing can bypass the rules.");
}

// ---------------------------------------------------------------- 9b. models
{
  const s = pres.addSlide({ masterName: "CONTENT_LIGHT", sectionTitle: "How it is built" });
  s.addText("Models: roads in GeoDjango, status as an event log", { placeholder: "title" });
  const bw = 2.5, bh = 1.1, cols = [0.6, 3.45, 6.3], rowsY = [1.55, 3.25, 4.95];
  const box = (col, row, name, lines, highlight = false) => {
    const x = cols[col], y = rowsY[row];
    s.addShape(S.ROUNDED_RECTANGLE, { x, y, w: bw, h: bh, rectRadius: 0.1, fill: { color: highlight ? C.accent1 : C.background2 }, line: { type: "none" }, objectName: `${name} box` });
    s.addText(
      [
        { text: name, options: { bold: true, fontSize: 14, color: highlight ? C.background1 : C.text1, breakLine: true } },
        ...lines.map((l, i) => ({ text: l, options: { fontFace: MONO, fontSize: 10.5, color: highlight ? C.background2 : C.accent5, breakLine: i < lines.length - 1 } })),
      ],
      { x: x + 0.15, y, w: bw - 0.3, h: bh, valign: "middle", margin: 0, isTextBox: true, objectName: `${name} text` },
    );
  };
  box(0, 0, "Corridor", ["slug, name", "clip_area: MultiPolygon"]);
  box(1, 0, "CorridorSection", ["corridor FK, name", "geom: MultiLineString"]);
  box(2, 0, "RoadEdge", ["source, target, cost_s", "geom: LineString · GiST"]);
  box(0, 1, "Disruption", ["section FK, status", "confidence, point"]);
  box(1, 1, "StatusEvent", ["status, captured_at", "append-only log"], true);
  box(2, 1, "SectionStatus", ["OneToOne(section, pk)", "= latest captured_at"], true);
  box(0, 2, "IncidentReport", ["client_uuid: unique", "photo: ImageField"]);
  box(1, 2, "User", ["AbstractUser + role", "control · officer · driver"]);
  box(2, 2, "Place", ["kind, population", "point: PointField"]);
  const line = (opts, name) => s.addShape(S.LINE, { ...opts, line: { color: HEX.accent5, width: 1.5, ...(opts.arrow ? { endArrowType: "triangle" } : {}) }, objectName: name });
  line({ x: 3.1, y: 2.1, w: 0.35, h: 0 }, "corridor-section");
  line({ x: 5.95, y: 2.1, w: 0.35, h: 0 }, "section-edge");
  line({ x: 4.7, y: 2.65, w: 0, h: 0.6 }, "section-event");
  line({ x: 5.95, y: 3.8, w: 0.35, h: 0, arrow: true }, "event-status");
  s.addShape(S.LINE, { x: 2.95, y: 2.65, w: 0.65, h: 0.6, flipH: true, line: { color: HEX.accent5, width: 1.5 }, objectName: "section-disruption" });
  line({ x: 1.85, y: 4.35, w: 0, h: 0.6 }, "disruption-report");
  line({ x: 3.1, y: 5.5, w: 0.35, h: 0 }, "report-user");
  const x = 9.2, w = 3.55;
  dotRow(s, x, 1.55, w, C.accent1, "GeoDjango fields", "Points and lines become PostGIS columns with spatial indexes.", { h: 1.15, size: 15 });
  dotRow(s, x, 2.75, w, STATUS.restricted, "Status is an event log", "Current = latest observation, so a late report can't overwrite newer news.", { h: 1.25, size: 15 });
  dotRow(s, x, 4.05, w, STATUS.open, "Constraints do real work", "A unique device UUID makes sync idempotent; OneToOne keeps one current status.", { h: 1.25, size: 15 });
  dotRow(s, x, 5.35, w, C.accent5, "13 migrations", "Including CreateExtension(postgis, pgrouting) and a RunSQL sequence.", { h: 1.0, size: 15 });
  s.addNotes("Fifteen models across seven apps; these are the important ones. Roads are GeoDjango models: LineString edges, MultiLineString sections, Point vertices, all stored as PostGIS geometry with spatial indexes. The key design is road status as an event log: StatusEvent rows are only ever appended, each with the time it was observed and the time it arrived. SectionStatus, a one-to-one with the section, holds the current status, which is always the event with the latest observation time. That is why a report that syncs hours late can't undo newer information, and we get an audit trail for free. Field reports carry the UUID the phone made, with a unique constraint, which is what makes offline sync safe to repeat. The custom User model adds a role. Migrations include hand-written ones that install the PostGIS and pgRouting extensions and create the sequence that numbers live events.");
}

// ---------------------------------------------------------------- 9c. live updates
{
  const s = pres.addSlide({ masterName: "CONTENT_DARK", sectionTitle: "How it is built" });
  s.addText("Live updates: commit first, then Channels", { placeholder: "title" });
  const bw = 2.1, gap = 0.4, xs = [0, 1, 2, 3, 4].map((i) => 0.6 + i * (bw + gap));
  const node = (i, y, head, sub, name) => {
    s.addShape(S.ROUNDED_RECTANGLE, { x: xs[i], y, w: bw, h: 1.0, rectRadius: 0.1, fill: { color: "162133" }, line: { color: "2A3B55", width: 1 }, objectName: `${name} box` });
    s.addText(
      [
        { text: head, options: { bold: true, fontSize: 14, color: C.background1, breakLine: true } },
        { text: sub, options: { fontFace: MONO, fontSize: 10.5, color: C.accent6 } },
      ],
      { x: xs[i] + 0.12, y, w: bw - 0.24, h: 1.0, valign: "middle", margin: 0, isTextBox: true, objectName: `${name} text` },
    );
  };
  const arrow = (from, to, y, name) => s.addShape(S.LINE, { x: xs[from] + bw + 0.05, y, w: xs[to] - xs[from] - bw - 0.1, h: 0, line: { color: HEX.accent6, width: 1.5, endArrowType: "triangle" }, objectName: name });
  const yA = 1.75, yB = 3.35;
  s.addText("Road status change", { x: 0.6, y: 1.4, w: 6, h: 0.3, fontSize: 12, bold: true, color: C.accent5, margin: 0, isTextBox: true, objectName: "row A label" });
  node(0, yA, "Service", "@transaction.atomic", "service");
  node(1, yA, "on_commit", "publish(type, seq)", "commit");
  node(2, yA, "Redis layer", "group control_tower", "redis");
  node(3, yA, "Consumer ×N", "AsyncJsonWebsocket", "consumer");
  node(4, yA, "Browsers", "apply, or resync", "browsers");
  [0, 1, 2, 3].forEach((i) => arrow(i, i + 1, yA + 0.5, `arrow A${i}`));
  s.addText("Truck rerouted (another process)", { x: 0.6, y: 3.0, w: 6, h: 0.3, fontSize: 12, bold: true, color: C.accent5, margin: 0, isTextBox: true, objectName: "row B label" });
  node(0, yB, "Simulator", "run_simulator", "simulator");
  node(2, yB, "Redis layer", "group driver_<trip>", "redis2");
  node(3, yB, "DriverConsumer", "one truck's room", "driver consumer");
  node(4, yB, "Driver's phone", "English or Hindi", "phone");
  arrow(0, 2, yB + 0.5, "arrow B0");
  s.addText("async_to_sync(group_send)", { x: xs[1], y: yB + 0.12, w: bw, h: 0.3, fontFace: MONO, fontSize: 10, color: C.background2, align: "center", margin: 0, isTextBox: true, objectName: "group_send label" });
  [2, 3].forEach((i) => arrow(i, i + 1, yB + 0.5, `arrow B${i}`));
  card(s, 0.6, 4.85, 5.9, 1.45, { fill: "162133", name: "asgi card" });
  s.addText(
    [
      { text: "config/asgi.py", options: { fontFace: MONO, fontSize: 13, color: C.accent6, breakLine: true } },
      { text: "ProtocolTypeRouter: http → Django; websocket → AllowedHostsOriginValidator(AuthMiddlewareStack(URLRouter)). One Uvicorn server for both.", options: { fontSize: 13, color: C.background1 } },
    ],
    { x: 0.85, y: 4.85, w: 5.45, h: 1.45, valign: "middle", margin: 0, isTextBox: true, objectName: "asgi" },
  );
  card(s, 6.8, 4.85, 5.9, 1.45, { fill: "162133", name: "seq card" });
  s.addText(
    [
      { text: "No missed events", options: { bold: true, fontSize: 14, color: C.background1, breakLine: true } },
      { text: "Each event carries a seq from a PostgreSQL sequence. A client that sees a gap reloads /api/snapshot/ and carries on.", options: { fontSize: 13, color: C.background2 } },
    ],
    { x: 7.05, y: 4.85, w: 5.45, h: 1.45, valign: "middle", margin: 0, isTextBox: true, objectName: "seq" },
  );
  s.addNotes("Live updates use Django Channels. Uvicorn runs Django as an ASGI application, so one server handles normal HTTP requests and long-lived WebSockets; config/asgi.py routes each protocol. When a service changes road status, it publishes only after the transaction commits, so no browser ever sees an event before the data is saved. The event goes to a Redis channel-layer group; every connected ControlTowerConsumer forwards it to its browser. The simulator is a separate process, a management command, and uses async_to_sync(group_send) to reach the same groups, including one room per truck, so each driver gets only their own alerts, which the phone shows in English or Hindi. Every event is numbered from a PostgreSQL sequence; a client that notices a gap reloads a snapshot. One bug we found: redis-py's default 5-second socket timeout matched channels-redis's 5-second blocking read, so idle sockets dropped; we raised it to 30 seconds.");
}

// ---------------------------------------------------------------- 10. routing performance
{
  const s = pres.addSlide({ masterName: "CONTENT_LIGHT", sectionTitle: "How it is built" });
  s.addText("Routing: from 145 ms to 29 ms", { placeholder: "title" });
  s.addChart(
    pres.charts.BAR,
    [
      { name: "pgRouting (before)", labels: ["NH-10 · 23.6k road segments", "NH-27 · 61.1k road segments"], values: [56, 145] },
      { name: "In-memory engine (now)", labels: ["NH-10 · 23.6k road segments", "NH-27 · 61.1k road segments"], values: [12, 29] },
    ],
    {
      x: 0.6, y: 1.55, w: 7.3, h: 4.95, barDir: "col", barGapWidthPct: 60,
      chartColors: ["94A3B8", HEX.accent1],
      showTitle: true, title: "p95 route compute time, 200 random trips", titleFontSize: 14, titleColor: C.text1, titleFontFace: "+mn-lt",
      showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: '0" ms"', dataLabelFontSize: 13, dataLabelColor: C.text1, dataLabelFontFace: "+mn-lt",
      showLegend: true, legendPos: "b", legendFontSize: 12, legendColor: C.accent5, legendFontFace: "+mn-lt",
      valAxisMaxVal: 160, valAxisMinVal: 0, valAxisLabelFormatCode: '0" ms"', valAxisLabelFontSize: 11, valAxisLabelColor: C.accent5, valAxisLabelFontFace: "+mn-lt",
      catAxisLabelFontSize: 12, catAxisLabelColor: C.text1, catAxisLabelFontFace: "+mn-lt",
      valGridLine: { color: "E2E8F0", size: 0.5 }, catGridLine: { style: "none" }, catAxisLineShow: false, valAxisLineShow: false,
      objectName: "routing chart", altText: "p95 routing time: NH-10 56 ms to 12 ms, NH-27 145 ms to 29 ms",
    },
  );
  dotRow(s, 8.4, 1.6, 4.35, C.accent5, "The bottleneck", "pgRouting rebuilt the graph from SQL on every request: 40-80 ms on 61k segments.", { h: 1.3 });
  dotRow(s, 8.4, 3.05, 4.35, C.accent1, "The fix", "Each corridor's graph lives in memory (SciPy); road status and truck weight apply per request.", { h: 1.3 });
  dotRow(s, 8.4, 4.5, 4.35, STATUS.open, "Checked against pgRouting", "A property test confirms both find equally fast routes under random closures.", { h: 1.3 });
  caption(s, "Target: p95 under 100 ms. Met on both corridors (docs/benchmarks/routing.md).", 8.4, 6.0, 4.35);
  s.addNotes("Our target was 95% of routes under 100 ms. The first version used pgRouting inside PostgreSQL, and on the bigger NH-27 network it took 145 ms. Profiling showed Dijkstra itself was 5 ms; the time went into rebuilding the graph from SQL on every call. So each server process now keeps the corridor graph in memory with SciPy and applies live road status per request. Result: 12 ms and 29 ms. pgRouting is kept as the reference, and a property test checks both engines agree.");
}

// ---------------------------------------------------------------- 11. data
{
  const s = pres.addSlide({ masterName: "CONTENT_LIGHT", sectionTitle: "How it is built" });
  s.addText("Real road data, checked automatically", { placeholder: "title" });
  [["84,782", "road segments"], ["1,896", "bridges"], ["969", "villages and health facilities"], ["611", "dated landslides (NASA)"]].forEach(([v, l], i) => {
    stat(s, 0.6 + i * 3.08, 1.55, 2.8, v, l, { size: 44 });
  });
  const chips = ["OpenStreetMap (Overpass)", "osm2pgrouting", "Sections & bridges", "Copernicus DEM slopes", "Seed dump · 10 s restore"];
  const cw = 2.1, gap = 0.4, y = 3.35;
  chips.forEach((t, i) => {
    const x = 0.6 + i * (cw + gap);
    s.addShape(S.ROUNDED_RECTANGLE, { x, y, w: cw, h: 0.78, rectRadius: 0.1, fill: { color: i === 4 ? C.accent1 : C.background2 }, line: { type: "none" }, objectName: `${t} chip` });
    s.addText(t, { x: x + 0.1, y, w: cw - 0.2, h: 0.78, fontSize: 13, bold: true, color: i === 4 ? C.background1 : C.text1, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: `${t} chip text` });
    if (i < chips.length - 1) s.addShape(S.LINE, { x: x + cw + 0.06, y: y + 0.39, w: gap - 0.12, h: 0, line: { color: HEX.accent5, width: 1.5, endArrowType: "triangle" }, objectName: `pipeline arrow ${i}` });
  });
  const checks = [
    ["Sevoke → Gangtok", "89 km, 97% on NH-10 (ref. 80–110 km)"],
    ["Teesta gorge closed", "Detour found: 174 km via NH-717A"],
    ["Jorabat → Silchar", "302 km on NH-6; 388 km via NH-27 when it closes"],
  ];
  checks.forEach(([head, text], i) => {
    const x = 0.6 + i * 4.08;
    card(s, x, 4.65, 3.85, 1.3, { name: `${head} card` });
    dotRow(s, x + 0.25, 4.85, 3.4, STATUS.open, head, text, { h: 1.2, size: 15 });
  });
  caption(s, "python manage.py check_network runs these gates after every network build.", 0.6, 6.2, 12.1);
  s.addNotes("The road network is real: downloaded from OpenStreetMap, converted to a routable graph with osm2pgrouting, cut into named sections between towns, and given slopes from the Copernicus elevation model. The whole build is one command and is saved as a seed that restores in ten seconds. An automated gate checks the result against known distances and checks that a detour exists when a main road closes.");
}

// ---------------------------------------------------------------- 12. honesty
pres.addSection({ title: "Wrap-up" });
{
  const s = pres.addSlide({ masterName: "CONTENT_LIGHT", sectionTitle: "Wrap-up" });
  s.addText("Real versus simulated, stated openly", { placeholder: "title" });
  const cols = [
    ["Real", STATUS.open, ["Roads, villages and hospitals: OpenStreetMap", "Terrain: Copernicus GLO-30 elevation", "Landslide history (NASA) and rainfall (ERA5, Open-Meteo)", "Routing, rerouting, risk and access logic"]],
    ["Simulated", STATUS.restricted, ["Trucks, cargo and GPS positions", "Scenario rain, the officers' reports and the bridge limit", "Telecom dead zones", "All of it labelled SIMULATED on screen"]],
  ];
  cols.forEach(([head, color, items], i) => {
    const x = 0.6 + i * 6.2;
    card(s, x, 1.6, 5.9, 3.0, { name: `${head} card` });
    pill(s, x + 0.3, 1.85, 1.5, head.toUpperCase(), color, { color: C.text2 });
    s.addText(items.map((t, j) => ({ text: t, options: { bullet: true, breakLine: j < items.length - 1 } })),
      { x: x + 0.3, y: 2.4, w: 5.3, h: 2.5, fontSize: 16, color: C.text1, paraSpaceAfter: 8, valign: "top", margin: 0, isTextBox: true, objectName: `${head} list` });
  });
  card(s, 0.6, 4.95, 12.1, 1.2, { fill: C.text2, name: "governance card" });
  s.addText(
    [
      { text: "Governance   ", options: { bold: true, color: C.accent6 } },
      { text: "The risk model never closes a road. Status changes only through the control room or verified field reports, and every change is an event that can be audited.", options: { color: C.background1 } },
    ],
    { x: 0.95, y: 4.95, w: 11.45, h: 1.2, fontSize: 15, valign: "middle", margin: 0, isTextBox: true, objectName: "governance" },
  );
  s.addNotes("Be upfront: the trucks and incidents are simulated, because we do not have access to real fleet GPS. Everything about roads, terrain, routing and weather is real. The screen says SIMULATED wherever it applies. And the system never lets the model close a road on its own.");
}

// ---------------------------------------------------------------- 13. roadmap
{
  const s = pres.addSlide({ masterName: "CONTENT_LIGHT", sectionTitle: "Wrap-up" });
  s.addText("Built in nine phases; what comes next", { placeholder: "title" });
  const items = [
    ["1", "Phone pilot", "Field officers on one corridor for a monsoon season; tune the two-report rule with real data.", "Next", STATUS.open],
    ["2", "More data, retrain", "Add the GSI Bhukosh inventory and recent years, then retrain; calibrate truck speeds with real GPS.", "Next", STATUS.open],
    ["3", "SMS fallback", "An SMS fallback for officers and drivers where even 2G is missing.", "Next", STATUS.open],
    ["4", "More corridors", "The same pipeline builds any corridor: Shillong–Silchar, Imphal, Itanagar.", "Next", STATUS.open],
  ];
  const cw = 2.85, gap = 0.233;
  items.forEach(([phase, title, text, status, color], i) => {
    const x = 0.6 + i * (cw + gap);
    card(s, x, 1.6, cw, 4.2, { name: `${phase} card` });
    s.addText(phase, { x: x + 0.3, y: 1.85, w: 1.2, h: 0.6, fontSize: 28, bold: true, fontFace: HEAD, color: C.accent1, margin: 0, isTextBox: true, objectName: `${phase} label` });
    s.addText(title, { x: x + 0.3, y: 2.55, w: cw - 0.6, h: 0.5, fontSize: 17, bold: true, color: C.text1, margin: 0, isTextBox: true, fit: "shrink", objectName: `${phase} title` });
    s.addText(text, { x: x + 0.3, y: 3.15, w: cw - 0.6, h: 2.3, fontSize: 14, color: C.accent5, margin: 0, valign: "top", isTextBox: true, objectName: `${phase} text` });
    pill(s, x + 0.3, 5.1, 1.65, status, color, { color: color === C.accent5 ? C.background1 : C.text2 });
  });
  s.addNotes("All nine phases are built: the network, routing, the control tower, the live fleet, the demo, the offline field app, the trained risk model, accessibility and demo hardening. The next steps need partners more than code: a pilot with real officers and phones, better landslide data, an SMS fallback, and more corridors.");
  s.addText("Done: road network · routing · control tower · live fleet · demo · offline field app · trained risk model · accessibility · offline maps and preflight", { x: 0.6, y: 6.05, w: 12.1, h: 0.4, fontSize: 12, color: C.accent5, margin: 0, isTextBox: true, objectName: "phases done" });
}

// ---------------------------------------------------------------- 14. close
{
  const s = pres.addSlide({ masterName: "COVER_DARK", sectionTitle: "Wrap-up" });
  s.addImage({ path: IMG("closing"), x: 6.9, y: 0, w: 6.433, h: 7.5, sizing: { type: "cover", w: 6.433, h: 7.5 }, altText: "NH-10 after the road reopened, trucks back on the main road", objectName: "closing image" });
  s.addText("Thank you", { x: 0.7, y: 2.2, w: 5.9, h: 1.2, fontSize: 54, bold: true, fontFace: HEAD, color: C.background1, margin: 0, isTextBox: true, objectName: "thanks" });
  s.addText("Questions?", { x: 0.7, y: 3.4, w: 5.9, h: 0.7, fontSize: 28, color: C.accent6, margin: 0, isTextBox: true, objectName: "questions" });
  s.addText(
    [
      { text: "Run it locally", options: { bold: true, color: C.background1, breakLine: true } },
      { text: "scripts\\start-dev.cmd, then open http://localhost:5173", options: { color: C.background2 } },
    ],
    { x: 0.7, y: 4.6, w: 5.9, h: 0.9, fontSize: 14, margin: 0, valign: "top", isTextBox: true, objectName: "run it" },
  );
  s.addNotes("Thank the audience and invite questions. Keep the browser open on the Control Tower so you can answer by showing: click a section for its risk reasons, click a truck for its reroutes, or use the route planner with a different vehicle.");
}

(async () => {
  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("wrote", OUT);
})();
