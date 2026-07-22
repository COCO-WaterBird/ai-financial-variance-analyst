import os
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
openai_client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY", ""))

from src.explanation_generator import generate_variance_explanation, retrieve_historical_context
from src.transaction_analyzer import get_supporting_transactions
from src.rag_engine import RAGEngine
from src.management_actions_ui import render_management_actions_tab
from src.id_generator import generate_variance_id


st.set_page_config(
    page_title="AI Financial Variance Analyst",
    layout="wide",
)

st.title("AI-Powered Financial Variance Analyst")


# =========================================================
# 1. Variance calculation
# =========================================================
def calculate_variances(df: pd.DataFrame) -> pd.DataFrame:
    result = df.copy()

    numeric_columns = [
        "Budget",
        "Actual",
        "Prior Month Actual",
        "Prior Year Actual",
    ]

    for column in numeric_columns:
        result[column] = pd.to_numeric(
            result[column],
            errors="coerce",
        )

    result["Month"] = pd.to_datetime(
        result["Month"],
        errors="coerce",
    )

    result["Account"] = result["Account"].astype(str)
    result["Cost Center"] = result["Cost Center"].astype(str)

    # Actual - Budget
    result["Variance Amount"] = (
        result["Actual"] - result["Budget"]
    )

    # 避免 Budget 为 0 时除零
    budget_denominator = (
        result["Budget"]
        .abs()
        .replace(0, np.nan)
    )

    result["Variance %"] = (
        result["Variance Amount"]
        / budget_denominator
    )

    result["MoM Change"] = (
        result["Actual"]
        - result["Prior Month Actual"]
    )

    prior_month_denominator = (
        result["Prior Month Actual"]
        .abs()
        .replace(0, np.nan)
    )

    result["MoM %"] = (
        result["MoM Change"]
        / prior_month_denominator
    )

    result["YoY Change"] = (
        result["Actual"]
        - result["Prior Year Actual"]
    )

    prior_year_denominator = (
        result["Prior Year Actual"]
        .abs()
        .replace(0, np.nan)
    )

    result["YoY %"] = (
        result["YoY Change"]
        / prior_year_denominator
    )

    result["Variance Direction"] = result.apply(
        determine_direction,
        axis=1,
    )

    result["Abs_Variance"] = result["Variance Amount"].abs()

    result = detect_material_variances(result)

    return result


def determine_direction(row: pd.Series) -> str:
    variance = row["Variance Amount"]
    account_type = row.get("Account Type", "Expense")

    if variance == 0:
        return "Neutral"

    if account_type == "Revenue":
        return (
            "Favorable"
            if variance > 0
            else "Unfavorable"
        )

    if account_type == "Expense":
        return (
            "Unfavorable"
            if variance > 0
            else "Favorable"
        )

    return "Review"


# =========================================================
# 2. Material variance rules
# =========================================================
def detect_material_variances(
    df: pd.DataFrame,
    amount_threshold: float = 50_000,
    percentage_threshold: float = 0.05,
    trend_threshold: float = 0.20,
) -> pd.DataFrame:
    result = df.copy()

    # Data unit is $000, so 50,000 represents $50 million.
    result["Amount Flag"] = (
        result["Variance Amount"].abs()
        >= amount_threshold
    )

    # 5% budget variance threshold.
    result["Percentage Flag"] = (
        result["Variance %"].abs()
        >= percentage_threshold
    )

    # 20% month-over-month movement threshold.
    result["MoM Flag"] = (
        result["MoM %"].abs()
        >= trend_threshold
    )

    # 20% year-over-year movement threshold.
    result["YoY Flag"] = (
        result["YoY %"].abs()
        >= trend_threshold
    )

    result["Zero Budget Flag"] = (
        (result["Budget"] == 0)
        & (result["Actual"] != 0)
    )

    # A normal material variance must meet both the dollar
    # threshold and percentage threshold.
    result["Materiality Flag"] = (
        result["Amount Flag"]
        & result["Percentage Flag"]
    )

    # Trend exceptions and zero-budget activity are reviewed
    # even when normal materiality is not met.
    result["Review Required"] = (
        result["Materiality Flag"]
        | result["MoM Flag"]
        | result["YoY Flag"]
        | result["Zero Budget Flag"]
    )

    result["Anomaly Reasons"] = result.apply(
        build_anomaly_reasons,
        axis=1,
    )

    return result


def build_anomaly_reasons(row: pd.Series) -> str:
    reasons = []

    if row["Materiality Flag"]:
        reasons.append(
            "Material dollar and percentage variance"
        )

    if row["MoM Flag"]:
        reasons.append(
            "Significant month-over-month change"
        )

    if row["YoY Flag"]:
        reasons.append(
            "Significant year-over-year change"
        )

    if row["Zero Budget Flag"]:
        reasons.append(
            "Actual activity with zero budget"
        )

    return "; ".join(reasons)


# =========================================================
# 3. File upload
# =========================================================
budget_file = st.file_uploader(
    "Upload Budget vs. Actual",
    type=["xlsx"],
)

transaction_file = st.file_uploader(
    "Upload GL Transactions",
    type=["xlsx"],
)

supporting_docs_file = st.file_uploader(
    "3. Supporting Documents (Optional)",
    type=["xlsx"],
    help="Contains: Historical comments, Budget assumptions, Management notes, Department explanations",
)


# =========================================================
# 4. Run analysis
# =========================================================
if (
    budget_file
    and transaction_file
):
    if st.button(
        "Run Variance Analysis",
        type="primary",
    ):
        try:
            budget_df = pd.read_excel(
                budget_file,
                sheet_name="Budget_Actual",
            )

            transaction_df = pd.read_excel(
                transaction_file,
                sheet_name="GL_Transactions",
            )

            # Supporting documents is optional
            supporting_df = None
            if supporting_docs_file:
                supporting_df = pd.read_excel(
                    supporting_docs_file,
                    sheet_name="Historical_Comments",
                )

            # 运行真正的 variance analysis
            variance_df = calculate_variances(
                budget_df
            )

            # 标准化匹配字段
            transaction_df["Month"] = pd.to_datetime(
                transaction_df["Month"],
                errors="coerce",
            )

            if supporting_df is not None:
                supporting_df["Month"] = pd.to_datetime(
                    supporting_df["Month"],
                    errors="coerce",
                )

                supporting_df["Account"] = (
                    supporting_df["Account"]
                    .astype(str)
                )

            transaction_df["Account"] = (
                transaction_df["Account"]
                .astype(str)
            )

            # 存入 session_state
            # 这样点击下拉框后结果不会消失
            st.session_state["variance_df"] = (
                variance_df
            )

            st.session_state["transaction_df"] = (
                transaction_df
            )

            st.session_state["supporting_df"] = (
                supporting_df
            )

            st.session_state["analysis_ready"] = True
            st.session_state["ai_ready"] = False

        except Exception as error:
            st.error(f"Analysis failed: {error}")

else:
    st.info(
        "Please upload Budget vs. Actual and GL Transactions files."
    )


# =========================================================
# 5. Display analysis results
# =========================================================
if st.session_state.get(
    "analysis_ready",
    False,
):
    variance_df = st.session_state["variance_df"]
    transaction_df = st.session_state[
        "transaction_df"
    ]
    supporting_df = st.session_state.get(
        "supporting_df"
    )

    material_df = variance_df[
        variance_df["Review Required"]
    ].copy()

    # Unfavorable/Favorable from ALL items (not just material)
    unfavorable_df = variance_df[
        variance_df["Variance Direction"]
        == "Unfavorable"
    ]

    favorable_df = variance_df[
        variance_df["Variance Direction"]
        == "Favorable"
    ]

    st.success(
        "Variance analysis completed."
    )

    # =========================================================
    # COMPUTE AGGREGATIONS (used across tabs)
    # =========================================================
    total_budget = variance_df["Budget"].sum()
    total_actual = variance_df["Actual"].sum()
    net_variance = total_actual - total_budget
    total_unfavorable = unfavorable_df["Variance Amount"].sum()
    total_favorable = favorable_df["Variance Amount"].sum()
    sum_of_variances = variance_df["Variance Amount"].sum()

    # Derive reporting period from the data
    if "Month" in variance_df.columns and not variance_df["Month"].dropna().empty:
        month_col = variance_df["Month"].dropna()
        min_dt = month_col.min()
        max_dt = month_col.max()
        if min_dt.year == max_dt.year:
            period = f"{min_dt.strftime('%B')}–{max_dt.strftime('%B')} {min_dt.year}"
        else:
            period = f"{min_dt.strftime('%B %Y')}–{max_dt.strftime('%B %Y')}"
    else:
        period = "Unknown Period"

    material_net = material_df["Variance Amount"].sum()
    remaining_net = net_variance - material_net
    remaining_items_count = len(variance_df) - len(material_df)
    remaining_unfavorable = variance_df[
        (variance_df["Variance Direction"] == "Unfavorable")
        & (~variance_df.index.isin(material_df.index))
    ]["Variance Amount"].sum()
    remaining_favorable = variance_df[
        (variance_df["Variance Direction"] == "Favorable")
        & (~variance_df.index.isin(material_df.index))
    ]["Variance Amount"].sum()

    coverage = (material_net / net_variance * 100) if net_variance != 0 else 0

    # Period label
    if "Month" in variance_df.columns:
        min_month = variance_df["Month"].min()
        max_month = variance_df["Month"].max()
        if min_month == max_month:
            period_label = min_month.strftime("%b %Y")
        else:
            period_label = f"{min_month.strftime('%b')}–{max_month.strftime('%b %Y')}"
    else:
        period_label = "Period"

    # =========================================================
    # AI ANALYSIS (runs once before tabs so data is available in all tabs)
    # =========================================================
    agg_cols = ["Account Name"]
    if "Department" in variance_df.columns and not variance_df["Department"].isna().all():
        agg_cols.append("Department")
    if "Cost Center" in variance_df.columns and not variance_df["Cost Center"].isna().all():
        agg_cols.append("Cost Center")

    agg_dict = {
        "Budget": "sum",
        "Actual": "sum",
        "Variance Amount": "sum",
        "Review Required": "max",
    }
    ai_agg_df = variance_df.groupby(agg_cols, as_index=False).agg(agg_dict)
    ai_agg_df["Abs_Variance"] = ai_agg_df["Variance Amount"].abs()
    ai_agg_df["Direction"] = ai_agg_df["Variance Amount"].apply(
        lambda x: "Unfavorable" if x > 0 else "Favorable"
    )

    if "Department" in ai_agg_df.columns:
        ai_agg_df["Display_Name"] = (
            ai_agg_df["Account Name"].str.replace("_", " ") + " – " + ai_agg_df["Department"].astype(str)
        )
    elif "Cost Center" in ai_agg_df.columns:
        ai_agg_df["Display_Name"] = (
            ai_agg_df["Account Name"].str.replace("_", " ") + " (" + ai_agg_df["Cost Center"].astype(str) + ")"
        )
    else:
        ai_agg_df["Display_Name"] = ai_agg_df["Account Name"].str.replace("_", " ")

    material_items = ai_agg_df[ai_agg_df["Review Required"] == True]
    non_material_unfavorable = ai_agg_df[
        (ai_agg_df["Review Required"] != True)
        & (ai_agg_df["Direction"] == "Unfavorable")
    ].nlargest(2, "Abs_Variance")

    MAX_AI_ITEMS = 12
    ai_top = pd.concat([material_items, non_material_unfavorable]).drop_duplicates()
    if len(ai_top) > MAX_AI_ITEMS:
        ai_top = ai_top.sort_values("Abs_Variance", ascending=False).head(MAX_AI_ITEMS)
    ai_top = ai_top.sort_values("Variance Amount", ascending=True).tail(MAX_AI_ITEMS)

    ai_top_net = ai_top["Variance Amount"].sum()
    all_material_net = ai_agg_df[ai_agg_df["Review Required"] == True]["Variance Amount"].sum()
    ai_count = len(ai_top)
    material_count = len(ai_agg_df[ai_agg_df["Review Required"] == True])
    ai_coverage = (ai_top_net / all_material_net * 100) if all_material_net != 0 else 0

    # Read cached AI results from session_state
    ai_explanations = st.session_state.get("ai_explanations", [])

    rag_engine = None
    if supporting_df is not None and not supporting_df.empty:
        try:
            rag_engine = RAGEngine(vector_store_path="data/vector_store")
            rag_engine.index_documents(supporting_df)
        except Exception:
            pass

    # Only run AI analysis when data is ready but AI hasn't been run yet
    if st.session_state.get("analysis_ready") and not st.session_state.get("ai_ready"):
        def process_single_variance(var_row, tx_df, var_df, rag):
            try:
                mask = (var_df["Account Name"] == var_row["Account Name"])
                if "Department" in var_row and "Department" in var_df.columns:
                    mask &= var_df["Department"] == var_row["Department"]
                if "Cost Center" in var_row and "Cost Center" in var_df.columns:
                    mask &= var_df["Cost Center"] == var_row["Cost Center"]
                raw_row = var_df[mask].iloc[0]
                supporting_tx = get_supporting_transactions(tx_df, raw_row, top_n=10)
                historical_context = retrieve_historical_context(
                    rag, var_row.get("Account Name", ""), var_row.get("Variance Amount", 0)
                )
                tx_records = supporting_tx.to_dict("records") if hasattr(supporting_tx, "to_dict") else []
                explanation = generate_variance_explanation(
                    variance_record=dict(var_row),
                    supporting_transactions=tx_records,
                    historical_context=historical_context if historical_context else None,
                )
                return {"variance": var_row, "explanation": explanation}
            except Exception as e:
                return {"variance": var_row, "explanation": None, "error": str(e)}

        with st.spinner(f"AI analyzing {len(ai_top)} variances in parallel..."):
            from concurrent.futures import ThreadPoolExecutor, as_completed
            MAX_PARALLEL = 5
            results = []
            with ThreadPoolExecutor(max_workers=MAX_PARALLEL) as executor:
                futures = {
                    executor.submit(process_single_variance, var_row, transaction_df, variance_df, rag_engine): var_row
                    for var_row in ai_top.to_dict("records")
                }
                for future in as_completed(futures):
                    results.append(future.result())
            st.session_state["ai_explanations"] = results
            st.session_state["ai_ready"] = True
            st.rerun()

    # Read updated ai_explanations after potential rerun
    ai_explanations = st.session_state.get("ai_explanations", [])


    # =========================================================
    # VALIDATION WARNINGS
    # =========================================================
    def run_validation_warnings(variance_df, ai_explanations, ai_agg_df):
        warnings = []
        exp_net = sum(
            (item["explanation"].recurring_impact or 0) + (item["explanation"].timing_impact or 0)
            for item in ai_explanations if item.get("explanation")
        )
        dash_net = variance_df["Variance Amount"].sum()
        if abs(exp_net - dash_net) > abs(dash_net) * 0.1 and len(ai_explanations) > 0:
            warnings.append(f"⚠ {len(ai_explanations)} AI explanation(s) may not fully reconcile to dashboard aggregation.")

        favorable_with_unfav_lang = [
            item for item in ai_explanations
            if item.get("explanation")
            and item["variance"]["Variance Amount"] < 0
            and any(u in (item["explanation"].business_explanation or "").lower()
                     for u in ["unfavorable", "over budget", "higher than", "increased cost"])
        ]
        if favorable_with_unfav_lang:
            warnings.append(f"⚠ {len(favorable_with_unfav_lang)} favorable explanation(s) contain unfavorable-language conflict.")

        warnings.append("⚠ Price/volume analysis unavailable because unit-price and quantity data were not provided.")

        explained_accounts = {item["variance"]["Account Name"] for item in ai_explanations if item.get("explanation")}
        material_accounts = set(ai_agg_df[ai_agg_df["Review Required"] == True]["Account Name"])
        missing = len(material_accounts - explained_accounts)
        if missing > 0:
            warnings.append(f"⚠ {missing} material item(s) do not currently have AI explanations.")
        return warnings

    validation_warnings = run_validation_warnings(variance_df, ai_explanations, ai_agg_df)

    # =========================================================
    # MONTHLY TREND DATA (used in Tab 4)
    # =========================================================
    monthly = variance_df.copy()
    monthly["Month"] = pd.to_datetime(monthly["Month"])
    monthly = monthly.sort_values("Month")
    monthly["Month_Label"] = monthly["Month"].dt.strftime("%b %Y")

    trend_data = monthly.groupby("Month", as_index=False).agg({"Budget": "sum", "Actual": "sum"})
    trend_data = trend_data.sort_values("Month")
    trend_data["Month_Label"] = trend_data["Month"].dt.strftime("%b %Y")
    trend_data["Variance"] = trend_data["Actual"] - trend_data["Budget"]
    trend_data["Variance_Pct"] = (trend_data["Variance"] / trend_data["Budget"] * 100).round(1)
    best_month = trend_data.loc[trend_data["Variance"].idxmin()] if len(trend_data) >= 1 else None
    worst_month = trend_data.loc[trend_data["Variance"].idxmax()] if len(trend_data) >= 1 else None

    # =========================================================
    # ACCOUNT AGGREGATION (used in Tab 2 and Tab 7)
    # =========================================================
    if "Cost Center" in variance_df.columns and not variance_df["Cost Center"].isna().all():
        agg_df = variance_df.groupby(["Account Name", "Cost Center"], as_index=False)["Variance Amount"].sum()
        agg_df["Display_Name"] = agg_df["Account Name"].str.replace("_", " ") + " (" + agg_df["Cost Center"].astype(str) + ")"
    else:
        agg_df = variance_df.groupby("Account Name", as_index=False)["Variance Amount"].sum()
        agg_df["Display_Name"] = agg_df["Account Name"].str.replace("_", " ")
    agg_df["Abs_Variance"] = agg_df["Variance Amount"].abs()
    agg_df = agg_df.sort_values("Variance Amount", ascending=True)
    agg_df["Direction"] = agg_df["Variance Amount"].apply(
        lambda x: "Unfavorable" if x > 0 else "Favorable"
    )

    # =========================================================
    # 6-TAB MAIN LAYOUT
    # =========================================================
    tab1, tab2, tab3, tab4, tab5, tab6, tab7 = st.tabs([
        "Executive Overview",
        "Driver Analysis",
        "Project Analysis",
        "Monthly Trend",
        "Management Actions",
        "Transaction Drill-down",
        "Complete Variance Results",
    ])

    # -----------------------------------------------------
    # Tab 1: Executive Overview
    # -----------------------------------------------------
    with tab1:
        # Analysis scope
        scope_cols = {
            "Period": period_label,
            "Variance Lines Analyzed": str(len(variance_df)),
            "Material Items Identified": str(len(material_df)),
            "Materiality Threshold": "$50K",
        }
        scope_df = pd.DataFrame(list(scope_cols.items()), columns=["Scope Item", "Value"])
        st.dataframe(scope_df, hide_index=True, use_container_width=True)

        # KPI row
        kpi1, kpi2, kpi3, kpi4, kpi5, kpi6 = st.columns(6)
        kpi1.metric("Total Budget", f"${total_budget:,.0f}")
        kpi2.metric("Total Actual", f"${total_actual:,.0f}")
        kpi3.metric("Net Variance", f"${net_variance:,.0f}", delta=f"{net_variance/total_budget*100:.1f}%" if total_budget else None)
        kpi4.metric("Gross Unfavorable", f"${total_unfavorable:,.0f}", delta="Unfavorable" if total_unfavorable else None, delta_color="inverse")
        kpi5.metric("Gross Favorable", f"${abs(total_favorable):,.0f}", delta="Favorable" if total_favorable else None, delta_color="normal")
        kpi6.metric("Material Coverage", f"{coverage:.1f}%")

        # Overall Status summary
        if net_variance >= 0:
            status_emoji = "⚠️"
            status_label = "Unfavorable"
        else:
            status_emoji = "✅"
            status_label = "Favorable"

        top_drivers_df = (
            variance_df[variance_df["Variance Direction"] == "Unfavorable"]
            .nlargest(5, "Variance Amount")
        )

        st.markdown("#### Overall Status")
        st.markdown(
            f"**{status_emoji} {status_label}** — "
            f"Net variance of **${abs(net_variance):,.0f}** "
            f"({'+' if net_variance >= 0 else '-'}${abs(net_variance):,.0f} vs. budget)"
        )

        if not top_drivers_df.empty:
            st.markdown("**Primary Drivers:**")
            for i, (_, row) in enumerate(top_drivers_df.iterrows(), 1):
                name = str(row.get("Account Name", row.get("Account", "Unknown"))).strip()
                amount = row["Variance Amount"]
                st.markdown(f"  {i}. {name} — **+${amount:,.0f}**")

        st.divider()

        # Waterfall chart + narrative analysis
        st.markdown("**Budget Bridge Analysis**")
        wf_col_chart, wf_col_text = st.columns([1.2, 1])

        with wf_col_chart:
            # Build waterfall data from top 8 variance drivers
            drivers_df = (
                variance_df[["Account Name", "Variance Amount", "Variance Direction"]]
                .copy()
            )
            drivers_df["Abs_Var"] = drivers_df["Variance Amount"].abs()
            drivers_df = (
                drivers_df.sort_values("Abs_Var", ascending=False)
                .head(8)
                .sort_values("Variance Amount", ascending=True)
            )

            var_rows = list(drivers_df.iterrows())

            # Build VERTICAL waterfall: Budget → Drivers → Actual
            # using go.Bar for full per-bar base control
            budget_v = float(total_budget)

            # For each bar, compute (x_label, base, height)
            bar_data = []
            # Budget
            bar_data.append(("Budget", 0, budget_v))
            # Drivers — each unfavorable adds on top of running total,
            # each favorable subtracts from running total
            running = budget_v
            for _, row in var_rows:
                var = float(row["Variance Amount"])
                name = str(row["Account Name"])[:30]
                if var > 0:  # unfavorable: starts at running, extends up
                    bar_data.append((name, running, var))
                    running += var
                else:  # favorable: starts at running + var, extends up to running
                    bar_data.append((name, running + var, abs(var)))
                    running += var
            # Actual
            bar_data.append(("Actual", 0, running))

            wf_labels = [b[0] for b in bar_data]
            wf_bases = [b[1] for b in bar_data]
            wf_heights = [b[2] for b in bar_data]
            wf_colors = (
                ["#4F46E5"]  # Budget
                + ["#EF4444" if float(r["Variance Amount"]) > 0 else "#22C55E"
                   for _, r in var_rows]
                + ["#4F46E5"]  # Actual
            )

            fig_wf = go.Figure()
            fig_wf.add_trace(go.Bar(
                x=wf_labels,
                y=wf_heights,
                base=wf_bases,
                marker=dict(
                    color=wf_colors,
                    line=dict(color=wf_colors, width=0),
                ),
                text=[f"${h/1e6:.3f}M" for h in wf_heights],
                textposition="outside",
                cliponaxis=False,
                showlegend=False,
                hovertemplate="<b>%{x}</b><br>Amount: $%{customdata:,.0f}<extra></extra>",
                customdata=wf_heights,
            ))

            # Connector lines between consecutive bar tops
            for i in range(len(bar_data) - 1):
                top_curr = wf_bases[i] + wf_heights[i]
                fig_wf.add_shape(
                    type="line",
                    x0=i + 0.5, x1=i + 0.5,
                    y0=top_curr, y1=top_curr,
                    line=dict(color="#9CA3AF", width=1),
                    layer="above",
                )

            fig_wf.update_layout(
                height=360,
                margin=dict(l=10, r=10, t=10, b=60),
                xaxis_title=None,
                yaxis_title="USD ($M)",
                plot_bgcolor="white",
                font=dict(size=11),
                showlegend=False,
                xaxis=dict(tickangle=-25),
                barmode="overlay",
            )
            st.plotly_chart(fig_wf, use_container_width=True)

        with wf_col_text:
            # Narrative
            delta_pct = (net_variance / total_budget * 100) if total_budget else 0
            direction_word = "higher" if net_variance > 0 else "lower"
            st.markdown(
                f"**Actual spending of ${total_actual/1e6:.2f}M was "
                f"{direction_word} than budget by **"
                f"**${abs(net_variance)/1e6:.2f}M ({abs(delta_pct):.1f}%)**."
            )

            top5_unfav = (
                variance_df[variance_df["Variance Direction"] == "Unfavorable"]
                .nlargest(5, "Variance Amount")
            )
            if not top5_unfav.empty:
                st.markdown("**Top Unfavorable Drivers:**")
                for i, (_, row) in enumerate(top5_unfav.iterrows(), 1):
                    st.markdown(
                        f"  {i}. **{str(row['Account Name'])[:40]}** "
                        f"+${row['Variance Amount']:,.0f}"
                    )

            top5_fav = (
                variance_df[variance_df["Variance Direction"] == "Favorable"]
                .nsmallest(5, "Variance Amount")
            )
            if not top5_fav.empty:
                st.markdown("**Top Favorable Drivers:**")
                for i, (_, row) in enumerate(top5_fav.iterrows(), 1):
                    st.markdown(
                        f"  {i}. **{str(row['Account Name'])[:40]}** "
                        f"-${abs(row['Variance Amount']):,.0f}"
                    )

        # Reconciliation check
        diff = abs(total_actual - total_budget - sum_of_variances)
        if diff < 0.01:
            st.success("✓ Budget bridge reconciled")
        else:
            st.error(f"✗ Reconciliation difference: ${diff:,.0f}")

        # Validation warnings
        with st.expander(f"Analysis Status ({len(validation_warnings)} warning(s))"):
            if validation_warnings:
                for w in validation_warnings:
                    st.warning(w)
            else:
                st.success("✓ Analysis completed and reconciled")

        # Material vs remaining breakdown
        st.markdown("---")
        bc1, bc2 = st.columns(2)
        with bc1:
            st.markdown("**Variance Coverage**")
            cov_df = pd.DataFrame({
                "Amount": ["Total Net Variance", f"{len(material_df)} Material Items", f"Remaining {remaining_items_count} Items"],
                "Value": [
                    f"${net_variance:,.0f}{' U' if net_variance > 0 else ' F'}",
                    f"${material_net:,.0f}{' U' if material_net > 0 else ' F'}",
                    f"${remaining_net:,.0f}{' U' if remaining_net > 0 else ' F'}",
                ]
            })
            st.dataframe(cov_df, hide_index=True, use_container_width=True)
            st.caption(f"Material-item coverage: {coverage:.1f}%")
        with bc2:
            st.markdown("**Remaining Variance (Gross)**")
            st.markdown(f"Unfavorable: ${remaining_unfavorable:,.0f}")
            st.markdown(f"Favorable: ${abs(remaining_favorable):,.0f}")
            st.markdown(f"**Net remaining: ${remaining_net:,.0f}{' U' if remaining_net > 0 else ' F'}**")

    # -----------------------------------------------------
    # Tab 2: Driver Analysis
    # -----------------------------------------------------
    with tab2:
        st.markdown(f"**AI Analysis · {ai_count} of {material_count} Material Items** · ${ai_top_net:,.0f} covered · {ai_coverage:.1f}% of material variance")

        # Unified driver summary table
        if ai_explanations:
            driver_rows = []
            for item in ai_explanations:
                exp = item.get("explanation")
                var = item["variance"]
                if exp and exp.variance_drivers:
                    total_drivers = sum(d.impact_amount for d in exp.variance_drivers)
                    pct_net = (total_drivers / net_variance * 100) if net_variance != 0 else 0
                    pattern = "Recurring" if (exp.recurring_impact or 0) > (exp.timing_impact or 0) else "Timing"
                    forecast = exp.management_action.forecast_impact if exp.management_action else "TBD"
                    owner = exp.management_action.owner if exp.management_action else "TBD"
                    driver_rows.append({
                        "Driver": var["Display_Name"],
                        "Variance": total_drivers,
                        "% of Net Variance": pct_net,
                        "Pattern": pattern,
                        "Forecast Impact": forecast,
                        "Owner": owner,
                    })
            if driver_rows:
                driver_table = pd.DataFrame(driver_rows)
                driver_table = driver_table.sort_values("Variance", ascending=False)
                driver_table["Variance ($)"] = driver_table["Variance"].apply(
                    lambda x: f"${x/1000:.1f}K{' U' if x > 0 else ' F'}"
                )
                driver_table["% of Net Variance"] = driver_table["% of Net Variance"].apply(lambda x: f"{x:.1f}%")
                driver_display = driver_table.drop(columns=["Variance"])
                st.dataframe(driver_display, hide_index=True, use_container_width=True)
                st.markdown("---")

        # Individual explanation expanders
        for item in ai_explanations:
            var_row = item["variance"]
            explanation = item.get("explanation")
            variance_k = var_row["Variance Amount"] / 1000
            account_display = str(var_row["Display_Name"])
            direction_icon = "🔴" if var_row["Variance Amount"] > 0 else "🟢"

            with st.expander(
                f"{direction_icon} {account_display} | {period_label} | ${variance_k:.0f}K",
                expanded=False
            ):
                # Three-field status header
                mat_status = "Material" if var_row.get("Review Required") else "Non-material"
                mat_color = "🔴" if var_row.get("Review Required") else "⚪"
                dir_status = var_row.get("Direction", "N/A")

                # Derive explanation status using tolerance-based reconciliation
                has_drivers = bool(explanation and explanation.variance_drivers)
                driver_sum = sum(d.impact_amount for d in (explanation.variance_drivers if explanation else []) or [])
                unexplained = (explanation.unexplained_variance if explanation else None) or 0.0
                variance_amt = float(var_row.get("Variance Amount", 0))
                tolerance = max(1000, abs(variance_amt) * 0.01)
                gap = abs(driver_sum + unexplained - variance_amt)
                is_reconciled = has_drivers and gap <= tolerance

                if explanation:
                    if has_drivers and gap <= tolerance:
                        exp_status = "Explained"
                        exp_icon = "✅"
                    elif has_drivers:
                        exp_status = "Partially explained"
                        exp_icon = "⚠️"
                    else:
                        exp_status = "Unexplained"
                        exp_icon = "❌"

                    col_m, col_d, col_e = st.columns(3)
                    with col_m:
                        st.markdown(f"**Materiality:** {mat_color} {mat_status}")
                    with col_d:
                        st.markdown(f"**Direction:** {dir_status}")
                    with col_e:
                        st.markdown(f"**Analysis Status:** {exp_icon} {exp_status}")

                    bridge_data = []
                    for driver in explanation.variance_drivers:
                        bridge_data.append({
                            "Variance Driver": driver.driver_name,
                            "Variance Impact ($)": f"${abs(driver.impact_amount)/1000:.1f}K {'U' if driver.impact_amount > 0 else 'F'}",
                            "Source": driver.source_note or "",
                        })

                    if not is_reconciled:
                        bridge_data.append({
                            "Variance Driver": "⚠ Reconciliation gap",
                            "Variance Impact ($)": f"${abs(variance_amt - driver_sum - unexplained)/1000:.1f}K",
                            "Source": "driver sum + unexplained ≠ variance",
                        })
                        unexplained = variance_amt - driver_sum

                    bridge_data.append({
                        "Variance Driver": "**Total Variance**",
                        "Variance Impact ($)": f"${abs(variance_amt)/1000:.1f}K {'U' if variance_amt > 0 else 'F'}",
                        "Source": f"Budget ${float(var_row.get('Budget', 0))/1000:.1f}K → Actual ${float(var_row.get('Actual', 0))/1000:.1f}K",
                    })

                    if bridge_data:
                        st.markdown("**Variance Bridge**")
                        st.table(pd.DataFrame(bridge_data))

                        # Reconciliation status
                        if is_reconciled:
                            st.success("✅ Explained — driver impacts reconcile to variance within tolerance")
                        else:
                            st.warning(f"⚠️ Partially explained — driver impacts do not reconcile to the total variance (gap: ${abs(variance_amt - driver_sum - unexplained)/1000:.1f}K)")

                    st.markdown(f"**Business Explanation:** {explanation.business_explanation}")

                    recurring = explanation.recurring_impact or 0.0
                    timing = explanation.timing_impact or 0.0
                    if recurring or timing:
                        st.markdown("**Classification:**")
                        if recurring:
                            rec_pct = f"({recurring/abs(variance_amt)*100:.0f}% of variance)" if variance_amt != 0 else ""
                            st.markdown(f"- Recurring operational impact: ${recurring/1000:.1f}K {rec_pct}")
                        if timing:
                            tim_pct = f"({timing/abs(variance_amt)*100:.0f}% of variance)" if variance_amt != 0 else ""
                            st.markdown(f"- Potential timing impact: ${timing/1000:.1f}K {tim_pct}")
                    action = explanation.management_action
                    if action:
                        st.markdown("**Management Action:**")
                        col_owner, col_due, col_status = st.columns(3)
                        with col_owner:
                            st.markdown(f"**Owner:** {action.owner}")
                        if action.due_date:
                            with col_due:
                                st.markdown(f"**Due Date:** {action.due_date}")
                        with col_status:
                            st.markdown(f"**Status:** {action.status}")
                        if action.action_description:
                            st.markdown(f"**Action:** {action.action_description}")
                        if action.forecast_impact:
                            st.markdown(f"**Forecast Impact:** {action.forecast_impact}")
                    conf = explanation.confidence_score or 0
                    st.markdown(f"**Confidence:** {conf:.0f}%")
                else:
                    col_m, col_d, col_e = st.columns(3)
                    with col_m:
                        st.markdown(f"**Materiality:** {mat_color} {mat_status}")
                    with col_d:
                        st.markdown(f"**Direction:** {dir_status}")
                    with col_e:
                        st.markdown("**Analysis Status:** ❌ Unexplained")
                    st.markdown(f"**Variance:** ${var_row['Variance Amount']:,.0f}")
                    if item.get("error"):
                        st.caption(f"Error: {item['error']}")

    # -----------------------------------------------------
    # Tab 3: Project Analysis
    # -----------------------------------------------------
    with tab3:
        project_cols = [c for c in variance_df.columns if c.lower() in ("project", "project id", "project name", "project id", "projectcode", "project_code")]
        project_col = project_cols[0] if project_cols else None

        if project_col:
            # Build project-level aggregation
            proj_agg = variance_df.copy()
            proj_grp = proj_agg.groupby(project_col, as_index=False).agg({
                "Budget": "sum",
                "Actual": "sum",
                "Variance Amount": "sum",
                "Department": lambda x: x.mode()[0] if len(x.mode()) else "",
                "Review Required": "max",
            })
            proj_grp["Abs_Variance"] = proj_grp["Variance Amount"].abs()
            proj_grp["Variance %"] = (proj_grp["Variance Amount"] / proj_grp["Budget"].abs().replace(0, np.nan) * 100).round(1)
            proj_grp["Direction"] = proj_grp["Variance Amount"].apply(
                lambda x: "Unfavorable" if x > 0 else "Favorable"
            )
            proj_grp["Project ID"] = proj_grp[project_col]
            proj_grp["Project Name"] = proj_grp[project_col]

            # KPI row
            total_projects = len(proj_grp)
            over_budget = proj_grp[proj_grp["Variance Amount"] > 0]
            net_proj_var = proj_grp["Variance Amount"].sum()
            material_proj = proj_grp[proj_grp["Review Required"] == True]
            material_proj_var = material_proj["Variance Amount"].sum()

            kp1, kp2, kp3, kp4, kp5, kp6 = st.columns(6)
            kp1.metric("Projects Analyzed", str(total_projects))
            kp2.metric("Projects Over Budget", str(len(over_budget)))
            kp3.metric("Net Project Variance", f"${net_proj_var/1000:.0f}K {'U' if net_proj_var > 0 else 'F'}")
            kp4.metric("Material Project Variances", str(len(material_proj)))
            kp5.metric("Net Material Project Variance", f"${material_proj_var/1000:.0f}K {'U' if material_proj_var > 0 else 'F'}")
            kp6.metric("Materiality Threshold", "$50K")

            st.markdown("---")
            st.markdown("**Project Portfolio Overview**")

            # Sort options
            sort_options = {
                "Absolute Variance (largest first)": ("Abs_Variance", False),
                "Variance Amount (largest first)": ("Variance Amount", False),
                "Variance % (highest first)": ("Variance %", False),
                "Budget (largest first)": ("Budget", False),
                "Alphabetical": ("Project ID", True),
            }
            sort_col, _ = st.columns([1, 3])
            with sort_col:
                sort_key = st.selectbox("Sort by", list(sort_options.keys()), index=0)

            sort_col_name, sort_asc = sort_options[sort_key]
            proj_display = proj_grp.sort_values(sort_col_name, ascending=sort_asc).copy()

            def color_direction(v, col):
                if col in ("Variance Amount", "Abs_Variance"):
                    if v > 0:
                        return "color: #e74c3c"
                    elif v < 0:
                        return "color: #27ae60"
                if col == "Variance %":
                    if v > 0:
                        return "color: #e74c3c"
                    elif v < 0:
                        return "color: #27ae60"
                if col == "Direction":
                    if v == "Unfavorable":
                        return "color: #e74c3c"
                    elif v == "Favorable":
                        return "color: #27ae60"
                return ""

            def fmt_variance(v):
                return f"${abs(v)/1000:.0f}K {'U' if v > 0 else 'F'}"

            proj_table = proj_display[["Project ID", "Project Name", "Department",
                                        "Budget", "Actual", "Variance Amount", "Variance %",
                                        "Direction"]].copy()
            proj_table["Budget"] = proj_table["Budget"].apply(lambda x: f"${x/1000:.0f}K")
            proj_table["Actual"] = proj_table["Actual"].apply(lambda x: f"${x/1000:.0f}K")
            proj_table["Variance Amount"] = proj_table["Variance Amount"].apply(fmt_variance)
            proj_table["Variance %"] = proj_table["Variance %"].apply(lambda x: f"{x:.1f}%" if pd.notna(x) else "—")

            # Click selection
            proj_names = proj_display["Project ID"].tolist()
            selected_proj = st.selectbox("Select a project for detail view", proj_names)

            st.dataframe(
                proj_table,
                hide_index=True,
                use_container_width=True,
                height=min(400, 40 + 35 * len(proj_table)),
            )

            # ── Single Project Scorecard ──────────────────────
            st.markdown("---")
            sel_row = proj_display[proj_display["Project ID"] == selected_proj].iloc[0]
            sel_variance = float(sel_row["Variance Amount"])
            sel_dir = sel_row["Direction"]
            dir_icon = "🔴" if sel_dir == "Unfavorable" else "🟢"
            mat_icon = "🔴" if sel_row["Review Required"] else "⚪"

            st.markdown(f"### {dir_icon} {selected_proj} — {sel_row['Project Name']}")
            col_p1, col_p2, col_p3, col_p4, col_p5 = st.columns(5)
            with col_p1:
                st.metric("Budget", f"${float(sel_row['Budget'])/1000:.0f}K")
            with col_p2:
                st.metric("Actual", f"${float(sel_row['Actual'])/1000:.0f}K")
            with col_p3:
                st.metric("Variance", f"${abs(sel_variance)/1000:.0f}K {sel_dir}", delta=f"{float(sel_row['Variance %']):.1f}%" if pd.notna(sel_row["Variance %"]) else None)
            with col_p4:
                st.metric("Materiality", f"{'Material' if sel_row['Review Required'] else 'Non-material'}")
            with col_p5:
                owner_val = sel_row.get("Department", "—")
                st.metric("Owner / Dept", str(owner_val) if pd.notna(owner_val) else "—")

            # Project transactions
            proj_tx = transaction_df[
                (transaction_df.get(project_col, pd.Series(dtype=str)).astype(str) == str(selected_proj))
            ].copy()
            proj_tx["Abs_Amount"] = proj_tx["Amount"].abs()
            proj_tx = proj_tx.sort_values("Abs_Amount", ascending=False)

            if not proj_tx.empty:
                st.markdown(f"**Project Transactions ({len(proj_tx)} records)**")
                tx_cols = [c for c in ["Posting Date", "Vendor", "Description", "Amount", "PO Number", "Journal Type"] if c in proj_tx.columns]
                if tx_cols:
                    display_tx = proj_tx[tx_cols].head(30).copy()
                    display_tx["Amount"] = display_tx["Amount"].apply(lambda x: f"${x/1000:.0f}K")
                    st.dataframe(display_tx, hide_index=True, use_container_width=True)

                gl_total = proj_tx["Amount"].sum()
                budget_val = float(sel_row["Budget"])
                actual_val = float(sel_row["Actual"])
                st.markdown(f"**GL Transaction Total:** ${gl_total/1000:.0f}K  |  **BvA Actual:** ${actual_val/1000:.0f}K  |  **BvA Budget:** ${budget_val/1000:.0f}K")
            else:
                st.info("No transactions found for this project.")

        else:
            st.info("📋 No **Project** column detected in your uploaded Budget vs. Actual data. "
                    "To enable Project Analysis, add a `Project` column to your BvA spreadsheet and re-upload. "
                    "Projects are identified by Project ID or Project Name and support portfolio-level and per-project drill-down.")

    # -----------------------------------------------------
    # Tab 4: Monthly Trend
    # -----------------------------------------------------
    with tab4:
        st.markdown("**Monthly Budget vs. Actual**")
        trend_fig = go.Figure()
        trend_fig.add_trace(go.Scatter(
            x=trend_data["Month_Label"], y=trend_data["Budget"],
            mode="lines+markers+text", name="Budget",
            line=dict(color="#4A90D9", width=2), marker=dict(size=8),
            text=[f"${y/1000:.0f}K" for y in trend_data["Budget"]],
            textposition="top center", textfont=dict(size=9),
        ))
        trend_fig.add_trace(go.Scatter(
            x=trend_data["Month_Label"], y=trend_data["Actual"],
            mode="lines+markers+text", name="Actual",
            line=dict(color="#EF5350", width=2), marker=dict(size=8),
            text=[f"${y/1000:.0f}K" for y in trend_data["Actual"]],
            textposition="bottom center", textfont=dict(size=9),
        ))
        trend_fig.update_layout(
            height=350, xaxis_title="Month", yaxis_title="Period Amount ($)",
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="center", x=0.5),
            margin=dict(l=40, r=40, t=40, b=40),
        )
        st.plotly_chart(trend_fig, use_container_width=True)

        # Monthly table
        trend_table = trend_data[["Month_Label", "Budget", "Actual", "Variance", "Variance_Pct"]].copy()
        trend_table["Budget"] = trend_table["Budget"].apply(lambda x: f"${x:,.0f}")
        trend_table["Actual"] = trend_table["Actual"].apply(lambda x: f"${x:,.0f}")
        trend_table["Variance"] = trend_table["Variance"].apply(
            lambda x: f"${x:,.0f}{' U' if x > 0 else ' F'}"
        )
        trend_table["Variance_Pct"] = trend_table["Variance_Pct"].apply(lambda x: f"{x:.1f}%")
        trend_table.columns = ["Month", "Budget", "Actual", "Variance", "Variance %"]
        st.dataframe(trend_table, hide_index=True, use_container_width=True)

        # Best / Worst labels
        if best_month is not None and worst_month is not None:
            st.markdown("---")
            col_best, col_worst, col_trend = st.columns(3)
            with col_best:
                st.markdown(f"**Best Month:** {best_month['Month_Label']}")
                st.markdown(f"${best_month['Variance']:,.0f} ({best_month['Variance_Pct']:.1f}%)")
            with col_worst:
                st.markdown(f"**Worst Month:** {worst_month['Month_Label']}")
                st.markdown(f"${worst_month['Variance']:,.0f} ({worst_month['Variance_Pct']:.1f}%)")
            with col_trend:
                if len(trend_data) >= 2:
                    first_v, last_v = trend_data.iloc[0]["Variance_Pct"], trend_data.iloc[-1]["Variance_Pct"]
                    if last_v > first_v:
                        trend_label = "Worsening"
                        detail = f"Variance increased from {first_v:.1f}% to {last_v:.1f}%."
                    else:
                        trend_label = "Improving"
                        detail = f"Variance decreased from {first_v:.1f}% to {last_v:.1f}%."
                    st.markdown(f"**Trend:** {trend_label}")
                    st.caption(detail)

    # -----------------------------------------------------
    # Tab 5: Management Actions
    # -----------------------------------------------------
    with tab5:
        # Inject variance_id into each variance dict so the workflow module can use it
        enriched_explanations = []
        for item in ai_explanations:
            var = item.get("variance", {})
            period_val = var.get("Period", period)
            var_id = var.get("variance_id") or generate_variance_id(
                period=period_val,
                department=var.get("Department", ""),
                project_id=var.get("Project ID"),
                cost_center=var.get("Cost Center"),
                account_code=var.get("Account"),
                account_name=var.get("Account Name"),
            )
            item["variance"]["variance_id"] = var_id
            enriched_explanations.append(item)

        render_management_actions_tab(
            ai_explanations=enriched_explanations,
            period=period,
            total_budget=total_budget,
            total_actual=total_actual,
            openai_client=openai_client,
        )

    # -----------------------------------------------------
    # Tab 6: Transaction Drill-down
    # -----------------------------------------------------
    with tab6:
        if material_df.empty:
            st.info("No material variance available for drill-down.")
        else:
            material_df_reset = material_df.reset_index(drop=True)
            material_df_reset["Selection Label"] = (
                material_df_reset["Month"].dt.strftime("%Y-%m") + " | "
                + material_df_reset["Department"].astype(str) + " | "
                + material_df_reset["Account"].astype(str) + " | "
                + material_df_reset["Account Name"].astype(str)
            )
            selected_label = st.selectbox("Select a variance item", material_df_reset["Selection Label"])
            selected_row = material_df_reset[material_df_reset["Selection Label"] == selected_label].iloc[0]

            d1, d2, d3 = st.columns(3)
            d1.metric("Budget", f"${selected_row['Budget']:,.0f}")
            d2.metric("Actual", f"${selected_row['Actual']:,.0f}")
            d3.metric("Variance", f"${selected_row['Variance Amount']:,.0f} — {selected_row['Variance Direction']}")

            selected_month = selected_row["Month"].to_period("M")
            gl_month = transaction_df["Month"].dt.to_period("M")
            supporting_tx = transaction_df[
                (gl_month == selected_month)
                & (transaction_df["Entity"] == selected_row["Entity"])
                & (transaction_df["Department"] == selected_row["Department"])
                & (transaction_df["Cost Center"].astype(str) == str(selected_row["Cost Center"]))
                & (transaction_df["Account"].astype(str) == str(selected_row["Account"]))
            ].copy()
            supporting_tx["Abs_Amount"] = supporting_tx["Amount"].abs()
            supporting_tx = supporting_tx.sort_values("Abs_Amount", ascending=False)

            # Metadata cards with non-overlapping risk breakdown
            m1, m2, m3 = st.columns(3)
            total_tx = len(supporting_tx)
            po_col = supporting_tx["PO Number"] if "PO Number" in supporting_tx.columns else pd.Series([], dtype=object)
            jt_col = supporting_tx["Journal Type"] if "Journal Type" in supporting_tx.columns else pd.Series(dtype=object)

            missing_po_mask = po_col.isna()
            manual_journal_mask = jt_col.str.contains("Manual", na=False)

            missing_po_amt = supporting_tx.loc[missing_po_mask, "Amount"].sum()
            manual_journal_amt = supporting_tx.loc[manual_journal_mask, "Amount"].sum()
            both_mask = missing_po_mask & manual_journal_mask
            both_amt = supporting_tx.loc[both_mask, "Amount"].sum()

            missing_po_pct = (missing_po_mask.sum() / total_tx * 100) if total_tx > 0 else 0
            manual_journal_pct = (manual_journal_mask.sum() / total_tx * 100) if total_tx > 0 else 0
            both_pct = (both_mask.sum() / total_tx * 100) if total_tx > 0 else 0

            m1.metric(
                "Missing PO Exposure",
                f"{missing_po_pct:.1f}%",
                help=f"Missing PO Amount: ${missing_po_amt:,.0f} ({missing_po_mask.sum()} transactions)"
            )
            m2.metric(
                "Manual Journal Exposure",
                f"{manual_journal_pct:.1f}%",
                help=f"Manual Journal Amount: ${manual_journal_amt:,.0f} ({manual_journal_mask.sum()} transactions)"
            )
            m3.metric(
                "High-Risk (Both)",
                f"{both_pct:.1f}%",
                help=f"Transactions that are both manual journal AND missing PO: ${both_amt:,.0f} ({both_mask.sum()} transactions)"
            )
            st.caption("⚠️ Metrics may overlap. A transaction can be both a manual journal and missing PO.")

            # Transaction table
            tx_cols = ["Posting Date", "Vendor", "Description", "Amount", "PO Number", "Journal Type"]
            available_cols = [c for c in tx_cols if c in supporting_tx.columns]
            st.dataframe(supporting_tx[available_cols].head(20), hide_index=True, use_container_width=True)

            gl_total = supporting_tx["Amount"].sum()
            diff = abs(gl_total - selected_row["Actual"])
            if diff < 0.01:
                st.success(f"Actual Expense Evidence (${gl_total:,.0f}) reconciles to BvA Actual (${selected_row['Actual']:,.0f}).")
            else:
                st.error(f"Reconciliation difference between Actual Expense Evidence and BvA Actual: ${diff:,.0f}")

    # -----------------------------------------------------
    # Tab 7: Complete Variance Results
    # -----------------------------------------------------
    with tab7:
        # Filters
        filter_col1, filter_col2, filter_col3 = st.columns(3)
        with filter_col1:
            direction_filter = st.multiselect(
                "Direction", ["Unfavorable", "Favorable"], default=["Unfavorable", "Favorable"]
            )
        with filter_col2:
            materiality_filter = st.multiselect(
                "Materiality", ["Material", "Non-material"], default=["Material", "Non-material"]
            )
        with filter_col3:
            pattern_options = ["Recurring", "Timing", "N/A"]
            pattern_filter = st.multiselect("Pattern", pattern_options, default=pattern_options)

        filtered_df = variance_df.copy()
        if "Unfavorable" not in direction_filter:
            filtered_df = filtered_df[filtered_df["Variance Direction"] != "Unfavorable"]
        if "Favorable" not in direction_filter:
            filtered_df = filtered_df[filtered_df["Variance Direction"] != "Favorable"]
        if "Material" not in materiality_filter:
            filtered_df = filtered_df[~filtered_df["Review Required"]]
        if "Non-material" not in materiality_filter:
            filtered_df = filtered_df[filtered_df["Review Required"]]

        # Build result table columns
        result_cols = {
            "Month": filtered_df["Month"].dt.strftime("%Y-%m") if "Month" in filtered_df else "",
            "Department": filtered_df.get("Department", pd.Series([""] * len(filtered_df))).astype(str),
            "Cost Center": filtered_df.get("Cost Center", pd.Series([""] * len(filtered_df))).astype(str),
            "Account Code": filtered_df["Account"].astype(str),
            "Budget": filtered_df["Budget"].apply(lambda x: f"${x:,.0f}"),
            "Actual": filtered_df["Actual"].apply(lambda x: f"${x:,.0f}"),
            "Variance $": filtered_df["Variance Amount"].apply(
                lambda x: f"${x:,.0f}{' U' if x > 0 else ' F'}"
            ),
            "Variance %": filtered_df["Variance %"].apply(lambda x: f"{x*100:.1f}%"),
            "Materiality": filtered_df["Review Required"].map({True: "Yes", False: "No"}),
            "Pattern": "N/A",
            "Confidence": "N/A",
            "Owner": "TBD",
            "Action Status": "Open",
        }
        result_df = pd.DataFrame(result_cols)

        # Enrich with AI explanation data
        for idx, row in filtered_df.iterrows():
            acct = row.get("Account Name", "")
            dept = str(row.get("Department", ""))
            matching = [
                item for item in ai_explanations
                if item["variance"].get("Account Name") == acct
                and str(item["variance"].get("Department", "")) == dept
            ]
            if matching and matching[0].get("explanation"):
                exp = matching[0]["explanation"]
                result_df.at[idx, "Pattern"] = (
                    "Recurring" if (exp.recurring_impact or 0) > (exp.timing_impact or 0)
                    else "Timing"
                )
                result_df.at[idx, "Confidence"] = f"{exp.confidence_score:.0f}%" if exp.confidence_score else "N/A"
                if exp.management_action:
                    result_df.at[idx, "Owner"] = exp.management_action.owner
                    result_df.at[idx, "Action Status"] = exp.management_action.status

        st.dataframe(result_df, hide_index=True, use_container_width=True)
        st.markdown(f"**{len(result_df)} rows** (filtered from {len(variance_df)} total)")

        # Downloads
        dl1, dl2 = st.columns(2)
        with dl1:
            st.download_button(
                "Download filtered results (CSV)",
                result_df.to_csv(index=False).encode("utf-8"),
                "variance_results.csv",
                "text/csv",
            )
        with dl2:
            action_items = result_df[result_df["Action Status"] != "Completed"]
            st.download_button(
                "Download management report (CSV)",
                action_items.to_csv(index=False).encode("utf-8"),
                "management_actions.csv",
                "text/csv",
            )

