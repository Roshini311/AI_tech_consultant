import json
import pytest
import httpx

from app.config import get_settings
from app.database import get_connection, init_db
from ingestion.sitemap import parse_sitemap_xml, deduplicate_entries, SitemapEntry
from ingestion.parser import parse_article_html
from ingestion.crawler import run_ingestion_job


SAMPLE_SITEMAP_INDEX = """<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>https://support.brilliantdirectories.com/support/sitemap-articles.xml</loc></sitemap>
</sitemapindex>
"""

SAMPLE_ARTICLE_HTML_1 = """
<html>
<head><title>Configure Member Search Filters - Support</title></head>
<body>
  <header class="portal-header"><nav>Home | Login | Pricing</nav></header>
  <div class="breadcrumb"><a href="/">Home</a><a href="/search">Search Settings</a></div>
  <main>
    <h1>How to Configure Member Search Filters</h1>
    <article class="article-body">
      <p>Use search filters to help visitors narrow down member listings by category and location.</p>
      <h2>Step-by-Step Setup</h2>
      <ol>
        <li>Navigate to Toolbox &gt; Sidebar Manager in the Admin Dashboard.</li>
        <li>Drag the Member Search widget into your active sidebar.</li>
      </ol>
      <p>Below is the Search Widget Configuration panel:</p>
      <img src="/images/search-widget-panel.png" alt="Search Widget Configuration Panel" />
      <h2>Supported Filter Modes</h2>
      <table>
        <thead><tr><th>Filter Mode</th><th>Plan Required</th><th>Notes</th></tr></thead>
        <tbody>
          <tr><td>Keyword + Category</td><td>All Plans</td><td>Default search mode</td></tr>
          <tr><td>Radius Geo-Search</td><td>VIP Add-on</td><td>Requires Google Maps API key</td></tr>
        </tbody>
      </table>
    </article>
  </main>
  <footer>Copyright Brilliant Directories | Cookie Policy</footer>
</body>
</html>
"""


def test_sitemap_parsing_and_deduplication():
    children, entries = parse_sitemap_xml(SAMPLE_SITEMAP_INDEX)
    assert children == ["https://support.brilliantdirectories.com/support/sitemap-articles.xml"]
    assert entries == []

    urlset_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://example.com/a1#top</loc><lastmod>2026-01-01</lastmod></url>
      <url><loc>https://example.com/a1</loc><lastmod>2026-02-01</lastmod></url>
      <url><loc>ftp://invalid.com/bad</loc></url>
      <url><loc>https://example.com/img.png</loc></url>
    </urlset>
    """
    _, parsed = parse_sitemap_xml(urlset_xml)
    deduped = deduplicate_entries(parsed)
    assert len(deduped) == 1
    assert deduped[0].url == "https://example.com/a1"
    assert deduped[0].lastmod == "2026-02-01"


def test_html_article_parser_extracts_structure_and_images():
    url = "https://support.brilliantdirectories.com/support/solutions/articles/1001"
    parsed = parse_article_html(url, SAMPLE_ARTICLE_HTML_1, last_modified="2026-02-01")

    assert parsed["title"] == "How to Configure Member Search Filters"
    assert parsed["section_category"] == "Search Settings"
    assert "Login | Pricing" not in parsed["plain_text"]
    assert "Cookie Policy" not in parsed["plain_text"]
    assert "Filter Mode | Plan Required | Notes" in parsed["plain_text"]
    assert "Radius Geo-Search | VIP Add-on | Requires Google Maps API key" in parsed["plain_text"]
    assert len(parsed["images"]) == 1
    img = parsed["images"][0]
    assert img["image_url"] == "https://support.brilliantdirectories.com/images/search-widget-panel.png"
    assert img["section_heading"] == "Step-by-Step Setup"
    assert "Search Widget Configuration" in img["nearby_text"]


@pytest.mark.asyncio
async def test_crawler_retries_incremental_versioning_removal_and_resume(tmp_path, monkeypatch):
    db_file = tmp_path / "t1_crawl.db"
    raw_dir = tmp_path / "raw"
    monkeypatch.setenv("TASK1_DB_PATH", str(db_file))
    monkeypatch.setenv("TASK1_RAW_DATA_DIR", str(raw_dir))
    monkeypatch.setenv("CRAWL_RATE_LIMIT_RPS", "50")
    monkeypatch.setenv("CRAWL_MAX_RETRIES", "2")
    get_settings.cache_clear()
    init_db(str(db_file))

    state = {
        "sitemap_version": 1,
        "a1_attempts": 0,
        "a1_body": "Initial billing configuration instructions.",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/robots.txt"):
            return httpx.Response(200, text="User-agent: *\nAllow: /")
        if url.endswith("/sitemap.xml"):
            if state["sitemap_version"] == 1:
                xml = """<urlset>
                  <url><loc>https://support.brilliantdirectories.com/support/a1</loc><lastmod>2026-01-01</lastmod></url>
                  <url><loc>https://support.brilliantdirectories.com/support/a2</loc><lastmod>2026-01-01</lastmod></url>
                  <url><loc>https://support.brilliantdirectories.com/support/a4-remove</loc><lastmod>2026-01-01</lastmod></url>
                  <url><loc>https://support.brilliantdirectories.com/support/a3-bad</loc><lastmod>2026-01-01</lastmod></url>
                </urlset>"""
            else:
                # a1 updated, a2 unchanged, a4-remove removed
                xml = """<urlset>
                  <url><loc>https://support.brilliantdirectories.com/support/a1</loc><lastmod>2026-02-01</lastmod></url>
                  <url><loc>https://support.brilliantdirectories.com/support/a2</loc><lastmod>2026-01-01</lastmod></url>
                </urlset>"""
            return httpx.Response(200, text=xml)

        if url.endswith("/support/a1"):
            state["a1_attempts"] += 1
            if state["a1_attempts"] == 1:
                return httpx.Response(503, text="Temporary error")
            return httpx.Response(200, text=f"<html><body><h1>Billing Setup</h1><p>{state['a1_body']}</p></body></html>")

        if url.endswith("/support/a2"):
            return httpx.Response(200, text="<html><body><h1>Domain Setup</h1><p>Point CNAME record.</p></body></html>")

        if url.endswith("/support/a4-remove"):
            return httpx.Response(200, text="<html><body><h1>Legacy Tool</h1><p>Deprecated tool page.</p></body></html>")

        if url.endswith("/support/a3-bad"):
            return httpx.Response(404, text="Not Found")

        return httpx.Response(404, text="Unknown")

    transport = httpx.MockTransport(handler)

    # Run 1: 3 new, 1 failed (a3-bad), a1 succeeded after 503 retry
    run1 = await run_ingestion_job(db_path=str(db_file), raw_data_dir=raw_dir, transport=transport)
    assert run1["new_count"] == 3
    assert run1["failed_count"] == 1
    assert run1["status"] == "partial"
    assert state["a1_attempts"] == 2

    # Run 2: update a1, leave a2 unchanged, remove a4-remove
    state["sitemap_version"] = 2
    state["a1_body"] = "Updated billing configuration with Stripe webhooks."
    run2 = await run_ingestion_job(db_path=str(db_file), raw_data_dir=raw_dir, transport=transport)
    assert run2["updated_count"] == 1
    assert run2["unchanged_count"] == 1
    assert run2["removed_count"] == 1
    assert run2["status"] == "completed"

    conn = get_connection(str(db_file))
    try:
        versions = conn.execute("SELECT * FROM article_versions").fetchall()
        assert len(versions) == 1
        assert versions[0]["version"] == 1

        a4 = conn.execute(
            "SELECT status FROM articles WHERE url = ?",
            ("https://support.brilliantdirectories.com/support/a4-remove",),
        ).fetchone()
        assert a4["status"] == "removed"

        # Verify normalized JSON file exists on disk
        json_files = list(raw_dir.glob("*.json"))
        assert len(json_files) == 3
        loaded = json.loads(json_files[0].read_text(encoding="utf-8"))
        assert "content_hash" in loaded

        # Test resume_run_id on a synthetic interrupted run
        conn.execute(
            "INSERT INTO ingestion_runs (id, trigger_type, status, total_urls, started_at) VALUES ('run_interrupted', 'manual', 'running', 1, '2026-01-01')"
        )
        conn.execute(
            """
            INSERT INTO ingestion_manifest_items (url, last_run_id, sitemap_lastmod, status, retry_count, last_error, updated_at)
            VALUES ('https://support.brilliantdirectories.com/support/a2', 'run_interrupted', '2026-01-01', 'pending', 0, '', '2026-01-01')
            ON CONFLICT(url) DO UPDATE SET last_run_id = 'run_interrupted', status = 'pending'
            """
        )
        conn.commit()
    finally:
        conn.close()

    resumed = await run_ingestion_job(
        resume_run_id="run_interrupted",
        db_path=str(db_file),
        raw_data_dir=raw_dir,
        transport=transport,
    )
    assert resumed["status"] == "completed"
    assert resumed["unchanged_count"] == 1
