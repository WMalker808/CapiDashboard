"""
Guardian CAPI Dashboard — Home Page
"""

import os
import streamlit as st
import plotly.express as px
import pandas as pd
from dotenv import load_dotenv
import guardian_api as api

load_dotenv()

st.set_page_config(
    page_title="Guardian CAPI Dashboard",
    page_icon="📰",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Sidebar ──────────────────────────────────────────────────────────────────
with st.sidebar:
    st.title("📰 Guardian CAPI")
    st.divider()

    env_key = os.getenv("GUARDIAN_API_KEY", "")
    api_key = st.text_input(
        "API Key",
        value=env_key,
        type="password",
        help="Your Guardian Open Platform API key. Set GUARDIAN_API_KEY in .env to pre-fill.",
    )
    if api_key:
        st.session_state["api_key"] = api_key

    st.divider()
    req_count = st.session_state.get("api_request_count", 0)
    colour = "normal" if req_count < 400 else "off"
    st.metric("API Requests (session)", req_count, help="Developer tier limit: 500/day")
    if req_count >= 400:
        st.warning("Approaching daily limit (500 req/day). Use filters carefully.")

    st.divider()
    st.caption("Pages")
    st.page_link("app.py", label="Home", icon="🏠")
    st.page_link("pages/1_🔍_Search.py", label="Search Explorer", icon="🔍")
    st.page_link("pages/2_📈_Trends.py", label="Publication Trends", icon="📈")
    st.page_link("pages/3_🏷️_Tags.py", label="Tag Analytics", icon="🏷️")
    st.page_link("pages/4_👤_Contributors.py", label="Contributors", icon="👤")
    st.page_link("pages/5_📰_Article.py", label="Article Viewer", icon="📰")

# ── Main ─────────────────────────────────────────────────────────────────────
st.title("Guardian CAPI Dashboard")
st.caption("Explore and analyse Guardian content via the Open Content API.")

if not api_key:
    st.info("Enter your Guardian CAPI key in the sidebar to get started, or set `GUARDIAN_API_KEY` in a `.env` file.")
    st.stop()

# Load sections for overview chart
with st.spinner("Loading sections…"):
    try:
        sections = api.get_sections(api_key)
    except Exception as e:
        st.error(f"Failed to load sections: {e}")
        st.stop()

col1, col2, col3 = st.columns(3)
col1.metric("Guardian Sections", len(sections))
col2.metric("Total Archive", "1.9M+ articles", help="Approximate size of the developer-accessible archive")
col3.metric("Tags", "50,000+", help="Manually curated tags across all content")

st.divider()

# ── Quick Search ──────────────────────────────────────────────────────────────
st.subheader("Quick Search")
quick_q = st.text_input("Search term", placeholder='e.g. "climate change" OR elections', label_visibility="collapsed")
if quick_q:
    with st.spinner("Searching…"):
        try:
            results = api.search(api_key, q=quick_q, page_size=5)
        except Exception as e:
            st.error(str(e))
            results = {}
    items = results.get("results", [])
    if items:
        for item in items:
            flat = api.flatten_article(item)
            st.markdown(f"**[{flat['title']}]({flat['url']})** — *{flat['section']}* · {flat['date']} · {flat['wordcount']:,} words")
        st.caption(f"Showing 5 of {results.get('total', 0):,} results — use the Search Explorer for full filtering.")
    else:
        st.info("No results found.")

st.divider()

# ── Sections Overview ─────────────────────────────────────────────────────────
st.subheader("Sections Overview")

# Group sections by pillar (inferred from id prefix where possible)
df_sections = pd.DataFrame([{"id": s["id"], "name": s["webTitle"]} for s in sections])

# We don't have pillar from /sections, so just show all sections in a searchable table
col_chart, col_table = st.columns([1, 1])

with col_chart:
    # Show a simple count grouped by first path segment (approximate pillar)
    df_sections["category"] = df_sections["id"].str.split("/").str[0].str.title()
    cat_counts = df_sections["category"].value_counts().reset_index()
    cat_counts.columns = ["Category", "Sections"]
    fig = px.bar(
        cat_counts.head(20),
        x="Sections",
        y="Category",
        orientation="h",
        title="Sections by Top-Level Category",
        color="Sections",
        color_continuous_scale="Blues",
    )
    fig.update_layout(showlegend=False, height=500, margin=dict(l=0, r=0, t=40, b=0))
    st.plotly_chart(fig, use_container_width=True)

with col_table:
    st.caption("All sections — click a section ID to browse on the Guardian website.")
    search_sec = st.text_input("Filter sections", placeholder="sport, tech…", key="sec_filter")
    filtered = df_sections if not search_sec else df_sections[
        df_sections["name"].str.contains(search_sec, case=False) |
        df_sections["id"].str.contains(search_sec, case=False)
    ]
    st.dataframe(
        filtered[["id", "name"]].rename(columns={"id": "Section ID", "name": "Name"}),
        use_container_width=True,
        height=450,
        hide_index=True,
    )

# ── Most Viewed ───────────────────────────────────────────────────────────────
st.divider()
st.subheader("Most Viewed Right Now")

with st.spinner("Fetching most viewed…"):
    try:
        most_viewed = api.get_most_viewed(api_key)
    except Exception as e:
        st.warning(f"Could not load most viewed: {e}")
        most_viewed = []

if most_viewed:
    cols = st.columns(min(len(most_viewed), 5))
    for col, item in zip(cols, most_viewed[:5]):
        fields = item.get("fields", {})
        with col:
            if fields.get("thumbnail"):
                st.image(fields["thumbnail"], use_container_width=True)
            st.caption(f"**{item.get('webTitle', '')}**")
            st.caption(f"[Read →]({item.get('webUrl', '')})")
else:
    st.info("Most viewed data unavailable.")
