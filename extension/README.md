# T0ckSn1per V3.4 · Chrome preview

An independent Manifest V3 extension for one Tock restaurant tab. Preferences stay in Chrome. No Python service, remote debugging or credentials are required at runtime.

**Using V2 as your primary runner?** Follow the [two-runner guide](../USAGE.md) and leave **Click Book** unchecked. Both runners can act independently on the same inventory.

## Install

From this directory with a current Node.js LTS and npm, run `npm ci` and `npm run build`. Open `chrome://extensions`, enable Developer mode, choose **Load unpacked**, and select **extension/dist**. Refresh any existing Tock tab. After rebuilding, reload the extension and refresh the tab.

## First run

The popup defaults to three guests, a 5:30 PM seating, today for both dates and the next local hour for release. Saved preferences for the restaurant take precedence when still valid. Changing **From** moves **Through** forward if necessary and keeps the range in one month. Always verify the actual release time.

1. Open the restaurant on `https://www.exploretock.com`. Check the restaurant name in the toolbar popup.
2. Choose guest count, preferred seating in restaurant time, and a date range within one calendar month. Choose **At release** for a scheduled launch in the displayed timezone or **Restock now** for immediate monitoring. Set the watch duration to 5, 10, 15 (default), 30 or 60 minutes.
3. Keep **Click Book** unchecked for manual handoff. Arming opens the search in the same tab. Keep it visible and your machine awake.
4. For a scheduled launch, the assistant refreshes the search at release. Both modes inspect enabled dates in preference order and allow four seconds for a unique matching seating before checking alternatives. When an exact Book button stays disabled for 150 ms and another candidate exists, the assistant moves on early. Dates marked “no availability” are skipped.
5. If there are no candidates left, **RESTOCK** watches for changes while counting down to another page load. Consecutive waits are 5, 10, 20, then 30 seconds until the original deadline. These are application defaults, not Tock-approved rate limits. A fresh search revisits exhausted dates but keeps explicitly rejected dates excluded. The assistant pauses on page-level HTTP errors, recognized verification pages, missing calendars or inconsistent guest counts. It cannot see every background request error.
6. Review the date, time, party, experience, price and terms before paying yourself. **Stop assistant** ends observation without canceling a cart. Stop before rearming. The popup shows the last 100 transitions for the current or most recently stopped run in this browser session.

### Multiple seatings

Enter **First choice** and optional comma-separated **Backups in order** such as `6:00 PM, 19:30`. Dates take priority. On each date the assistant checks the currently visible seating cards in your preferred time order. Tock's search URL uses the first choice. Times omitted from the returned cards cannot be matched. After a confirmed rejection, the next attempt still uses a different date.

Leave **Exact experience** blank to allow any menu. To restrict it, enter the complete experience name as shown on the Book button's accessible label, for example `Surrell Full Tasting Menu Experience`. An unrecognized label cannot match a requested experience. Use manual mode to verify new restaurants before enabling automatic clicks.

### After Book

The assistant records PENDING before clicking. Automatic mode allows **at most two Book clicks per run on distinct dates**. Only a newly visible alert matching a narrow “slot is no longer available” pattern on the same search and date allows the second attempt. The wording comes from simulated tests and remains unverified on live Tock. The assistant skips rejected dates across refreshes, follows the configured date order and checks the same allowed seating list, experience filter and party size. If no alternative is available yet, it continues the existing restock watch. After two explicit rejections, further matches require manual booking. A visible hold timer stops monitoring. Missing confirmation after 12 seconds pauses for manual review. The watch deadline never extends on refresh.

## Limits and safeguards

- Experimental. Calendar and card matching checked on live Seattle pages. V3.3 detected a live anonymous Surrell hold that persisted after refresh. Other venues may require login or show different checkout steps. No guarantee of release timing, inventory freshness, login state or a hold. Background throttling, sleep and verification screens can interrupt monitoring.
- Manual mode selects a calendar day but never clicks Book. Opting in allows a Book click only when the selected date, URL date and size, visible exact time and unambiguous button match. It may place a temporary hold. Only use where permitted.
- A pending click is recorded before dispatch. An uncertain result goes to manual review without retrying. Only a visible hold timer triggers HELD. Trust the site timer. The extension never enters payment information or submits final checkout.
- Storage is the only requested API permission. The content script is restricted to www.exploretock.com. Preferences are local, active state is session-only, and automatic clicking must be opted into each run.

## Test

`npm test` runs unit tests. After building, use the repository's Python Playwright environment with Chromium installed to run `../venv/bin/python tests/replay.py`. This loads the unpacked extension in an isolated profile, intercepts Tock navigation with local fixtures, captures `dist-preview.png`, and exercises both modes, reload and stop.

### Additional checks

- Run `../venv/bin/python tests/compare.py` after building. It alternates 12 paired dry runs in local Chromium with intercepted traffic. V2 starts at the first poll, V3 at the scheduled timestamp. Both end at match detection. It also tests delayed results, alternative dates, mismatched party size, duplicate seatings and missing hold confirmation.
- The optional `tests/live_calendar.py`, `tests/live_results.py` and `tests/live_manual.py` scripts contact Tock. They are separate from offline tests. The first checks Taneda, the second inspects Canlis and Surrell cards, and the third runs the extension in manual mode with non-calendar clicks blocked. Dates and times are snapshots from December 2026 and will need updating as availability changes.

### Traces and replay

Open **Run history → Export JSON** before starting another run. Chrome keeps the latest 500 events for the current or last stopped run in session storage. An extension reload clears that session. To save V2 traces, prefix your usual Python command with `TOCK_TRACE=/tmp/tock-v2.jsonl`. Each worker appends one JSON object on exit. A process killed before exit can lose that trace.

Both formats include the runner, venue slug, party size and events with Unix millisecond timestamps. They contain reservation preferences. Keep them private. No page HTML, arbitrary alert text, cookies or login fields are collected. Compare `SEARCH_STARTED`, `CALENDAR_READY`, `DATE_SELECTED`, `SLOT_MATCHED`, `BOOK_CLICKED` and `HOLD_CONFIRMED`. V2 can finish at `CHECKOUT_REACHED` if navigation wins the race against the visible timer. V3 records `PENDING` before click dispatch and reports the click afterward on a best-effort basis. A missing event does not prove that no click occurred.

From `extension/` after building, run the offline suite with the project Python environment.

```sh
../venv/bin/python tests/parity.py --pairs 100 --seed 32
```

The simulator uses fresh Chromium profiles, intercepts page requests and writes `parity-report.json`. Set `--jobs 1` to reduce contention. Seed 32 controls scenario inputs. Browser scheduling and measured times vary. Both implementations receive the same scenario and alternate which goes first. Each block of 50 pairs includes one restock, one disabled first Book button, one first-slot rejection and 47 ordinary releases. The suite checks the date, time, party, click sequence and final state. The rejection scenario requires a second click on the other date and a confirmed simulated hold. Inspect per-trial events in the report before comparing median and nearest-rank P95 times.

- V2 starts at the first direct worker poll and retries once immediately on failure. This skips the CLI scheduler and configured interval. V3 starts at its scheduled deadline and uses its real refresh backoff. Recovery timings therefore describe this harness only.
- The fixture files contain three allowlisted snapshots per venue from public January 2027 searches. Only the final frame supplies calendar states and card templates. The simulator reconstructs a minimal page, reuses card templates across dates and generates delays, inventory openings, rejection alerts and timers locally. It does not reproduce server contention, anonymous session persistence, or Tock's complete page lifecycle.
- Optional `../venv/bin/python tests/capture.py` contacts Taneda, Canlis and Surrell in a temporary browser and overwrites these snapshots. It only clicks calendar days. Review changed fixtures and adjust the hardcoded month and simulated dates before using a later release.

### V3.3 stress and live comparisons

Run the offline stress suite from this directory after building.

```sh
../venv/bin/python tests/parity.py --stress --jobs 8 --output stress-report.json
../venv/bin/python tests/stress_summary.py stress-report.json
```

The stress suite runs 1,000 pairs across 11 scenarios. The report is written before assertions so failures in either runner remain inspectable. Every simulated hold must match the requested date, guest count and time. When checkout confirmation is missing, V3 should pause for manual review. The [recorded V3.3 results](stress-results.md) include 84 V2 failures, so the combined assertion can fail even if V3 passes. The rejection recovery clock starts at V3's REJECTED transition. Higher concurrency can increase scheduling jitter.

For a separate live check, `../venv/bin/python tests/live_manual.py` visits public searches in a temporary browser, blocks non-calendar clicks and compares V2 dry runs with V3 manual results. The fixed January 2027 searches can change between visits.
