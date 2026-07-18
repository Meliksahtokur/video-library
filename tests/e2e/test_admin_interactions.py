"""Browser-level contracts for the dynamic control panel."""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

pytestmark = [pytest.mark.postgres, pytest.mark.e2e]


@pytest.fixture(autouse=True)
def browser_health(page: Page):
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(f"pageerror: {error}"))
    page.on(
        "console",
        lambda message: errors.append(f"console: {message.text}")
        if message.type == "error"
        else None,
    )
    page.on(
        "response",
        lambda response: errors.append(f"HTTP {response.status}: {response.url}")
        if response.status >= 400
        else None,
    )
    yield
    assert errors == []


@pytest.fixture
def admin_page(page: Page, e2e_base_url: str) -> Page:
    page.set_viewport_size({"width": 760, "height": 720})
    page.goto(f"{e2e_base_url}/admin", wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="Control panel")).to_be_visible()
    return page


def test_job_table_stays_stable_while_it_is_being_inspected(admin_page: Page) -> None:
    details = admin_page.locator('[data-job-details="fetch_transcript"]')
    details.locator("summary").click()
    table = details.locator(".job-table-wrap")
    expect(table).to_be_visible()

    maximum = table.evaluate("element => element.scrollWidth - element.clientWidth")
    assert maximum > 20, "fixture must produce a horizontally scrollable table"
    table.evaluate("(element, value) => { element.scrollLeft = value; }", maximum)
    before = table.evaluate("element => element.scrollLeft")

    admin_page.wait_for_timeout(6500)  # More than two queue polling intervals.

    details = admin_page.locator('[data-job-details="fetch_transcript"]')
    table = details.locator(".job-table-wrap")
    assert details.get_attribute("open") is not None
    assert abs(table.evaluate("element => element.scrollLeft") - before) <= 2
    expect(admin_page.get_by_text("Live refresh paused while inspecting")).to_be_visible()


def test_pasted_youtube_url_is_enqueued_and_invalid_url_shows_an_error(
    admin_page: Page,
) -> None:
    refs = admin_page.get_by_label(
        "One YouTube video, public playlist, or channel URL/ID per line"
    )
    refs.fill("https://www.youtube.com/watch?si=shared&v=aaaaaaaaaaa")
    admin_page.get_by_role("button", name="Add and enqueue").click()
    expect(admin_page.get_by_role("status").filter(has_text="Ingested 1: 1 new")).to_be_visible()

    refs.fill("https://youtube.com/playlist?list=PLaVnBFBK4PI4&si=tracking")
    admin_page.get_by_role("button", name="Add and enqueue").click()
    expect(admin_page.get_by_role("status").filter(has_text="Queued 1 source sync")).to_be_visible()

    refs.fill("https://example.com/not-youtube")
    admin_page.get_by_role("button", name="Add and enqueue").click()
    expect(admin_page.get_by_role("alert")).to_contain_text(
        "Paste a YouTube video, public playlist, or public channel URL/ID/handle."
    )


def test_history_and_sources_are_searchable_and_rerunnable(
    page: Page, e2e_base_url: str
) -> None:
    page.goto(f"{e2e_base_url}/admin", wait_until="domcontentloaded")
    refs = page.get_by_label(
        "One YouTube video, public playlist, or channel URL/ID per line"
    )
    raw_video = "https://youtu.be/zzzzzzzzzzz?feature=shared"
    refs.fill(raw_video)
    page.get_by_role("button", name="Add and enqueue").click()
    expect(page.get_by_role("status").filter(has_text="Ingested 1: 1 new")).to_be_visible()

    refs.fill("https://www.youtube.com/@e2e_source/videos")
    page.get_by_role("button", name="Add and enqueue").click()
    expect(page.get_by_role("status").filter(has_text="Queued 1 source sync")).to_be_visible()

    page.get_by_role("link", name="Add history").click()
    expect(page.get_by_role("heading", name="Add history")).to_be_visible()
    page.get_by_label("Search URL, title, video/source ID, or status").fill("zzzzzzzzzzz")
    page.get_by_role("button", name="Search").click()
    expect(page.get_by_role("heading", name=raw_video, exact=True)).to_be_visible()
    page.get_by_text("Resolved targets (1)", exact=True).click()
    page.get_by_role("button", name="Run again").click()
    expect(page.get_by_role("status")).to_contain_text("Video rerun: already active")

    page.get_by_role("link", name="Sources").click()
    expect(page.get_by_role("heading", name="Sources")).to_be_visible()
    page.get_by_label("Search title or YouTube source reference").fill("e2e_source")
    page.get_by_role("button", name="Search").click()
    expect(page.get_by_text("https://www.youtube.com/@e2e_source/videos", exact=True)).to_be_visible()
    page.get_by_role("button", name="Sync now").click()
    expect(page.get_by_role("status")).to_contain_text("Sync request: already active")


def test_queue_polling_resumes_as_soon_as_inspection_closes(admin_page: Page) -> None:
    details = admin_page.locator('[data-job-details="fetch_transcript"]')
    details.locator("summary").click()
    admin_page.wait_for_timeout(3300)

    with admin_page.expect_request(lambda request: request.url.endswith("/admin/queue")):
        details.locator("summary").click()


def test_manual_refresh_preserves_the_open_table_and_horizontal_scroll(
    admin_page: Page,
) -> None:
    details = admin_page.locator('[data-job-details="fetch_transcript"]')
    details.locator("summary").click()
    table = details.locator(".job-table-wrap")
    maximum = table.evaluate("element => element.scrollWidth - element.clientWidth")
    table.evaluate("(element, value) => { element.scrollLeft = value; }", maximum)

    with admin_page.expect_response(lambda response: response.url.endswith("/admin/queue")):
        admin_page.get_by_role("button", name="Refresh now").click()

    details = admin_page.locator('[data-job-details="fetch_transcript"]')
    assert details.get_attribute("open") is not None
    assert abs(details.locator(".job-table-wrap").evaluate(
        "element => element.scrollLeft"
    ) - maximum) <= 2


def test_table_expands_by_button_and_double_click_and_escape_restores(
    admin_page: Page,
) -> None:
    details = admin_page.locator('[data-job-details="fetch_transcript"]')
    details.locator("summary").click()
    expand = admin_page.get_by_role("button", name="Expand Fetch Transcript jobs")
    expand.click()

    expect(details).to_contain_class("is-expanded")
    bounds = details.bounding_box()
    assert bounds is not None
    assert bounds["width"] >= 744 and bounds["height"] >= 704
    expect(admin_page.get_by_role("button", name="Restore Fetch Transcript jobs")).to_be_visible()

    admin_page.keyboard.press("Escape")
    expect(details).not_to_contain_class("is-expanded")

    details.locator(".job-table-wrap").dblclick()
    expect(details).to_contain_class("is-expanded")


def test_chart_and_log_surfaces_support_large_reading_mode(admin_page: Page) -> None:
    throughput = admin_page.locator('[data-expandable="throughput-chart"]')
    before = throughput.bounding_box()
    assert before is not None

    admin_page.get_by_role("button", name="Expand Throughput chart").click()
    expect(throughput).to_contain_class("is-expanded")
    after = throughput.bounding_box()
    assert after is not None and after["height"] > before["height"] * 2
    admin_page.keyboard.press("Escape")

    logs = admin_page.locator('[data-expandable="worker-logs"]')
    logs.dblclick(position={"x": 20, "y": 20})
    expect(logs).to_contain_class("is-expanded")
    expect(admin_page.get_by_role("button", name="Restore Worker logs")).to_be_visible()


def test_expand_controls_remain_usable_on_mobile(page: Page, e2e_base_url: str) -> None:
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(f"{e2e_base_url}/admin", wait_until="domcontentloaded")
    details = page.locator('[data-job-details="fetch_transcript"]')
    details.locator("summary").click()
    page.get_by_role("button", name="Expand Fetch Transcript jobs").click()

    bounds = details.bounding_box()
    assert bounds is not None
    assert bounds["width"] <= 390 and bounds["height"] <= 844
    assert bounds["width"] >= 374 and bounds["height"] >= 828
