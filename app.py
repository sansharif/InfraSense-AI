"""InfraSense AI — private hackathon prototype."""
import os
from pathlib import Path

import folium
import pandas as pd
import streamlit as st
from google import genai
from streamlit.components.v1 import html

from infrasense_core import (
    MODEL, assess_image, build_report, compact_bytes, load_roads,
    payload_metrics, road_label, road_name, validate_image,
)

st.set_page_config(page_title="InfraSense AI", page_icon="🛣️", layout="wide")
st.title("InfraSense AI")
st.caption("AI-assisted road inspection · Barrie open road data · Semantic reports")
st.info("Prototype for preliminary visual screening. No municipal connection, independent location verification, or automatic work orders.")


@st.cache_data(show_spinner=False)
def get_roads():
    return load_roads(Path(__file__).with_name("Barrie_Road_Segments.geojson"))


@st.cache_data(show_spinner=False)
def map_html(context_features, features, selected_id):
    # Use only municipal vector data. No requests to public basemap tile servers.
    m = folium.Map(tiles=None, zoom_start=13, control_scale=True)
    folium.GeoJson(
        {
            "type": "FeatureCollection",
            "features": [
                {"type": "Feature", "properties": {}, "geometry": f["geometry"]}
                for f in context_features
            ],
        },
        name="Barrie road network",
        style_function=lambda f: {"color": "#B8C2CC", "weight": 2, "opacity": 0.75},
        smooth_factor=1,
    ).add_to(m)
    layer = folium.GeoJson(
        {"type": "FeatureCollection", "features": features},
        style_function=lambda f: {
            "color": "#1565C0" if int(f["properties"]["OBJECTID"]) == selected_id
            else "#94A3B8",
            "weight": 7 if int(f["properties"]["OBJECTID"]) == selected_id else 3,
            "opacity": 0.95,
        },
        tooltip=folium.GeoJsonTooltip(
            fields=["LABEL", "OBJECTID", "SPEED_LIMIT"],
            aliases=["Road", "Segment ID", "Speed limit (km/h)"],
        ),
    ).add_to(m)
    m.fit_bounds(layer.get_bounds())
    return m.get_root().render()


def get_key():
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"]
    try:
        return st.secrets.get("GEMINI_API_KEY")
    except (FileNotFoundError, KeyError):
        return None
    except Exception:
        # Some deployments raise a Streamlit-specific no-secrets exception.
        return None


try:
    roads = get_roads()
except (OSError, ValueError, KeyError):
    st.error("Road data could not load. Keep Barrie_Road_Segments.geojson beside app.py.")
    st.stop()

if "reports" not in st.session_state:
    st.session_state.reports = []

left, right = st.columns([0.95, 1.3], gap="large")
with left:
    st.subheader("1 Select a road")
    names = sorted({road_name(f) for f in roads.values()}, key=str.casefold)
    default = next((i for i, n in enumerate(names) if n.casefold() == "bayfield st"), 0)
    name = st.selectbox("Search road name", names, index=default)
    matches = [f for f in roads.values() if road_name(f) == name]
    ids = [int(f["properties"]["OBJECTID"]) for f in matches]
    selected_id = st.selectbox("Road segment", ids, format_func=lambda ident: road_label(roads[ident]))
    selected = roads[selected_id]
    p = selected["properties"]
    st.caption(f"Road class: {p.get('ROADCLASS') or 'Not listed'} · Posted speed: {p.get('SPEED_LIMIT') if p.get('SPEED_LIMIT') is not None else 'Not listed'} km/h")
    mode = st.radio(
        "Location association", ["Demo / location unverified", "I took or verified this photo at the selected road"],
    )
    confirmed = mode.startswith("I took")
    if not confirmed:
        st.caption("The road is selected for demonstration only; a defect will not be attributed to it.")
    st.subheader("2 Upload an inspection image")
    upload = st.file_uploader("Road photograph (JPG or PNG, max 10 MB)", type=["jpg", "jpeg", "png"])
    image = None
    image_bytes = None
    if upload is not None:
        try:
            image_bytes = upload.getvalue()
            image = validate_image(image_bytes)
            st.image(image, caption="Uploaded inspection photo", use_container_width=True)
        except Exception:
            st.error("Could not read the image. Use a valid JPG or PNG within the size limit.")
    consent = st.checkbox("I have permission to use this image and it does not contain identifiable people, licence plates, or other sensitive details.")
    st.caption("Clicking Analyze sends image pixels to Gemini for processing. Reports are kept only for this session unless you export them.")
    analyze = st.button("Analyze road image", type="primary", disabled=(image is None or not consent))

with right:
    st.subheader("Barrie road map")
    st.caption(f"{len(roads):,} road segments in the downloaded dataset · selected segment {selected_id}")
    try:
        html(map_html(list(roads.values()), matches, selected_id), height=430)
    except Exception:
        st.warning("Map unavailable. The road selector and assessment remain usable.")
    st.markdown(f"[Source: City of Barrie Road Segment open data](https://opendata.barrie.ca/datasets/barrie::road-segment)")
    st.caption("Tile-free map using the official Barrie road network. The blue line is a road segment, not a verified defect location.")

if analyze and image is not None and consent:
    key = get_key()
    if not key:
        st.error("Gemini API key not configured. Set GEMINI_API_KEY in the server environment or Streamlit Secrets.")
    else:
        with st.spinner("Analyzing the image and validating the report…"):
            try:
                assessment, latency = assess_image(genai.Client(api_key=key), image)
                report = build_report(assessment, image_bytes, upload.name, selected, confirmed, latency)
                st.session_state.reports.append(report)
                st.success("Assessment completed. Review the preliminary result below.")
            except Exception as exc:
                code = getattr(exc, "code", None)
                st.error(f"Assessment unavailable{f' (API status {code})' if isinstance(code, int) else ''}. Check the API configuration or try again. No finding was recorded.")

st.divider()
st.subheader("3 Assessment and semantic report")
if not st.session_state.reports:
    st.caption("Upload and analyze a photo to see the preliminary finding, payload metrics and JSON report.")
else:
    latest = st.session_state.reports[-1]
    metrics = payload_metrics(latest)
    if latest["location_status"] == "demo_unverified":
        st.warning("Demo photograph. No actual road defect is verified in Barrie.")
    else:
        st.info("Road location is user-reported, not independently verified.")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Defect type", latest["defect_type"].replace("_", " ").title())
    m2.metric("Tentative severity", latest["severity"].title())
    m3.metric("Preliminary priority", latest["priority"])
    m4.metric("Analysis time", f"{latest['analysis_seconds']:.2f} s")
    st.write("**Observation:**", latest["observation"])
    st.write("**Rationale:**", latest["rationale"])
    st.write("**Suggested follow-up:**", latest["follow_up"])
    if latest["review_required"]:
        st.warning("Human review required. AI output is not an engineering diagnosis.")

    st.markdown("#### Semantic payload efficiency")
    a, b, c, d = st.columns(4)
    a.metric("Original image", f"{metrics['original']:,} B")
    b.metric("Compact JSON", f"{metrics['compact']:,} B")
    c.metric("Payload reduction", f"{metrics['reduction']:.2f}%")
    d.metric("Size ratio", f"{metrics['ratio']:.2f}×")
    st.caption("Comparison measures the downstream JSON payload against the original image bytes, not the initial cloud image upload.")
    st.download_button(
        "Download semantic report", data=compact_bytes(latest),
        file_name=f"infrasense_{latest['report_id']}.json",
        mime="application/json",
    )
    with st.expander("View structured report"):
        st.json(latest)

    with st.expander("Session inspection history"):
        st.dataframe(pd.DataFrame([
            {
                "Road (user-reported)": r["road_name"],
                "Demo road": r["demo_road_name"],
                "Defect": r["defect_type"],
                "Severity": r["severity"],
                "Priority": r["priority"],
                "Review required": r["review_required"],
                "Location status": r["location_status"],
            }
            for r in reversed(st.session_state.reports)
        ]), use_container_width=True, hide_index=True)
        if st.button("Clear session reports"):
            st.session_state.reports = []
            st.rerun()
