"""Playwright reservation search.

Exact times share a calendar by month and seating. A per-task lock serializes
checkout attempts. The coordinator keeps the winning tab open for manual payment.
"""

import asyncio
import logging
import json
import time
from collections import deque
import os
import random
import re
import sys
from urllib.parse import parse_qs, urlsplit
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from typing import List, Optional

from playwright.async_api import (
    async_playwright,
    Browser,
    BrowserContext,
    Page,
    TimeoutError as PWTimeout,
)

from models import Task, Target, RESERVATION_TIME_FORMAT
from notifier import notify_user

log = logging.getLogger(__name__)

# ── Configuration ─────────────────────────────────────────────────────────────

CHROME_EXECUTABLE = os.environ.get("CHROME_EXECUTABLE") or None
# Set PLAYWRIGHT_HEADLESS=1 in environments without a display (CI, containers)
HEADLESS = os.environ.get("PLAYWRIGHT_HEADLESS", "0") == "1"

PAGE_LOAD_TIMEOUT  = 15_000    # ms
SLOT_WAIT_TIMEOUT  = 8_000     # ms — wait for time slots after clicking a day
BROWSER_HOLD_SEC   = 600       # keep browser alive after securing cart (10 min)
LAUNCH_STAGGER_SEC = 0.5       # delay between spinning up worker tabs
SHUTDOWN_GRACE_SEC = 5.0       # allow in-flight polls to settle before force-cancel

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

# ── __NEXT_DATA__ shared helpers ─────────────────────────────────────────────

# Keys in __NEXT_DATA__.props.pageProps to search for availability data
_AVAILABILITY_KEYS = (
    "availabilities", "availability", "searchResults",
    "experiences", "timeslots", "slots",
)

# Fields whose values are treated as time strings
_TIME_FIELDS = {"time", "dateTime", "startTime", "start_time", "startDate"}


def _collect_times_from_tree(obj, out: list) -> None:
    """Recursively collect formatted time values from *obj*."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in _TIME_FIELDS and isinstance(value, str):
                fmt = _format_time_str(value)
                if fmt:
                    out.append(fmt)
            else:
                _collect_times_from_tree(value, out)
    elif isinstance(obj, list):
        for item in obj:
            _collect_times_from_tree(item, out)


# JavaScript snippet to extract __NEXT_DATA__ from a Next.js page.
# Shared between sniper and recon modules.
NEXT_DATA_JS = """() => {
    const el = document.querySelector('#__NEXT_DATA__');
    if (!el) return null;
    try { return JSON.parse(el.textContent); }
    catch { return null; }
}"""


def _format_time_str(raw: str) -> Optional[str]:
    """Convert a raw time string to 'H:MM AM/PM' format.

    Handles:
      - ISO datetime: '2026-03-15T17:00' or '2026-03-15T17:00:00'
      - 24-hour: '17:00'
      - 12-hour passthrough: '5:00 PM'
    """
    if not raw:
        return None

    raw = raw.strip()

    # 12-hour passthrough (already in target format)
    if re.search(r'[AaPp][Mm]', raw):
        try:
            dt = datetime.strptime(raw, "%I:%M %p")
            return dt.strftime("%-I:%M %p")
        except ValueError:
            return None

    # ISO datetime (contains 'T')
    if 'T' in raw:
        time_part = raw.split('T', 1)[1]
        # Strip seconds and timezone if present
        time_part = time_part[:5]
    else:
        time_part = raw[:5]

    # Parse as 24-hour
    try:
        dt = datetime.strptime(time_part, "%H:%M")
        return dt.strftime("%-I:%M %p")
    except ValueError:
        return None


def _parse_next_data_json(next_data: dict) -> Optional[list]:
    """Parse a __NEXT_DATA__ JSON dict and return deduplicated time strings.

    Returns a list of "H:MM AM/PM" time strings, or None if no availability
    data could be extracted.
    """
    if not next_data or not isinstance(next_data, dict):
        return None

    try:
        page_props = next_data.get("props", {}).get("pageProps", {})
    except (AttributeError, TypeError):
        return None

    # Collect candidates from all known paths (scan all, not first-match)
    candidates: list = []

    # Direct keys under pageProps
    for key in _AVAILABILITY_KEYS:
        val = page_props.get(key)
        if val is not None:
            candidates.append(val)

    # initialData.availability / initialData.searchResults
    initial = page_props.get("initialData")
    if isinstance(initial, dict):
        for key in ("availability", "searchResults"):
            val = initial.get(key)
            if val is not None:
                candidates.append(val)

    # dehydratedState.queries[0].state.data (React Query hydration)
    dehydrated = page_props.get("dehydratedState")
    if isinstance(dehydrated, dict):
        queries = dehydrated.get("queries")
        if isinstance(queries, list) and queries:
            state = queries[0].get("state", {}) if isinstance(queries[0], dict) else {}
            if "data" in state:
                candidates.append(state["data"])

    if not candidates:
        return None

    times: list = []
    for candidate in candidates:
        _collect_times_from_tree(candidate, times)

    if not times:
        return None

    # Deduplicate while preserving order
    seen: set = set()
    result: list = []
    for t in times:
        if t not in seen:
            seen.add(t)
            result.append(t)
    return result


def _requested_dates_from_task(task: Task) -> Optional[list]:
    requested = []
    for selector in task.selectors:
        requested.extend(selector.dates)
    unique = sorted(set(requested))
    return unique or None


def _newly_released_dates(
    before: set,
    after: set,
    requested_dates: Optional[list] = None,
) -> list:
    eligible = sorted(after - before)
    if requested_dates:
        allowed = set(requested_dates)
        eligible = [date for date in eligible if date in allowed]
    return eligible


def _default_launch_window_dates(days: int = 30) -> list:
    today = datetime.now().date()
    return [(today + timedelta(days=offset)).isoformat() for offset in range(days)]


def _remaining_deadline_seconds(deadline: Optional[float]) -> Optional[float]:
    if deadline is None:
        return None
    return max(0.0, deadline - asyncio.get_running_loop().time())


def _monitor_timeout_message(
    max_duration: float,
    deadline: Optional[float],
) -> tuple[Optional[float], Optional[str]]:
    deadline_timeout = _remaining_deadline_seconds(deadline)
    max_timeout = max_duration * 60 if max_duration > 0 else None

    timeout_options = [timeout for timeout in (deadline_timeout, max_timeout) if timeout is not None]
    if not timeout_options:
        return None, None

    timeout_seconds = min(timeout_options)
    if max_timeout is not None and timeout_seconds == max_timeout:
        return timeout_seconds, f"max-duration {max_duration:.0f}min reached"
    if deadline is not None:
        return timeout_seconds, "monitoring window reached"
    return timeout_seconds, None


async def _wait_for_worker_outcome(
    task_url: str,
    found_event: asyncio.Event,
    worker_tasks: list,
    timeout_seconds: Optional[float],
    timeout_message: Optional[str],
) -> None:
    if not worker_tasks:
        return

    loop = asyncio.get_running_loop()
    deadline = None if timeout_seconds is None else (loop.time() + timeout_seconds)
    event_task = asyncio.create_task(found_event.wait())

    try:
        while True:
            if all(worker_task.done() for worker_task in worker_tasks):
                await asyncio.gather(*worker_tasks, return_exceptions=True)
                return

            pending = {worker_task for worker_task in worker_tasks if not worker_task.done()}
            if not event_task.done():
                pending.add(event_task)

            wait_timeout = None
            if deadline is not None:
                wait_timeout = max(0.0, deadline - loop.time())
                if wait_timeout <= 0:
                    if timeout_message:
                        log.info("[%s] %s — stopping.", task_url, timeout_message)
                    await _stop_worker_tasks(task_url, found_event, worker_tasks)
                    return

            done, _ = await asyncio.wait(
                pending,
                timeout=wait_timeout,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if not done:
                if timeout_message:
                    log.info("[%s] %s — stopping.", task_url, timeout_message)
                await _stop_worker_tasks(task_url, found_event, worker_tasks)
                return

            if event_task in done:
                await _stop_worker_tasks(task_url, found_event, worker_tasks)
                return
    finally:
        if not event_task.done():
            event_task.cancel()
            await asyncio.gather(event_task, return_exceptions=True)


async def _monitor_newly_released_dates(
    page: Page,
    task: Task,
    requested_dates: Optional[list],
    interval: float,
    deadline: Optional[float],
    baseline_dates: Optional[set] = None,
) -> list:
    if baseline_dates is None:
        baseline = set(await _capture_available_dates(page, task.url, task.size))
    else:
        baseline = set(baseline_dates)

    while True:
        current = await _capture_available_dates(page, task.url, task.size)
        eligible = _newly_released_dates(
            before=baseline,
            after=current,
            requested_dates=requested_dates,
        )
        if eligible:
            return eligible

        remaining = _remaining_deadline_seconds(deadline)
        if remaining is not None and remaining <= 0:
            return []

        sleep_for = max(0.5, interval)
        if remaining is not None:
            sleep_for = min(sleep_for, remaining)
        await asyncio.sleep(sleep_for)


async def _open_browser_context(playwright, cdp_url: Optional[str] = None):
    """Open a browser/context pair and return ownership flags for cleanup."""
    if cdp_url:
        browser = await playwright.chromium.connect_over_cdp(cdp_url)
        if browser.contexts:
            return browser, browser.contexts[0], False, False
        context = await browser.new_context(user_agent=USER_AGENT)
        return browser, context, False, True

    launch_kwargs: dict = {"headless": HEADLESS}
    if CHROME_EXECUTABLE:
        launch_kwargs["executable_path"] = CHROME_EXECUTABLE
    browser: Browser = await playwright.chromium.launch(**launch_kwargs)
    context: BrowserContext = await browser.new_context()
    return browser, context, True, True


async def _cleanup_browser_session(
    browser: Browser,
    context: BrowserContext,
    pages: list,
    owns_browser: bool,
    owns_context: bool,
) -> None:
    """Close only the resources owned by this run."""
    if owns_browser:
        await browser.close()
        return

    if owns_context:
        await context.close()
        return

    # In CDP attach mode we intentionally leave the user's browser/context open.
    # Exiting Playwright disconnects the session; force-closing attached pages can
    # race with in-flight protocol work and surface noisy TargetClosedError logs.


async def _stop_worker_tasks(task_url: str, found_event: asyncio.Event, worker_tasks: list) -> None:
    """Request a graceful stop, then cancel only if workers fail to settle."""
    found_event.set()
    try:
        await asyncio.wait_for(
            asyncio.gather(*worker_tasks, return_exceptions=True),
            timeout=SHUTDOWN_GRACE_SEC,
        )
        return
    except asyncio.TimeoutError:
        log.debug("[%s] Worker shutdown grace period elapsed — cancelling remaining tasks.", task_url)

    for worker_task in worker_tasks:
        if not worker_task.done():
            worker_task.cancel()
    await asyncio.gather(*worker_tasks, return_exceptions=True)


# ── Stealth helper ────────────────────────────────────────────────────────────

async def _apply_stealth(page: Page) -> None:
    try:
        from playwright_stealth import stealth_async  # type: ignore
        await stealth_async(page)
    except ImportError:
        # Fallback: manual WebDriver flag removal
        await page.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )


# ── Per-day worker ────────────────────────────────────────────────────────────

class DayWorker:
    """Polls one (restaurant, target) combination inside a shared browser context."""

    def __init__(
        self,
        task: Task,
        target: Target,
        page: Page,
        found_event: asyncio.Event,
        dry_run: bool = False,
        interval: float = 30.0,
        prompt_login: bool = False,
    ):
        self.task         = task
        self.target       = target
        self.calendar_targets = [target]
        self.page         = page
        self.found_event  = found_event
        self.checkout_lock = asyncio.Lock()
        self.dry_run      = dry_run
        self.interval     = interval
        self.prompt_login = prompt_login
        self.checkout_url: Optional[str] = None
        self.matched_time: Optional[str] = None
        self.trace = deque(maxlen=500)

    def _record(self, event, **fields):
        self.trace.append(dict(at=time.time_ns() // 1_000_000, event=event, **fields))

    def _export_trace(self):
        path = os.getenv("TOCK_TRACE")
        if path:
            try:
                with open(path, "a", encoding="utf-8") as out:
                    print(json.dumps(dict(runner="v2", slug=self.task.url if re.fullmatch(r"[a-zA-Z0-9_-]+", self.task.url) else None,
                                          size=int(self.task.size),
                                          events=list(self.trace))), file=out)
            except (OSError, ValueError) as exc:
                log.warning("Trace export failed: %s", exc)

    async def _wait_for_selector_until_stop(
        self,
        selector: str,
        timeout_ms: int,
        step_ms: int = 500,
    ) -> bool:
        """Wait for a selector, but bail out quickly once shutdown is requested."""
        deadline = asyncio.get_running_loop().time() + (timeout_ms / 1000)
        while not self.found_event.is_set():
            remaining_ms = int((deadline - asyncio.get_running_loop().time()) * 1000)
            if remaining_ms <= 0:
                raise PWTimeout(f"Timeout waiting for selector: {selector}")
            try:
                await self.page.wait_for_selector(selector, timeout=min(step_ms, remaining_ms))
                return True
            except PWTimeout:
                continue
        return False

    async def _wait_for_target_day_button(
        self,
        timeout_ms: int = 1_500,
        step_ms: int = 100,
    ):
        """Wait briefly for the specific target day button to render/enabled."""
        selector = (
            f"button[data-testid='consumer-calendar-day']"
            f"[aria-label='{self.target.date}'][aria-disabled='false']:enabled:not(.is-out-of-month):visible"
        )
        deadline = asyncio.get_running_loop().time() + (timeout_ms / 1000)
        while not self.found_event.is_set():
            btn = await self.page.query_selector(selector)
            if btn:
                return btn

            remaining_ms = int((deadline - asyncio.get_running_loop().time()) * 1000)
            if remaining_ms <= 0:
                return None
            await asyncio.sleep(min(step_ms, remaining_ms) / 1000)
        return None

    async def run(self) -> None:
        log.info(
            "[%s/%s] Worker started | party=%s | %s–%s",
            self.task.url, self.target.date,
            self.task.size, self.target.earliest_time, self.target.latest_time,
        )
        self._record("RELEASE_TRIGGERED")
        try:
            while not self.found_event.is_set():
                if await self._poll():
                    self.found_event.set()
                    break
                self._record("RESTOCK")
                # Sleep between polls (not before the first one)
                jitter = random.uniform(
                    -min(self.interval * 0.1, 2.0),
                    min(self.interval * 0.1, 2.0),
                )
                delay = max(0.5, self.interval + jitter)
                try:
                    await asyncio.wait_for(self.found_event.wait(), timeout=delay)
                except asyncio.TimeoutError:
                    pass
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            log.error("[%s/%s] Unexpected error: %s", self.task.url, self.target.date, exc)
        finally:
            self._export_trace()

    # ── Poll cycle ────────────────────────────────────────────────────────────

    def _any_slot_in_window(self, time_strings: list) -> bool:
        """Check if any time string falls within the target's earliest/latest window."""
        for t_str in time_strings:
            if self.target.matches_time(t_str):
                return True
        return False

    async def _poll(self) -> bool:
        """Load search page and look for an available slot on self.target.date."""
        try:
            self._record("SEARCH_STARTED")
            started = asyncio.get_running_loop().time()
            response = await self.page.goto(
                self.target.search_url(self.task.url, self.task.size),
                wait_until="domcontentloaded",
                timeout=PAGE_LOAD_TIMEOUT,
            )
        except PWTimeout:
            self._record("PAGE_TIMEOUT")
            log.debug("[%s/%s] Page timeout, retrying", self.task.url, self.target.date)
            return False
        except Exception as e:
            log.warning("[%s/%s] Page load error: %s", self.task.url, self.target.date, e)
            return False

        if response and response.status in (403, 429):
            self._record("ACCESS_ERROR", status=response.status)
            log.warning("HTTP %s. Check Chrome for verification. Pausing for one minute.", response.status)
            await asyncio.sleep(60)
            return False

        # Embedded availability can be stale or scoped to a different date.
        # Check the rendered calendar even when embedded times do not match.
        try:
            calendar_ready = await self._wait_for_selector_until_stop(
                "[data-testid=consumer-calendar-day], div.ConsumerCalendar-month",
                timeout_ms=PAGE_LOAD_TIMEOUT,
            )
            if not calendar_ready:
                return False
        except PWTimeout:
            self._record("CALENDAR_TIMEOUT")
            log.warning("[%s/%s] Calendar selector timeout, retrying", self.task.url, self.target.date)
            return False
        except Exception as e:
            log.warning("[%s/%s] Calendar load error: %s", self.task.url, self.target.date, e)
            return False

        self._record("CALENDAR_READY")
        log.info("[%s] Calendar ready in %.3fs", self.task.url,
                 asyncio.get_running_loop().time() - started)
        if len(self.calendar_targets) > 1:
            # One calendar contains all service days for this month and sitting.
            selector = ("button[data-testid='consumer-calendar-day'][aria-disabled='false']"
                        ":enabled:not(.is-out-of-month):visible")
            try:
                await self.page.wait_for_selector(selector, timeout=1500)
            except PWTimeout:
                self._record("NO_ENABLED_DAYS")
                log.info("[%s] No enabled days yet", self.task.url)
                return False
            available = set(await self.page.eval_on_selector_all(
                selector, "buttons => buttons.map(b => b.getAttribute('aria-label'))"))
            self._record("AVAILABLE_DATES", dates=sorted(d for d in available if d and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d)))
            candidate = next((t for t in self.calendar_targets if t.date in available), None)
            if not candidate:
                log.info("[%s] No eligible date among %d enabled days", self.task.url, len(available))
                return False
            self.target = candidate
            # If this sitting is unavailable, give the other days priority next poll.
            self.calendar_targets.remove(candidate)
            self.calendar_targets.append(candidate)
        return await self._try_day()

    async def _try_day(self) -> bool:
        """Click the target day using its aria-label date attribute."""
        try:
            btn = await self._wait_for_target_day_button()
            if btn:
                log.info("[%s/%s] Day available — clicking", self.task.url, self.target.date)
                await btn.click(timeout=3000)
                if len(self.calendar_targets) > 1:
                    await self.page.wait_for_selector(
                        f"button.is-selected[aria-label='{self.target.date}']:not(.is-out-of-month)",
                        timeout=2000)
                self._record("DATE_SELECTED", day=self.target.date)
                return await self._try_time()
            log.debug("[%s/%s] Day %s not available", self.task.url, self.target.date, self.target.date)
        except Exception as e:
            log.warning("[%s/%s] Error in _try_day: %s", self.task.url, self.target.date, e)
        return False

    async def _try_time(self) -> bool:
        """
        After a day is selected, find a search-result card whose time falls
        within the task window and click its 'Book' button.

        Each card uses:
          data-testid="search-result"          — the card container
          data-testid="search-result-time"     — the time label (e.g. "5:30 PM")
          data-testid="booking-card-button"    — the Book action button
        """
        try:
            results_ready = await self._wait_for_selector_until_stop(
                "[data-testid='search-result']",
                timeout_ms=SLOT_WAIT_TIMEOUT,
            )
            if not results_ready:
                return False
            cards = await self.page.query_selector_all("[data-testid='search-result']")
            for card in cards:
                time_el = await card.query_selector("[data-testid='search-result-time']")
                if not time_el:
                    continue
                time_text = (await time_el.inner_text()).strip()
                if not self.target.matches_time(time_text):
                    continue
                book_btn = await card.query_selector(
                    "button[data-testid='booking-card-button']"
                )
                if not book_btn:
                    continue
                if len(self.calendar_targets) > 1:
                    if not await book_btn.is_visible() or not await book_btn.is_enabled():
                        continue
                    url = urlsplit(self.page.url)
                    query = parse_qs(url.query)
                    selected = await self.page.query_selector(
                        f"button.is-selected[aria-label='{self.target.date}']:not(.is-out-of-month):visible")
                    if (url.hostname != "www.exploretock.com" or
                            not url.path.startswith(f"/{self.task.url}/") or
                            not selected or query.get("size") != [str(self.task.size)]):
                        log.warning("Selection changed or unverified. Skipping this card.")
                        return False
                async with self.checkout_lock:
                    if self.found_event.is_set():
                        return False
                    self._record("SLOT_MATCHED", day=self.target.date,
                                 time=time_text if re.fullmatch(r"\d{1,2}:\d{2}\s[AP]M", time_text, re.I) else None)
                    self.matched_time = time_text
                    if self.dry_run:
                        self.checkout_url = "(dry-run)"
                    else:
                        log.info("[%s/%s] Clicking slot %s", self.task.url, self.target.date, time_text)
                        await book_btn.click(timeout=3000)
                        self._record("BOOK_CLICKED", day=self.target.date)
                        if not await self._confirm_checkout():
                            self._record("UNCONFIRMED")
                            log.warning("[%s/%s] Checkout unconfirmed for %s",
                                        self.task.url, self.target.date, time_text)
                            return False
                        self.checkout_url = self.page.url
                    self.found_event.set()
                    return True
        except PWTimeout:
            log.warning("[%s/%s] Slot selection timed out", self.task.url, self.target.date)
        except Exception as e:
            log.warning("[%s/%s] Error in _try_time: %s", self.task.url, self.target.date, e)
        return False

    async def _confirm_checkout(self) -> bool:
        """A visible hold can appear without a navigation."""
        async def visible(selector, event):
            await self.page.wait_for_selector(selector, timeout=8000)
            return event

        checks = [
            asyncio.create_task(self.page.wait_for_url(
                "**/checkout/**", wait_until="commit", timeout=8000)),
            asyncio.create_task(visible("[data-testid='holding-time']", "HOLD_CONFIRMED")),
            asyncio.create_task(visible(":text-is('Complete your reservation')", "CHECKOUT_REACHED")),
        ]
        try:
            for check in asyncio.as_completed(checks):
                try:
                    event = await check or "CHECKOUT_REACHED"
                    self._record(event, day=self.target.date)
                    return True
                except PWTimeout:
                    continue
            return False
        finally:
            for check in checks:
                check.cancel()
            await asyncio.gather(*checks, return_exceptions=True)

    # ── __NEXT_DATA__ extraction ─────────────────────────────────────────────

    async def _extract_next_data(self) -> Optional[List[str]]:
        """Extract availability times from __NEXT_DATA__ JSON embedded in the page.

        Returns a deduplicated list of "H:MM AM/PM" time strings, or None if
        no data could be extracted.
        """
        try:
            raw = await self.page.evaluate(NEXT_DATA_JS)
        except Exception:
            return None
        return _parse_next_data_json(raw)


# ── Cookie helpers ────────────────────────────────────────────────────────────

def _parse_netscape_cookies(lines) -> list:
    """Parse Netscape-format cookie file lines into Playwright cookie dicts."""
    cookies = []
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        domain, _, path, secure, expires, name, value = parts[:7]
        cookies.append({
            "name":     name,
            "value":    value,
            "domain":   domain,
            "path":     path,
            "secure":   secure.upper() == "TRUE",
            "httpOnly": False,
            "sameSite": "Lax",
        })
    return cookies


async def _load_cookies(context: BrowserContext, cookies_file: str) -> None:
    try:
        with open(cookies_file) as f:
            lines = f.readlines()
    except (FileNotFoundError, PermissionError) as e:
        log.error("Cannot read cookies file '%s': %s", cookies_file, e)
        print(f"[AUTH] Error: cannot read cookies file: {e}", file=sys.stderr)
        return
    cookies = _parse_netscape_cookies(lines)
    if cookies:
        await context.add_cookies(cookies)
        log.info("Loaded %d cookies from %s", len(cookies), cookies_file)
    else:
        log.warning("No cookies parsed from %s — proceeding unauthenticated", cookies_file)
        print(f"[AUTH] Warning: no cookies found in '{cookies_file}' — proceeding unauthenticated", file=sys.stderr)


async def _interactive_login(context: BrowserContext, page_load_timeout: int) -> None:
    """Open Tock login page and wait for the user to log in manually."""
    page = await context.new_page()
    await page.goto("https://www.exploretock.com/login", wait_until="domcontentloaded",
                    timeout=page_load_timeout)
    if sys.stdin.isatty():
        log.info("Waiting for manual login in Chrome and Return in Terminal")
        while True:
            await asyncio.to_thread(input, "Sign in to Tock in Chrome, then press Return here. ")
            if "/login" not in page.url and "Just a moment" not in await page.title():
                break
            log.warning("Login or verification still pending. Finish in Chrome first.")
    else:
        await page.wait_for_url(lambda url: "/login" not in url, timeout=300_000)
    if "/login" in page.url or "Just a moment" in await page.title():
        raise RuntimeError("Login or verification still pending. Finish it before starting.")
    # Keep the session alive while opening the first search page.
    if len(context.pages) == 1:
        return
    await page.close()


async def _prompt_and_login(page: Page, restaurant_slug: str) -> None:
    """After cart add: prompt for Tock credentials via stdin and log in."""
    print(
        f"\n[AUTH] Slot secured! To tie this cart to your Tock account:\n"
        f"  Enter credentials below (or Ctrl+C to skip).\n"
        f"  Alternatively, open exploretock.com/{restaurant_slug} in your browser\n"
        f"  and log in — the cart will be waiting there.\n",
        file=sys.stderr,
    )
    try:
        import getpass
        email    = input("  Tock email: ")
        password = getpass.getpass("  Tock password: ")
    except (KeyboardInterrupt, EOFError):
        print("\n[AUTH] Skipped — log in manually to complete checkout.", file=sys.stderr)
        return

    if not email.strip() or not password:
        print("[AUTH] No credentials entered — skipping.", file=sys.stderr)
        return

    try:
        await page.goto("https://www.exploretock.com/login", timeout=PAGE_LOAD_TIMEOUT)
        await page.fill("input[name='email']",    email.strip())
        await page.fill("input[name='password']", password)
        await page.click("button[type='submit']")
        try:
            await page.wait_for_url(
                lambda url: "/login" not in url,
                timeout=15_000,
            )
        except Exception:
            pass
        checkout = f"https://www.exploretock.com/{restaurant_slug}"
        log.info("Login complete. Cart available at: %s", checkout)
        print(f"\n[AUTH] Logged in! Cart ready at: {checkout}", file=sys.stderr)
    except Exception as e:
        log.warning("Login attempt failed: %s", e)
        print(f"[AUTH] Login failed ({e}). Log in manually.", file=sys.stderr)


# ── Release-time scheduler ────────────────────────────────────────────────────

def _release_today(release_at: str, timezone: Optional[str]) -> datetime:
    tz = ZoneInfo(timezone) if timezone else None
    clock = datetime.strptime(release_at, "%H:%M")
    return datetime.now(tz).replace(hour=clock.hour, minute=clock.minute, second=0, microsecond=0)


async def _wait_until(target: datetime) -> None:
    while True:
        remaining = target.timestamp() - datetime.now(target.tzinfo).timestamp()
        if remaining <= 0:
            return
        await asyncio.sleep(min(1.0, remaining))


async def _wait_for_release(release_at: str, timezone: str = None) -> None:
    target = _release_today(release_at, timezone)
    await _wait_until(target)
    drift = datetime.now(target.tzinfo).timestamp() - target.timestamp()
    log.info("Release %s, start drift %.3fs", target, drift)


async def _capture_available_dates(page: Page, slug: str, size: str) -> set:
    """Capture currently visible available dates from the restaurant calendar."""
    month_n = f"{datetime.now().month:02d}"
    year = str(datetime.now().year)
    url = (
        f"https://www.exploretock.com/{slug}/search"
        f"?date={year}-{month_n}-01&size={size}&time=19%3A00"
    )

    await page.goto(url, wait_until="domcontentloaded", timeout=PAGE_LOAD_TIMEOUT)
    await page.wait_for_selector("div.ConsumerCalendar-month", timeout=PAGE_LOAD_TIMEOUT)
    await page.wait_for_selector(
        "button[data-testid='consumer-calendar-day']",
        timeout=PAGE_LOAD_TIMEOUT,
    )

    buttons = await page.query_selector_all(
        "button[data-testid='consumer-calendar-day'][aria-disabled='false']"
    )
    dates = set()
    for button in buttons:
        label = await button.get_attribute("aria-label")
        if label and len(label) == 10:
            dates.add(label)
    return dates


# ── Task orchestration ────────────────────────────────────────────────────────

async def _handoff(winner: DayWorker) -> None:
    """The coordinator owns checkout after the polling workers stop."""
    try:
        await winner.page.bring_to_front()
    except Exception as exc:
        log.warning("Could not focus checkout tab: %s", exc)
    msg = (f"{winner.task.url}  {winner.target.date}  {winner.matched_time}  "
           f"party of {winner.task.size}")
    try:
        await asyncio.to_thread(notify_user, msg, hold_minutes=BROWSER_HOLD_SEC // 60)
    except Exception:
        log.exception("Notification failed. Check the checkout tab.")
    if winner.prompt_login:
        await _prompt_and_login(winner.page, winner.task.url)
    log.info("Keeping checkout open for up to %ds. Check the timer on Tock.", BROWSER_HOLD_SEC)
    if not winner.page.is_closed():
        try:
            await winner.page.wait_for_event("close", timeout=BROWSER_HOLD_SEC * 1000)
        except PWTimeout:
            pass


async def snipe_task(
    task: Task,
    dry_run: bool = False,
    interval: float = 30.0,
    max_duration: float = 0,
    monitor: bool = False,
    monitor_duration: float = 15.0,
    release_at=None,
    cdp_url: str = None,
    timezone: str = None,
    cookies_file=None,
    interactive_login: bool = False,
    prompt_login: bool = False,
) -> Optional[dict]:
    """
    Open one browser per task and poll calendar groups concurrently.
    Returns a result dict on success, or None if no reservation was secured.
    """
    found_event = asyncio.Event()
    effective_release_at = release_at or (task.launch.release_at if task.launch else None)
    launch_newly_released_only = bool(task.launch and task.launch.newly_released_only)
    log.info(
        "[%s] Starting snipe — %d target(s) to watch",
        task.url, len(task.targets),
    )

    async with async_playwright() as p:
        browser, context, owns_browser, owns_context = await _open_browser_context(
            p,
            cdp_url=cdp_url,
        )
        opened_pages: list = []

        if cookies_file:
            await _load_cookies(context, cookies_file)
        if interactive_login:
            await _interactive_login(context, PAGE_LOAD_TIMEOUT)

        resolved_task = task
        monitor_deadline: Optional[float] = None
        if effective_release_at and launch_newly_released_only:
            scout = await context.new_page()
            opened_pages.append(scout)
            await _apply_stealth(scout)
            requested_dates = _requested_dates_from_task(task) or _default_launch_window_dates()
            try:
                before_dates = await _capture_available_dates(scout, task.url, task.size)
                await _wait_for_release(effective_release_at, timezone=timezone)
                monitor_deadline = asyncio.get_running_loop().time() + (monitor_duration * 60)
                eligible_dates = await _monitor_newly_released_dates(
                    scout,
                    task,
                    requested_dates=requested_dates,
                    interval=interval,
                    deadline=monitor_deadline,
                    baseline_dates=before_dates,
                )
            finally:
                await scout.close()

            if not eligible_dates:
                log.info("[%s] No newly released eligible dates found before monitoring window expired.", task.url)
                await _cleanup_browser_session(
                    browser,
                    context,
                    opened_pages,
                    owns_browser=owns_browser,
                    owns_context=owns_context,
                )
                return None
            resolved_task = task.filter_dates(eligible_dates)
        elif monitor:
            monitor_deadline = asyncio.get_running_loop().time() + (monitor_duration * 60)

        # Group exact-time requests by calendar month and seating
        workers: List[DayWorker] = []
        checkout_lock = asyncio.Lock()
        groups = {}
        for index, target in enumerate(resolved_task.expand_targets()):
            key = (target.date[:7], target.exact_time) if target.exact_time else index
            groups.setdefault(key, []).append(target)
        expanded_targets = [group[0] for group in groups.values()]
        log.info("Using %d calendar pages", len(groups))
        for i, group in enumerate(groups.values()):
            target = group[0]
            page = await context.new_page()
            opened_pages.append(page)
            workers.append(DayWorker(resolved_task, target, page, found_event, dry_run=dry_run, interval=interval, prompt_login=prompt_login))
            workers[-1].checkout_lock = checkout_lock
            workers[-1].calendar_targets = group
            if i < len(expanded_targets) - 1:
                await asyncio.sleep(LAUNCH_STAGGER_SEC)

        if effective_release_at and not launch_newly_released_only:
            target_time = _release_today(effective_release_at, timezone)
            log.info("Scheduled for %s. Preflight at T-90s.", target_time)
            if interactive_login and workers and target_time.timestamp() - datetime.now().timestamp() > 120:
                w = workers[0]
                try:
                    await w.page.goto(w.target.search_url(task.url, task.size),
                                      wait_until="domcontentloaded", timeout=PAGE_LOAD_TIMEOUT)
                    await w.page.wait_for_selector(
                        f"button[aria-label='{w.target.date}']:not(.is-out-of-month)",
                        timeout=PAGE_LOAD_TIMEOUT)
                    log.info("Calendar verified for %s. Keep Chrome and Terminal open.", w.target.date)
                except Exception as exc:
                    log.warning("Check the search page in Chrome before release: %s", exc)
            await _wait_until(target_time - timedelta(seconds=90))
            for w in workers:
                budget = target_time.timestamp() - datetime.now(target_time.tzinfo).timestamp() - 3
                if budget < 1:
                    break
                try:
                    await w.page.goto(w.target.search_url(resolved_task.url, resolved_task.size),
                                      wait_until="domcontentloaded",
                                      timeout=min(PAGE_LOAD_TIMEOUT, budget * 1000))
                    log.info("Preflight page: %s", await w.page.title())
                except Exception as exc:
                    log.warning("Preflight failed: %s", exc)
            await _wait_until(target_time)
            log.info("Release %s, start drift %.3fs", target_time,
                     datetime.now(target_time.tzinfo).timestamp() - target_time.timestamp())
            if monitor:
                monitor_deadline = asyncio.get_running_loop().time() + monitor_duration * 60

        # Run all workers concurrently
        worker_tasks = [asyncio.create_task(w.run()) for w in workers]
        timeout_seconds, timeout_message = _monitor_timeout_message(max_duration, monitor_deadline)
        await _wait_for_worker_outcome(
            task.url,
            found_event,
            worker_tasks,
            timeout_seconds=timeout_seconds,
            timeout_message=timeout_message,
        )

        winning_worker = next((w for w in workers if w.checkout_url is not None), None)
        try:
            if winning_worker and not dry_run:
                await _handoff(winning_worker)
        finally:
            await _cleanup_browser_session(
                browser, context, opened_pages,
                owns_browser=owns_browser, owns_context=owns_context,
            )

    if winning_worker is None:
        return None

    return {
        "restaurant":   task.url,
        "date":         winning_worker.target.date,
        "time":         winning_worker.matched_time or "",
        "checkout_url": winning_worker.checkout_url or "",
    }


async def snipe_all(
    tasks: List[Task],
    monitor: bool = False,
    monitor_duration: float = 15.0,
    **kwargs,
) -> List[dict]:
    """Run multiple restaurant tasks concurrently, returning a list of result dicts."""
    log.info(
        "Sniping %d restaurant(s) | %d total target-workers",
        len(tasks), sum(len(t.targets) for t in tasks),
    )
    raw = await asyncio.gather(
        *[
            snipe_task(
                t,
                monitor=monitor,
                monitor_duration=monitor_duration,
                **kwargs,
            )
            for t in tasks
        ],
        return_exceptions=True,
    )
    results = []
    for task, outcome in zip(tasks, raw):
        if isinstance(outcome, Exception):
            log.error("[%s] Task failed: %s", task.url, outcome)
            results.append({
                "status": "error",
                "restaurant": task.url,
                "error": str(outcome),
                "date": "",
                "time": "",
                "checkout_url": "",
            })
        elif outcome:
            log.info("[%s] %s", task.url, "Dry run matched" if outcome.get("checkout_url") == "(dry-run)" else "Checkout detected")
            results.append({"status": "success", **outcome})
        else:
            log.info("[%s] No reservation found in this run.", task.url)
            results.append({
                "status": "no_slots",
                "restaurant": task.url,
                "date": "",
                "time": "",
                "checkout_url": "",
            })
    return results
