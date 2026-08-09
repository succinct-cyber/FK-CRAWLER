"""HTML parsing for https://books.toscrape.com.

Kept deliberately isolated from networking/persistence so it can be unit
tested against static HTML fixtures with zero I/O, and so that a change to
the site's markup only requires touching this one file.

Every parsing function is defensive: a missing/unexpected element degrades
gracefully (sensible default + warning log) instead of raising, so that one
malformed page never aborts an entire crawl run.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from app.logging_config import get_logger
from app.models.book import RawBookPage

logger = get_logger(__name__)

_RATING_WORDS = {"One": 1, "Two": 2, "Three": 3, "Four": 4, "Five": 5}
_AVAILABILITY_COUNT_RE = re.compile(r"(\d+)\s+available", re.IGNORECASE)
_PRICE_RE = re.compile(r"[\d.,]+")


@dataclass(frozen=True, slots=True)
class ListingPage:
    """Result of parsing one catalogue listing page."""

    book_urls: list[str]
    next_page_url: str | None


def _parse_price(raw: str) -> float:
    """Extract a float from a price string, tolerating stray currency symbols
    or encoding artefacts (e.g. 'Â£51.77') seen in the wild.
    """
    match = _PRICE_RE.search(raw or "")
    if not match:
        logger.warning("Could not parse price from %r; defaulting to 0.0", raw)
        return 0.0
    try:
        return float(match.group().replace(",", ""))
    except ValueError:
        logger.warning("Could not parse price from %r; defaulting to 0.0", raw)
        return 0.0


def _parse_rating(tag: Tag | None) -> int:
    if tag is None:
        return 0
    classes = tag.get("class") or []
    for cls in classes:
        if cls in _RATING_WORDS:
            return _RATING_WORDS[cls]
    logger.warning("Unrecognised rating classes %r; defaulting to 0", classes)
    return 0


def parse_listing_page(html: str, page_url: str) -> ListingPage:
    """Parse a catalogue page: list of book detail URLs + the "next" link, if any."""
    soup = BeautifulSoup(html, "html.parser")

    book_urls: list[str] = []
    for article in soup.select("article.product_pod"):
        link = article.select_one("h3 a")
        if link is None or not link.get("href"):
            logger.warning("product_pod without a usable link on %s; skipping entry", page_url)
            continue
        book_urls.append(urljoin(page_url, link["href"]))

    next_tag = soup.select_one("li.next a")
    next_url = urljoin(page_url, next_tag["href"]) if next_tag and next_tag.get("href") else None

    return ListingPage(book_urls=book_urls, next_page_url=next_url)


def _table_lookup(soup: BeautifulSoup) -> dict[str, str]:
    """Turn the product info table into a {header: value} dict."""
    table: dict[str, str] = {}
    for row in soup.select("table.table.table-striped tr"):
        header = row.find("th")
        value = row.find("td")
        if header is not None and value is not None:
            table[header.get_text(strip=True)] = value.get_text(strip=True)
    return table


def parse_book_page(html: str, page_url: str) -> RawBookPage:
    """Parse an individual book detail page into a validated ``RawBookPage``.

    Raises ``ValueError`` (via Pydantic validation) only for truly unusable
    pages (e.g. no title at all); every other quirk is handled with a
    sensible fallback so a partially-broken page still yields useful data.
    """
    soup = BeautifulSoup(html, "html.parser")

    main = soup.select_one("div.product_main")
    title_tag = (main.select_one("h1") if main else None) or soup.select_one("h1")
    title = title_tag.get_text(strip=True) if title_tag else ""
    if not title:
        logger.error("No title found on %s", page_url)

    category_tag = soup.select_one("ul.breadcrumb li:nth-of-type(3) a")
    category = category_tag.get_text(strip=True) if category_tag else "Unknown"

    description_tag = soup.select_one("#product_description ~ p")
    description = description_tag.get_text(strip=True) if description_tag else ""

    rating_tag = main.select_one("p.star-rating") if main else soup.select_one("p.star-rating")
    rating = _parse_rating(rating_tag)

    image_tag = soup.select_one("#product_gallery img") or soup.select_one("div.item.active img")
    image_url = urljoin(page_url, image_tag["src"]) if image_tag and image_tag.get("src") else ""

    table = _table_lookup(soup)
    price_excl = _parse_price(table.get("Price (excl. tax)", ""))
    price_incl = _parse_price(table.get("Price (incl. tax)", table.get("Price (excl. tax)", "")))
    tax = _parse_price(table.get("Tax", "0"))
    availability_raw = table.get("Availability", "")
    availability_match = _AVAILABILITY_COUNT_RE.search(availability_raw)
    available_count = int(availability_match.group(1)) if availability_match else 0
    in_stock = "in stock" in availability_raw.lower() if availability_raw else False

    try:
        num_reviews = int(table.get("Number of reviews", "0"))
    except ValueError:
        logger.warning("Non-numeric review count on %s: %r", page_url, table.get("Number of reviews"))
        num_reviews = 0

    return RawBookPage(
        title=title or "Untitled",
        description=description,
        category=category,
        price_excl_tax=price_excl,
        price_incl_tax=price_incl,
        tax=tax,
        availability_raw=availability_raw,
        available_count=available_count,
        in_stock=in_stock,
        num_reviews=num_reviews,
        rating=rating,
        image_url=image_url,
        source_url=page_url,
        upc=table.get("UPC"),
    )
