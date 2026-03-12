"""
Tag Analytics — browse the Guardian's 50,000+ tag taxonomy and analyse
tag frequency across a search result set.
"""

from collections import Counter

import pandas as pd
import plotly.express as px
import streamlit as st

import guardian_api as api

st.set_page_config(page_title="Tag Analytics — Guardian CAPI", page_icon="🏷️", layout="wide")

TAG_TYPES = ["", "keyword", "series", "contributor", "tone", "type", "blog"]
TAG_TYPE_COLOURS = {
    "keyword": "#4C78A8",
    "series": "#F58518",
    "contributor": "#E45756",
    "tone": "#72B7B2",
    "type": "#54A24B",
    "blog": "#B279A2",
}

# ── Sidebar ──────────────────────────────────────────────────────────────────
with st.sidebar:
    st.title("🏷️ Tag Analytics")
    st.divider()

    req_count = st.session_state.get("api_request_count", 0)
    st.metric("API Requests (session)", req_count)

    api_key = st.session_state.get("api_key", "")
    if not api_key:
        st.warning("No API key — go to Home to set it.")

    st.divider()
    mode = st.radio("Mode", ["Tag Browser", "Tag Frequency (from search)"], key="tag_mode")

    if mode == "Tag Browser":
        tag_q = st.text_input("Search tags", placeholder="environment, sport…", key="tag_q")
        tag_type_filter = st.selectbox("Tag type", TAG_TYPES, key="tag_type")
        sections = []
        if api_key:
            try:
                raw_sections = api.get_sections(api_key)
                sections = [""] + sorted([s["id"] for s in raw_sections])
            except Exception:
                pass
        tag_section = st.selectbox("Section", sections, key="tag_section")
        tag_page = st.number_input("Page", min_value=1, value=1, key="tag_page")
        tag_page_size = st.slider("Results per page", 10, 100, 50, key="tag_page_size")
        fetch_tags = st.button("Browse Tags", type="primary", use_container_width=True)
    else:
        freq_q = st.text_input("Search query", placeholder='"artificial intelligence"', key="freq_q")
        freq_section = st.text_input("Section filter", key="freq_section")
        freq_pages = st.slider("Pages of results to scan (10 articles each)", 1, 10, 3, key="freq_pages",
                                help="Each page = 1 API call. Max 10 pages = 100 articles sampled.")
        fetch_freq = st.button("Analyse Tags", type="primary", use_container_width=True)

# ── Main ─────────────────────────────────────────────────────────────────────
st.title("🏷️ Tag Analytics")

if not api_key:
    st.info("Set your API key on the Home page.")
    st.stop()

# ═══════════════════════════════════════════════════════════════════════════
# MODE 1: Tag Browser
# ═══════════════════════════════════════════════════════════════════════════
if mode == "Tag Browser":
    if fetch_tags or "tag_browse_results" in st.session_state:
        if fetch_tags:
            with st.spinner("Fetching tags…"):
                try:
                    result = api.get_tags(
                        api_key=api_key,
                        q=tag_q,
                        tag_type=tag_type_filter,
                        section=tag_section,
                        page=int(tag_page),
                        page_size=int(tag_page_size),
                    )
                    st.session_state["tag_browse_results"] = result
                except Exception as e:
                    st.error(str(e))
                    st.stop()

        result = st.session_state.get("tag_browse_results", {})
        tags = result.get("results", [])
        total = result.get("total", 0)
        pages = result.get("pages", 1)

        st.caption(f"**{total:,}** matching tags · page {result.get('currentPage', 1)} of {pages:,}")

        if tags:
            df = pd.DataFrame([{
                "ID": t["id"],
                "Name": t["webTitle"],
                "Type": t.get("type", ""),
                "Section": t.get("sectionName", ""),
                "URL": t.get("webUrl", ""),
            } for t in tags])

            # Type distribution for this result set
            col_chart, col_table = st.columns([1, 2])
            with col_chart:
                type_counts = df["Type"].value_counts().reset_index()
                type_counts.columns = ["Type", "Count"]
                type_counts["Colour"] = type_counts["Type"].map(TAG_TYPE_COLOURS)
                fig = px.pie(type_counts, names="Type", values="Count",
                              title="Tag types in results",
                              color="Type",
                              color_discrete_map=TAG_TYPE_COLOURS)
                fig.update_layout(height=300, margin=dict(l=0, r=0, t=40, b=0))
                st.plotly_chart(fig, use_container_width=True)

            with col_table:
                st.dataframe(
                    df[["ID", "Name", "Type", "Section"]],
                    use_container_width=True,
                    hide_index=True,
                    height=300,
                    column_config={
                        "ID": st.column_config.TextColumn(width="medium"),
                        "Name": st.column_config.TextColumn(width="large"),
                        "Type": st.column_config.TextColumn(width="small"),
                    },
                )

            # Section breakdown
            if df["Section"].notna().any() and df["Section"].str.len().sum() > 0:
                sec_counts = df[df["Section"] != ""]["Section"].value_counts().head(15).reset_index()
                sec_counts.columns = ["Section", "Count"]
                fig2 = px.bar(sec_counts, x="Count", y="Section", orientation="h",
                               title="Tags by section (top 15)")
                fig2.update_layout(height=350, margin=dict(l=0, r=0, t=40, b=0))
                st.plotly_chart(fig2, use_container_width=True)
        else:
            st.info("No tags found. Try a different search term or type filter.")
    else:
        st.info("Use the sidebar to search the Guardian's 50,000+ tags, then click **Browse Tags**.")
        st.markdown("""
**Tag types:**
| Type | Description |
|------|-------------|
| `keyword` | Subject tags — what the article is about |
| `series` | Named columns, podcasts, recurring features |
| `contributor` | Individual authors / journalists |
| `tone` | Editorial intent (feature, obituary, review, …) |
| `type` | Media type (article, video, gallery, …) |
| `blog` | Named Guardian blogs |
        """)


# ═══════════════════════════════════════════════════════════════════════════
# MODE 2: Tag frequency analysis on a search result set
# ═══════════════════════════════════════════════════════════════════════════
else:
    if fetch_freq or "tag_freq_data" in st.session_state:
        if fetch_freq:
            if not freq_q and not freq_section:
                st.warning("Please enter a search query or section.")
                st.stop()

            all_items = []
            with st.spinner(f"Scanning {freq_pages} page(s) of results…"):
                for page_num in range(1, freq_pages + 1):
                    try:
                        result = api.search(
                            api_key=api_key,
                            q=freq_q,
                            section=freq_section,
                            page=page_num,
                            page_size=10,
                            show_tags="all",
                            show_fields="headline,byline,wordcount",
                        )
                        all_items.extend(result.get("results", []))
                    except Exception as e:
                        st.error(str(e))
                        break

            st.session_state["tag_freq_data"] = all_items
            st.session_state["tag_freq_query"] = freq_q

        all_items = st.session_state.get("tag_freq_data", [])
        query_used = st.session_state.get("tag_freq_query", "")

        if not all_items:
            st.warning("No results returned.")
            st.stop()

        # Count tags
        tag_counter: Counter = Counter()
        type_counter: Counter = Counter()
        tag_type_map: dict = {}
        tag_section_map: dict = {}

        for item in all_items:
            for t in item.get("tags", []):
                key = t["webTitle"]
                tag_counter[key] += 1
                type_counter[t.get("type", "unknown")] += 1
                tag_type_map[key] = t.get("type", "")
                tag_section_map[key] = t.get("sectionName", "")

        n_articles = len(all_items)
        n_unique_tags = len(tag_counter)
        st.caption(f"Analysed **{n_articles}** articles · **{n_unique_tags}** unique tags found")

        # ── Charts ──────────────────────────────────────────────────────────────
        col1, col2 = st.columns([2, 1])

        with col1:
            top_n = st.slider("Show top N tags", 10, 50, 20, key="freq_top_n")
            top_tags = pd.DataFrame([
                {"Tag": k, "Count": v, "Type": tag_type_map.get(k, ""), "Section": tag_section_map.get(k, "")}
                for k, v in tag_counter.most_common(top_n)
            ])
            fig = px.bar(
                top_tags, x="Count", y="Tag", orientation="h",
                color="Type",
                color_discrete_map=TAG_TYPE_COLOURS,
                title=f"Top {top_n} tags in results for: `{query_used}`",
            )
            fig.update_layout(height=max(300, top_n * 22), margin=dict(l=0, r=0, t=40, b=0),
                               yaxis=dict(autorange="reversed"))
            st.plotly_chart(fig, use_container_width=True)

        with col2:
            type_df = pd.DataFrame([{"Type": k, "Count": v} for k, v in type_counter.most_common()])
            fig2 = px.pie(type_df, names="Type", values="Count",
                           title="Tag type distribution",
                           color="Type",
                           color_discrete_map=TAG_TYPE_COLOURS)
            fig2.update_layout(height=320, margin=dict(l=0, r=0, t=40, b=0))
            st.plotly_chart(fig2, use_container_width=True)

        # ── Contributor tags ─────────────────────────────────────────────────────
        contributor_tags = {k: v for k, v in tag_counter.items() if tag_type_map.get(k) == "contributor"}
        if contributor_tags:
            st.subheader("Contributors in result set")
            contrib_df = pd.DataFrame([
                {"Contributor": k, "Articles": v}
                for k, v in sorted(contributor_tags.items(), key=lambda x: -x[1])
            ])
            fig3 = px.bar(contrib_df.head(15), x="Articles", y="Contributor", orientation="h",
                           title="Most frequent contributors")
            fig3.update_layout(height=350, margin=dict(l=0, r=0, t=40, b=0),
                                yaxis=dict(autorange="reversed"))
            st.plotly_chart(fig3, use_container_width=True)

        # ── Full tag table ────────────────────────────────────────────────────────
        with st.expander("Full tag table"):
            full_df = pd.DataFrame([
                {"Tag": k, "Count": v, "Type": tag_type_map.get(k, ""), "Section": tag_section_map.get(k, "")}
                for k, v in tag_counter.most_common()
            ])
            st.dataframe(full_df, use_container_width=True, hide_index=True)
    else:
        st.info("Enter a search query in the sidebar and click **Analyse Tags** to see which tags appear most frequently in those results.")
