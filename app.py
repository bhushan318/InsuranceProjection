"""KSA Insured Population Projection - Streamlit app.
Run:  streamlit run app.py
Inputs come from KSA_Model_Inputs.xlsx (upload in the sidebar, or keep the
file next to app.py to auto-load).
"""
import os
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import model_core as m

GREEN, LEAF, AMBER, CLAY = "#0B3D2E", "#178A5A", "#D9A62E", "#B3543B"

st.set_page_config(page_title="KSA Insured Population Model", layout="wide", page_icon=None)

st.markdown(
    f"""<div style="background:{GREEN};padding:18px 24px;border-radius:12px;color:white">
    <div style="font-size:11px;letter-spacing:2px;color:{AMBER};font-weight:700">
    KINGDOM OF SAUDI ARABIA · HEALTH INSURANCE MARKET</div>
    <div style="font-size:24px;font-weight:800">Insured Population Projection Lab</div>
    </div>""",
    unsafe_allow_html=True,
)

# ---------------- sidebar: inputs ----------------
st.sidebar.header("1 · Input file")
up = st.sidebar.file_uploader("Upload KSA_Model_Inputs.xlsx", type=["xlsx"])
src = up if up is not None else ("KSA_Model_Inputs.xlsx" if os.path.exists("KSA_Model_Inputs.xlsx") else None)
if src is None:
    st.info("Upload the inputs workbook in the sidebar to begin (or place KSA_Model_Inputs.xlsx next to app.py).")
    st.stop()

try:
    inputs = m.load_inputs(src)
except Exception as e:
    st.error(f"Could not parse the inputs file: {e}")
    st.stop()

base, scenarios, regions, mcp = inputs["base"], inputs["scenarios"], inputs["regions"], inputs["mc"]

st.sidebar.header("2 · Experiment")
scen_name = st.sidebar.selectbox("Scenario (for Monte Carlo & regions)", list(scenarios.keys()))
n_sims = st.sidebar.slider("Monte Carlo simulations", 1000, 20000, int(mcp.get("n_sims", 5000)), step=1000)

st.sidebar.header("3 · What-if overrides (optional)")
lev = dict(scenarios[scen_name])
with st.sidebar.expander("Override levers for this run"):
    lev["saudi_growth"] = st.slider("Saudi worker growth (%/yr)", 0.0, 8.0, float(lev["saudi_growth"]) * 100, 0.25) / 100
    lev["nonsaudi_growth"] = st.slider("Non-Saudi worker growth (%/yr)", -2.0, 7.0, float(lev["nonsaudi_growth"]) * 100, 0.25) / 100
    lev["saudi_dep_ratio_end"] = st.slider("Saudi dep. ratio (end year)", 0.9, 1.5, float(lev["saudi_dep_ratio_end"]), 0.01)
    lev["nonsaudi_dep_ratio_end"] = st.slider("Non-Saudi dep. ratio (end year)", 0.05, 0.5, float(lev["nonsaudi_dep_ratio_end"]), 0.01)
    lev["compliance_end"] = st.slider("Compliance (end year)", 0.95, 1.0, float(lev["compliance_end"]), 0.005)
    lev["domestic_target_m"] = st.slider("Domestic-worker mandate (M)", 0.0, 3.0, float(lev["domestic_target_m"]), 0.1)
    lev["public_inclusion_end"] = st.slider(
        "Public-sector inclusion by end year (% of public employees + deps moved into insured pool)",
        0.0, 100.0, float(lev.get("public_inclusion_end", 0.0)) * 100, 5.0) / 100

# ---------------- compute ----------------
det_all = m.run_scenarios(base, scenarios)          # file scenarios as-is
det_run = m.project(base, lev)                      # possibly overridden run
mc_df = m.monte_carlo(base, lev, mcp, n_sims=n_sims)
reg_df = m.regional(det_run["Total"], det_run["Year"], regions, base["base_year"])
end_y = int(det_run["Year"].iloc[-1])

k1, k2, k3, k4 = st.columns(4)
k1.metric(f"{end_y} — your run", f"{det_run['Total'].iloc[-1]:.1f}M")
k2.metric(f"{end_y} — MC median", f"{mc_df['P50'].iloc[-1]:.1f}M")
k3.metric("90% range (P5–P95)", f"{mc_df['P5'].iloc[-1]:.1f}–{mc_df['P95'].iloc[-1]:.1f}M")
cagr = (det_run["Total"].iloc[-1] / det_run["Total"].iloc[0]) ** (1 / base["horizon_years"]) - 1
k4.metric("CAGR", f"{cagr*100:.1f}%")

tab1, tab2, tab3, tab4 = st.tabs(["Monte Carlo fan", "Scenarios", "Regions", "Data & download"])

# ---------------- tab 1: fan ----------------
with tab1:
    fig = go.Figure()
    yrs = mc_df["Year"]
    fig.add_scatter(x=yrs, y=mc_df["P95"], line=dict(width=0), showlegend=False, hoverinfo="skip")
    fig.add_scatter(x=yrs, y=mc_df["P5"], fill="tonexty", fillcolor="rgba(23,138,90,0.14)",
                    line=dict(width=0), name="P5–P95 (pessimistic ↔ optimistic)")
    fig.add_scatter(x=yrs, y=mc_df["P75"], line=dict(width=0), showlegend=False, hoverinfo="skip")
    fig.add_scatter(x=yrs, y=mc_df["P25"], fill="tonexty", fillcolor="rgba(23,138,90,0.30)",
                    line=dict(width=0), name="P25–P75 (likely)")
    fig.add_scatter(x=yrs, y=mc_df["P50"], line=dict(color=GREEN, dash="dash", width=2), name="Median")
    fig.add_scatter(x=det_run["Year"], y=det_run["Total"], line=dict(color=AMBER, width=3.5), name="Your run")
    if inputs["hist"] is not None:
        fig.add_scatter(x=inputs["hist"]["Year"], y=inputs["hist"]["Total_Insured_M"],
                        mode="markers", marker=dict(color=CLAY, size=9, symbol="diamond"), name="Historical")
    fig.update_layout(height=460, template="plotly_white", yaxis_title="Insured (millions)",
                      legend=dict(orientation="h", y=1.08), margin=dict(t=30, b=10))
    st.plotly_chart(fig, use_container_width=True)
    st.caption(f"{n_sims:,} simulations around the '{scen_name}' levers"
               + (" (with your overrides)" if lev != scenarios[scen_name] else "")
               + ". Uncertainty parameters come from the MC_Params sheet.")

# ---------------- tab 2: scenarios ----------------
with tab2:
    c1, c2 = st.columns([3, 2])
    with c1:
        fig2 = go.Figure()
        colors = [GREEN, LEAF, CLAY, AMBER, "#6B7A72"]
        for i, (name, df) in enumerate(det_all.items()):
            fig2.add_scatter(x=df["Year"], y=df["Total"], name=name,
                             line=dict(color=colors[i % len(colors)], width=3))
        fig2.update_layout(height=420, template="plotly_white", yaxis_title="Insured (millions)",
                           legend=dict(orientation="h", y=1.1), margin=dict(t=30, b=10))
        st.plotly_chart(fig2, use_container_width=True)
    with c2:
        seg = det_run[["Year", "Saudi_Workers", "Saudi_Dependents", "NonSaudi_Workers",
                       "NonSaudi_Dependents", "Domestic_Workers", "Public_Sector"]]
        fig3 = go.Figure()
        for col, color in [("NonSaudi_Workers", GREEN), ("NonSaudi_Dependents", LEAF),
                           ("Saudi_Workers", AMBER), ("Saudi_Dependents", "#E8C46B"),
                           ("Domestic_Workers", CLAY), ("Public_Sector", "#5B7FA6")]:
            fig3.add_bar(x=seg["Year"], y=seg[col], name=col.replace("_", " "), marker_color=color)
        fig3.update_layout(barmode="stack", height=420, template="plotly_white",
                           yaxis_title="Millions", legend=dict(orientation="h", y=1.15),
                           margin=dict(t=30, b=10), title="Segment mix — your run")
        st.plotly_chart(fig3, use_container_width=True)

# ---------------- tab 3: regions ----------------
with tab3:
    c1, c2 = st.columns([3, 2])
    with c1:
        top = reg_df.loc[reg_df[end_y].sort_values(ascending=False).index]
        fig4 = go.Figure()
        palette = [GREEN, LEAF, AMBER, CLAY, "#8FB3A5"]
        shown = 0
        other = np.zeros(len(reg_df.columns))
        for name, row in top.iterrows():
            if shown < 4:
                fig4.add_scatter(x=list(reg_df.columns), y=row.values, stackgroup="r",
                                 name=name, line=dict(width=0.5, color=palette[shown]))
                shown += 1
            else:
                other = other + row.values
        fig4.add_scatter(x=list(reg_df.columns), y=other, stackgroup="r",
                         name="Other regions", line=dict(width=0.5, color="#C9D6CF"))
        fig4.update_layout(height=430, template="plotly_white", yaxis_title="Insured (millions)",
                           legend=dict(orientation="h", y=1.1), margin=dict(t=30, b=10))
        st.plotly_chart(fig4, use_container_width=True)
    with c2:
        tbl = pd.DataFrame({
            "Region": reg_df.index,
            f"{base['base_year']} (M)": reg_df.iloc[:, 0].round(2).values,
            f"{end_y} (M)": reg_df[end_y].round(2).values,
        }).sort_values(f"{end_y} (M)", ascending=False).reset_index(drop=True)
        tbl[f"P5–P95 {end_y}"] = [
            f"{mc_df['P5'].iloc[-1] * s:.1f}–{mc_df['P95'].iloc[-1] * s:.1f}"
            for s in (reg_df[end_y] / reg_df[end_y].sum()).loc[tbl["Region"]].values
        ]
        st.dataframe(tbl, use_container_width=True, height=430, hide_index=True)
    st.caption("National total allocated by drifting, auto-normalized shares from the Regions sheet. "
               "Regional bands assume regions move with the national cycle.")

# ---------------- tab 4: data & download ----------------
with tab4:
    st.subheader("Monte Carlo percentiles")
    st.dataframe(mc_df.round(2), use_container_width=True, hide_index=True)
    st.subheader("Your run — detail")
    st.dataframe(det_run.round(3), use_container_width=True, hide_index=True)

    det_export = dict(det_all)
    det_export[f"{scen_name}_run" if lev != scenarios[scen_name] else scen_name] = det_run
    xls_bytes = m.results_workbook(det_export, mc_df, reg_df, inputs)
    c1, c2 = st.columns(2)
    c1.download_button("Download results (Excel)", xls_bytes,
                       "KSA_Projection_Results.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       use_container_width=True)
    c2.download_button("Download MC percentiles (CSV)", mc_df.to_csv(index=False).encode(),
                       "mc_percentiles.csv", "text/csv", use_container_width=True)
