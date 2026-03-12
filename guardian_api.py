"""
Guardian Content API (CAPI) client.

Developer tier limits: 1 req/sec, 500 req/day.
All public methods respect the rate limit and use Streamlit's cache where possible.
"""

import time
import re
from datetime import date, timedelta, datetime

import requests
import streamlit as st

BASE_URL = "https://content.guardianapis.com"
_LAST_CALL_TIME: float = 0.0


def _rate_limit() -> None:
    """Enforce 1 request per second and track daily request count."""
    global _LAST_CALL_TIME
    elapsed = time.monotonic() - _LAST_CALL_TIME
    if elapsed < 1.05:
        time.sleep(1.05 - elapsed)
    _LAST_CALL_TIME = time.monotonic()

    # Track count in session state
    if "api_request_count" not in st.session_state:
        st.session_state["api_request_count"] = 0
    st.session_state["api_request_count"] += 1


def _get(endpoint: str, api_key: str, params: dict) -> dict:
    """Make a GET request to CAPI and return the parsed response data."""
    _rate_limit()
    params = {k: v for k, v in params.items() if v not in (None, "", [])}
    params["api-key"] = api_key
    params["format"] = "json"

    url = f"{BASE_URL}/{endpoint.lstrip('/')}"
    resp = requests.get(url, params=params, timeout=15)
    resp.raise_for_status()
    body = resp.json()
    if body.get("response", {}).get("status") != "ok":
        raise RuntimeError(f"CAPI error: {body}")
    return body["response"]


# ---------------------------------------------------------------------------
# Cached wrappers — use st.cache_data so identical calls within 5 min are free
# ---------------------------------------------------------------------------

@st.cache_data(ttl=300, show_spinner=False)
def get_sections(api_key: str) -> list[dict]:
    data = _get("sections", api_key, {})
    return data.get("results", [])


@st.cache_data(ttl=300, show_spinner=False)
def search(
    api_key: str,
    q: str = "",
    section: str = "",
    tag: str = "",
    from_date: str = "",
    to_date: str = "",
    order_by: str = "newest",
    page: int = 1,
    page_size: int = 10,
    show_fields: str = "headline,byline,wordcount,thumbnail,trailText,standfirst,starRating,lastModified",
    show_tags: str = "contributor,keyword,series,tone",
    lang: str = "",
    production_office: str = "",
    star_rating: str = "",
) -> dict:
    params = dict(
        q=q,
        section=section,
        tag=tag,
        **{"from-date": from_date, "to-date": to_date},
        **{"order-by": order_by},
        page=page,
        **{"page-size": page_size},
        **{"show-fields": show_fields},
        **{"show-tags": show_tags},
        lang=lang,
        **{"production-office": production_office},
        **{"star-rating": star_rating},
    )
    return _get("search", api_key, params)


@st.cache_data(ttl=300, show_spinner=False)
def get_tags(
    api_key: str,
    q: str = "",
    tag_type: str = "",
    section: str = "",
    page: int = 1,
    page_size: int = 50,
) -> dict:
    params = dict(
        q=q,
        type=tag_type,
        section=section,
        page=page,
        **{"page-size": page_size},
    )
    return _get("tags", api_key, params)


@st.cache_data(ttl=300, show_spinner=False)
def get_item(
    api_key: str,
    item_id: str,
    show_fields: str = "body,headline,byline,trailText,wordcount,thumbnail,standfirst,lastModified,commentable,starRating,shortUrl",
    show_tags: str = "all",
    show_related: bool = True,
    show_editors_picks: bool = False,
    show_story_package: bool = True,
) -> dict:
    params = {
        "show-fields": show_fields,
        "show-tags": show_tags,
        "show-related": str(show_related).lower(),
        "show-editors-picks": str(show_editors_picks).lower(),
        "show-story-package": str(show_story_package).lower(),
    }
    return _get(item_id, api_key, params)


@st.cache_data(ttl=300, show_spinner=False)
def get_most_viewed(api_key: str, section: str = "") -> list[dict]:
    """Return most-viewed articles site-wide or for a given section."""
    item_id = section if section else "/"
    data = _get(item_id, api_key, {
        "show-most-viewed": "true",
        "show-fields": "headline,thumbnail,byline,wordcount",
    })
    return data.get("mostViewed", {}).get("results", [])


# ---------------------------------------------------------------------------
# Trend helpers — NOT cached (caller controls cache via session state)
# ---------------------------------------------------------------------------

def count_by_period(
    api_key: str,
    q: str,
    section: str,
    tag: str,
    from_date: date,
    to_date: date,
    period: str,  # "daily" | "weekly" | "monthly"
    progress_callback=None,
) -> list[dict]:
    """
    Return a list of {date, count} dicts by making one API call per time bucket.
    Uses page-size=1; only the 'total' field is read — very API-efficient.
    """
    buckets = _build_buckets(from_date, to_date, period)
    results = []
    for i, (start, end) in enumerate(buckets):
        if progress_callback:
            progress_callback(i / len(buckets))
        params = {
            "page-size": "1",
            "from-date": start.isoformat(),
            "to-date": end.isoformat(),
        }
        if q:
            params["q"] = q
        if section:
            params["section"] = section
        if tag:
            params["tag"] = tag
        data = _get("search", api_key, params)
        results.append({"date": start, "count": data.get("total", 0)})
    if progress_callback:
        progress_callback(1.0)
    return results


def _build_buckets(from_date: date, to_date: date, period: str) -> list[tuple[date, date]]:
    buckets = []
    cursor = from_date
    while cursor <= to_date:
        if period == "daily":
            end = cursor
            next_cursor = cursor + timedelta(days=1)
        elif period == "weekly":
            end = min(cursor + timedelta(days=6), to_date)
            next_cursor = cursor + timedelta(days=7)
        else:  # monthly
            # last day of cursor's month
            if cursor.month == 12:
                end = date(cursor.year + 1, 1, 1) - timedelta(days=1)
            else:
                end = date(cursor.year, cursor.month + 1, 1) - timedelta(days=1)
            end = min(end, to_date)
            next_cursor = end + timedelta(days=1)
        buckets.append((cursor, end))
        cursor = next_cursor
    return buckets


def estimate_trend_calls(from_date: date, to_date: date, period: str, n_terms: int) -> int:
    return len(_build_buckets(from_date, to_date, period)) * n_terms


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------

def url_to_id(url: str) -> str:
    """Convert a theguardian.com URL to a CAPI item ID."""
    url = url.strip()
    url = re.sub(r"^https?://(www\.)?theguardian\.com/", "", url)
    url = re.sub(r"^https?://content\.guardianapis\.com/", "", url)
    return url.split("?")[0].rstrip("/")


def flatten_article(item: dict) -> dict:
    """Flatten a CAPI result/content dict for display in a DataFrame."""
    fields = item.get("fields", {})
    tags = item.get("tags", [])
    byline_tag = next((t for t in tags if t.get("type") == "contributor"), None)
    return {
        "id": item.get("id", ""),
        "title": fields.get("headline") or item.get("webTitle", ""),
        "section": item.get("sectionName", ""),
        "pillar": item.get("pillarName", ""),
        "date": item.get("webPublicationDate", "")[:10],
        "byline": fields.get("byline", ""),
        "wordcount": int(fields.get("wordcount") or 0),
        "url": item.get("webUrl", ""),
        "api_url": item.get("apiUrl", ""),
        "star_rating": fields.get("starRating", ""),
        "thumbnail": fields.get("thumbnail", ""),
        "trail": fields.get("trailText", ""),
    }
