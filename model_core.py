"""Core engine for the KSA insured population model.
Loads an inputs workbook, runs deterministic scenarios, Monte Carlo, and
regional allocation. Kept free of Streamlit so it can be tested / reused.
"""
from io import BytesIO
import numpy as np
import pandas as pd


# ---------------- input loading ----------------
def load_inputs(file) -> dict:
    xl = pd.ExcelFile(file)

    base_df = xl.parse("Base_Year", skiprows=2)
    base = dict(zip(base_df["Parameter"], base_df["Value"]))
    base["base_year"] = int(base["base_year"])
    base["horizon_years"] = int(base["horizon_years"])

    sc = xl.parse("Scenarios", skiprows=2).set_index("Parameter")
    scenarios = {col: sc[col].to_dict() for col in sc.columns}

    rg = xl.parse("Regions", skiprows=2).dropna(subset=["Region", "Share_2025"])
    rg = rg[pd.to_numeric(rg["Share_2025"], errors="coerce").notna()].reset_index(drop=True)

    mc_df = xl.parse("MC_Params", skiprows=2)
    mc = dict(zip(mc_df["Parameter"], mc_df["Value"]))

    hist = None
    if "Historical" in xl.sheet_names:
        hist = xl.parse("Historical", skiprows=2).dropna(subset=["Total_Insured_M"])
        hist = hist[pd.to_numeric(hist["Total_Insured_M"], errors="coerce").notna()]
        if len(hist) == 0:
            hist = None

    return {"base": base, "scenarios": scenarios, "regions": rg, "mc": mc, "hist": hist}


# ---------------- deterministic projection ----------------
def project(base: dict, lev: dict) -> pd.DataFrame:
    y0, H = base["base_year"], base["horizon_years"]
    years = np.arange(y0, y0 + H + 1)
    rs0 = base["saudi_dependents"] / base["saudi_workers"]
    rn0 = base["nonsaudi_dependents"] / base["nonsaudi_workers"]
    rows = []
    for t, y in enumerate(years):
        f = t / H
        sw = base["saudi_workers"] * (1 + lev["saudi_growth"]) ** t
        nw = base["nonsaudi_workers"] * (1 + lev["nonsaudi_growth"]) ** t
        rs = rs0 + (lev["saudi_dep_ratio_end"] - rs0) * f
        rn = rn0 + (lev["nonsaudi_dep_ratio_end"] - rn0) * f
        comp = base["base_compliance"] + (lev["compliance_end"] - base["base_compliance"]) * f
        ds, de, dt = lev["domestic_start"], lev["domestic_end"], lev["domestic_target_m"]
        dom = 0.0 if y < ds else (dt if y >= de else dt * (y - ds + 1) / (de - ds + 1))
        # public-sector inclusion (policy switch; 0 = status quo, free MOH care)
        pi_end = lev.get("public_inclusion_end", 0.0)
        pi_start = lev.get("public_inclusion_start", y0 + H + 1)
        pw = base.get("saudi_public_employees_m", 0.0) * (1 + base.get("public_growth", 0.0)) ** t
        ramp = 0.0 if y < pi_start else min(1.0, (y - pi_start + 1) / max(1, (y0 + H) - pi_start + 1))
        pub = pw * (1 + base.get("public_dep_ratio", 0.0)) * pi_end * ramp
        up = comp / base["base_compliance"]
        rows.append({
            "Year": int(y),
            "Saudi_Workers": sw * up, "Saudi_Dependents": sw * rs * up,
            "NonSaudi_Workers": nw * up, "NonSaudi_Dependents": nw * rn * up,
            "Domestic_Workers": dom * up, "Public_Sector": pub, "Compliance": comp,
            "Total": (sw * (1 + rs) + nw * (1 + rn) + dom) * up + pub,
        })
    return pd.DataFrame(rows)


def run_scenarios(base: dict, scenarios: dict) -> dict:
    return {name: project(base, lev) for name, lev in scenarios.items()}


# ---------------- Monte Carlo ----------------
def monte_carlo(base: dict, lev: dict, mc: dict, n_sims=None) -> pd.DataFrame:
    n = int(n_sims or mc.get("n_sims", 5000))
    seed = mc.get("seed")
    rng = np.random.default_rng(int(seed) if seed == seed and seed not in (None, "") else None)
    H = base["horizon_years"]
    years = np.arange(base["base_year"], base["base_year"] + H + 1)

    g_s = rng.normal(lev["saudi_growth"], mc["sd_saudi_growth"], n)
    g_n = rng.normal(lev["nonsaudi_growth"], mc["sd_nonsaudi_growth"], n)
    rs_e = np.maximum(0.5, rng.normal(lev["saudi_dep_ratio_end"], mc["sd_saudi_ratio"], n))
    rn_e = np.maximum(0.03, rng.normal(lev["nonsaudi_dep_ratio_end"], mc["sd_nonsaudi_ratio"], n))
    hw = mc["compliance_halfwidth"]
    comp_e = np.clip(rng.uniform(lev["compliance_end"] - hw, lev["compliance_end"] + hw, n), 0.9, 1.0)
    dt = lev["domestic_target_m"]
    dom_t = rng.triangular(dt * mc["domestic_lo_mult"], dt, dt * mc["domestic_hi_mult"], n) if dt > 0 else np.zeros(n)

    rs0 = base["saudi_dependents"] / base["saudi_workers"]
    rn0 = base["nonsaudi_dependents"] / base["nonsaudi_workers"]
    t = np.arange(H + 1)
    f = t / H
    sw = base["saudi_workers"] * (1 + g_s[:, None]) ** t
    nw = base["nonsaudi_workers"] * (1 + g_n[:, None]) ** t
    rs = rs0 + (rs_e[:, None] - rs0) * f
    rn = rn0 + (rn_e[:, None] - rn0) * f
    comp = base["base_compliance"] + (comp_e[:, None] - base["base_compliance"]) * f
    ds, de = lev["domestic_start"], lev["domestic_end"]
    ramp = np.clip((years - ds + 1) / (de - ds + 1), 0, 1) * (years >= ds)
    dom = dom_t[:, None] * ramp
    # public-sector inclusion with uncertainty on the achieved share
    pi_end = lev.get("public_inclusion_end", 0.0)
    pi_start = lev.get("public_inclusion_start", years[-1] + 1)
    if pi_end > 0:
        pi_s = np.clip(rng.triangular(pi_end * 0.6, pi_end, min(1.0, pi_end * 1.4), n), 0, 1)
    else:
        pi_s = np.zeros(n)
    pw = base.get("saudi_public_employees_m", 0.0) * (1 + base.get("public_growth", 0.0)) ** t
    pub_ramp = np.clip((years - pi_start + 1) / max(1, years[-1] - pi_start + 1), 0, 1) * (years >= pi_start)
    pub = pi_s[:, None] * pw * (1 + base.get("public_dep_ratio", 0.0)) * pub_ramp
    totals = (sw * (1 + rs) + nw * (1 + rn) + dom) * (comp / base["base_compliance"]) + pub

    out = pd.DataFrame({"Year": years.astype(int)})
    for p in (5, 25, 50, 75, 95):
        out[f"P{p}"] = np.percentile(totals, p, axis=0)
    out["Mean"] = totals.mean(axis=0)
    return out


# ---------------- regional allocation ----------------
def regional(total: pd.Series, years: pd.Series, regions: pd.DataFrame, base_year: int) -> pd.DataFrame:
    t = (years - base_year).values
    raw = np.maximum(0, regions["Share_2025"].values[:, None]
                     + (regions["Drift_pp_per_year"].values[:, None] / 100) * t)
    shares = raw / raw.sum(axis=0)
    df = pd.DataFrame(shares * total.values, index=regions["Region"], columns=years.astype(int))
    return df


# ---------------- results workbook for download ----------------
def results_workbook(det: dict, mc_df: pd.DataFrame, reg_df: pd.DataFrame, inputs: dict) -> bytes:
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        summary = pd.DataFrame({"Year": next(iter(det.values()))["Year"]})
        for name, df in det.items():
            summary[name] = df["Total"].round(3)
        summary.to_excel(w, sheet_name="Scenario_Totals", index=False)
        for name, df in det.items():
            df.round(4).to_excel(w, sheet_name=f"Detail_{name[:24]}", index=False)
        mc_df.round(3).to_excel(w, sheet_name="MonteCarlo_Percentiles", index=False)
        reg_df.round(3).to_excel(w, sheet_name="Regional_Split")
        pd.DataFrame(list(inputs["base"].items()), columns=["Parameter", "Value"]).to_excel(w, sheet_name="Inputs_BaseYear", index=False)
        pd.DataFrame(inputs["scenarios"]).to_excel(w, sheet_name="Inputs_Scenarios")
    return buf.getvalue()
