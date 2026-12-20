# Running V2 with V3 as a backup

Use **one automatic runner at a time**. V2 and V3 cannot see each other's pending clicks or holds across browsers. Use a separate Chrome window or machine for V3 and keep **Click Book** unchecked while V2 is active.

[Setup](README.md#setup) · [V2 flags](README.md#cli-flags) · [V3 controls and tests](extension/README.md)

## 1. Rehearse with V2

From the repository root, activate the Python environment. Replace the example dates, times and party size with your own. The restaurant slug is the first path segment after `exploretock.com/`. For example, The French Laundry uses `tfl`.

```bash
source venv/bin/activate
python main.py snipe taneda --size 3 \
  --dates 2027-01-31,2027-01-30 \
  --exact-times "5:30 PM,7:30 PM" \
  --dry-run --max-duration 1
```

This visits Tock and can select calendar dates. It stops at a match or after the polling budget without clicking Book. V2 checks exact times concurrently. Include only times you would accept. To watch an inclusive range, replace `--dates ...` with `--date-ranges "2027-01-06:2027-01-31"`.

## 2. Set up the V3 backup

Open the restaurant in the Chrome profile where you loaded the extension. Verify the restaurant slug in the popup. For the example above, use these settings.

| Control | Value |
|---|---|
| Guests | 3 |
| From / Through | January 30 through January 31, 2027 |
| Preference | Later dates first |
| First choice | 5:30 PM |
| Backups in order | `19:30` |
| Exact experience | Leave blank only if any menu is acceptable |
| Start | At release |
| Release | The actual release date and time in the timezone shown |
| Watch for | 15 minutes |
| Click Book | **Unchecked** |

Choose **Arm this tab**. Keep the tab visible and the computer awake. For a cancellation watch, select **Restock now** and **Start restock watch** instead.

V3 checks dates in preference order. On each date it checks visible cards for the first choice, then the listed backups. V3 sends only the first choice in the search URL. It cannot select times Tock omits from the results. A manual match stops the watch and leaves Book to you.

**Check the defaults before arming.** The date fields start at today and the release defaults to the next local hour. Valid saved preferences can override these values. Seating times refer to the restaurant's local time. Release time refers to the popup timezone. V3 accepts a single continuous range within one month. For a V2 list with gaps, avoid including unwanted dates in V3.

## 3. Start the primary runner

**Live mode can place a temporary hold.** Confirm the restaurant's actual release schedule first. The example assumes an 11 AM Pacific release today. V2 treats a past release time as due immediately. Start early enough for the preflight page load about 90 seconds before release.

```bash
python main.py snipe taneda --size 3 \
  --dates 2027-01-31,2027-01-30 \
  --exact-times "5:30 PM,7:30 PM" \
  --release-at 11:00 --timezone America/Los_Angeles \
  --monitor --monitor-duration 15
```

For a live restock watch starting immediately, omit `--release-at` and `--timezone`. The V2 polling interval defaults to 30 seconds. Use `--monitor` with `--monitor-duration` or set `--max-duration` to bound the run. Without a deadline the workers can keep polling.

V2 has no exact experience filter. If the menu matters, use V2 in dry-run mode and review the experience yourself before clicking Book.

## 4. Handle the result

| What you see | What to do |
|---|---|
| V2 reaches checkout | Check the timer, restaurant, date, party size, menu, price and terms. Stop V3. Finish checkout in the original V2 tab before the site timer expires. |
| V3 shows a match first | Check V2 for an in-flight click or cart. If V2 is still only searching, stop it with Ctrl+C and wait for it to exit. Verify the selection in V3 before clicking Book yourself. |
| V2 exits without a hold | Continue the manual watch. To switch to automatic V3, stop the assistant, recheck the settings, select **Restock now**, enable **Click Book** and start again. |
| Checkout is uncertain or a verification page appears | Check the original browser and cart before trying another slot. Avoid restarting or closing a possible checkout. V2 can retry when confirmation is missing. |
| V3 shows HELD | Leave that tab open and follow Tock's countdown. The assistant stops monitoring. You complete login and payment as needed. |
| V3 shows REVIEW | Read the reason in **Run history**. Resolve the mismatch or check the cart before rearming. |

In V3 automatic mode, one explicit rejection can trigger a second click on a **different date**. V3 never attempts more than two automatic clicks per run. After two recognized rejections, any further matches are manual. An unconfirmed click pauses for review after 12 seconds. Stopping the assistant does not cancel an existing cart.

## 5. Save diagnostics

In the V3 popup, choose **Run history → Export JSON** before rearming or reloading the extension. For V2, set `export TOCK_TRACE="$HOME/tock-v2.jsonl"` before launching the command. Workers append traces when they exit. Use `unset TOCK_TRACE` when finished. Keep traces private and outside version control.

Compare the date, time and event sequence starting with `SEARCH_STARTED`. A `SLOT_MATCHED` event only indicates a candidate. `CHECKOUT_REACHED` can appear before a timer. Verify the actual countdown on Tock.
