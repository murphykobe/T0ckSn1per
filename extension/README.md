# T0ckSn1per V3 · Chrome preview

An independent Manifest V3 extension for one Tock restaurant tab. Preferences stay in Chrome. No Python service, remote debugging or credentials are required at runtime.

## Install

From this directory with a current Node.js LTS and npm, run `npm ci` and `npm run build`. Open `chrome://extensions`, enable Developer mode, choose **Load unpacked**, and select **extension/dist**. Refresh any existing Tock tab. After rebuilding, reload the extension and refresh the tab.

## First run

1. Open the restaurant on `https://www.exploretock.com`. Check the restaurant name in the toolbar popup.
2. Choose the party size, exact seating in restaurant time, inclusive date range within a single month, and release date and time in the computer's displayed timezone.
3. Keep **Click Book** unchecked for a manual handoff. **Arm this tab** navigates the tab to the search page immediately. Keep Chrome open, the tab visible and the machine awake. Do not run another assistant on the same account.
4. At release the assistant refreshes search once. It watches rendered calendar changes for up to ten minutes. If the site does not update on its own, refresh manually while observing. The assistant chooses the first eligible enabled day in preference order. If no unique matching button is ready after four seconds, the assistant can select another eligible day. It skips tried dates for the rest of the run. After a Book attempt there are no automatic retries.
5. Review the date, time, party, experience, price and terms before paying yourself. **Stop assistant** ends observation without canceling a cart. Stop before rearming, including after closing a tab.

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
