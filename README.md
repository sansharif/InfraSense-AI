# InfraSense AI

Private 40-hour hackathon prototype. Road image assessment, rule-based maintenance prioritization, Barrie road mapping and compact semantic JSON reports.

## Files

- `app.py`: Streamlit interface.
- `infrasense_core.py`: Gemini assessment, data lookup, priority and report logic.
- `Barrie_Road_Segments.geojson`: official City of Barrie Road Segment data (3,651 features, retrieved December 16, 2026). Source: https://opendata.barrie.ca/datasets/barrie::road-segment. Attribute the City of Barrie and comply with its applicable open-data licence.
- `requirements.txt`: Python dependencies.
- `test_core.py`: offline unit tests.

## Setup

1. Install the dependencies: `pip install -r requirements.txt`.
2. Configure `GEMINI_API_KEY` in an environment variable or private Streamlit Secrets. Do not store it in code, notebooks, screenshots, Git commits or this folder.
3. Run the offline tests: `python test_core.py`.
4. Run the app locally: `streamlit run app.py`. This starts a local Streamlit server.

In Google Colab, retrieve credentials with `google.colab.userdata.get("GEMINI_API_KEY")` and set the environment variable only in the runtime. Verify the application with Streamlit AppTest before choosing a private development preview or deployment route.

## Limitations

The app uses Gemini 3.5 Flash-Lite. Its map draws the official Barrie road network directly, without external basemap tile requests. Images are transmitted to Gemini only when the user selects Analyze. The report-size metric compares the original uploaded image against the exact exported compact JSON, not the initial API request. A manually linked road location is self-reported, not independently verified. Demo photographs do not become verified defects. Output is preliminary visual screening, and no maintenance orders are issued. The app does not persist raw photos or reports outside the session. Provider-side processing and retention are governed by the provider's terms.
