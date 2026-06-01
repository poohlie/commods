import pandas as pd
import numpy as np
from datetime import date
import config


def load_data() -> pd.DataFrame:
    df = pd.read_csv(config.DATA_PATH)
    df["DATE"] = pd.to_datetime(df["DATE"], dayfirst=True).dt.date
    df["GS_SEC_ID"] = pd.to_numeric(df["GS_SEC_ID"], errors="coerce")
    df["AGG_VALUE"] = pd.to_numeric(df["AGG_VALUE"], errors="coerce")
    return df


def _constituent_metrics(period_df: pd.DataFrame, constituent: str):
    """Compute period return, contribution, and avg weight for a constituent."""
    mask = (
        (period_df["GS_CONS_CODE"] == constituent)
        & (period_df["GS_CONS_CODE"] != period_df["GS_COMP_CODE"])
    )

    # Daily contributions summed across contracts
    c = period_df[mask & (period_df["DATA_TYPE"] == "CONTRIBUTION")]
    daily_c = c.groupby("DATE")["AGG_VALUE"].sum()

    # Daily weights summed across contracts
    w = period_df[mask & (period_df["DATA_TYPE"] == "WEIGHT")]
    daily_w = w.groupby("DATE")["AGG_VALUE"].sum()

    if daily_c.empty or daily_w.empty:
        return 0.0, 0.0, 0.0

    period_contribution = float((1 + daily_c).prod() - 1)

    merged = pd.DataFrame({"c": daily_c, "w": daily_w}).dropna()
    daily_r = np.where(merged["w"] != 0, merged["c"] / merged["w"], 0.0)
    period_return = float((1 + pd.Series(daily_r)).prod() - 1)

    avg_weight = float(daily_w.mean())
    return period_return, period_contribution, avg_weight


def _component_metrics(period_df: pd.DataFrame, component: str):
    """Compute period return, contribution, and avg weight for a component."""
    mask = (
        (period_df["GS_COMP_CODE"] == component)
        & (period_df["GS_CONS_CODE"] == component)
    )

    r_df = period_df[mask & (period_df["DATA_TYPE"] == "RETURN")]["AGG_VALUE"]
    period_return = float((1 + r_df).prod() - 1) if not r_df.empty else 0.0

    c_df = period_df[mask & (period_df["DATA_TYPE"] == "CONTRIBUTION")]["AGG_VALUE"]
    period_contribution = float((1 + c_df).prod() - 1) if not c_df.empty else 0.0

    w_df = period_df[mask & (period_df["DATA_TYPE"] == "WEIGHT")]["AGG_VALUE"]
    avg_weight = float(w_df.mean()) if not w_df.empty else 0.0

    return period_return, period_contribution, avg_weight


def _index_return(period_df: pd.DataFrame) -> float:
    mask = (period_df["INDEX"] == config.INDEX_TICKER) & (period_df["DATA_TYPE"] == "RETURN")
    r = period_df[mask]["AGG_VALUE"]
    return float((1 + r).prod() - 1) if not r.empty else 0.0


def get_daily_component_contributions(df: pd.DataFrame, start: date, end: date) -> pd.DataFrame:
    """Returns DATE × component daily contribution values (for stacked bar chart)."""
    period_df = df[(df["DATE"] >= start) & (df["DATE"] <= end)]
    mask = (
        (period_df["GS_CONS_CODE"] == period_df["GS_COMP_CODE"])
        & (period_df["GS_COMP_CODE"] != "Not Applicable")
        & (period_df["DATA_TYPE"] == "CONTRIBUTION")
    )
    out = period_df[mask][["DATE", "GS_COMP_CODE", "AGG_VALUE"]].copy()
    out.columns = ["date", "component", "contribution"]
    return out.sort_values("date")


def get_daily_index_returns(df: pd.DataFrame, start: date, end: date) -> pd.DataFrame:
    """Returns DATE × daily index return (for cumulative line on stacked bar chart)."""
    period_df = df[(df["DATE"] >= start) & (df["DATE"] <= end)]
    mask = (period_df["INDEX"] == config.INDEX_TICKER) & (period_df["DATA_TYPE"] == "RETURN")
    out = period_df[mask][["DATE", "AGG_VALUE"]].copy()
    out.columns = ["date", "return"]
    return out.sort_values("date")


def get_daily_component_returns(df: pd.DataFrame, start: date, end: date) -> pd.DataFrame:
    """Returns DATE × component daily returns (for sparklines and volatility)."""
    period_df = df[(df["DATE"] >= start) & (df["DATE"] <= end)]
    mask = (
        (period_df["GS_CONS_CODE"] == period_df["GS_COMP_CODE"])
        & (period_df["GS_COMP_CODE"] != "Not Applicable")
        & (period_df["DATA_TYPE"] == "RETURN")
    )
    out = period_df[mask][["DATE", "GS_COMP_CODE", "AGG_VALUE"]].copy()
    out.columns = ["date", "component", "return"]
    return out.sort_values("date")


def aggregate_period(df: pd.DataFrame, start: date, end: date):
    """
    Returns (result_df, index_return) for the given date range.

    result_df columns: level, gs_cons_code, gs_comp_code,
                       period_return, period_contribution, avg_weight
    """
    period_df = df[(df["DATE"] >= start) & (df["DATE"] <= end)].copy()

    # Discover components dynamically
    comp_mask = (
        (period_df["GS_CONS_CODE"] == period_df["GS_COMP_CODE"])
        & (period_df["GS_COMP_CODE"] != "Not Applicable")
    )
    components = period_df[comp_mask]["GS_COMP_CODE"].unique().tolist()

    rows = []
    for comp in sorted(components):
        comp_ret, comp_contrib, comp_wt = _component_metrics(period_df, comp)
        rows.append(
            dict(level="component", gs_cons_code=comp, gs_comp_code=comp,
                 period_return=comp_ret, period_contribution=comp_contrib, avg_weight=comp_wt)
        )

        # Discover constituents for this component
        cons_mask = (
            (period_df["GS_COMP_CODE"] == comp)
            & (period_df["GS_CONS_CODE"] != period_df["GS_COMP_CODE"])
            & (period_df["GS_CONS_CODE"] != "Not Applicable")
        )
        constituents = period_df[cons_mask]["GS_CONS_CODE"].unique().tolist()

        for cons in sorted(constituents):
            c_ret, c_contrib, c_wt = _constituent_metrics(period_df, cons)
            rows.append(
                dict(level="constituent", gs_cons_code=cons, gs_comp_code=comp,
                     period_return=c_ret, period_contribution=c_contrib, avg_weight=c_wt)
            )

    result_df = pd.DataFrame(rows)
    idx_ret = _index_return(period_df)
    return result_df, idx_ret
