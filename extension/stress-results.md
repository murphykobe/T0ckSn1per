# V3.3 paired stress test

Each column counts scenarios with the expected actions and result. For unsafe or unavailable inventory, success can mean stopping without a hold.

| Scenario | Pairs | V2 passed | V3 passed |
|---|---:|---:|---:|
| Normal release | 200 | 200 | 200 |
| First slot rejected | 200 | 200 | 200 |
| Disabled Book | 150 | 150 | 150 |
| Date disappears | 100 | 100 | 100 |
| Slow calendar and cards | 100 | 100 | 100 |
| Sold out then restocked | 100 | 100 | 100 |
| Both dates rejected | 50 | 50 | 50 |
| No checkout confirmation | 50 | 0 | 50 |
| Wrong URL date | 17 | 0 | 17 |
| Wrong guest count on page | 17 | 0 | 17 |
| Wrong seating time | 16 | 16 | 16 |

## Outcomes

- V2 passed 916/1000 with 850 expected holds, 0 multiple holds and 0 repeated clicks on the same slot.
- V3 passed 1000/1000 with 850 expected holds, 0 multiple holds and 0 repeated clicks on the same slot.

## V3 recovery timing

- Detected rejection to second Book click across 200 recoveries took 90.5 ms at the median and 158 ms at P95.
- Detected rejection to visible timer across 200 recoveries took 147 ms at the median and 232 ms at P95.

The simulator used local inventory, synthetic alerts and timers. V2 ran up to two direct polls without the CLI retry interval. V3 used the extension scheduler. The results measure browser behavior under simulated conditions. They cannot establish live booking odds.
