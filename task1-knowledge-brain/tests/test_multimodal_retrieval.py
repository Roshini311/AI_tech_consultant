import io
import pytest
import httpx
from PIL import Image

from app.config import get_settings
from app.database import get_connection, init_db
from ingestion.parser import parse_article_html
from multimodal.vision import process_article_images
from retrieval.chunker import build_article_chunks
from retrieval.vector_store import (
    compare_retrieval_strategies,
    delete_article_vectors,
    search_chunks,
    upsert_article_chunks,
)


def _make_png_bytes(width: int = 320, height: int = 180) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (width, height), color=(30, 90, 160))
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.asyncio
async def test_multimodal_vision_chunking_and_hybrid_retrieval(tmp_path, monkeypatch):
    db_file = tmp_path / "t1_phase3.db"
    img_dir = tmp_path / "images"
    monkeypatch.setenv("TASK1_DB_PATH", str(db_file))
    monkeypatch.setenv("TASK1_IMAGES_DIR", str(img_dir))
    monkeypatch.setenv("AI_MODE", "mock")
    get_settings.cache_clear()
    init_db(str(db_file))

    png_bytes = _make_png_bytes(400, 220)

    def img_handler(request: httpx.Request) -> httpx.Response:
        if "good-panel.png" in str(request.url):
            return httpx.Response(200, content=png_bytes)
        return httpx.Response(404, text="Missing")

    transport = httpx.MockTransport(img_handler)

    html = """
    <html><body>
      <h1>How to Connect Stripe Payment Gateway</h1>
      <article class="article-body">
        <h2>Prerequisites</h2>
        <p>Before enabling payments, ensure your SSL certificate is active and you have an active Stripe account.</p>
        <h2>Step-by-Step Setup</h2>
        <ol>
          <li>Open Finance &gt; Payment Gateways in the Admin Dashboard.</li>
          <li>Select Stripe and paste your Publishable Key and Secret Key.</li>
        </ol>
        <img src="https://cdn.example.com/good-panel.png" alt="Stripe API Key Input Panel" />
        <img src="https://cdn.example.com/broken-panel.png" alt="Broken Screenshot" />
        <h2>Supported Currencies</h2>
        <table>
          <thead><tr><th>Currency</th><th>Code</th><th>Minimum Charge</th></tr></thead>
          <tbody>
            <tr><td>US Dollar</td><td>USD</td><td>$0.50</td></tr>
            <tr><td>Euro</td><td>EUR</td><td>€0.50</td></tr>
            <tr><td>British Pound</td><td>GBP</td><td>£0.30</td></tr>
            <tr><td>Canadian Dollar</td><td>CAD</td><td>$0.50</td></tr>
            <tr><td>Australian Dollar</td><td>AUD</td><td>$0.50</td></tr>
          </tbody>
        </table>
      </article>
    </body></html>
    """
    article = parse_article_html("https://support.brilliantdirectories.com/support/solutions/articles/2001", html)

    # Insert article row so FK constraints pass
    conn = get_connection(str(db_file))
    conn.execute(
        """
        INSERT INTO articles (id, url, title, status, first_ingested_at, last_ingested_at, updated_at)
        VALUES (?, ?, ?, 'active', '2026-01-01', '2026-01-01', '2026-01-01')
        """,
        (article["article_id"], article["url"], article["title"]),
    )
    conn.commit()
    conn.close()

    img_records = await process_article_images(
        article,
        db_path=str(db_file),
        images_dir=img_dir,
        transport=transport,
    )
    assert len(img_records) == 2
    assert img_records[0]["local_path"] != ""
    assert "400x220px" in img_records[0]["vision_description"]
    assert img_records[1]["local_path"] == ""
    assert "404" in img_records[1]["uncertainty_note"]

    # Chunk with small max_chars to force table splitting and verify header preservation
    chunks = build_article_chunks(article, image_records=img_records, max_chars=120, overlap_chars=25)
    table_chunks = [c for c in chunks if "Currency | Code | Minimum Charge" in c["content"]]
    assert len(table_chunks) >= 2  # table split across chunks, header preserved in every piece!

    # Verify screenshot description & refs attached to Step-by-Step Setup chunk
    step_chunks = [c for c in chunks if c["section_heading"] == "Step-by-Step Setup"]
    assert any(c["image_ids"] for c in step_chunks)
    assert any("Stripe API Key Input Panel" in c["content"] for c in step_chunks)

    # Upsert chunks and search
    inserted = await upsert_article_chunks(article["article_id"], chunks, db_path=str(db_file))
    assert inserted == len(chunks)

    # Add a second article on DNS CNAME records for retrieval comparison
    html2 = """
    <html><body><h1>Custom Domain CNAME DNS Setup</h1>
      <p>Point your www CNAME record to sites.directorysecure.com in Cloudflare or GoDaddy.</p>
    </body></html>
    """
    article2 = parse_article_html("https://support.brilliantdirectories.com/support/solutions/articles/2002", html2)
    conn = get_connection(str(db_file))
    conn.execute(
        """
        INSERT INTO articles (id, url, title, status, first_ingested_at, last_ingested_at, updated_at)
        VALUES (?, ?, ?, 'active', '2026-01-01', '2026-01-01', '2026-01-01')
        """,
        (article2["article_id"], article2["url"], article2["title"]),
    )
    conn.commit()
    conn.close()
    chunks2 = build_article_chunks(article2)
    await upsert_article_chunks(article2["article_id"], chunks2, db_path=str(db_file))

    comparison = compare_retrieval_strategies(
        [
            {"query": "How do I connect Stripe publishable key?", "expected_keyword": "Publishable Key"},
            {"query": "Where should I point my custom domain CNAME?", "expected_keyword": "directorysecure"},
        ],
        top_k=3,
        db_path=str(db_file),
    )
    assert comparison["hybrid"]["hit_at_3"] == 1.0
    assert comparison["semantic"]["hit_at_3"] >= 0.5
    assert comparison["keyword"]["hit_at_3"] >= 0.5

    hybrid_results = search_chunks("Stripe publishable key", top_k=3, mode="hybrid", db_path=str(db_file))
    assert len(hybrid_results) > 0
    assert hybrid_results[0]["article_id"] == article["article_id"]

    # Delete vectors test
    deleted = delete_article_vectors(article2["article_id"], db_path=str(db_file))
    assert deleted == len(chunks2)
