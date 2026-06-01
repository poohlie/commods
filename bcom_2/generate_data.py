"""Generates synthetic BCOM daily data from 01/04/2025 to 31/05/2026."""
import calendar
import pandas as pd
import numpy as np
from datetime import date

np.random.seed(42)

dates = pd.bdate_range(start="2025-04-01", end="2026-05-31").date

# Period drift overrides to make data tell a coherent story
# Keys: (year, quarter) where Q1=Apr-Jun, Q2=Jul-Sep, Q3=Oct-Dec, Q4=Jan-Mar
PERIOD_DRIFTS = {
    # FY25/26 Q1 (Apr-Jun 2025): energy weak, PM strong
    (2025, 1): {"PRECIOUS METALS": 0.0008, "ENERGY": -0.0004, "AGRICULTURE": 0.0001,
                "INDUSTRIAL METALS": 0.0002, "LIVESTOCK": 0.0001},
    # FY25/26 Q2 (Jul-Sep 2025): agriculture gains, energy continues weak
    (2025, 2): {"PRECIOUS METALS": 0.0004, "ENERGY": -0.0003, "AGRICULTURE": 0.0005,
                "INDUSTRIAL METALS": 0.0001, "LIVESTOCK": 0.0002},
    # FY25/26 Q3 (Oct-Dec 2025): natural gas picks up, mixed otherwise
    (2025, 3): {"PRECIOUS METALS": 0.0003, "ENERGY": 0.0002, "AGRICULTURE": 0.0001,
                "INDUSTRIAL METALS": 0.0001, "LIVESTOCK": 0.0000},
    # FY25/26 Q4 (Jan-Mar 2026): PM rally on geopolitics, energy recovery
    (2026, 4): {"PRECIOUS METALS": 0.0010, "ENERGY": 0.0005, "AGRICULTURE": 0.0001,
                "INDUSTRIAL METALS": 0.0003, "LIVESTOCK": 0.0001},
    # FY26/27 Q1 start (Apr-May 2026)
    (2026, 1): {"PRECIOUS METALS": 0.0006, "ENERGY": 0.0003, "AGRICULTURE": 0.0002,
                "INDUSTRIAL METALS": 0.0002, "LIVESTOCK": 0.0001},
}

CONSTITUENT_DRIFTS = {
    # Q4 FY25/26: gold & silver lead precious metals
    (2026, 4): {"GOLD": 0.0012, "SILVER": 0.0014, "NATURAL GAS": 0.0008,
                "WTI CRUDE OIL": 0.0004, "BRENT CRUDE OIL": 0.0004,
                "CORN": 0.0002, "SOYBEANS": 0.0001, "COPPER": 0.0004},
}

def get_fy_quarter(d):
    m = d.month
    if m >= 4:
        fy_start_year = d.year
        if m <= 6:
            q = 1
        elif m <= 9:
            q = 2
        else:
            q = 3
    else:
        fy_start_year = d.year - 1
        q = 4
    return fy_start_year, q


def next_quarterly_maturity(d, offset=0):
    m, y = d.month, d.year
    if m <= 3:
        mat_m, mat_y = 3, y
    elif m <= 6:
        mat_m, mat_y = 6, y
    elif m <= 9:
        mat_m, mat_y = 9, y
    else:
        mat_m, mat_y = 12, y
    for _ in range(offset):
        if mat_m == 12:
            mat_m, mat_y = 3, mat_y + 1
        elif mat_m == 3:
            mat_m, mat_y = 6, mat_y
        elif mat_m == 6:
            mat_m, mat_y = 9, mat_y
        else:
            mat_m, mat_y = 12, mat_y
    return date(mat_y, mat_m, calendar.monthrange(mat_y, mat_m)[1])


STRUCTURE = {
    "PRECIOUS METALS": {
        "ticker": "BCOMPRTR", "base_weight": 0.175, "vol": 0.010,
        "constituents": {
            "GOLD":   {"ticker": "BCOMGCTR", "base_weight": 0.125, "vol": 0.008, "contracts": [123456, 234567]},
            "SILVER": {"ticker": "BCOMNATR", "base_weight": 0.050, "vol": 0.014, "contracts": [345678]},
        },
    },
    "ENERGY": {
        "ticker": "BCOMENTR", "base_weight": 0.280, "vol": 0.015,
        "constituents": {
            "WTI CRUDE OIL":     {"ticker": "BCOMCLTR", "base_weight": 0.075, "vol": 0.016, "contracts": [456789]},
            "BRENT CRUDE OIL":   {"ticker": "BCOMCOTR", "base_weight": 0.070, "vol": 0.015, "contracts": [567890]},
            "NATURAL GAS":       {"ticker": "BCOMNGTR", "base_weight": 0.080, "vol": 0.026, "contracts": [678901]},
            "ULS DIESEL":        {"ticker": "BCOMHOTR", "base_weight": 0.030, "vol": 0.013, "contracts": [789012]},
            "UNLEADED GASOLINE": {"ticker": "BCOMRBTR", "base_weight": 0.025, "vol": 0.014, "contracts": [890123]},
        },
    },
    "AGRICULTURE": {
        "ticker": "BCOMAGTR", "base_weight": 0.245, "vol": 0.010,
        "constituents": {
            "CORN":        {"ticker": "BCOMCNTR", "base_weight": 0.055, "vol": 0.013, "contracts": [901234]},
            "SOYBEANS":    {"ticker": "BCOMSBTR", "base_weight": 0.055, "vol": 0.012, "contracts": [912345]},
            "SOYBEAN OIL": {"ticker": "BCOMBOTR", "base_weight": 0.030, "vol": 0.013, "contracts": [923456]},
            "WHEAT":       {"ticker": "BCOMWHTR", "base_weight": 0.030, "vol": 0.015, "contracts": [934567]},
            "SUGAR":       {"ticker": "BCOMSUTR", "base_weight": 0.030, "vol": 0.014, "contracts": [945678]},
            "COFFEE":      {"ticker": "BCOMKCTR", "base_weight": 0.025, "vol": 0.016, "contracts": [956789]},
            "COTTON":      {"ticker": "BCOMCTTR", "base_weight": 0.020, "vol": 0.014, "contracts": [967890]},
        },
    },
    "INDUSTRIAL METALS": {
        "ticker": "BCOMIMTR", "base_weight": 0.175, "vol": 0.010,
        "constituents": {
            "COPPER":   {"ticker": "BCOMHGTR", "base_weight": 0.075, "vol": 0.011, "contracts": [978901]},
            "ALUMINUM": {"ticker": "BCOMLATR", "base_weight": 0.045, "vol": 0.010, "contracts": [989012]},
            "ZINC":     {"ticker": "BCOMZSTR", "base_weight": 0.030, "vol": 0.012, "contracts": [990123]},
            "NICKEL":   {"ticker": "BCOMLNTR", "base_weight": 0.025, "vol": 0.015, "contracts": [991234]},
        },
    },
    "LIVESTOCK": {
        "ticker": "BCOMLVTR", "base_weight": 0.065, "vol": 0.007,
        "constituents": {
            "LIVE CATTLE": {"ticker": "BCOMFCTR", "base_weight": 0.040, "vol": 0.007, "contracts": [992345]},
            "LEAN HOGS":   {"ticker": "BCOMLETR", "base_weight": 0.025, "vol": 0.012, "contracts": [993456]},
        },
    },
}

rows = []

for d in dates:
    date_str = d.strftime("%d/%m/%Y")
    fy_yr, q = get_fy_quarter(d)
    period_key = (fy_yr if q >= 1 else fy_yr, q)
    # Map calendar year of the date for period lookup
    cal_yr = d.year
    lookup_key = (cal_yr if d.month >= 4 else cal_yr, q)
    # Simplified: use fy_yr for the key
    p_drifts = PERIOD_DRIFTS.get((fy_yr, q), {})
    c_drifts = CONSTITUENT_DRIFTS.get((fy_yr, q), {})

    comp_results = {}
    for comp_name, comp_data in STRUCTURE.items():
        comp_drift_adj = p_drifts.get(comp_name, 0.0)
        cons_results = {}
        for cons_name, cons_data in comp_data["constituents"].items():
            cons_drift_adj = c_drifts.get(cons_name, comp_drift_adj)
            daily_ret = np.random.normal(cons_drift_adj, cons_data["vol"])
            w_noise = np.random.normal(0, cons_data["base_weight"] * 0.015)
            daily_w = max(0.001, cons_data["base_weight"] + w_noise)
            cons_results[cons_name] = {
                "return": daily_ret,
                "weight": daily_w,
                "contribution": daily_ret * daily_w,
                "ticker": cons_data["ticker"],
                "contracts": cons_data["contracts"],
            }

        total_contrib = sum(v["contribution"] for v in cons_results.values())
        w_noise_comp = np.random.normal(0, comp_data["base_weight"] * 0.01)
        comp_w = max(0.01, comp_data["base_weight"] + w_noise_comp)
        comp_ret = total_contrib / comp_w

        comp_results[comp_name] = {
            "ticker": comp_data["ticker"],
            "return": comp_ret,
            "weight": comp_w,
            "contribution": total_contrib,
            "constituents": cons_results,
        }

    index_return = sum(v["contribution"] for v in comp_results.values())

    # Index-level row
    rows.append({
        "INDEX": "BCOMTRCUST", "DATE": date_str, "DATA_TYPE": "RETURN",
        "GS_CONS_CODE": "Not Applicable", "GS_COMP_CODE": "Not Applicable",
        "TIMESPAN": "1D", "AGG_VALUE": round(index_return, 9),
        "GS_MATURITY_DT": "", "GS_SEC_ID": "",
    })

    for comp_name, comp_info in comp_results.items():
        for dtype, val in [
            ("WEIGHT", comp_info["weight"]),
            ("RETURN", comp_info["return"]),
            ("CONTRIBUTION", comp_info["contribution"]),
        ]:
            rows.append({
                "INDEX": comp_info["ticker"], "DATE": date_str, "DATA_TYPE": dtype,
                "GS_CONS_CODE": comp_name, "GS_COMP_CODE": comp_name,
                "TIMESPAN": "1D", "AGG_VALUE": round(val, 9),
                "GS_MATURITY_DT": "", "GS_SEC_ID": "",
            })

        for cons_name, cons_info in comp_info["constituents"].items():
            contracts = cons_info["contracts"]
            ticker = cons_info["ticker"]

            if len(contracts) == 1:
                mat_str = next_quarterly_maturity(d).strftime("%d/%m/%Y")
                sec_id = float(contracts[0])
                for dtype, val in [
                    ("WEIGHT", cons_info["weight"]),
                    ("RETURN", cons_info["return"]),
                    ("CONTRIBUTION", cons_info["contribution"]),
                ]:
                    rows.append({
                        "INDEX": ticker, "DATE": date_str, "DATA_TYPE": dtype,
                        "GS_CONS_CODE": cons_name, "GS_COMP_CODE": comp_name,
                        "TIMESPAN": "1D", "AGG_VALUE": round(val, 9),
                        "GS_MATURITY_DT": mat_str, "GS_SEC_ID": sec_id,
                    })
            else:
                # Two contracts: primary ~99.5%, secondary ~0.5%
                fracs = [0.995, 0.005]
                for i, (sec_id, frac) in enumerate(zip(contracts, fracs)):
                    mat_str = next_quarterly_maturity(d, offset=i).strftime("%d/%m/%Y")
                    for dtype in ["WEIGHT", "RETURN", "CONTRIBUTION"]:
                        if dtype == "RETURN":
                            val = cons_info["return"]
                        elif dtype == "WEIGHT":
                            val = cons_info["weight"] * frac
                        else:
                            val = cons_info["contribution"] * frac
                        rows.append({
                            "INDEX": ticker, "DATE": date_str, "DATA_TYPE": dtype,
                            "GS_CONS_CODE": cons_name, "GS_COMP_CODE": comp_name,
                            "TIMESPAN": "1D", "AGG_VALUE": round(val, 9),
                            "GS_MATURITY_DT": mat_str, "GS_SEC_ID": float(sec_id),
                        })

df = pd.DataFrame(rows)
out_path = "/Users/min/Documents/ai_projects/bcom_2/data/bcom_daily.csv"
df.to_csv(out_path, index=False)
print(f"Generated {len(df):,} rows across {len(dates)} business days → {out_path}")
print(f"Date range: {dates[0]} to {dates[-1]}")
print(f"Components: {df[df['GS_CONS_CODE']==df['GS_COMP_CODE']]['GS_COMP_CODE'].dropna().unique().tolist()}")
print(f"Constituents: {sorted(df[(df['GS_CONS_CODE']!=df['GS_COMP_CODE'])&(df['GS_CONS_CODE']!='Not Applicable')]['GS_CONS_CODE'].unique().tolist())}")
