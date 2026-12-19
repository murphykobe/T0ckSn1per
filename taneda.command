#!/bin/zsh
set -eu
cd "${0:A:h}"
export CHROME_EXECUTABLE="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
export PLAYWRIGHT_HEADLESS=0
if [[ "$(TZ=America/Los_Angeles date +%F)" != 2026-12-19 ]]; then
  echo "This launcher is for the December 19, 2026 drop only."
  exit 1
fi
dates=$(venv/bin/python -c 'from datetime import date
print(",".join(d.isoformat() for day in range(31,5,-1) if (d:=date(2027,1,day)).weekday() >= 2))')
echo "Taneda • 3 guests • 5:30 PM • January 2027 • later dates first"
echo "Finish checkout yourself in Chrome. Keep the Mac open and plugged in."
exec /usr/bin/caffeinate -i venv/bin/python main.py snipe taneda \
  --size 3 --dates "$dates" --exact-time "5:30 PM" --login \
  --release-at 11:00 --timezone America/Los_Angeles --interval 5 --max-duration 10 "$@"
