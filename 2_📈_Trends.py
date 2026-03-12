"""
Publication Trends — time series of article frequency for one or more queries.
Uses the efficient bucketing strategy: 1 API call per time period, reads `total`.
"""

from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import guardian_api as api

st.set_page_config(page_title="Publication Trends — Guardian CAPI", page_icon="📈", layout="wide")

# ── Sidebar ──────────────────────────────────────────────────────────────────
with st.sidebar:
    st.title("📈 Publication Trends")
    st.divider()

    req_count = st.session_state.get("api_request_count", 0)
    st.metric("API Requests (session)", req_count)

    api_key = st.session_state.get("api_key", "")
    if not api_key:
        st.warning("No API key — go to Home to set it.")

    st.divider()
    st.markdown("**Search Terms** (up to 3, one per line)")
    terms_raw = st.text_area(
        "Query terms",
        placeholder="climate change\nartificial intelligence\neconomy",
        height=100,
        key="trend_terms",
    )
    terms = [t.strip() for t in terms_raw.strip().splitlines() if t.strip()][:3]

    st.markdown("**Optional filters**")
    sections = []
    if api_key:
        try:
            raw_sections = api.get_sections(api_key)
            sections = sorted([s["id"] for s in raw_sections])
        except Exception:
            pass
    trend_section = st.selectbox("Section", [""] + sections, key="trend_section")
    trend_tag = st.text_input("Tag", placeholder="politics/conservatives", key="trend_tag")

    st.markdown("**Date Range**")
    today = date.today()
    preset = st.selectbox("Preset", ["Last 30 days", "Last 90 days", "Last year", "Last 3 years", "Custom"],
                          key="trend_preset")
    presets = {
        "Last 30 days": (today - timedelta(days=30), today),
        "Last 90 days": (today - timedelta(days=90), today),
        "Last year": (today - timedelta(days=365), today),
        "Last 3 years": (today - timedelta(days=365 * 3), today),
    }
    if preset == "Custom":
        from_date = st.date_input("From", value=today - timedelta(days=90), key="trend_from")
        to_date = st.date_input("To", value=today, key="trend_to")
    else:
        from_date, to_date = presets[preset]

    granularity = st.selectbox("Granularity", ["monthly", "weekly", "daily"], key="trend_granularity")
    smooth = st.checkbox("Smoothing (3-period rolling avg)", value=False, key="trend_smooth")

    # Estimate API cost
    if terms and api_key:
        est = api.estimate_trend_calls(from_date, to_date, granularity, max(len(terms), 1))
        remaining = 500 - req_count
        colour = "green" if est < remaining * 0.5 else "orange" if est < remaining else "red"
        st.markdown(f"**Estimated API calls:** :{colour}[{est}]")
        if est > remaining:
            st.error(f"Estimated calls ({est}) exceed session budget ({remaining} remaining). Reduce date range or switch to monthly granularity.")

    fetch = st.button("Fetch Trends", type="primary", use_container_width=True, disabled=not terms or not api_key)

# ── Main ─────────────────────────────────────────────────────────────────────
st.title("📈 Publication Trends")
st.caption("Compare publication frequency for up to 3 query terms over time.")

if not api_key:
    st.info("Set your API key on the Home page.")
    st.stop()

if not terms:
    st.info("Enter at least one search term in the sidebar, then click **Fetch Trends**.")
    st.stop()

if fetch or "trend_data" in st.session_state:
    if fetch:
        # Clear old data
        st.session_state.pop("trend_data", None)
        all_series: dict[str, pd.DataFrame] = {}

        for term in terms:
            st.write(f"Fetching data for: `{term}`…")
            progress_bar = st.progress(0.0)

            def _progress(p, bar=progress_bar):
                bar.progress(p)

            try:
                rows = api.count_by_period(
                    api_key=api_key,
                    q=term,
                    section=trend_section,
                    tag=trend_tag,
                    from_date=from_date,
                    to_date=to_date,
                    period=granularity,
                    progress_callback=_progress,
                )
                df = pd.DataFrame(rows)
                df["date"] = pd.to_datetime(df["date"])
                df = df.sort_values("date")
                if smooth:
                    df["count"] = df["count"].rolling(3, min_periods=1, center=True).mean()
                all_series[term] = df
            except Exception as e:
                st.error(f"Error fetching `{term}`: {e}")
            finally:
                progress_bar.empty()

        st.session_state["trend_data"] = all_series
        st.session_state["trend_terms_used"] = terms[:]
        st.session_state["trend_granularity_used"] = granularity

    all_series = st.session_state.get("trend_data", {})
    if not all_series:
        st.warning("No data returned. Try adjusting your parameters.")
        st.stop()

    # ── Line chart ─────────────────────────────────────────────────────────────
    st.subheader("Publication Frequency Over Time")

    fig = go.Figure()
    colours = px.colors.qualitative.Set2
    for i, (term, df) in enumerate(all_series.items()):
        fig.add_trace(go.Scatter(
            x=df["date"], y=df["count"],
            mode="lines+markers",
            name=term,
            line=dict(color=colours[i % len(colours)], width=2),
            marker=dict(size=4),
        ))

    gran_label = {"daily": "day", "weekly": "week", "monthly": "month"}[
        st.session_state.get("trend_granularity_used", granularity)
    ]
    fig.update_layout(
        xaxis_title="Date",
        yaxis_title=f"Articles per {gran_label}",
        hovermode="x unified",
        legend=dict(orientation="h", y=-0.2),
        height=420,
        margin=dict(l=0, r=0, t=20, b=0),
    )
    st.plotly_chart(fig, use_container_width=True)

    # ── Summary stats ───────────────────────────────────────────────────────────
    st.subheader("Summary Statistics")
    stat_cols = st.columns(len(all_series))
    for col, (term, df) in zip(stat_cols, all_series.items()):
        with col:
            total = int(df["count"].sum())
            peak_row = df.loc[df["count"].idxmax()]
            avg = df["count"].mean()
            col.metric(f"`{term}`", f"{total:,} total")
            col.caption(f"Avg {avg:.1f}/{gran_label} · Peak {int(peak_row['count'])} on {peak_row['date'].date()}")

    # ── Stacked area chart ──────────────────────────────────────────────────────
    if len(all_series) > 1:
        st.subheader("Relative Volume (Stacked Area)")
        merged = None
        for term, df in all_series.items():
            df2 = df.set_index("date")[["count"]].rename(columns={"count": term})
            merged = df2 if merged is None else merged.join(df2, how="outer")
        merged = merged.fillna(0).reset_index()
        fig2 = px.area(merged, x="date", y=list(all_series.keys()),
                       title="Stacked publication volume",
                       color_discrete_sequence=px.colors.qualitative.Set2)
        fig2.update_layout(height=350, margin=dict(l=0, r=0, t=40, b=0),
                           legend=dict(orientation="h", y=-0.25))
        st.plotly_chart(fig2, use_container_width=True)

    # ── Raw data table ──────────────────────────────────────────────────────────
    with st.expander("Raw data"):
        for term, df in all_series.items():
            st.caption(f"**{term}**")
            st.dataframe(df.rename(columns={"date": "Date", "count": "Count"}),
                         use_container_width=True, hide_index=True)
