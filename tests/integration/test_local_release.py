"""Local browser replay. No network traffic or real reservations."""
import asyncio
import pytest
from playwright.async_api import async_playwright
from models import Task, Selector
from sniper import DayWorker


@pytest.mark.integration
@pytest.mark.parametrize("size, expected", [("3", True), ("2", False)])
async def test_release(size, expected):
    task = Task(url="taneda", size="3", selectors=[Selector(
        dates=["2027-01-31", "2027-01-30", "2027-01-06"], exact_times=["5:30 PM"])])
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        page = await browser.new_page()
        html = """
        <button data-testid="consumer-calendar-day" aria-disabled="true" aria-label="2027-01-31">31</button>
        <button data-testid="consumer-calendar-day" aria-disabled="false" aria-label="2027-01-06">6</button>
        <button class="is-out-of-month" data-testid="consumer-calendar-day" aria-disabled="false"
          aria-label="2027-01-30">30</button>
        <button data-testid="consumer-calendar-day" aria-disabled="false" aria-label="2027-01-30"
          onclick="this.classList.add('is-selected'); document.querySelector('section').hidden=false;
          history.replaceState(null,'','?size=SIZE&date=2027-01-30')">30</button>
        <section hidden data-testid="search-result"><span data-testid="search-result-time">05:30 PM</span>
        <button data-testid="booking-card-button" onclick="document.querySelector('aside').hidden=false">Book</button>
        </section><aside hidden data-testid="holding-time">09:59</aside>""".replace("SIZE", size)
        await page.route("**/*", lambda route: route.fulfill(content_type="text/html", body=html))
        worker = DayWorker(task, task.targets[0], page, asyncio.Event())
        worker.calendar_targets = task.targets
        assert await worker._poll() is expected
        assert worker.target.date == "2027-01-30"
        assert await page.locator("aside").is_visible() is expected
        await browser.close()
