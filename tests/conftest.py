"""Shared pytest fixtures.

Uses ``mongomock_motor`` to provide an in-memory Motor-compatible database so
the test suite never needs a real MongoDB instance, and sets safe test-only
environment values before ``Settings`` is ever instantiated.
"""
from __future__ import annotations

import os

import pytest
import pytest_asyncio

# Configure a minimal, valid environment *before* any app module (which reads
# Settings at import time in a couple of places) gets imported.
os.environ.setdefault("MONGO_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGO_DB_NAME", "fk_books_test")
os.environ.setdefault("API_KEYS", "test-key-123,test-key-456")
os.environ.setdefault("RATE_LIMIT_REQUESTS", "5")
os.environ.setdefault("RATE_LIMIT_WINDOW_SECONDS", "2")
os.environ.setdefault("LOG_DIR", "logs")
os.environ.setdefault("RAW_HTML_DIR", "data/raw_html_test")
os.environ.setdefault("REPORTS_DIR", "data/reports_test")

from app.config import get_settings  # noqa: E402


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    """Ensure each test sees a fresh Settings instance reflecting env changes."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest_asyncio.fixture
async def mongo_db():
    """An isolated, in-memory Motor-compatible database per test."""
    from mongomock_motor import AsyncMongoMockClient

    client = AsyncMongoMockClient()
    yield client["fk_books_test"]


LISTING_PAGE_HTML = """
<html><body>
<ol>
  <li><article class="product_pod">
    <h3><a href="../../catalogue/a-light-in-the-attic_1000/index.html" title="A Light in the Attic">A Light in the Attic</a></h3>
    <p class="star-rating Three"></p>
    <div class="price_color">£51.77</div>
    <p class="instock availability">In stock</p>
  </article></li>
  <li><article class="product_pod">
    <h3><a href="../../catalogue/tipping-the-velvet_999/index.html" title="Tipping the Velvet">Tipping the Velvet</a></h3>
    <p class="star-rating One"></p>
    <div class="price_color">£53.74</div>
    <p class="instock availability">In stock</p>
  </article></li>
</ol>
<ul class="pager">
  <li class="next"><a href="page-2.html">next</a></li>
</ul>
</body></html>
"""

LISTING_PAGE_HTML_LAST = LISTING_PAGE_HTML.replace(
    '<ul class="pager">\n  <li class="next"><a href="page-2.html">next</a></li>\n</ul>', ""
)

BOOK_PAGE_HTML = """
<html><body>
<ul class="breadcrumb">
  <li><a href="../../../index.html">Home</a></li>
  <li><a href="../category/books_1/index.html">Books</a></li>
  <li><a href="../category/books/poetry_23/index.html">Poetry</a></li>
  <li class="active">A Light in the Attic</li>
</ul>
<div id="product_gallery">
  <div class="item active"><img src="../../../../media/cache/fe/72/example.jpg" /></div>
</div>
<div class="product_main">
  <h1>A Light in the Attic</h1>
  <p class="price_color">£51.77</p>
  <p class="instock availability">
      In stock (22 available)
  </p>
  <p class="star-rating Three"></p>
</div>
<div id="product_description">
  <h2>Product Description</h2>
</div>
<p>It's hard to imagine a world without A Light in the Attic. This is the description.</p>
<table class="table table-striped">
  <tr><th>UPC</th><td>a897fe39b1053632</td></tr>
  <tr><th>Product Type</th><td>Books</td></tr>
  <tr><th>Price (excl. tax)</th><td>£51.77</td></tr>
  <tr><th>Price (incl. tax)</th><td>£51.77</td></tr>
  <tr><th>Tax</th><td>£0.00</td></tr>
  <tr><th>Availability</th><td>In stock (22 available)</td></tr>
  <tr><th>Number of reviews</th><td>0</td></tr>
</table>
</body></html>
"""

BOOK_PAGE_HTML_MALFORMED = """
<html><body>
<div class="product_main">
  <h1>Broken Book</h1>
</div>
<table class="table table-striped">
  <tr><th>Availability</th><td>Weird format</td></tr>
</table>
</body></html>
"""
