# T0ckSn1per

Watch Tock for a release or a cancellation, then complete checkout yourself. The repository includes two independent runners.

| | V2 · Python CLI | V3.4 · Chrome extension |
|---|---|---|
| Suggested role | Primary runner | Manual backup, or standalone runner |
| Search | Lists, ranges, time windows and concurrent exact times | One month, ordered exact times and an optional experience filter |
| Start | Immediately or at a time today | Restock now or at a specific date and time |
| Booking | Automatic unless you pass `--dry-run` | Manual unless you enable **Click Book** for that run |
| Runtime | Python and Playwright | JavaScript in Chrome, compiled from TypeScript |

**[Follow the release and restock guide](USAGE.md)** for matching V2 and V3 settings, a one-minute dry run and checkout handoff. Keep only one runner authorized to click Book. The two runners do not coordinate across sessions.

## Setup

### V3.4 Chrome extension

From the repository root, use a current Node.js LTS release and npm to build the extension.

```bash
cd extension
npm ci
npm run build
cd ..
```

Open `chrome://extensions`, enable **Developer mode**, select **Load unpacked** and choose `extension/dist`. Refresh open Tock tabs. After an update, rebuild, reload the extension and refresh the restaurant tab. Chrome runs the compiled JavaScript without Python, Node.js or a separate service.

See the [extension guide](extension/README.md) for popup settings, backup times, experience matching and trace export.

### V2 Python CLI

Use Python 3.9 or later and a display for interactive checkout. The source installation below matches the usage guide and the V2 code in this repository.

#### Development setup (clone the repo)

```bash
# 1. Clone and enter the repo
git clone https://github.com/murphykobe/T0ckSn1per && cd T0ckSn1per

# 2. Create and activate a virtual environment
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate

# 3. Install with dev/optional extras
pip install -e ".[dev,notify]"

# 4. Install Playwright's Chromium browser
playwright install chromium
```

In development you can also run directly with `python main.py` instead of `t0cksn1per`.

#### Installing from PyPI

```bash
# 1. Install the package
uv tool install t0cksn1per

# 2. Install Playwright's Chromium browser (required — browsers are not bundled)
uvx --from playwright playwright install chromium
```

This installs the `t0cksn1per` command globally. The published package may differ from the repository version.

#### One-off run (no install)

```bash
uvx t0cksn1per --help
```

## Usage

Start with the [step-by-step guide](USAGE.md). The examples below use the V2 CLI. Replace sample dates and times before running. Commands without `--dry-run` can click Book, except for `recon` which only discovers inventory.

There are three subcommands. The Tock restaurant **slug** is the first URL path segment. For `https://www.exploretock.com/canlis/` the slug is `canlis`.

### `recon` — discover available dates

Scrapes the restaurant's Tock calendar and prints (or saves) a JSON task config. `recon` looks ahead 60 calendar days by default instead of only checking the current month.

```bash
# Print discovered availability
t0cksn1per recon canlis --size 2

# Save to a file for later use with `snipe`
t0cksn1per recon canlis --size 2 --save canlis.json
```

Example output

```json
[
  {
    "url": "canlis",
    "size": "2",
    "targets": [
      {"date": "2027-03-14", "earliest_time": "5:00 PM", "latest_time": "9:30 PM"},
      {"date": "2027-03-21", "earliest_time": "5:00 PM", "latest_time": "9:30 PM"}
    ]
  }
]
```

If no time slots were sampled, a broad fallback (`12:00 PM – 11:00 PM`) is used — edit the JSON to tighten it before sniping.

---

### `snipe` — snipe from a saved config or inline targets

Loads a JSON config from `recon`, or accepts inline `--target` flags, compact `--dates` / `--date-ranges` filters, optional deterministic `--exact-times` values, and explicit monitoring mode.

```bash
# Live snipe from a config file
t0cksn1per snipe --config canlis.json

# Inline targets (no config file needed)
t0cksn1per snipe canlis \
  --target 2027-03-14 "5:00 PM" "9:30 PM" 2 \
  --target 2027-03-21 "5:00 PM" "9:30 PM" 2

# Compact deterministic mode: try exact start times on a list of dates
t0cksn1per snipe taneda \
  --dates 2027-06-17,2027-06-18 \
  --exact-times "5:30 PM,7:30 PM"

# Compact ranges: expand date windows without listing every day
t0cksn1per snipe taneda \
  --date-ranges "2027-05-07:2027-05-09,2027-05-21:2027-05-25" \
  --exact-times "5:30 PM,7:30 PM"

# Monitoring mode: keep polling a known target window for restocks/cancellations
t0cksn1per snipe taneda \
  --dates 2027-05-21,2027-05-22 \
  --monitor \
  --monitor-duration 15 \
  --interval 5

# Dry-run: finds slots but does not click them
t0cksn1per snipe --config canlis.json --dry-run

# Output structured JSON on stdout
t0cksn1per snipe --config canlis.json --json
```

V2 keeps the checkout tab available for up to ten minutes after detecting checkout. Follow the countdown shown by Tock and finish payment manually.

---

### `run` — recon + snipe in one shot

```bash
t0cksn1per run canlis --size 2

# Also save the discovered config
t0cksn1per run canlis --size 2 --save canlis.json

# Release mode: wait until 11:00 in local machine time, then fire
t0cksn1per run canlis --size 2 --release-at 11:00

# Taneda-style launch mode: only target newly released dates and hit exact slots
t0cksn1per run taneda \
  --size 2 \
  --release-at 11:00 \
  --newly-released-only \
  --dates 2027-06-17,2027-06-18 \
  --exact-times "5:30 PM,7:30 PM"

# No date preference: target any newly released date for this party size
t0cksn1per run taneda \
  --size 1 \
  --release-at 11:00 \
  --newly-released-only

# No date preference but deterministic seatings: target the next 30 calendar days by default
t0cksn1per run taneda \
  --size 1 \
  --release-at 11:00 \
  --newly-released-only \
  --exact-times "5:30 PM,7:30 PM"

# Regular monitoring: recon the next 60 days, then keep polling what is eligible now
t0cksn1per run taneda \
  --size 1 \
  --monitor \
  --monitor-duration 15 \
  --interval 5

# Attach to an existing local Chrome via CDP instead of launching a managed browser
t0cksn1per run taneda \
  --size 2 \
  --release-at 11:00 \
  --newly-released-only \
  --dates 2027-06-17,2027-06-18 \
  --exact-times "5:30 PM,7:30 PM" \
  --cdp-url http://127.0.0.1:9222

# Dry-run with custom interval
t0cksn1per run canlis --size 2 --dry-run --interval 15
```

`--release-at` uses local machine time by default. `--timezone` remains available as an advanced override, but most local runs do not need it.

Default windows:
- launch mode without explicit dates targets the next 30 calendar days
- regular `recon` and `run` look ahead 60 calendar days
- `--monitor-duration` defaults to 15 minutes

With inline date selectors, `run` skips discovery. Use `t0cksn1per run --help` for its flags. Use `snipe` for a saved config or an explicit time window.

---

## OpenClaw Skill

This repo includes an OpenClaw-ready skill at `.agents/skills/tock-sniper/SKILL.md`.

- use local plus headed mode when you want the browser on your Mac
- use node plus headless mode for unattended polling
- use CDP only when you explicitly want to attach to an existing local Chrome

The skill shells out to the CLI instead of reimplementing reservation logic:

```bash
uvx t0cksn1per --help
```

---

## CDP Mode

CDP is an advanced local-only mode for "use my existing Chrome on this Mac" workflows.

Start Chrome with remote debugging enabled:

```bash
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  --remote-debugging-port=9222 \
  --user-data-dir=/tmp/tocksn1per-cdp
```

Then point `t0cksn1per` at that browser:

```bash
PLAYWRIGHT_HEADLESS=0 t0cksn1per run taneda \
  --size 2 \
  --release-at 11:00 \
  --newly-released-only \
  --dates 2027-06-17,2027-06-18 \
  --exact-times "5:30 PM,7:30 PM" \
  --cdp-url http://127.0.0.1:9222
```

If `--cdp-url` is omitted, the CLI keeps using its normal Playwright-managed browser.

---

## How the runners differ

V2 groups exact-time targets by calendar month and seating. Each group uses one tab. Time-window targets use individual tabs. Workers read the rendered calendar, select eligible dates and inspect visible seating cards. A per-task lock serializes checkout attempts. V2 can report checkout from navigation, a checkout heading or a visible hold timer.

V3 observes page changes in one tab and stores run state in a Chrome service worker and session storage. It checks visible cards in preference order. A visible countdown confirms a hold. If a search runs out of candidates, refreshes follow waits of 5, 10, 20 and then 30 seconds until the watch ends.

### What the speed tests measured

In 200 ordinary simulated releases, median time to a visible hold timer was **244 ms for V3.3 and 391 ms for V2**, about 38% shorter for V3.3. V2 started at the first direct poll. V3 started at its scheduled deadline. The simulator used local pages and synthetic inventory. Live latency and competitive booking odds remain unknown.

Across [1,000 paired scenarios](extension/stress-results.md), V3.3 passed 1,000 and V2 passed 916. V2 clicked in 34 cases with conflicting date or guest data and retried in 50 cases without checkout confirmation. Verify the selection and cart before switching runners. The test predates V3.4 multi-time matching.

## Environment variables

All optional. Set in your shell or a `.env` file (loaded manually — no `python-dotenv` dependency).

| Variable              | Default                        | Description                                            |
|-----------------------|--------------------------------|--------------------------------------------------------|
| `TOCK_TRACE` | Unset | Append one JSON trace per V2 worker on exit |
| `PLAYWRIGHT_HEADLESS` | `0`                            | Set to `1` for headless mode (CI / no display)         |
| `CHROME_EXECUTABLE`   | Playwright's bundled Chromium  | Path to a custom Chrome binary                         |


---

## CLI Flags

### `snipe` subcommand

| Flag              | Description                                                        |
|-------------------|--------------------------------------------------------------------|
| `--size N` | Party size for inline dates (default 2) |
| `--target DATE EARLIEST LATEST SIZE` | Inline target (repeatable). Example: `--target 2027-03-14 "5:00 PM" "9:30 PM" 2` |
| `--dates YYYY-MM-DD,YYYY-MM-DD` | Comma-separated compact date filter |
| `--date-ranges YYYY-MM-DD:YYYY-MM-DD,...` | Comma-separated inclusive date ranges |
| `--exact-times "H:MM AM/PM,H:MM AM/PM"` | Comma-separated deterministic exact start times |
| `--date YYYY-MM-DD` | Legacy repeatable date flag, still supported |
| `--exact-time "H:MM AM/PM"` | Legacy repeatable exact-time flag, still supported |
| `--config FILE`   | JSON config file from `recon`                                      |
| `--interval SECONDS` | Poll interval in seconds (default: 30)                          |
| `--max-duration MINUTES` | Stop after this many minutes (0 = unlimited)                |
| `--monitor`       | Apply the monitoring deadline to cancellation or restock polling |
| `--monitor-duration MINUTES` | Monitoring window in minutes (default: 15)            |
| `--release-at HH:MM` | Start today at this time. A past time starts immediately                       |
| `--cdp-url URL`   | Advanced: connect to an existing Chrome/Chromium CDP endpoint     |
| `--newly-released-only` | In launch mode, target only dates that appear after release |
| `--timezone TZ`   | Optional advanced override for `--release-at`                      |
| `--cookies-file FILE` | Path to Netscape cookies file for authentication               |
| `--login`         | Perform interactive browser login before sniping                   |
| `--prompt-login`  | After cart add, prompt for Tock credentials to tie cart to your account |
| `--json`          | Output result as JSON on stdout                                    |
| `--dry-run`       | Find slots but do not click them                                   |

---

## Tests

For V3, see the [offline and live test instructions](extension/README.md#test). The V2 tests below use the development environment.

### Unit tests — fast, no browser, no network

```bash
venv/bin/pytest tests/ --ignore=tests/integration -v
```

| File | What it covers |
|---|---|
| `tests/test_models.py` | URL building, time-window parsing, JSON round-trip, date-range expansion |
| `tests/test_main.py` | CLI parsing, inline task construction, runtime kwarg wiring |
| `tests/test_recon.py` | `_parse_time`, `_time_str`, `_build_tasks`, forward-window month scanning, `__NEXT_DATA__` parsing |
| `tests/test_sniper.py` | `DayWorker._try_time`, `_extract_next_data`, launch monitoring, worker cleanup, rendered calendar polling, cart verification, cookies |

All Playwright interactions are replaced with `AsyncMock` — the unit tests run without contacting Tock.

---

### Integration tests — real browser, live Tock site

Two tests live under `tests/integration/`:

#### Smoke test (`test_smoke.py`)

Verifies that the browser can load a Tock search page, the calendar renders, and month headings are parseable. Does **not** click anything.

```bash
PLAYWRIGHT_HEADLESS=0 venv/bin/pytest tests/integration/test_smoke.py -v -s
```

#### E2E slot-click test (`test_e2e.py`) — requires real availability

Full end-to-end flow: `recon` → find available slot → click it → assert Tock's cart UI appears. Skips cleanly when:
- No availability exists for the target restaurant today
- `exploretock.com` is unreachable (network blocked, proxy)

```bash
# Headed (watch the browser):
PLAYWRIGHT_HEADLESS=0 venv/bin/pytest tests/integration/test_e2e.py -v -s

# Headless (CI):
PLAYWRIGHT_HEADLESS=1 venv/bin/pytest tests/integration/test_e2e.py -v -s

# Override restaurant and party size:
TEST_TOCK_SLUG=canlis TEST_TOCK_SIZE=2 venv/bin/pytest tests/integration/test_e2e.py -v -s
```

**E2E environment variables:**

| Variable              | Default   | Description                        |
|-----------------------|-----------|------------------------------------|
| `PLAYWRIGHT_HEADLESS` | `0`       | `1` = headless                     |
| `TEST_TOCK_SLUG`      | `alinea`  | Restaurant slug to test against    |
| `TEST_TOCK_SIZE`      | `2`       | Party size                         |

**What the test does:**

| Step | Action |
|------|--------|
| 1 | `recon()` opens a real browser and scrapes the Tock calendar |
| 2 | `DayWorker._poll()` navigates to the search page and clicks the target day |
| 3 | `DayWorker._try_time()` clicks the first time slot in the acceptable window |
| 4 | Asserts Tock's cart/checkout UI is visible on the page |

This test can place a real temporary hold. It leaves final checkout to you. Follow the timer shown by Tock.

**Run all integration tests together:**

```bash
PLAYWRIGHT_HEADLESS=0 venv/bin/pytest tests/integration/ -v -s
```

---

## Project layout

```
extension/               ← V3.4 Chrome extension, build scripts and replay tests
USAGE.md                 ← primary and backup workflow
main.py                  ← unified CLI (recon / snipe / run)
recon.py                 ← calendar scraper
sniper.py                ← async concurrent slot-clicker
models.py                ← Task dataclass, shared constants
notifier.py              ← console banner + desktop notification + bell
requirements.txt
pytest.ini               ← asyncio_mode=auto, integration marker
t0cksn1per.log           ← runtime log (created on first run)
tests/
  test_models.py         ← unit: Task dataclass
  test_recon.py          ← unit: recon helpers
  test_sniper.py         ← unit: DayWorker logic (mocked Playwright)
  integration/
    conftest.py          ← browser / context / page fixtures + shared config
    test_smoke.py        ← calendar-render check
    test_e2e.py          ← full slot-click → cart assertion
```

---

## Logs

Every run appends to `t0cksn1per.log` in the working directory and writes diagnostic messages to stderr. Adjust the log level in `main.py` if you want quieter output.

---

## Disclaimer

This tool interacts with a live website. Use it responsibly and in accordance with Tock's terms of service. The authors take no responsibility for bans, missed reservations, or unintended charges.
