"""Print a Markdown summary of a paired stress run without repeating the simulations."""
from collections import Counter
import json
import math
from pathlib import Path
from statistics import median
import sys


def summarize(rows):
    modes = {
        "release":"Normal release", "lost":"First slot rejected", "disabled":"Disabled Book",
        "vanish":"Date disappears", "delayed":"Slow calendar and cards",
        "restock":"Sold out then restocked", "twice":"Both dates rejected",
        "uncertain":"No checkout confirmation", "date":"Wrong URL date",
        "party":"Wrong guest count on page", "time":"Wrong seating time"
    }
    assert Counter((r["trial"],r["runner"]) for r in rows) == Counter(
        (i,runner) for i in range(1000) for runner in ("v2","v3"))
    lines = ["# V3.3 paired stress test", "",
             "Each column counts scenarios with the expected actions and result. "
             "For unsafe or unavailable inventory, success can mean stopping without a hold.", "",
             "| Scenario | Pairs | V2 passed | V3 passed |", "|---|---:|---:|---:|"]
    for mode, title in modes.items():
        subset = [r for r in rows if r["mode"]==mode]
        passes = Counter(r["runner"] for r in subset if r["correct"])
        lines.append(f'| {title} | {len(subset)//2} | {passes["v2"]} | {passes["v3"]} |')
    lines.extend(["", "## Outcomes", ""])
    for runner in ("v2","v3"):
        group = [r for r in rows if r["runner"]==runner]
        passed = sum(r["correct"] for r in group)
        held = sum(r["holds"]==1 and r["correct"] for r in group)
        duplicates = sum(r["holds"]>1 for r in group)
        repeated = sum(r["duplicate"] for r in group)
        lines.append(f"- {runner.upper()} passed {passed}/1000 with {held} expected holds, "
                     f"{duplicates} multiple holds and {repeated} repeated clicks on the same slot.")
    lines.extend(["", "## V3 recovery timing", ""])
    for key, title in [("BOOK_CLICKED","second Book click"),("HOLD_CONFIRMED","visible timer")]:
        values = []
        for r in rows:
            if r["mode"]!="lost" or r["runner"]!="v3" or not r["correct"]:
                continue
            rejected = next(e["at"] for e in r["events"] if e["event"]=="REJECTED")
            end = next(e["at"] for e in reversed(r["events"]) if e["event"]==key)
            values.append(end-rejected)
        if values:
            p95 = sorted(values)[math.ceil(.95*len(values))-1]
            lines.append(f"- Detected rejection to {title} across {len(values)} recoveries "
                         f"took {median(values):g} ms at the median and {p95} ms at P95.")
    lines.extend(["", "The simulator used local inventory, synthetic alerts and timers. "
                  "V2 ran up to two direct polls without the CLI retry interval. V3 used the extension scheduler. "
                  "The results measure browser behavior under simulated conditions. They cannot establish live booking odds."])
    return "\n".join(lines)


if __name__=="__main__":
    print(summarize(json.loads(Path(sys.argv[1]).read_text())["rows"]))
