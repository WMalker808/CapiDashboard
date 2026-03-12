"""
Article Viewer — read a full Guardian article by URL or CAPI item ID,
with metadata panel, tags, and related articles.
"""

import re
import html

import streamlit as st

import guardian_api as api

st.set_page_config(page_title="Article Viewer — Guardian CAPI", page_icon="📰", layout="wide")

# ── Sidebar ──────────────────────────────────────────────────────────────────
with st.sidebar:
    st.title("📰 Article Viewer")
    st.divider()

    req_count = st.session_state.get("api_request_count", 0)
    st.metric("API Requests (session)", req_count)

    api_key = st.session_state.get("api_key", "")
    if not api_key:
        st.warning("No API key — go to Home to set it.")

    st.divider()
    article_input = st.text_area(
        "Guardian URL or article ID",
        placeholder="https://www.theguardian.com/technology/2025/jan/01/example\nor\ntechnology/2025/jan/01/example",
        height=100,
        key="article_input",
    )

    load = st.button("Load Article", type="primary", use_container_width=True,
                      disabled=not article_input.strip() or not api_key)

    st.divider()
    st.markdown("**Options**")
    show_body = st.checkbox("Show article body", value=True)
    show_related = st.checkbox("Show related articles", value=True)
    show_story_pkg = st.checkbox("Show story package", value=True)

# ── Helpers ──────────────────────────────────────────────────────────────────

ALLOWED_TAGS = {"p", "b", "strong", "em", "i", "a", "ul", "ol", "li", "h2", "h3", "blockquote", "br"}

def sanitise_html(raw: str) -> str:
    """Strip HTML down to a safe subset for st.markdown unsafe_allow_html."""
    # Remove script/style blocks entirely
    raw = re.sub(r"<(script|style)[^>]*>.*?</(script|style)>", "", raw, flags=re.DOTALL | re.IGNORECASE)
    # Strip disallowed tags but keep content
    def _replace_tag(m):
        tag = m.group(1).split()[0].lower().lstrip("/")
        if tag in ALLOWED_TAGS:
            return m.group(0)
        return ""
    raw = re.sub(r"<[^>]+>", _replace_tag, raw)
    return raw


def plain_text(raw: str) -> str:
    """Strip all HTML tags for plain text fallback."""
    return re.sub(r"<[^>]+>", "", raw or "").strip()


def stars(n: str) -> str:
    try:
        return "★" * int(n) + "☆" * (5 - int(n))
    except Exception:
        return ""

# ── Main ─────────────────────────────────────────────────────────────────────
st.title("📰 Article Viewer")

if not api_key:
    st.info("Set your API key on the Home page.")
    st.stop()

if load or "article_data" in st.session_state:
    if load:
        item_id = api.url_to_id(article_input)
        if not item_id:
            st.error("Could not parse that URL or ID.")
            st.stop()

        with st.spinner(f"Loading `{item_id}`…"):
            try:
                data = api.get_item(
                    api_key=api_key,
                    item_id=item_id,
                    show_related=show_related,
                    show_story_package=show_story_pkg,
                )
                st.session_state["article_data"] = data
                st.session_state["article_options"] = {
                    "show_body": show_body,
                    "show_related": show_related,
                }
            except Exception as e:
                st.error(f"Failed to load article: {e}")
                st.stop()

    data = st.session_state.get("article_data", {})
    opts = st.session_state.get("article_options", {})
    if not data:
        st.warning("No article data. Please load an article.")
        st.stop()

    content = data.get("content", {})
    fields = content.get("fields", {})
    tags = content.get("tags", [])

    # Classify tags
    contributor_tags = [t for t in tags if t.get("type") == "contributor"]
    keyword_tags = [t for t in tags if t.get("type") == "keyword"]
    series_tags = [t for t in tags if t.get("type") == "series"]
    tone_tags = [t for t in tags if t.get("type") == "tone"]

    # ── Article header ──────────────────────────────────────────────────────────
    headline = plain_text(fields.get("headline") or content.get("webTitle", ""))
    st.markdown(f"## {headline}")

    standfirst = plain_text(fields.get("standfirst", ""))
    if standfirst:
        st.markdown(f"*{standfirst}*")

    byline = plain_text(fields.get("byline", ""))
    pub_date = content.get("webPublicationDate", "")[:10]
    section = content.get("sectionName", "")
    pillar = content.get("pillarName", "")
    wordcount = fields.get("wordcount", "")
    star_rating = fields.get("starRating", "")

    meta_parts = []
    if byline:
        meta_parts.append(f"**{byline}**")
    if pub_date:
        meta_parts.append(pub_date)
    if section:
        meta_parts.append(f"[{section}]")
    if pillar:
        meta_parts.append(f"*{pillar}*")
    st.caption(" · ".join(meta_parts))

    # ── Main columns ────────────────────────────────────────────────────────────
    col_body, col_meta = st.columns([3, 1])

    with col_meta:
        # Thumbnail
        thumbnail = fields.get("thumbnail", "")
        if thumbnail:
            st.image(thumbnail, use_container_width=True)

        st.divider()

        # Metadata
        if wordcount:
            st.metric("Word count", f"{int(wordcount):,}")
        if star_rating:
            st.markdown(f"**Rating:** {stars(star_rating)} ({star_rating}/5)")
        last_mod = fields.get("lastModified", "")
        if last_mod:
            st.caption(f"Last modified: {last_mod[:10]}")
        commentable = fields.get("commentable", "")
        if commentable:
            st.caption(f"Comments: {'open' if commentable == 'true' else 'closed'}")

        st.divider()

        # Tags
        if contributor_tags:
            st.markdown("**By**")
            for t in contributor_tags:
                st.caption(f"[{t['webTitle']}]({t['webUrl']})")

        if series_tags:
            st.markdown("**Series**")
            for t in series_tags:
                st.caption(f"[{t['webTitle']}]({t['webUrl']})")

        if tone_tags:
            st.markdown("**Tone**")
            for t in tone_tags:
                st.caption(t["webTitle"])

        if keyword_tags:
            st.markdown("**Topics**")
            tag_str = " · ".join(f"`{t['webTitle']}`" for t in keyword_tags[:12])
            st.caption(tag_str)

        st.divider()
        web_url = content.get("webUrl", "")
        if web_url:
            st.markdown(f"[Read on The Guardian ↗]({web_url})")
        short_url = fields.get("shortUrl", "")
        if short_url:
            st.caption(f"Short URL: {short_url}")

    with col_body:
        if opts.get("show_body", True):
            body_html = fields.get("body", "")
            if body_html:
                safe_html = sanitise_html(body_html)
                st.markdown(safe_html, unsafe_allow_html=True)
            else:
                st.info("Body text not available (developer tier may not include full body for all content). "
                        "Try opening the article directly on The Guardian.")
        else:
            trail = plain_text(fields.get("trailText", ""))
            if trail:
                st.markdown(trail)

    # ── Related content ─────────────────────────────────────────────────────────
    related = data.get("relatedContent", {}).get("results", [])
    story_pkg = data.get("storyPackage", {}).get("results", [])

    if related and show_related:
        st.divider()
        with st.expander(f"Related articles ({len(related)})"):
            for item in related[:10]:
                f = item.get("fields", {})
                title = plain_text(f.get("headline") or item.get("webTitle", ""))
                section_name = item.get("sectionName", "")
                pub = item.get("webPublicationDate", "")[:10]
                url = item.get("webUrl", "")
                st.markdown(f"- **[{title}]({url})** — *{section_name}* · {pub}")

    if story_pkg and show_story_pkg:
        st.divider()
        with st.expander(f"Story package ({len(story_pkg)})"):
            for item in story_pkg[:10]:
                f = item.get("fields", {})
                title = plain_text(f.get("headline") or item.get("webTitle", ""))
                pub = item.get("webPublicationDate", "")[:10]
                url = item.get("webUrl", "")
                st.markdown(f"- **[{title}]({url})** · {pub}")

else:
    st.info("Paste a Guardian article URL or CAPI item ID in the sidebar, then click **Load Article**.")
    st.markdown("""
**Examples:**
```
https://www.theguardian.com/technology/2025/jan/01/some-article
```
```
technology/2025/jan/01/some-article
```

You can also navigate here from the **Search Explorer** by clicking a result row.
    """)
