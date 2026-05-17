# Office Tracker — Full Project Specification

> A personal work-session time tracker and todo list web app. Built with Python/Flask backend and vanilla HTML/CSS/JS frontend. Uses SQLite for persistence. Designed as a single-user local tool launched via a shell script on macOS.

---

## Tech Stack

| Layer     | Technology                                  |
| --------- | ------------------------------------------- |
| Backend   | Python 3, Flask                             |
| Database  | SQLite (file: `tracker.db`)                 |
| Frontend  | Vanilla HTML, CSS (custom properties), JS   |
| Fonts     | Google Fonts — Inter (UI), JetBrains Mono (timers/numbers) |
| Launcher  | Bash script (`tasks.sh`)                    |

**No build tools, no bundler, no npm, no frontend framework.** Everything is served by Flask's template engine (Jinja2) with inline `<style>` and `<script>` blocks.

### Dependencies

`requirements.txt`:
```
Flask
```

---

## Project Structure

```
office_tracker/
├── app.py                  # Flask backend — all routes, DB init, API endpoints
├── requirements.txt        # Python dependencies (Flask only)
├── tasks.sh                # Bash launcher script (venv, port finding, browser open)
├── tracker.db              # SQLite database (auto-created on first run)
├── static/                 # Empty — reserved for future static assets
└── templates/
    ├── index.html          # Main page — timer, task controls, todo list
    └── analytics.html      # Analytics page — charts, date filtering
```

---

## Database Schema

Three tables in SQLite:

### `tasks`
Stores unique task names.

```sql
CREATE TABLE tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### `sessions`
Each row is one work session (a start–stop time range tied to a task).

```sql
CREATE TABLE sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL,
    start_time TIMESTAMP NOT NULL,
    end_time TIMESTAMP,
    tag TEXT,
    notes TEXT,
    FOREIGN KEY (task_id) REFERENCES tasks (id)
);
```

- `end_time IS NULL` means the session is currently running.
- `tag` is a category label (e.g. "QM-2", "SSP", "Project", etc.).
- `notes` are free-text annotations attached to a session.

### `todos`
A simple todo list with drag-and-drop ordering.

```sql
CREATE TABLE todos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    completed INTEGER DEFAULT 0,
    sort_order INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMP
);
```

### Migrations

On startup, `init_db()` runs `ALTER TABLE` statements wrapped in try/except to add columns that may not exist yet (`tag`, `notes` on sessions; `sort_order` on todos). This provides forward-compatible schema evolution without a migration framework.

---

## Backend — `app.py`

### App Config

- `DB_FILE = 'tracker.db'`
- Uses Flask's `g` object for per-request database connections.
- Connections use `sqlite3.Row` row factory for dict-like access.
- Default port: `9999` (overridable via `PORT` env var).
- `debug=True` is enabled when run directly.

### Page Routes

| Method | Path         | Description                        |
| ------ | ------------ | ---------------------------------- |
| GET    | `/`          | Renders `index.html` (main page)   |
| GET    | `/analytics` | Renders `analytics.html`           |

### API Endpoints

All API endpoints are JSON-based (`Content-Type: application/json`).

#### Timer / Session APIs

| Method | Path                       | Description                                                                                       |
| ------ | -------------------------- | ------------------------------------------------------------------------------------------------- |
| GET    | `/api/status`              | Returns current running session (if any). Response: `{running, task, tag, notes, start_time, session_id}` or `{running: false}`. |
| POST   | `/api/start`               | Starts a new session. Stops any currently running session first. Body: `{task_name, tag}`. Creates the task in `tasks` table if it doesn't exist. |
| POST   | `/api/stop`                | Stops the running session by setting `end_time` to now. Optional body: `{notes}`.                 |
| POST   | `/api/note`                | Updates notes on the currently running session. Body: `{notes}`.                                  |
| GET    | `/api/history`             | Returns session history. Query params: `start` (YYYY-MM-DD), `end` (YYYY-MM-DD). Returns array of `{id, task_name, tag, notes, start_time, end_time}` ordered by `start_time DESC`. |
| GET    | `/api/recent`              | Returns last 6 distinct task names (most recently used). Response: array of strings.              |
| POST   | `/api/update/<session_id>` | Updates `end_time` of a specific session. Body: `{end_time}`.                                     |

#### Todo APIs

| Method | Path                    | Description                                                                                       |
| ------ | ----------------------- | ------------------------------------------------------------------------------------------------- |
| GET    | `/api/todos`            | Returns all todos ordered by: incomplete first, then by `sort_order ASC`, then `created_at DESC`. |
| POST   | `/api/todos`            | Creates a new todo. Body: `{text}`. Auto-assigns `sort_order` as max+1 among incomplete todos.    |
| PUT    | `/api/todos/<todo_id>`  | Updates a todo. Body can contain `{completed: bool}` and/or `{text: string}`. Sets `completed_at` timestamp when completing. |
| DELETE | `/api/todos/<todo_id>`  | Deletes a todo.                                                                                   |
| POST   | `/api/todos/reorder`    | Reorders todos. Body: `{order: [id1, id2, ...]}`. Sets `sort_order` to the array index.          |

#### Analytics API

| Method | Path             | Description                                                                                  |
| ------ | ---------------- | -------------------------------------------------------------------------------------------- |
| GET    | `/api/analytics` | Aggregated stats. Query params: `start`, `end` (default: last 7 days). Returns `{by_tag, by_day, total_minutes, session_count, start_date, end_date}`. |

`by_tag` — Array of `{tag, minutes}` grouped by tag, ordered by total minutes descending.
`by_day` — Array of `{day, minutes}` grouped by date, ordered chronologically.
Duration is computed using `julianday()` difference in SQLite.

---

## Frontend — `templates/index.html` (Main Page)

### Design System

Dark theme with glassmorphism aesthetic. CSS custom properties define the entire palette:

- **Background**: Near-black (`#0a0a0f`) with subtle radial gradient overlays (purple and green)
- **Cards**: Semi-transparent dark backgrounds with `backdrop-filter: blur(20px)` and subtle borders
- **Accent**: Indigo (`#6366f1`) for primary accent
- **Success**: Emerald green (`#10b981`) for active/running states
- **Warning**: Amber (`#f59e0b`) for pause states
- **Danger**: Red (`#ef4444`) for stop/delete actions
- **Typography**: Inter for UI text, JetBrains Mono for timer digits and numeric data
- **Border radius**: Consistent scale from 8px to 24px
- **Shadows**: Three-tier shadow system (sm, md, lg)

All icons are inline SVGs (no icon library dependency).

### Layout

Single column, centered, max-width 900px. Responsive breakpoint at 600px.

### Header

- Title: "Work Log" with gradient text effect (white to indigo)
- Subtitle: "Track your time, stay focused"
- Navigation button (top-right): Links to `/analytics` with a bar-chart SVG icon

### Active Task Card

The main interaction area. Has two states:

**Idle state:**
- Shows "No active task" badge with a grey dot
- Shows the start controls (tag dropdown, task name input, START button)
- Shows recent tasks as clickable pill buttons below

**Running state:**
- Green pulsing top border (CSS animation)
- "In Progress" badge with blinking green dot
- Current task name with tag badge
- Large timer display (HH:MM:SS format, green gradient text, JetBrains Mono font, 4rem size)
- Notes textarea with save button (auto-saves every 60s)
- PAUSE button (amber) and STOP button (red)

### Tag Dropdown Options

The dropdown has these hardcoded options (these are course/project names):
- QM-2, SSP, Project, AMP, ACS, Lab, DSA, MLP, Other

### Recent Tasks

- Shows last 6 distinct tasks as pill buttons
- Each pill has a play icon (▶) and clicking it immediately starts that task
- The task name is pre-filled in the input and `startTask()` is called

### Todo List Card

- Input field + "Add" button
- Todo items display in a scrollable list (max-height 300px)
- Each todo item has:
  - Drag handle (6-dot grid icon) for reordering
  - Circular checkbox (green with checkmark when completed)
  - Text content
  - Delete button (trash icon, appears on hover with red glow)
- Completed items: greyed out with line-through text, sorted to bottom
- Drag and drop reordering via HTML5 Drag and Drop API
- Empty state message: "No tasks yet. Add one above!"

### JavaScript Behavior

**State variables:**
- `timerInterval` — setInterval reference for the running clock
- `currentStartTime` — Date object of when the current session started
- `notificationSent` — boolean flag for 2-hour notification
- `isPaused` — boolean for pause state
- `accumulatedTime` — milliseconds accumulated across pause/resume cycles
- `NOTIFY_THRESHOLD_MS` — 2 hours (7,200,000 ms)

**On page load:**
1. Request browser notification permission
2. Call `checkStatus()` to sync with server
3. Call `loadRecent()` to populate recent tasks
4. Call `loadTodos()` to populate todo list
5. Set up 60-second polling interval for `checkStatus()`
6. Set up 60-second auto-save interval for notes

**Pause/Resume logic:**
- PAUSE: Saves accumulated time, calls `/api/stop`, keeps the UI in "active" mode but stops the timer and removes the green running state. Timer shows frozen accumulated time.
- RESUME: Calls `/api/start` with the same task name and tag (stored in `dataset` attributes on the card element). Timer resumes counting from the accumulated time.

**Browser notifications:**
- After 2 hours of continuous work on a task, sends a desktop notification: "Long Task Alert — You've been working on this task for over 2 hours."

---

## Frontend — `templates/analytics.html` (Analytics Page)

### Layout

Single column, centered, max-width 1000px. Same dark theme as main page.

### Header

- Back button (top-left): arrow icon linking to `/`
- Title: "Analytics"
- Subtitle: "Track progress, plan ahead"

### Date Filter Bar

- "From" and "To" date inputs (default: last 7 days)
- "Refresh" button with a reload icon
- Changing either date input or clicking refresh calls `loadAnalytics()`

### Stats Grid

Two stat cards side by side:
1. **Total Time** (highlighted with indigo accent background) — shows hours and minutes
2. **Sessions** — shows count of sessions in the date range

### Charts Grid

Two charts in a 2-column grid (stacks on mobile):

1. **Time by Course** (horizontal bar chart):
   - Each bar shows a tag label, a filled bar proportional to max value, and time label inside
   - Bar color: indigo gradient
   - Empty state: "No data for this period"

2. **Daily Activity** (vertical bar chart):
   - Each bar represents a day, height proportional to max value
   - Shows time value above bar and weekday abbreviation below
   - Bar color: green gradient
   - Empty state: "No data for this period"

All charts are rendered with pure DOM manipulation (no charting library).

---

## Launcher Script — `tasks.sh`

A self-contained bash launcher for macOS:

1. `cd` to its own directory
2. **Port finding**: Starts at 9999, increments until a free port is found (uses Python socket check)
3. **Cleanup trap**: On Ctrl+C (SIGINT):
   - Kills the Flask process
   - Uses AppleScript (`osascript`) to close browser tabs containing `localhost:$PORT` in Chrome, Safari, and Arc
4. **Virtual environment**: Creates `venv` if it doesn't exist, activates it
5. **Dependency check**: Only runs `pip install` if Flask isn't already importable (fast subsequent starts)
6. **Starts Flask** in the background with the `PORT` env var
7. **Waits 2 seconds**, then opens `http://localhost:$PORT` in the default browser
8. Waits for the server process to exit

Make the script executable: `chmod +x tasks.sh`

---

## Key Design Decisions

1. **Single-user, local-only**: No authentication, no multi-user support. The SQLite file lives in the project directory.
2. **Only one session can be active at a time**: Starting a new task auto-stops any running session.
3. **Inline everything**: All CSS and JS is inline in the HTML templates — no external files, no build step.
4. **No frontend framework**: Pure vanilla JS with direct DOM manipulation and `fetch()` for API calls.
5. **Pause is implemented as stop+restart**: Pausing stops the backend session; resuming starts a new one. The frontend tracks `accumulatedTime` across pauses to show continuous elapsed time to the user.
6. **Tags are hardcoded in the HTML dropdown** — not stored in the database as a separate entity. To add new tags, edit the `<select>` options in `index.html`.
7. **Timestamps are ISO format strings** stored as TEXT in SQLite (not Unix epochs).
8. **Duration calculation happens in SQL** using `julianday()` for the analytics API, and in JavaScript for the live timer display.
9. **Drag-and-drop todo reordering** uses the HTML5 Drag and Drop API with `sort_order` column persisted to the database.
10. **Schema migrations** are handled by try/except ALTER TABLE on every startup — idempotent and simple.

---

## How to Run

```bash
# Option 1: Use the launcher script (macOS)
chmod +x tasks.sh
./tasks.sh

# Option 2: Manual
python3 -m venv venv
source venv/bin/activate
pip install Flask
python app.py
# Open http://localhost:9999
```

The app runs on port 9999 by default. Set the `PORT` environment variable to override.
