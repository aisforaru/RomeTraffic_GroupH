"""Streamlit dashboard: Road accidents in Lazio.

Reads everything from PostgreSQL (filled by the loader). One tab per question.
Run inside Docker (see docker-compose.yml) and open http://localhost:8501
"""
import os
import time

import altair as alt
import pandas as pd
import psycopg
import streamlit as st

import queries as q

st.set_page_config(
    page_title="Road Accidents in Lazio · Traffic Safety Monitor",
    page_icon="🚦",
    layout="wide",
)

st.markdown(
    """
    <style>
    /* Subtle asphalt-grey sidebar with amber accent border */
    [data-testid="stSidebar"] {
        background-color: #1E242B;
        border-right: 3px solid #F59E0B;
    }
    [data-testid="stSidebar"] * {
        color: #F3F4F6 !important;
    }
    [data-testid="stSidebar"] .stSelectbox div[data-baseweb="select"] * {
        color: #111827 !important;
    }

    /* Traffic-sign style KPI metric cards */
    [data-testid="stMetric"] {
        background-color: #F8FAFC;
        border-left: 5px solid #D97706;
        border-top: 1px solid #E2E8F0;
        border-right: 1px solid #E2E8F0;
        border-bottom: 1px solid #E2E8F0;
        padding: 14px 18px;
        border-radius: 8px;
        box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06);
    }

    /* Highway-style tab underline & active pill */
    button[data-baseweb="tab"] {
        font-weight: 600;
        font-size: 0.95rem;
    }
    button[data-baseweb="tab"][aria-selected="true"] {
        color: #B45309 !important;
        border-bottom-color: #F59E0B !important;
    }

    /* Key finding callout box styled like a road hazard sign */
    div[data-testid="stAlert"] {
        background-color: #FFFBEB;
        border: 1px solid #FCD34D;
        border-left: 6px solid #D97706;
        color: #1F2937;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------- database
def connect():
    """Inside Docker the host is the service name 'db', not localhost."""
    return psycopg.connect(
        host=os.environ.get("DB_HOST", "db"),
        port=int(os.environ.get("DB_PORT", 5432)),
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
    )


@st.cache_data(ttl=600, show_spinner=False)
def run(sql, area="TRUE", year=None):
    """Run one query; return (DataFrame, seconds). Cached for 10 minutes."""
    t0 = time.perf_counter()
    with connect() as conn, conn.cursor() as cur:
        cur.execute(sql.format(area=area), {"year": year})
        cols = [d.name for d in cur.description]
        df = pd.DataFrame(cur.fetchall(), columns=cols)
    # PostgreSQL returns ROUND(...) as Decimal: turn those columns into normal numbers
    for col in df.columns:
        if df[col].dtype == object:
            try:
                df[col] = pd.to_numeric(df[col])
            except (ValueError, TypeError):
                pass
    return df, time.perf_counter() - t0


TIMINGS = []  # (query name, seconds) shown at the bottom of the page


def query(name, sql, area="TRUE", year=None):
    df, secs = run(sql, area, year)
    TIMINGS.append((name, secs))
    return df


# ---------------------------------------------------------------- data ready?
try:
    years = query("years", q.YEARS)["year"].tolist()
except psycopg.OperationalError:
    st.warning("Cannot reach the database yet. Wait a few seconds and refresh.")
    st.stop()

if not years:
    st.info("The accidents table is still empty: the loader is probably still running. Refresh in a minute.")
    run.clear()
    st.stop()

# ---------------------------------------------------------------- sidebar filters
st.sidebar.header("Filters")
area_name = st.sidebar.radio("Area", list(q.AREAS), index=0)
year_label = st.sidebar.selectbox("Year", ["All years"] + [str(y) for y in reversed(years)], index=1)
year = None if year_label == "All years" else int(year_label)
area = q.AREAS[area_name]
st.sidebar.caption("Source: ISTAT, road accidents with injuries (public-use microdata).")

st.title("Road accidents in Lazio")
st.caption(f"{area_name} · {year_label}")

tab1, tab2, tab3 = st.tabs(["Q1 · When", "Q2 · Severity", "Q3 · Rome vs Lazio"])

# ---------------------------------------------------------------- Q1
with tab1:
    st.subheader("Which hours and days have the most accidents?")

    tot = query("Q1 totals", q.Q1_TOTALS, area, year).iloc[0]
    by_hour = query("Q1 by hour", q.Q1_BY_HOUR, area, year)
    by_day = query("Q1 by weekday", q.Q1_BY_WEEKDAY, area, year)
    grid = query("Q1 hour x weekday", q.Q1_HOUR_X_WEEKDAY, area, year)
    by_qtr = query("Q1 by quarter", q.Q1_BY_QUARTER, area, year)

    by_day["day"] = by_day["weekday"].map(q.WEEKDAYS)
    grid["day"] = grid["weekday"].map(q.WEEKDAYS)
    day_order = list(q.WEEKDAYS.values())

    peak_hour = by_hour.loc[by_hour["accidents"].idxmax()]
    peak_day = by_day.loc[by_day["accidents"].idxmax()]
    weekday_avg = by_day.loc[by_day["weekday"] <= 5, "accidents"].mean()
    weekend_avg = by_day.loc[by_day["weekday"] >= 6, "accidents"].mean()

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Accidents", f"{int(tot['accidents']):,}")
    c2.metric(f"Busiest hour · {int(peak_hour['accidents']):,} accidents", f"{int(peak_hour['hour']):02d}:00")
    c3.metric(f"Busiest day · {int(peak_day['accidents']):,} accidents", peak_day["day"])
    c4.metric("Weekend day vs weekday", f"{weekend_avg / weekday_avg - 1:+.0%}")
    st.caption(f"Deaths (within 30 days): {int(tot['deaths']):,} · Injured: {int(tot['injured']):,}")

    left, right = st.columns(2)
    with left:
        st.markdown("**By hour of day**")
        st.altair_chart(
            alt.Chart(by_hour).mark_bar().encode(
                x=alt.X("hour:O", title="Hour", axis=alt.Axis(labelAngle=0)),
                y=alt.Y("accidents:Q", title="Accidents"),
                tooltip=["hour", "accidents"],
            ),
            use_container_width=True,
        )
    with right:
        st.markdown("**By day of week**")
        st.altair_chart(
            alt.Chart(by_day).mark_bar().encode(
                x=alt.X("day:N", sort=day_order, title=None, axis=alt.Axis(labelAngle=0)),
                y=alt.Y("accidents:Q", title="Accidents"),
                tooltip=["day", "accidents"],
            ),
            use_container_width=True,
        )

    st.markdown("**Hour × day: when exactly?**")
    st.altair_chart(
        alt.Chart(grid).mark_rect().encode(
            x=alt.X("hour:O", title="Hour", axis=alt.Axis(labelAngle=0)),
            y=alt.Y("day:N", sort=day_order, title=None),
            color=alt.Color("accidents:Q", title="Accidents", scale=alt.Scale(scheme="blues")),
            tooltip=["day", "hour", "accidents"],
        ).properties(height=260),
        use_container_width=True,
    )

    with st.expander("By quarter of the year"):
        by_qtr["quarter"] = "Q" + by_qtr["quarter"].astype(str)
        st.bar_chart(by_qtr, x="quarter", y="accidents")

    st.caption(
        f"Hours are rounded by ISTAT (0–23). {int(tot['unknown_hour']):,} accidents with unknown hour "
        "are left out of the hour charts. ISTAT gives the weekday and quarter but not the exact date."
    )

# ---------------------------------------------------------------- Q2
with tab2:
    st.subheader("Are accidents more serious in the rain, at night, or on certain road types?")
    st.caption("Official ISTAT indices: Mortality Index = deaths / accidents × 100 · Injury Index = injured / accidents × 100")

    weather_df = query("Q2 weather", q.Q2_BY_WEATHER, area, year)
    surface_df = query("Q2 surface", q.Q2_BY_SURFACE, area, year)
    lighting_df = query("Q2 lighting", q.Q2_BY_LIGHTING, area, year)

    col_w, col_s = st.columns(2)

    with col_w:
        st.markdown("**Mortality index by weather condition**")
        st.altair_chart(
            alt.Chart(weather_df).mark_bar(color="#d95f02").encode(
                x=alt.X("mortality_index:Q", title="Mortality Index (%)"),
                y=alt.Y("weather:N", sort="-x", title=None),
                tooltip=["weather", "accidents", "mortality_index", "injury_index"]
            ),
            use_container_width=True,
        )

    with col_s:
        st.markdown("**Mortality index by road surface**")
        st.altair_chart(
            alt.Chart(surface_df).mark_bar(color="#7570b3").encode(
                x=alt.X("mortality_index:Q", title="Mortality Index (%)"),
                y=alt.Y("road_surface:N", sort="-x", title=None),
                tooltip=["road_surface", "accidents", "mortality_index", "injury_index"]
            ),
            use_container_width=True,
        )

    st.markdown("**Night vs. Day severity**")
    c1, c2 = st.columns([1, 2])
    with c1:
        st.dataframe(
            lighting_df[["lighting", "accidents", "mortality_index", "injury_index"]],
            hide_index=True,
            use_container_width=True
        )
    with c2:
        st.altair_chart(
            alt.Chart(lighting_df).mark_bar().encode(
                x=alt.X("lighting:N", title=None, axis=alt.Axis(labelAngle=0)),
                y=alt.Y("mortality_index:Q", title="Mortality Index (%)"),
                color=alt.Color("lighting:N", legend=None),
                tooltip=["lighting", "accidents", "mortality_index", "injury_index"]
            ).properties(height=220),
            use_container_width=True,
        )

# ---------------------------------------------------------------- Q3
with tab3:
    st.subheader("Is Rome more dangerous than the rest of Lazio?")
    st.caption("Comparing accident volume against fatal outcomes across Lazio territories.")

    geo_df = query("Q3 geographic", q.Q3_GEOGRAPHIC, area="TRUE", year=year)

    rome_city = geo_df[geo_df["area"] == "Rome (City)"].iloc[0]
    rest_lazio = geo_df[geo_df["area"] != "Rome (City)"]
    rest_mortality = (rest_lazio["deaths"].sum() / rest_lazio["accidents"].sum()) * 100

    m1, m2, m3 = st.columns(3)
    m1.metric("Rome City accidents", f"{int(rome_city['accidents']):,}")
    m2.metric("Rome City mortality index", f"{rome_city['mortality_index']:.2f}%")
    m3.metric("Rest of Lazio mortality index", f"{rest_mortality:.2f}%", f"{rest_mortality - float(rome_city['mortality_index']):+.2f}%")
    col_vol, col_rate = st.columns(2)
    with col_vol:
        st.markdown("**Total accident volume by area**")
        st.altair_chart(
            alt.Chart(geo_df).mark_bar().encode(
                x=alt.X("area:N", sort="-y", title=None, axis=alt.Axis(labelAngle=-25)),
                y=alt.Y("accidents:Q", title="Accidents"),
                tooltip=["area", "accidents", "deaths", "injured"]
            ),
            use_container_width=True,
        )

    with col_rate:
        st.markdown("**Mortality index (% deaths per 100 accidents)**")
        st.altair_chart(
            alt.Chart(geo_df).mark_bar(color="#e7298a").encode(
                x=alt.X("area:N", sort="-y", title=None, axis=alt.Axis(labelAngle=-25)),
                y=alt.Y("mortality_index:Q", title="Mortality Index (%)"),
                tooltip=["area", "mortality_index", "injury_index"]
            ),
            use_container_width=True,
        )

    st.info(
        "💡 **Key Finding:** Rome City concentrates the bulk of accidents (~66% of Lazio), "
        "whereas peripheral provinces (Frosinone, Latina, Viterbo, Rieti) show higher mortality indices "
        "(deaths per 100 accidents) across the observed period."
    )

# ---------------------------------------------------------------- timings (for the measurements)
with st.expander("Query timings"):
    st.caption("Time of the first, uncached run of each query on this page.")
    st.dataframe(
        pd.DataFrame(TIMINGS, columns=["query", "seconds"]).round(4),
        hide_index=True,
        use_container_width=True,
    )
