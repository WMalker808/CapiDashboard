"""
Search Explorer — full CAPI search with all filters, results table, CSV export.
"""

import io
from datetime import date, timedelta

import pandas as pd
import streamlit as st

import guardian_api as api

st.set_page_config(page_title="Search Explorer — Guardian CAPI", page_icon="🔍", layout="wide")

# ── Sidebar ──────────────────────────────────────────────────────────────────
with st.sidebar:
    st.title("🔍 Search Explorer")
    st.divider()

    req_count = st.session_state.get("api_request_count", 0)
    st.metric("API Requests (session)", req_count)

    api_key = st.session_state.get("api_key", "")
    if not api_key:
        st.warning("No API key — go to Home to set it.")

    st.divider()
    st.markdown("**Query**")
    q = st.text_input("Search terms", placeholder='"climate change" AND policy', key="search_q")
    st.caption("Supports `AND`, `OR`, `NOT`, `\"exact phrase\"`, parentheses")

    st.markdown("**Section**")
    sections = []
    if api_key:
        try:
            raw_sections = api.get_sections(api_key)
            sections = sorted([s["id"] for s in raw_sections])
        except Exception:
            pass
    selected_sections = st.multiselect("Sections", options=sections, key="search_sections")

    st.markdown("**Tag**")
    tag_input = st.text_input("Tag filter", placeholder="technology/apple", key="search_tag",
                               help="Use tag IDs, e.g. `politics/conservatives`. Supports AND (,), OR (|), NOT (-)")

    st.markdown("**Date Range**")
    preset = st.selectbox("Preset", ["Last 7 days", "Last 30 days", "Last 90 days", "Last year", "All time", "Custom"])
    today = date.today()
    presets = {
        "Last 7 days": (today - timedelta(days=7), today),
        "Last 30 days": (today - timedelta(days=30), today),
        "Last 90 days": (today - timedelta(days=90), today),
        "Last year": (today - timedelta(days=365), today),
        "All time": (None, None),
    }
    if preset == "Custom":
        from_date = st.date_input("From", value=today - timedelta(days=30), key="search_from")
        to_date = st.date_input("To", value=today, key="search_to")
    else:
        from_date, to_date = presets[preset]

    st.markdown("**Order By**")
    order_by = st.selectbox("Sort", ["newest", "oldest", "relevance"], key="search_order")

    st.markdown("**More filters**")
    with st.expander("Language / Office / Stars"):
        lang = st.text_input("Language (ISO code)", placeholder="en, fr…", key="search_lang")
        prod_office = st.selectbox("Production office", ["", "uk", "us", "aus"], key="search_office")
        star_rating = st.selectbox("Star rating", ["", "1", "2", "3", "4", "5"], key="search_stars")

    st.markdown("**Show fields**")
    with st.expander("Select fields"):
        field_opts = {
            "headline": True,
            "byline": True,
            "wordcount": True,
            "trailText": False,
            "standfirst": False,
            "thumbnail": True,
            "starRating": False,
            "lastModified": False,
            "commentable": False,
            "score": False,
        }
        selected_fields = [f for f in field_opts if st.checkbox(f, value=field_opts[f], key=f"field_{f}")]

    page_size = st.slider("Results per page", 5, 50, 10, key="search_page_size")

    do_search = st.button("Search", type="primary", use_container_width=True)

# ── Main ─────────────────────────────────────────────────────────────────────
st.title("🔍 Search Explorer")

if not api_key:
    st.info("Set your API key on the Home page.")
    st.stop()

# Pagination state
if "search_page" not in st.session_state:
    st.session_state["search_page"] = 1
if do_search:
    st.session_state["search_page"] = 1

# Build parameters
section_str = "|".join(selected_sections) if selected_sections else ""
fields_str = ",".join(selected_fields) if selected_fields else "headline,byline,wordcount"
from_str = from_date.isoformat() if from_date else ""
to_str = to_date.isoformat() if to_date else ""

current_page = st.session_state["search_page"]

results = {}
if do_search or st.session_state.get("search_ran"):
    st.session_state["search_ran"] = True
    with st.spinner("Fetching results…"):
        try:
            results = api.search(
                api_key=api_key,
                q=q,
                section=section_str,
                tag=tag_input,
                from_date=from_str,
                to_date=to_str,
                order_by=order_by,
                page=current_page,
                page_size=page_size,
                show_fields=fields_str,
                show_tags="contributor,keyword,series,tone",
                lang=lang,
                production_office=prod_office,
                star_rating=star_rating,
            )
            st.session_state["search_results"] = results
        except Exception as e:
            st.error(f"API error: {e}")
elif "search_results" in st.session_state:
    results = st.session_state["search_results"]

if not results:
    st.info("Configure your search in the sidebar and click **Search**.")
    st.stop()

items = results.get("results", [])
total = results.get("total", 0)
total_pages = results.get("pages", 1)

st.caption(f"**{total:,}** results · page {current_page} of {total_pages:,}")

# ── Results table ─────────────────────────────────────────────────────────────
if items:
    rows = [api.flatten_article(item) for item in items]
    df = pd.DataFrame(rows)

    display_cols = ["title", "section", "pillar", "date", "byline", "wordcount"]
    display_cols = [c for c in display_cols if c in df.columns]

    st.dataframe(
        df[display_cols].rename(columns={
            "title": "Title", "section": "Section", "pillar": "Pillar",
            "date": "Date", "byline": "Byline", "wordcount": "Word Count"
        }),
        use_container_width=True,
        hide_index=True,
        height=400,
        column_config={
            "Title": st.column_config.TextColumn(width="large"),
            "Word Count": st.column_config.NumberColumn(format="%d"),
        },
    )

    # ── Article preview ───────────────────────────────────────────────────────
    with st.expander("Preview an article"):
        titles = [r["title"][:80] for r in rows]
        chosen = st.selectbox("Select article", titles, key="preview_select")
        idx = titles.index(chosen)
        chosen_row = rows[idx]

        c1, c2 = st.columns([2, 1])
        with c1:
            st.markdown(f"### {chosen_row['title']}")
            st.caption(f"{chosen_row['byline']} · {chosen_row['date']} · {chosen_row['section']} · {chosen_row['wordcount']:,} words")
            trail = chosen_row.get("trail", "")
            if trail:
                import re
                trail_clean = re.sub(r"<[^>]+>", "", trail)
                st.markdown(f"*{trail_clean}*")
        with c2:
            if chosen_row.get("thumbnail"):
                st.image(chosen_row["thumbnail"], use_container_width=True)
            st.markdown(f"[Open article →]({chosen_row['url']})")
            st.markdown(f"[View in Article Viewer →](?article_id={chosen_row['id']})")
            # Tags for this article
            raw_item = items[idx]
            tags = raw_item.get("tags", [])
            if tags:
                st.caption("Tags: " + ", ".join(f"`{t['webTitle']}`" for t in tags[:8]))

    # ── Tag frequency for result set ──────────────────────────────────────────
    with st.expander("Tag frequency in these results"):
        from collections import Counter
        tag_counts: Counter = Counter()
        for item in items:
            for t in item.get("tags", []):
                tag_counts[(t["webTitle"], t.get("type", ""))] += 1
        if tag_counts:
            import plotly.express as px
            tc_df = pd.DataFrame(
                [{"Tag": k[0], "Type": k[1], "Count": v} for k, v in tag_counts.most_common(20)],
            )
            fig = px.bar(tc_df, x="Count", y="Tag", orientation="h", color="Type",
                         title="Top tags in result set")
            fig.update_layout(height=400, margin=dict(l=0, r=0, t=40, b=0))
            st.plotly_chart(fig, use_container_width=True)

    # ── Pagination ────────────────────────────────────────────────────────────
    st.divider()
    pcol1, pcol2, pcol3 = st.columns([1, 2, 1])
    with pcol1:
        if st.button("← Previous", disabled=current_page <= 1):
            st.session_state["search_page"] -= 1
            st.rerun()
    with pcol2:
        st.markdown(f"<p style='text-align:center'>Page {current_page} / {total_pages:,}</p>", unsafe_allow_html=True)
    with pcol3:
        if st.button("Next →", disabled=current_page >= total_pages):
            st.session_state["search_page"] += 1
            st.rerun()

    # ── CSV export ────────────────────────────────────────────────────────────
    st.divider()
    csv_buf = io.StringIO()
    df.to_csv(csv_buf, index=False)
    st.download_button(
        "⬇ Export this page to CSV",
        data=csv_buf.getvalue(),
        file_name="guardian_search_results.csv",
        mime="text/csv",
    )
else:
    st.info("No results found for this query.")
