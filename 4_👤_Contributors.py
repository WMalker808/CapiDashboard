"""
Contributor Analytics — search for a Guardian journalist/contributor, view their
publication timeline, section breakdown, and most common co-tags.
"""

from collections import Counter
from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import guardian_api as api

st.set_page_config(page_title="Contributors — Guardian CAPI", page_icon="👤", layout="wide")

# ── Sidebar ──────────────────────────────────────────────────────────────────
with st.sidebar:
    st.title("👤 Contributors")
    st.divider()

    req_count = st.session_state.get("api_request_count", 0)
    st.metric("API Requests (session)", req_count)

    api_key = st.session_state.get("api_key", "")
    if not api_key:
        st.warning("No API key — go to Home to set it.")

    st.divider()
    st.markdown("**Find Contributor**")
    contrib_search = st.text_input("Search by name", placeholder="Polly Toynbee", key="contrib_search")

    contributor_tag_id = ""
    if contrib_search and api_key:
        with st.spinner("Looking up contributors…"):
            try:
                tag_result = api.get_tags(api_key, q=contrib_search, tag_type="contributor", page_size=20)
                contrib_tags = tag_result.get("results", [])
            except Exception:
                contrib_tags = []

        if contrib_tags:
            options = {t["webTitle"]: t["id"] for t in contrib_tags}
            chosen_name = st.selectbox("Select contributor", list(options.keys()), key="contrib_select")
            contributor_tag_id = options[chosen_name]
            st.caption(f"Tag ID: `{contributor_tag_id}`")
        else:
            st.info("No contributors found. Try a different name.")

    st.markdown("**Date Range**")
    today = date.today()
    contrib_preset = st.selectbox("Preset", ["Last year", "Last 3 years", "Last 5 years", "All time", "Custom"],
                                   key="contrib_preset")
    presets = {
        "Last year": (today - timedelta(days=365), today),
        "Last 3 years": (today - timedelta(days=365 * 3), today),
        "Last 5 years": (today - timedelta(days=365 * 5), today),
        "All time": (date(2000, 1, 1), today),
    }
    if contrib_preset == "Custom":
        contrib_from = st.date_input("From", value=today - timedelta(days=365), key="contrib_from")
        contrib_to = st.date_input("To", value=today, key="contrib_to")
    else:
        contrib_from, contrib_to = presets[contrib_preset]

    granularity = st.selectbox("Timeline granularity", ["monthly", "weekly"], key="contrib_gran")
    max_articles = st.slider("Max articles to analyse (for tags/sections)", 50, 200, 100, step=50,
                              key="contrib_max",
                              help="Each 10 articles = 1 API call for tag analysis")

    fetch = st.button("Load Contributor", type="primary", use_container_width=True,
                       disabled=not contributor_tag_id or not api_key)

# ── Main ─────────────────────────────────────────────────────────────────────
st.title("👤 Contributor Analytics")
st.caption("Explore a Guardian journalist's output: publication history, sections, and topic tags.")

if not api_key:
    st.info("Set your API key on the Home page.")
    st.stop()

if not contrib_search:
    st.info("Search for a contributor by name in the sidebar.")
    st.stop()

if fetch or "contrib_data" in st.session_state:
    if fetch:
        st.session_state.pop("contrib_data", None)

        # 1. Fetch publication timeline via count_by_period
        st.write(f"Fetching publication timeline for `{contributor_tag_id}`…")
        progress_bar = st.progress(0.0)

        def _progress(p, bar=progress_bar):
            bar.progress(p)

        try:
            timeline_rows = api.count_by_period(
                api_key=api_key,
                q="",
                section="",
                tag=contributor_tag_id,
                from_date=contrib_from,
                to_date=contrib_to,
                period=granularity,
                progress_callback=_progress,
            )
        except Exception as e:
            st.error(f"Timeline fetch failed: {e}")
            st.stop()
        finally:
            progress_bar.empty()

        # 2. Fetch articles for section + tag analysis
        st.write("Fetching articles for detailed analysis…")
        all_articles = []
        pages_needed = max_articles // 10
        for page_num in range(1, pages_needed + 1):
            try:
                result = api.search(
                    api_key=api_key,
                    q="",
                    tag=contributor_tag_id,
                    from_date=contrib_from.isoformat(),
                    to_date=contrib_to.isoformat(),
                    order_by="newest",
                    page=page_num,
                    page_size=10,
                    show_fields="headline,byline,wordcount",
                    show_tags="keyword,series,tone",
                )
                items = result.get("results", [])
                all_articles.extend(items)
                if len(items) < 10:
                    break
            except Exception as e:
                st.warning(f"Stopped at page {page_num}: {e}")
                break

        st.session_state["contrib_data"] = {
            "timeline": timeline_rows,
            "articles": all_articles,
            "tag_id": contributor_tag_id,
            "name": st.session_state.get("contrib_select", contributor_tag_id),
            "granularity": granularity,
        }

    data = st.session_state.get("contrib_data", {})
    if not data:
        st.warning("No data loaded.")
        st.stop()

    name = data["name"]
    timeline_rows = data["timeline"]
    all_articles = data["articles"]
    gran = data["granularity"]

    st.subheader(f"📊 {name}")
    total_articles = sum(r["count"] for r in timeline_rows)
    total_scanned = len(all_articles)
    c1, c2, c3 = st.columns(3)
    c1.metric("Articles published (in period)", f"{total_articles:,}")
    c2.metric("Articles analysed (for tags)", total_scanned)
    if all_articles:
        wc_list = [int(a.get("fields", {}).get("wordcount") or 0) for a in all_articles if a.get("fields", {}).get("wordcount")]
        if wc_list:
            c3.metric("Avg word count", f"{sum(wc_list) // len(wc_list):,}")

    st.divider()

    # ── Timeline chart ──────────────────────────────────────────────────────────
    st.subheader("Publication Timeline")
    timeline_df = pd.DataFrame(timeline_rows)
    timeline_df["date"] = pd.to_datetime(timeline_df["date"])
    timeline_df = timeline_df.sort_values("date")

    gran_label = "month" if gran == "monthly" else "week"
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=timeline_df["date"], y=timeline_df["count"],
        name="Articles",
        marker_color="#4C78A8",
    ))
    fig.add_trace(go.Scatter(
        x=timeline_df["date"],
        y=timeline_df["count"].rolling(3, min_periods=1, center=True).mean(),
        mode="lines",
        name="3-period avg",
        line=dict(color="#E45756", width=2),
    ))
    fig.update_layout(
        xaxis_title="Date",
        yaxis_title=f"Articles per {gran_label}",
        hovermode="x unified",
        legend=dict(orientation="h", y=-0.25),
        height=350,
        margin=dict(l=0, r=0, t=10, b=0),
    )
    st.plotly_chart(fig, use_container_width=True)

    # ── Section & Tag analysis (from fetched articles) ────────────────────────
    if all_articles:
        col_sec, col_tag = st.columns(2)

        # Section breakdown
        with col_sec:
            st.subheader("Section Breakdown")
            sec_counter: Counter = Counter()
            for a in all_articles:
                sec_counter[a.get("sectionName", "Unknown")] += 1
            sec_df = pd.DataFrame([{"Section": k, "Count": v} for k, v in sec_counter.most_common(15)])
            fig2 = px.pie(sec_df, names="Section", values="Count", title="Articles by section",
                           color_discrete_sequence=px.colors.qualitative.Set2)
            fig2.update_layout(height=320, margin=dict(l=0, r=0, t=40, b=0))
            st.plotly_chart(fig2, use_container_width=True)

        # Top co-tags
        with col_tag:
            st.subheader("Common Topic Tags")
            tag_counter: Counter = Counter()
            for a in all_articles:
                for t in a.get("tags", []):
                    if t.get("type") in ("keyword", "series"):
                        tag_counter[t["webTitle"]] += 1
            if tag_counter:
                tag_df = pd.DataFrame([{"Tag": k, "Count": v} for k, v in tag_counter.most_common(20)])
                fig3 = px.bar(tag_df, x="Count", y="Tag", orientation="h",
                               title="Top keyword/series tags",
                               color="Count", color_continuous_scale="Blues")
                fig3.update_layout(height=420, margin=dict(l=0, r=0, t=40, b=0),
                                    yaxis=dict(autorange="reversed"), showlegend=False)
                st.plotly_chart(fig3, use_container_width=True)
            else:
                st.info("No keyword tags found in scanned articles.")

        # Tone distribution
        tone_counter: Counter = Counter()
        for a in all_articles:
            for t in a.get("tags", []):
                if t.get("type") == "tone":
                    tone_counter[t["webTitle"]] += 1
        if tone_counter:
            st.subheader("Article Tone Distribution")
            tone_df = pd.DataFrame([{"Tone": k, "Count": v} for k, v in tone_counter.most_common()])
            fig4 = px.bar(tone_df, x="Tone", y="Count", title="Editorial tone of articles",
                           color="Count", color_continuous_scale="Purples")
            fig4.update_layout(height=300, margin=dict(l=0, r=0, t=40, b=0), showlegend=False)
            st.plotly_chart(fig4, use_container_width=True)

        # Article list
        st.subheader("Recent Articles")
        flat_articles = [api.flatten_article(a) for a in all_articles]
        articles_df = pd.DataFrame(flat_articles)[["title", "section", "date", "wordcount"]]
        st.dataframe(
            articles_df.rename(columns={"title": "Title", "section": "Section",
                                         "date": "Date", "wordcount": "Words"}),
            use_container_width=True, hide_index=True, height=350,
            column_config={"Title": st.column_config.TextColumn(width="large"),
                            "Words": st.column_config.NumberColumn(format="%d")},
        )
