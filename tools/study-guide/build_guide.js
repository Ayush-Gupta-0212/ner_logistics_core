// Builds docs/presentation/NER-Backend-Study-Guide.docx: the project and its Django backend in easy language.
//   node tools/study-guide/build_guide.js

const fs = require("fs");
const path = require("path");
const {
  AlignmentType, BorderStyle, Document, Footer, HeadingLevel, LevelFormat, Packer, PageBreak, PageNumber, Paragraph,
  ShadingType, Table, TableCell, TableRow, TextRun, WidthType,
} = require("docx");

const OUT = path.resolve(__dirname, "../../docs/presentation/NER-Backend-Study-Guide.docx");
const FONT = "Calibri";
const MONO = "Consolas";
const TEAL = "0E7490";
const NAVY = "0F172A";
const MUTED = "475569";
const TINT = "EEF2F6";
const CONTENT_W = 9746; // A4 width 11906 - 2 x 1080 margins

// ---------------------------------------------------------------- helpers

/** Text with **bold** and `code` marks. */
function runs(text, base = {}) {
  const out = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0;
  for (const m of text.matchAll(re)) {
    if (m.index > last) out.push(new TextRun({ text: text.slice(last, m.index), ...base }));
    const t = m[0];
    if (t.startsWith("**")) out.push(new TextRun({ text: t.slice(2, -2), bold: true, ...base }));
    else out.push(new TextRun({ text: t.slice(1, -1), font: MONO, size: 20, color: TEAL, ...base }));
    last = m.index + t.length;
  }
  if (last < text.length) out.push(new TextRun({ text: text.slice(last), ...base }));
  return out;
}

const H1 = (text) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(text)] });
const H2 = (text) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(text)] });
const H3 = (text) => new Paragraph({ heading: HeadingLevel.HEADING_3, children: [new TextRun(text)] });
const P = (text, opts = {}) => new Paragraph({ children: runs(text), spacing: { after: 120 }, ...opts });
/** A lead-in paragraph that stays on the same page as the table or code after it. */
const PK = (text) => P(text, { keepNext: true });
const B = (text) => new Paragraph({ children: runs(text), numbering: { reference: "bullets", level: 0 }, spacing: { after: 60 } });
let listInstance = 0;
const numbered = (items) => {
  listInstance += 1;
  return items.map((t) => new Paragraph({ children: runs(t), numbering: { reference: "steps", level: 0, instance: listInstance }, spacing: { after: 80 } }));
};
const pageBreak = () => new Paragraph({ children: [new PageBreak()] });

function code(lines) {
  return lines.map((line, i) => new Paragraph({
    children: [new TextRun({ text: line || " ", font: MONO, size: 18, color: NAVY })],
    shading: { type: ShadingType.CLEAR, fill: "F1F5F9", color: "auto" },
    spacing: { before: i === 0 ? 60 : 0, after: i === lines.length - 1 ? 160 : 0 },
    indent: { left: 120, right: 120 },
    keepNext: i < lines.length - 1, // never split a code block across pages
    keepLines: true,
  }));
}

function cell(text, width, { header = false, fill } = {}) {
  return new TableCell({
    width: { size: width, type: WidthType.DXA },
    shading: header ? { type: ShadingType.CLEAR, fill: TEAL, color: "auto" } : fill ? { type: ShadingType.CLEAR, fill, color: "auto" } : undefined,
    margins: { top: 70, bottom: 70, left: 110, right: 110 },
    children: [new Paragraph({ children: runs(text, header ? { bold: true, color: "FFFFFF" } : {}) })],
  });
}

function table(headers, rows, fractions) {
  const widths = fractions.map((f) => Math.round(f * CONTENT_W));
  widths[widths.length - 1] = CONTENT_W - widths.slice(0, -1).reduce((a, b) => a + b, 0);
  const border = { style: BorderStyle.SINGLE, size: 4, color: "CBD5E1" };
  return new Table({
    width: { size: CONTENT_W, type: WidthType.DXA },
    columnWidths: widths,
    borders: { top: border, bottom: border, left: border, right: border, insideHorizontal: border, insideVertical: border },
    rows: [
      new TableRow({ tableHeader: true, children: headers.map((h, i) => cell(h, widths[i], { header: true })) }),
      ...rows.map((r, ri) => new TableRow({ cantSplit: true, children: r.map((c, i) => cell(c, widths[i], { fill: ri % 2 ? "F8FAFC" : undefined })) })),
    ],
  });
}

/** A shaded note box (one-cell table). */
function box(title, lines) {
  return new Table({
    width: { size: CONTENT_W, type: WidthType.DXA },
    columnWidths: [CONTENT_W],
    borders: { top: { style: BorderStyle.NONE }, bottom: { style: BorderStyle.NONE }, left: { style: BorderStyle.NONE }, right: { style: BorderStyle.NONE } },
    rows: [new TableRow({ cantSplit: true, children: [new TableCell({
      width: { size: CONTENT_W, type: WidthType.DXA },
      shading: { type: ShadingType.CLEAR, fill: TINT, color: "auto" },
      margins: { top: 140, bottom: 140, left: 200, right: 200 },
      children: [
        new Paragraph({ children: [new TextRun({ text: title, bold: true, color: TEAL })], spacing: { after: 80 } }),
        ...lines.map((l) => new Paragraph({ children: runs(l), spacing: { after: 60 } })),
      ],
    })] })],
  });
}

const gap = () => new Paragraph({ children: [], spacing: { after: 60 } });

// ---------------------------------------------------------------- content

const children = [];
const add = (...items) => children.push(...items.flat());

// Cover
add(
  new Paragraph({ spacing: { before: 2400 }, children: [new TextRun({ text: "INT253 · DJANGO PROJECT", bold: true, color: TEAL, size: 22, characterSpacing: 40 })] }),
  new Paragraph({ spacing: { after: 120 }, children: [new TextRun({ text: "NER Logistics Control Tower", bold: true, size: 56, color: NAVY })] }),
  new Paragraph({ spacing: { after: 480 }, children: [new TextRun({ text: "Study guide: the project and its Django backend, in easy language", size: 30, color: MUTED })] }),
  box("How to use this guide", [
    "Read **Part 1** to understand what the project does and how the pieces fit.",
    "Read **Part 2** for the Django backend: folders, apps, database, APIs, login, live updates.",
    "Read **Part 3** before the viva: a short talk you can give, likely questions with answers, and a glossary.",
    "You don't need to memorise everything. The boxes marked **Remember** are the parts worth knowing by heart.",
  ]),
  gap(),
  P("**Contents**"),
  ...[
    "Part 1. The project", "  1. The project in one page", "  2. The main parts and how they talk", "  3. Technologies used, and why",
    "Part 2. The Django backend", "  4. Folder structure", "  5. The seven Django apps", "  6. The database (models)",
    "  7. What happens when you click a button", "  8. The APIs", "  9. Login and roles", "  10. Live updates (WebSockets)",
    "  11. Background work", "  12. The four smart features", "  13. Admin panel, commands and tests", "  14. How to run the project",
    "Part 3. Explaining it to your teacher", "  15. A 3-minute talk", "  16. Likely questions with short answers", "  17. Glossary",
  ].map((t) => new Paragraph({ children: [new TextRun({ text: t, color: t.startsWith("Part") ? TEAL : NAVY, bold: t.startsWith("Part") })], spacing: { after: 20 } })),
  pageBreak(),
);

// ---------------------------------------------------------------- Part 1
add(
  H1("Part 1. The project"),
  H2("1. The project in one page"),
  P("**The problem.** In North-East India a few hill highways carry almost everything: NH-10 to Sikkim, and NH-6 / NH-27 to Silchar. Every monsoon, landslides close them. Today the news travels by phone calls, so trucks with fuel, rice and medicine drive up to the blocked road and wait for hours."),
  P("**What we built.** A website called the **Control Tower** that shows the whole road network live. It does four things:"),
  B("**Live road status:** every road section is green (open), amber (restricted) or red (blocked)."),
  B("**Instant rerouting:** when a road closes, the affected trucks get a new route in under a second. Heavy trucks avoid weak bridges."),
  B("**Disruption risk:** a trained model warns which sections are likely to fail after heavy rain, and explains why."),
  B("**Who is cut off:** it shows which villages lose access to a hospital when a road closes."),
  P("There is also a **field app** (an app that works offline) for officers to report landslides from places with no signal, and drivers get alerts in **English or Hindi**."),
  P("**Real vs simulated.** The roads, terrain, weather, landslide history, villages and hospitals are real open data. The trucks and the demo incidents are simulated, and the screen says so."),
  box("Remember", [
    "\"It's a Django backend with a React frontend that shows road status live, reroutes trucks instantly when a road closes, predicts landslide risk, and lets field officers report incidents even without signal.\"",
  ]),
  gap(),
  H2("2. The main parts and how they talk"),
  PK("Think of the system as a small team where each member has one job:"),
  table(["Part", "What it is", "Think of it as"], [
    ["Frontend (React)", "The screens you see in the browser: map, panels, buttons", "The dashboard"],
    ["Backend (Django)", "Receives requests, checks who is asking, applies the rules, saves data", "The brain"],
    ["Database (PostgreSQL + PostGIS)", "Stores everything, and understands map shapes (points and lines)", "The memory, which can read maps"],
    ["Redis", "A very fast in-memory store used to pass messages between programs", "The post office"],
    ["Celery", "Runs jobs in the background on a timer (every hour: weather and risk)", "The night-shift worker"],
    ["Simulator", "A program that moves the simulated trucks every second", "The fleet of toy trucks"],
  ], [0.25, 0.5, 0.25]),
  gap(),
  P("The browser talks to the backend in two ways:"),
  B("**REST API** (ask and answer). The browser asks, \"give me the road sections\", and the backend answers with JSON data. Used for loading data and for actions such as \"block this road\"."),
  B("**WebSocket** (live line). A connection that stays open, so the backend can **push** news the moment something changes: a road closes, a truck reroutes. No refresh needed."),
  gap(),
  H2("3. Technologies used, and why"),
  table(["Technology", "Used for", "Why this one"], [
    ["Django 5.2 (Python)", "The backend framework", "Comes with database tools (ORM), migrations, an admin panel and login built in"],
    ["Django REST Framework (DRF)", "Building the API", "Handles login checks, permissions, input validation and JSON for us"],
    ["GeoDjango + PostGIS", "Storing and searching map data", "Lets models have point and line fields, and do distance searches"],
    ["Django Channels + Uvicorn", "Live updates over WebSockets", "Normal Django only does ask-and-answer; Channels adds live connections"],
    ["Redis (Memurai on Windows)", "Messages, job queue, cache", "Very fast; Channels and Celery both need it"],
    ["Celery", "Hourly background jobs", "Runs tasks outside web requests, on a schedule"],
    ["SimpleJWT", "Login tokens", "Token login works for both the website and the phone app"],
    ["drf-spectacular", "API documentation", "Builds the Swagger page at /api/docs/ from our code automatically"],
    ["SciPy", "Fast route finding", "Dijkstra's shortest-path algorithm on an in-memory road graph"],
    ["LightGBM", "The risk model", "A small, fast machine-learning model that can explain each prediction"],
    ["React + MapLibre", "Frontend and map", "Modern UI; free map library with no API key"],
    ["pytest", "Automated tests", "48 backend tests check that the rules work"],
  ], [0.27, 0.27, 0.46]),
  pageBreak(),
);

// ---------------------------------------------------------------- Part 2
add(
  H1("Part 2. The Django backend"),
  H2("4. Folder structure"),
  PK("All backend code is in the `backend` folder. The two important places are `config` (settings for the whole project) and `apps` (the features)."),
  table(["Folder or file", "What is inside"], [
    ["`manage.py`", "Django's command tool: runs the server, migrations, tests and our own commands"],
    ["`config/settings/base.py`", "All settings: database, installed apps, Redis, login rules, time zone"],
    ["`config/settings/dev.py`, `test.py`", "Small changes for development (debug on) and for tests (no Redis needed)"],
    ["`config/urls.py`", "The main list of web addresses (URLs). It points to each app's own `urls.py`"],
    ["`config/asgi.py`", "The entry point for the web server; splits normal requests from WebSocket connections"],
    ["`config/routing.py`", "The list of WebSocket addresses"],
    ["`config/celery.py`", "Sets up Celery for background jobs"],
    ["`apps/<name>/models.py`", "Database tables of that app (one Python class = one table)"],
    ["`apps/<name>/api.py`", "The API views: functions that answer requests"],
    ["`apps/<name>/urls.py`", "The URLs of that app"],
    ["`apps/<name>/services.py`", "The business rules (the real logic), kept out of the views"],
    ["`apps/<name>/admin.py`", "How the models appear in the Django admin panel"],
    ["`apps/<name>/management/commands/`", "Our own `manage.py` commands, such as `demo_reset`"],
    ["`apps/<name>/migrations/`", "Step-by-step changes to the database structure"],
    ["`tests/`", "The 48 automated tests"],
  ], [0.38, 0.62]),
  gap(),
  box("Remember", [
    "**Views are thin, services are thick.** A view only checks who is asking and what they sent, then calls a service function that does the real work. The same service is reused by the API, the admin panel and the simulator.",
  ]),
  gap(),
  H2("5. The seven Django apps"),
  PK("Django projects are split into **apps**. Each app looks after one topic and has its own models, URLs and admin."),
  table(["App", "Its job", "Main files"], [
    ["`accounts`", "Users and their roles (control room, field officer, driver)", "`models.py`, `permissions.py`"],
    ["`gis_network`", "The roads: corridors, sections, bridges, road status, route planning", "`models.py`, `api.py`, `services.py`, `routing.py`, `graph_engine.py`"],
    ["`telemetry`", "Trucks, the truck simulator and the demo scenario", "`models.py`, `simulator.py`, `scenarios.py`, `api.py`"],
    ["`incidents`", "Field reports from officers, and disruptions (verified incidents)", "`models.py`, `api.py`, `services.py`"],
    ["`risk_engine`", "Weather, risk scores, landslide history, the trained model", "`models.py`, `services.py`, `ml.py`, `tasks.py`"],
    ["`accessibility`", "Villages and hospitals; who is cut off", "`models.py`, `services.py`, `api.py`"],
    ["`core`", "Health check, live-update system, WebSocket handlers, demo tools", "`realtime.py`, `consumers.py`, `views.py`"],
  ], [0.17, 0.48, 0.35]),
  gap(),
  H2("6. The database (models)"),
  PK("In Django, a **model** is a Python class, and Django turns it into a database table. You write Python; Django writes the SQL. This is called the **ORM** (object-relational mapper). There are **15 models**. The important ones:"),
  table(["Model (table)", "What one row means", "Notable fields"], [
    ["`User`", "A person who can log in", "username, password, **role**"],
    ["`Corridor`", "A highway corridor, e.g. NH-10 Sevoke to Gangtok", "name, area on the map"],
    ["`CorridorSection`", "A named stretch, e.g. \"Melli to Rangpo\"", "name, length, line shape on the map"],
    ["`RoadEdge`", "One small piece of road (85,000 of them)", "start, end, travel time, line shape"],
    ["`Bridge`", "A bridge on a road", "name, weight limit in tonnes"],
    ["`StatusEvent`", "One status change: \"blocked at 10:05 by X\"", "status, **captured_at** (when seen), received_at"],
    ["`SectionStatus`", "The current status of a section", "status, reason (one row per section)"],
    ["`Trip`", "A truck journey", "vehicle, cargo, from/to, state, reroutes"],
    ["`IncidentReport`", "One field report from a phone", "type, location, photo, **client_uuid** (unique)"],
    ["`Disruption`", "Reports on the same section grouped together", "status (reported/verified/cleared), confidence"],
    ["`WeatherSample`, `SectionRisk`", "Rain readings and risk scores per section", "rain in 72 h, score, reasons"],
    ["`LandslideEvent`", "A past landslide from NASA's catalogue", "date, location"],
    ["`Place`", "A village, hospital or clinic", "kind, population, location"],
  ], [0.24, 0.4, 0.36]),
  gap(),
  P("**Two ideas to remember about the database:**"),
  B("**Map fields (GeoDjango).** Fields like `PointField` and `LineStringField` store locations and road shapes. PostgreSQL with the PostGIS extension can then answer questions like \"which road is nearest to this point?\""),
  B("**Status is a log, not a single value.** Every change is added as a new `StatusEvent` row and never edited. The current status is simply the newest observation. So if a phone was offline and sends an old \"blocked\" report hours later, it cannot undo a newer \"cleared\". We also get a full history for free."),
  P("**Migrations** are files that record each change to the tables, so every laptop gets the same database with `python manage.py migrate`. The project has 13. One of them switches on the PostGIS and pgRouting database extensions."),
  gap(),
  H2("7. What happens when you click a button"),
  P("Example: the control-room user clicks **Block** on the section \"Melli to Rangpo\". This is the best way to explain how Django works:"),
  ...numbered([
    "The browser sends `POST /api/network/sections/12/status/` with `{\"status\": \"BLOCKED\"}` and the user's login token.",
    "Django reads the URL and finds the matching view in `config/urls.py` and then `apps/gis_network/urls.py`.",
    "The view `set_section_status` (in `apps/gis_network/api.py`) runs. Django REST Framework checks the token (who is this?) and the permission (are they control room?). If not, it answers **403 Forbidden**.",
    "A **serializer** checks the data (is the status one of OPEN, RESTRICTED, BLOCKED?). If not, it answers **400 Bad Request**.",
    "The view calls the service `apply_status_event` (in `services.py`). Inside one database **transaction** it adds a `StatusEvent`, locks the section so two changes can't clash, and updates `SectionStatus`.",
    "Only after the data is safely saved, an event is sent through **Redis** to every open browser over the **WebSocket**. The road turns red on every screen.",
    "The **simulator** notices the change within a second and gives new routes only to the trucks whose road ahead is now closed.",
  ]),
  box("Remember", [
    "**Request → URL → view → permission check → serializer (validation) → service → database → live update.** The admin panel, field reports and the demo scenario all use the same service, so nobody can skip the rules.",
  ]),
  gap(),
  H2("8. The APIs"),
  P("An **API** is a set of web addresses that programs (like our React website or the phone app) call to get data or do actions. Ours send and receive **JSON**. All addresses start with `http://localhost:8000/api/`. You can try every one in the browser at `http://localhost:8000/api/docs/` (the **Swagger** page, made automatically from the code)."),
  H3("All the endpoints"),
  table(["Method", "Address (after /api/)", "What it does", "Who can use it"], [
    ["POST", "`auth/token/`", "Log in with username and password; returns tokens", "Anyone"],
    ["POST", "`auth/token/refresh/`", "Get a new access token using the refresh token", "Anyone"],
    ["GET", "`health/`", "Is the database and Redis OK?", "Anyone"],
    ["GET", "`corridors/`", "List of highway corridors and town names", "Anyone"],
    ["GET", "`network/sections/`", "All road sections with status and risk (map data)", "Anyone"],
    ["POST", "`network/sections/<id>/status/`", "Change a section's status (block, open, one lane, weight limit)", "Control room"],
    ["GET", "`routes/?corridor=&from=&to=&vehicle=`", "Best route (and alternatives) for a vehicle", "Anyone"],
    ["GET", "`vehicles/`", "Vehicle types and weights", "Anyone"],
    ["GET", "`snapshot/`", "Everything at once, for catching up after a lost connection", "Anyone"],
    ["GET", "`fleet/trips/`", "All live trucks", "Anyone"],
    ["GET", "`fleet/trips/<id>/route/`", "One truck's route", "Anyone"],
    ["POST", "`fleet/speed/`", "Change the simulation speed", "Control room"],
    ["GET", "`scenarios/`", "List demo scenarios", "Anyone"],
    ["POST", "`scenarios/<name>/start/` · `step/` · `reset/`", "Run the demo scenario", "Control room"],
    ["POST", "`incidents/`", "Send a batch of field reports (safe to repeat)", "Logged-in users"],
    ["PUT", "`incidents/<uuid>/photo/`", "Upload a report's photo", "The reporter"],
    ["GET", "`incidents/mine/`", "My reports and their status", "Logged-in users"],
    ["GET", "`disruptions/`", "Open disruptions with their reports", "Anyone"],
    ["POST", "`disruptions/<id>/verify/` · `clear/` · `dismiss/`", "Confirm, clear or reject a disruption", "Control room"],
    ["GET", "`me/`", "Who am I, and my role", "Logged-in users"],
    ["GET", "`accessibility/?corridor=`", "Villages cut off from hospitals, or facing longer trips", "Anyone"],
    ["GET", "`accessibility/isochrone/<id>/`", "Area a hospital can reach in 90 minutes", "Anyone"],
  ], [0.1, 0.35, 0.37, 0.18]),
  gap(),
  H3("Example 1: plan a route"),
  PK("Request: `GET /api/routes/?corridor=nh10&from=88.48,26.90&to=88.61,27.33&vehicle=TRUCK_16T`"),
  PK("Answer (shortened):"),
  ...code([
    "{",
    "  \"status\": \"OK\",",
    "  \"corridor\": \"nh10\",",
    "  \"vehicle\": \"TRUCK_16T\",",
    "  \"compute_ms\": 28.2,",
    "  \"routes\": [{",
    "    \"rank\": 1, \"distance_km\": 89.61, \"eta_min\": 238.7,",
    "    \"segments\": [{\"name\": \"Sevoke – Kalijhora\", \"status\": \"OPEN\", \"distance_km\": 6.28}, ...],",
    "    \"warnings\": []",
    "  }]",
    "}",
  ]),
  H3("Example 2: a field officer sends a report"),
  PK("Request: `POST /api/incidents/` with the login token and this body:"),
  ...code([
    "{",
    "  \"device_now\": \"2026-11-27T10:05:00+05:30\",",
    "  \"reports\": [{",
    "    \"client_uuid\": \"3f1c...\",        <- made by the phone, makes repeats safe",
    "    \"type\": \"LANDSLIDE\", \"impact\": \"BLOCKED\",",
    "    \"lon\": 88.48, \"lat\": 27.12, \"accuracy_m\": 18,",
    "    \"captured_at\": \"2026-11-27T09:40:00+05:30\",",
    "    \"note\": \"Debris across both lanes\"",
    "  }]",
    "}",
  ]),
  P("The answer says, for each report, whether it was new (`created: true`) or already received (`created: false`), and which disruption it joined."),
  H3("What the answer codes mean"),
  table(["Code", "Meaning", "Example in this project"], [
    ["200 / 201", "OK / created", "Route planned; photo saved"],
    ["400", "Bad request: the data is wrong", "Status \"CLOSED\" is not a valid choice"],
    ["401", "Not logged in", "No token, or the token expired"],
    ["403", "Logged in but not allowed", "A field officer tries to block a road"],
    ["404", "Not found", "Section 9999 does not exist"],
  ], [0.15, 0.4, 0.45]),
  gap(),
  H2("9. Login and roles"),
  P("Login uses **JWT** (JSON Web Tokens). Think of a token as a cinema ticket: you show your ID once at the counter (username and password), get a ticket, and then just show the ticket at the door."),
  ...numbered([
    "The app sends the username and password to `POST /api/auth/token/`.",
    "Django checks them and returns two tokens: an **access token** (valid 30 minutes) and a **refresh token** (valid 30 days).",
    "Every later request carries `Authorization: Bearer <access token>`.",
    "When the access token expires, the app quietly gets a new one with the refresh token. Phones may be offline for days, which is why the refresh token lasts 30 days.",
  ]),
  PK("**Roles** are stored on the custom `User` model (it extends Django's `AbstractUser` and adds a `role` field):"),
  table(["Role", "Can do"], [
    ["Control-room admin", "Everything: change road status, run the demo, verify or clear disruptions, use the admin panel"],
    ["Field officer", "Send field reports with photos; see their own reports"],
    ["Driver", "Use the driver view and get alerts for their truck"],
    ["Not logged in", "View the map, routes, risk and accessibility (read only)"],
  ], [0.28, 0.72]),
  gap(),
  P("The check is a small class, `IsControlRoom`, in `apps/accounts/permissions.py`. Views say `@permission_classes([IsControlRoom])`, and Django REST Framework does the rest."),
  gap(),
  H2("10. Live updates (WebSockets)"),
  P("Normal Django answers one request and is done. For live updates we use **Django Channels**, which keeps a connection (a **WebSocket**) open to each browser."),
  B("The web server is **Uvicorn**, running Django in **ASGI** mode, which can handle both normal requests and WebSockets. `config/asgi.py` sends each to the right place."),
  B("There are three WebSocket addresses: `/ws/control-tower/` (every screen), `/ws/driver/<trip>/` (one truck's driver) and `/ws/echo/` (a test)."),
  B("A **consumer** (`apps/core/consumers.py`) is like a view for WebSockets. Each open browser joins a **group**. To tell everyone, the backend sends one message to the group through Redis."),
  B("Every message has a **sequence number**. If a browser notices a missing number (for example, Wi-Fi dropped), it reloads everything from `/api/snapshot/`, so nothing is missed."),
  B("Messages are sent only **after** the database has saved the change (`transaction.on_commit`), so screens never show something that wasn't saved."),
  gap(),
  H2("11. Background work"),
  B("**Celery** runs jobs outside web requests. **Celery beat** is its alarm clock. Every hour it runs `risk_engine.refresh`: it fetches live rain from the Open-Meteo weather service and recalculates the risk of every road section."),
  B("The **simulator** is not a Celery job, because it never stops: it moves trucks every second and keeps them in memory. It is a Django **management command** (`python manage.py run_simulator`) running as its own program. It talks to the others through Redis."),
  gap(),
  H2("12. The four smart features"),
  H3("a) Finding routes fast"),
  P("The road network is a **graph**: junctions are points, roads are lines between them, and each road has a travel time. Finding the fastest route uses **Dijkstra's algorithm**. Closed roads are removed, one-lane roads count as slower, and bridges too weak for the truck are removed for that truck only."),
  P("At first we did this inside the database (pgRouting), and it took up to 145 ms. The time went into rebuilding the graph on every request, so we now keep the graph in memory (with SciPy) and only apply the live road status each time. Now 95% of routes take **under 29 ms**."),
  H3("b) Field reports and the two-report rule"),
  B("Officers report from the **field app** at `/field`. It works with no signal: reports wait on the phone and are sent automatically when the network returns."),
  B("Each report has an ID made by the phone (`client_uuid`). If the same report is sent twice, the server recognises it and doesn't make a copy."),
  B("**One report never closes a road.** It only alerts the control room. When a **second, independent officer** reports the same section, the disruption is verified automatically, the road closes and trucks reroute. The control room can also verify, clear or dismiss by hand."),
  B("Photos are checked: was it taken near the report's time and place, and is it a copy of someone else's photo?"),
  H3("c) The risk model (machine learning)"),
  B("Trained on **611 real landslides** from NASA's catalogue (2007 to 2017) and 11 years of daily rainfall."),
  B("Inputs: rain in the last 3 days and 30 days, tomorrow's forecast, slope, how winding the road is, height range, and past landslides nearby."),
  B("Tested on years it never saw (2015 to 2017). When flagging the riskiest 3% of days, it caught **24%** of landslide days. Our first hand-made formula caught only **6%**."),
  B("Every score comes with its **reasons** in plain words. It is advisory only: it never closes a road by itself."),
  H3("d) Who is cut off from a hospital"),
  B("969 villages, hospitals and clinics come from OpenStreetMap."),
  B("After every road change, the backend works out each village's drive time to the nearest hospital, with all roads open and with today's status, in about **70 ms**."),
  B("Villages are marked **cut off** (no road to any hospital) or **longer trip** (at least 15 minutes and 25% longer)."),
  gap(),
  H2("13. Admin panel, commands and tests"),
  P("**Django admin** (`http://localhost:8000/admin/`) is a ready-made back office. Here it shows users (with roles), road sections, status events, bridges, disruptions with their reports on a map, and places. Status changes made in the admin also go through the service, so they reach every screen."),
  PK("**Management commands** are our own `python manage.py ...` tools:"),
  table(["Command", "What it does"], [
    ["`seed_demo`", "Creates the demo users from `.env`"],
    ["`demo_reset`", "Opens every road, removes incidents, normal traffic"],
    ["`demo_preflight`", "Checks 12 things before presenting and says how to fix problems"],
    ["`run_simulator`", "Starts the truck simulator"],
    ["`build_network`, `check_network`", "Builds the road network from OpenStreetMap and checks it"],
    ["`restore_network`, `dump_network`", "Loads or saves the ready-made road data in 10 seconds"],
    ["`load_landslides`, `train_risk`", "Imports NASA landslides; trains and tests the risk model"],
    ["`load_places`, `compute_risk`", "Loads villages and hospitals; recalculates risk now"],
    ["`warm_basemap`", "Saves the map on the laptop so it works without internet"],
    ["`bench_routing`, `check_stack`", "Measures routing speed; checks all services are installed"],
  ], [0.36, 0.64]),
  gap(),
  P("**Tests:** 48 automated tests with **pytest**. They check, for example, that a blocked road is never used in a route, that one report doesn't close a road but two do, that a repeated report creates no copy, and that a field officer can't block a road (403). Some tests try hundreds of random closures (property-based testing with Hypothesis)."),
  gap(),
  H2("14. How to run the project"),
  P("PostgreSQL and Memurai start with Windows. Then:"),
  ...numbered([
    "Double-click `scripts\\start-dev.cmd`. A window opens with five tabs: backend, worker, beat, simulator and frontend. Keep it open.",
    "In PowerShell, in the `backend` folder, run `.\\.venv\\Scripts\\python.exe manage.py demo_reset`, then `.\\.venv\\Scripts\\python.exe manage.py demo_preflight`. It should end with \"Ready to present\".",
    "Open `http://localhost:5173` (Control Tower), `http://localhost:5173/field` (field app), `http://localhost:8000/api/docs/` (API) and `http://localhost:8000/admin/` (admin).",
  ]),
  P("The demo login is the user `control`; the password is in the `.env` file (`DEMO_CONTROL_PASSWORD`). Field users `officer1`, `officer2` and `driver1` use the same password."),
  pageBreak(),
);

// ---------------------------------------------------------------- Part 3
add(
  H1("Part 3. Explaining it to your teacher"),
  H2("15. A 3-minute talk"),
  P("**What it is.** \"This is the backend of a control tower for hill highways in North-East India. It is a Django project with seven apps, each looking after one topic: roads, trucks, field reports, risk, accessibility, users, and the live-update system.\""),
  P("**How data flows.** \"The React website calls our REST API, built with Django REST Framework. For example, when the control room blocks a road, the request goes through the URL to a view. The view checks the login token and the role, a serializer validates the data, and then a service function saves the change inside a database transaction.\""),
  P("**Live updates.** \"After the save, Django Channels pushes the change through Redis to every open browser over a WebSocket, so the road turns red everywhere instantly, and the simulator reroutes the affected trucks.\""),
  P("**Database.** \"We use PostgreSQL with PostGIS, so our models can store map shapes with GeoDjango. Road status is stored as a log of events, so a late report can never overwrite newer information.\""),
  P("**Extra features.** \"A Celery job updates the risk every hour using a trained model. The field app works offline and sends each report exactly once. One report alone never closes a road; two independent officers do.\""),
  P("**Quality.** \"There are 48 automated tests, and the API is documented automatically at /api/docs.\""),
  gap(),
  H2("16. Likely questions with short answers"),
  table(["Question", "Short answer"], [
    ["Why Django?", "It has the ORM, migrations, an admin panel and login built in. GeoDjango handles map data, and DRF and Channels add the API and live updates."],
    ["What is the difference between Django and DRF?", "Django is the framework. DRF is an add-on for building JSON APIs: login checks, permissions, validation and docs."],
    ["What is a model?", "A Python class that becomes a database table. Each object is a row."],
    ["What is a migration?", "A file that records a change to the tables, so every database can be updated the same way with `migrate`."],
    ["What is a serializer?", "It checks incoming JSON (like a form does for HTML) and can also turn objects into JSON."],
    ["What is a view?", "A function that receives a request and returns a response. Ours are in each app's `api.py`."],
    ["Where is the business logic?", "In `services.py` files, so the API, admin, simulator and scenario all use the same rules."],
    ["How does login work?", "JWT: log in once, get a token, and send the token with every request. Roles decide what you may do."],
    ["What are WebSockets / Channels?", "A connection that stays open so the server can push updates. Channels adds this to Django."],
    ["What is Redis used for?", "Passing live messages between programs, Celery's job queue, and a shared cache."],
    ["What does Celery do?", "Runs background jobs on a schedule: every hour it fetches rain and updates risk."],
    ["What if two people change the same road at once?", "The service uses a database transaction and locks that section's row, so the changes happen one after the other."],
    ["What if a report is sent twice?", "Each report has a unique ID from the phone, so the second copy is recognised and not saved again."],
    ["What is PostGIS / GeoDjango?", "PostGIS adds map support to PostgreSQL; GeoDjango lets Django models use it, with point and line fields."],
    ["How did you test it?", "48 pytest tests for the rules, the API and WebSockets, plus two automatic browser tests of the full demo."],
    ["Is the data real?", "Roads, terrain, weather, landslide history and villages are real open data. Trucks and demo incidents are simulated and labelled."],
    ["How fast is it?", "In our benchmark of 200 random routes, 95% took under 12 ms on NH-10 and under 29 ms on NH-27 (the target was 100 ms). Every route shows its real time on screen. After a road closes, trucks are rerouted in under a second."],
  ], [0.33, 0.67]),
  gap(),
  H2("17. Glossary"),
  table(["Word", "Meaning in simple words"], [
    ["API", "A set of web addresses that programs call to get data or do actions"],
    ["Endpoint", "One address in the API, e.g. `/api/routes/`"],
    ["JSON", "A simple text format for data: `{\"name\": \"value\"}`"],
    ["REST", "A style of API where you GET data and POST/PUT changes to addresses"],
    ["ORM", "Django's way to use the database with Python classes instead of SQL"],
    ["Model", "A Python class that becomes a database table"],
    ["Migration", "A recorded change to the database structure"],
    ["View", "A function that answers a request"],
    ["Serializer", "Checks and converts data between JSON and Python"],
    ["URLconf", "The list that maps web addresses to views (`urls.py`)"],
    ["Service (function)", "Our name for a function holding the business rules"],
    ["Transaction", "A group of database changes that all succeed or all fail together"],
    ["JWT", "A login token: proof of who you are, sent with each request"],
    ["Permission", "A rule about who may do what (e.g. only the control room can block roads)"],
    ["WebSocket", "A connection that stays open so the server can push updates"],
    ["ASGI / Uvicorn", "The modern way to run Django that supports WebSockets / the server program that does it"],
    ["Channels / consumer / group", "Django's WebSocket add-on / a WebSocket handler / a set of connections that get the same message"],
    ["Redis", "A very fast in-memory store used for messages, queues and cache"],
    ["Celery / beat", "Background job runner / its scheduler (alarm clock)"],
    ["PostGIS / GeoDjango", "Map support in PostgreSQL / in Django"],
    ["Dijkstra's algorithm", "The classic way to find the shortest (fastest) path in a graph"],
    ["Idempotent", "Safe to repeat: sending the same thing twice has the same effect as once"],
    ["Management command", "A custom `python manage.py ...` tool"],
  ], [0.3, 0.7]),
);

// ---------------------------------------------------------------- document

const doc = new Document({
  creator: "NER Logistics Control Tower",
  title: "NER Logistics Control Tower: backend study guide",
  styles: {
    default: {
      document: { run: { font: FONT, size: 22, color: NAVY }, paragraph: { spacing: { line: 276 } } },
      heading1: { run: { font: FONT, size: 36, bold: true, color: NAVY }, paragraph: { spacing: { before: 120, after: 200 }, keepNext: true } },
      heading2: { run: { font: FONT, size: 28, bold: true, color: TEAL }, paragraph: { spacing: { before: 280, after: 120 }, keepNext: true } },
      heading3: { run: { font: FONT, size: 24, bold: true, color: NAVY }, paragraph: { spacing: { before: 200, after: 80 }, keepNext: true } },
    },
  },
  numbering: {
    config: [
      { reference: "bullets", levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 270 } } } }] },
      { reference: "steps", levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 360 } } } }] },
    ],
  },
  sections: [{
    properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1080, bottom: 1080, left: 1080, right: 1080 } } },
    footers: {
      default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [
        new TextRun({ text: "NER Logistics Control Tower · backend study guide · page ", color: MUTED, size: 18 }),
        new TextRun({ children: [PageNumber.CURRENT], color: MUTED, size: 18 }),
      ] })] }),
    },
    children,
  }],
});

Packer.toBuffer(doc).then((buf) => {
  fs.mkdirSync(path.dirname(OUT), { recursive: true });
  fs.writeFileSync(OUT, buf);
  console.log("wrote", OUT);
});
