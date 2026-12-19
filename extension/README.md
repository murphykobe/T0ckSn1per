# T0ckSn1per V3.1 · Chrome preview

An independent Manifest V3 extension for one Tock restaurant tab. Preferences stay in Chrome. No Python service, remote debugging or credentials are required at runtime.

## Install

From this directory with a current Node.js LTS and npm, run `npm ci` and `npm run build`. Open `chrome://extensions`, enable Developer mode, choose **Load unpacked**, and select **extension/dist**. Refresh any existing Tock tab. After rebuilding, reload the extension and refresh the tab.

## First run

1. Open the restaurant on `https://www.exploretock.com`. Check the restaurant name in the toolbar popup.
2. Choose guest count, exact seating in restaurant time, and a date range within one calendar month. Choose **At release** for a scheduled launch in the displayed timezone or **Restock now** for immediate monitoring. Set the watch duration to 5, 10, 15 (default), 30 or 60 minutes.
3. Keep **Click Book** unchecked for manual handoff. Arming opens the search in the same tab. Keep it visible and your machine awake.
4. For a scheduled launch, the assistant refreshes the search at release. Both modes inspect enabled dates in preference order and allow four seconds for a unique matching seating before checking alternatives. Dates marked “no availability” are skipped.
5. If there are no candidates left, **RESTOCK** watches for changes while counting down to another page load. Consecutive waits are 5, 10, 20, then 30 seconds until the original deadline. These are application defaults, not Tock-approved rate limits. A fresh search resets the skipped dates. The assistant pauses on page-level HTTP errors, recognized verification pages, missing calendars or inconsistent guest counts. It cannot see every background request error.
6. Review the date, time, party, experience, price and terms before paying yourself. **Stop assistant** ends observation without canceling a cart. Stop before rearming. The popup shows the last 100 transitions for the current or most recently stopped run in this browser session.

### After Book

The assistant records PENDING before clicking and never repeats Book during that run. A newly displayed alert matching a narrow “slot is no longer available” pattern on the same search returns to monitoring in **manual-only** mode. Those rejection messages are simulated test cases, not verified live wording. A visible hold timer stops monitoring. Missing confirmation after 12 seconds pauses for manual review. The watch deadline never extends on refresh.

## Limits and safeguards

- Experimental. Calendar and card matching checked on live Seattle pages. Checkout tested only with simulated inventory. No guarantee of release timing, inventory freshness, login state or a hold. Background throttling, sleep and verification screens can interrupt monitoring.
- Manual mode selects a calendar day but never clicks Book. Opting in allows one Book click when the selected date, URL date and size, visible exact time and unambiguous button match. It may place a temporary hold. Only use where permitted.
- A pending click is recorded before dispatch. An uncertain result goes to manual review without retrying. Only a visible hold timer triggers HELD. Trust the site timer. The extension never enters payment information or submits final checkout.
- Storage is the only requested API permission. The content script is restricted to www.exploretock.com. Preferences are local, active state is session-only, and automatic clicking must be opted into each run.

## Test

`npm test` runs unit tests. After building, use the repository's Python Playwright environment with Chromium installed to run `../venv/bin/python tests/replay.py`. This loads the unpacked extension in an isolated profile, intercepts Tock navigation with local fixtures, captures `dist-preview.png`, and exercises both modes, reload and stop.

### Additional checks

- Run `../venv/bin/python tests/compare.py` after building. It alternates 12 paired dry runs in local Chromium with intercepted traffic. V2 starts at the first poll, V3 at the scheduled timestamp. Both end at match detection. It also tests delayed results, alternative dates, mismatched party size, duplicate seatings and missing hold confirmation.
- The optional `tests/live_calendar.py`, `tests/live_results.py` and `tests/live_manual.py` scripts contact Tock. They are separate from offline tests. The first checks Taneda, the second inspects Canlis and Surrell cards, and the third runs the extension in manual mode with non-calendar clicks blocked. Dates and times are snapshots from December 2026 and will need updating as availability changes.
