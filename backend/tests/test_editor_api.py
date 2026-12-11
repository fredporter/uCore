"""Unit tests for the editor API scrape helpers (phase 5 / card 67f9a)."""
from app.api.editor_api import SCRAPE_HTML_LIMIT, _extract_article

NEWS_HTML = """<!doctype html><html><head>
<title>Story · Example News</title>
<meta property="og:description" content="A short summary.">
</head><body>
<nav>Home | Sections | Subscribe</nav>
<article>
  <h1>Main point</h1>
  <p>Some <strong>bold</strong> text with a
     <a href="https://example.com/more">link</a>.</p>
  <table><tr><th>Key</th><th>Value</th></tr><tr><td>alpha</td><td>1</td></tr></table>
</article>
<footer>Copyright Example</footer>
</body></html>"""

DOCS_HTML = """<html><head><title>Widget Guide</title></head><body>
<main><h2>Install</h2><p>Run the installer, then open the app.</p></main>
</body></html>"""


def test_extract_article_prefers_og_title_and_description():
    title, description, _ = _extract_article(NEWS_HTML, "https://example.com/story")
    assert title == "Story · Example News"
    assert description == "A short summary."


def test_extract_article_strips_chrome_and_tags_to_text():
    _, _, text = _extract_article(NEWS_HTML, "https://example.com/story")
    assert "Main point" in text
    assert "bold" in text
    assert "Home | Sections" not in text
    assert "Copyright Example" not in text
    assert "<strong>" not in text


def test_extract_article_falls_back_to_title_and_body():
    title, description, text = _extract_article(DOCS_HTML, "https://example.com/docs")
    assert title == "Widget Guide"
    assert description == ""
    assert "Run the installer" in text


def test_extract_article_unknown_page_uses_url_as_title():
    title, description, text = _extract_article("<html></html>", "https://example.com/x")
    assert title == "https://example.com/x"
    assert text == ""


def test_scrape_html_limit_is_a_sane_bound():
    # The old 4,000-char truncation cut most pages before the article body;
    # the bound must stay generous while remaining finite.
    assert 50_000 <= SCRAPE_HTML_LIMIT <= 1_000_000
