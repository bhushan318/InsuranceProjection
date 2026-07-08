# KSA Insured Population Projection Lab

## Files
- `app.py` - Streamlit app (all computation happens here)
- `model_core.py` - model engine (projection, Monte Carlo, regional split, export)
- `KSA_Model_Inputs.xlsx` - INPUTS ONLY workbook (data + assumptions)
- `requirements.txt`

## Run locally
```
pip install -r requirements.txt
streamlit run app.py
```
Opens at http://localhost:8501. The app auto-loads `KSA_Model_Inputs.xlsx` if it
sits next to `app.py`; otherwise upload any inputs workbook in the sidebar.

## Workflow
1. Edit blue cells in the inputs workbook (base year, scenario levers, regions,
   MC uncertainty, historical data). You can ADD scenario columns - the app
   detects them automatically.
2. Upload / reload in the app, pick a scenario, optionally override levers with
   the sidebar sliders for quick what-ifs.
3. Review the Monte Carlo fan (with historical back-test points if provided),
   scenario comparison, segment mix, and regional split.
4. Download the full results workbook or the MC percentiles CSV.

## Deploy for colleagues (optional)
Push these files to a GitHub repo and deploy free on Streamlit Community Cloud
(share.streamlit.io) - colleagues then use it in the browser with no installs.
