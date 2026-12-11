import streamlit as st
import pandas as pd
import requests
import plotly.express as px
import hashlib
import io
import json

API_URL = "http://127.0.0.1:8000"

REQUIRED_COLUMNS = [
    "date", "product", "category", "units_sold", "unit_price", "revenue", "cost"
]
NUMERIC_COLUMNS = ["units_sold", "unit_price", "revenue", "cost"]

st.set_page_config(page_title="Business Sales Analytics", layout="wide")


def get_api(endpoint, params=None):
    response = requests.get(
        f"{API_URL}{endpoint}", params=params, timeout=30
    )
    response.raise_for_status()
    return response.json()


st.title("Business Sales Analytics")
st.write("Upload and explore your business sales data.")

uploaded_file = st.file_uploader("Upload a CSV file", type=["csv"])

if uploaded_file is None:
    st.info("Upload a CSV file to get started.")
    st.stop()

file_bytes = uploaded_file.getvalue()
file_id = hashlib.sha256(file_bytes).hexdigest()

try:
    raw_df = pd.read_csv(io.BytesIO(file_bytes))
except Exception as e:
    st.error(f"Unable to read CSV file: {e}")
    st.stop()

if raw_df.empty:
    st.warning("The uploaded dataset is empty.")
    st.stop()

# ---- Column mapping: runs before upload so the API receives the names it needs
# (the API also accepts "month" in place of "date")
unmapped = [
    col for col in REQUIRED_COLUMNS
    if col not in raw_df.columns and not (col == "date" and "month" in raw_df.columns)
]

# A new file resets the mapping: nothing to ask if every column is present
if st.session_state.get("mapping_file") != file_id:
    st.session_state["mapping_file"] = file_id
    st.session_state["mapping"] = None if unmapped else {}

if st.session_state["mapping"] is None:
    st.subheader("Match Your Columns")
    st.write(
        "Some columns this dashboard needs were not found. "
        "Pick the matching column from your data for each one."
    )

    st.caption("First 5 rows of your data:")
    st.dataframe(raw_df.head(5))

    usable = list(raw_df.columns)
    numeric = raw_df.select_dtypes("number").columns.tolist()

    with st.form("column_mapping"):
        choices = {
            col: st.selectbox(
                f"Which column is '{col}'?",
                numeric if col in NUMERIC_COLUMNS else usable,
                index=None,
                placeholder="Select a column"
            )
            for col in unmapped
        }
        submitted = st.form_submit_button("Continue")

    if submitted:
        if None in choices.values():
            st.error("Please pick a column for every field.")
        else:
            st.session_state["mapping"] = choices
            st.rerun()
    st.stop()

for required, chosen in st.session_state["mapping"].items():
    raw_df[required] = raw_df[chosen]

payload = (
    raw_df.to_csv(index=False).encode()
    if st.session_state["mapping"] else file_bytes
)

# ---- Data processing options (sent to the API's /process endpoint)
st.sidebar.header("Data Processing Options")

remove_duplicates = st.sidebar.checkbox("Remove duplicate rows", value=True)

missing_choice = st.sidebar.selectbox(
    "Missing values",
    ["Fill with 0", "Drop rows"]
)

remove_outliers = st.sidebar.checkbox("Remove outliers", value=False)
outlier_columns, outlier_method, outlier_threshold = [], "iqr", 1.5

if remove_outliers:
    outlier_columns = st.sidebar.multiselect(
        "Columns to check for outliers",
        options=raw_df.select_dtypes("number").columns.tolist(),
        help="Only numeric columns can be checked."
    )
    outlier_method = st.sidebar.selectbox("Outlier method", ["iqr", "zscore"])
    outlier_threshold = st.sidebar.number_input(
        "Outlier threshold",
        min_value=0.1,
        value=1.5,
        step=0.1,
        help="Typical values: 1.5 for IQR, 3 for z-score"
    )

process_config = {
    "processing": {
        "remove_duplicates": remove_duplicates,
        "missing": {
            "enabled": True,
            "method": "drop" if missing_choice == "Drop rows" else "zero"
        },
        "outliers": {
            "enabled": remove_outliers and bool(outlier_columns),
            "columns": outlier_columns,
            "method": outlier_method,
            "threshold": outlier_threshold
        }
    }
}

# Reprocess whenever the file, the column mapping or a processing option changes
run_key = file_id + json.dumps(
    [st.session_state["mapping"], process_config], sort_keys=True
)
run_id = hashlib.sha256(run_key.encode()).hexdigest()[:12]

try:
    reload_data = st.button("Reload Dataset")

    if st.session_state.get("run_key") != run_key or reload_data:
        requests.post(
            f"{API_URL}/upload",
            files={"file": (
                uploaded_file.name,
                payload,
                "text/csv"
            )},
            timeout=60
        ).raise_for_status()

        requests.post(
            f"{API_URL}/process", json=process_config, timeout=60
        ).raise_for_status()

        st.session_state["run_key"] = run_key

    options = get_api("/filters/options")

except requests.RequestException as e:
    st.error(f"API request failed: {e}")
    st.stop()

if not options["min_month"] or not options["max_month"]:
    st.warning("The dataset is empty.")
    st.stop()

st.success("File uploaded successfully!")

st.sidebar.header("Dashboard Filters")

selected_categories = st.sidebar.multiselect(
    "Select Categories", options["categories"],
    default=options["categories"], key=f"categories_{run_id}"
)

selected_products = st.sidebar.multiselect(
    "Select Products", options["products"],
    default=options["products"], key=f"products_{run_id}"
)

min_date = pd.to_datetime(options["min_month"]).date()
max_date = pd.to_datetime(options["max_month"]).date()

date_range = st.sidebar.date_input(
    "Select Month Range", value=(min_date, max_date),
    min_value=min_date, max_value=max_date, key=f"dates_{run_id}"
)

rolling_window = st.sidebar.slider("Rolling Average (Months)", 1, 12, 3)

ranking_metric = st.sidebar.selectbox(
    "Rank Products By", ["revenue", "profit", "units_sold"]
)

top_n = st.sidebar.slider("Number of Top Products", 1, 20, 5)

if len(date_range) != 2:
    st.warning("Please select a complete date range.")
    st.stop()

if not selected_categories or not selected_products:
    st.warning("Please select categories and products.")
    st.stop()

params = {
    "category": selected_categories,
    "product": selected_products,
    "start_month": date_range[0].strftime("%Y-%m"),
    "end_month": date_range[1].strftime("%Y-%m")
}

try:
    summary = get_api("/analysis/summary", params)
    category_data = pd.DataFrame(get_api("/analysis/categories", params))

    monthly_data = pd.DataFrame(get_api(
        "/analysis/monthly", {**params, "window": rolling_window}
    ))

    top_products = pd.DataFrame(get_api(
        "/analysis/top-products",
        {**params, "n": top_n, "metric": ranking_metric}
    ))

    sales_data = pd.DataFrame(get_api(
        "/sales", {**params, "limit": 1000}
    ))

except requests.RequestException as e:
    st.error(f"API request failed: {e}")
    st.stop()

if summary["records"] == 0:
    st.warning("No data matches your selected filters.")
    st.stop()

st.subheader("Business Performance Overview")

col1, col2, col3, col4, col5 = st.columns(5)

col1.metric("Total Revenue", f"${summary['total_revenue']:,.2f}")
col2.metric("Total Cost", f"${summary['total_cost']:,.2f}")
col3.metric("Total Profit", f"${summary['total_profit']:,.2f}")
col4.metric("Units Sold", f"{summary['total_units']:,}")
col5.metric("Profit Margin", f"{summary['profit_margin_pct']:.2f}%")

st.subheader("Revenue by Category")

if not category_data.empty:
    fig = px.pie(
        category_data, names="category", values="revenue", hole=0.4
    )
    st.plotly_chart(fig, key="category_chart")

st.subheader("Monthly Financial Trends")

if not monthly_data.empty:
    monthly_data = monthly_data.sort_values("month")

    fig = px.line(
        monthly_data, x="month", y=["revenue", "profit"],
        markers=True, title="Monthly Revenue and Profit",
        labels={"value": "Amount ($)", "month": "Month"}
    )
    st.plotly_chart(fig, key="monthly_chart")

    fig = px.line(
        monthly_data, x="month",
        y=["rolling_revenue", "rolling_profit"],
        title=f"{rolling_window}-Month Rolling Average",
        labels={"value": "Amount ($)", "month": "Month"}
    )
    st.plotly_chart(fig, key="rolling_chart")

metric_label = ranking_metric.replace("_", " ").title()

st.subheader(f"Top {top_n} Products by {metric_label}")

if not top_products.empty:
    fig = px.bar(
        top_products, x="product", y="value", color="product",
        labels={"value": metric_label}
    )
    st.plotly_chart(fig, key="products_chart")

st.divider()
st.subheader("Ask a Question About Your Data")

st.caption(
    "Ask one of the supported business questions below. "
    "Answers use your selected dashboard filters."
)

question = st.text_input(
    "Enter your business question",
    placeholder="Which product generated the most revenue?",
    key="business_question"
)

product_questions = {
    "which product generated the most revenue": "revenue",
    "what is the best-selling product": "units_sold",
    "which product generated the most profit": "profit"
}

month_questions = {
    "which month had the highest profit": "profit",
    "which month had the highest revenue": "revenue"
}

category_questions = {
    "which category is the most profitable": "profit",
    "which category generated the most revenue": "revenue"
}

summary_questions = {
    "what is the total revenue": "total_revenue",
    "what is the total profit": "total_profit",
    "what is the total cost": "total_cost"
}

if st.button("Analyze"):
    q = question.lower().strip().rstrip("?")

    try:
        if not q:
            st.warning("Please enter a question.")

        elif q in product_questions:
            metric = product_questions[q]
            result = get_api(
                "/analysis/top-products",
                {**params, "n": 1, "metric": metric}
            )

            if result:
                best = result[0]
                value = best["value"]

                if metric == "units_sold":
                    value = f"{value:,.0f} units"
                else:
                    value = f"${value:,.2f}"

                st.success(
                    f"{best['product']} ranked first by "
                    f"{metric.replace('_', ' ')} with {value}."
                )
            else:
                st.warning("No matching products found.")

        elif q in month_questions:
            metric = month_questions[q]

            if not monthly_data.empty:
                best = monthly_data.loc[monthly_data[metric].idxmax()]
                st.success(
                    f"{best['month']} had the highest "
                    f"{metric} at ${best[metric]:,.2f}."
                )

        elif q in category_questions:
            metric = category_questions[q]

            if not category_data.empty:
                best = category_data.loc[category_data[metric].idxmax()]
                st.success(
                    f"{best['category']} ranked first by "
                    f"{metric} with ${best[metric]:,.2f}."
                )

        elif q in summary_questions:
            metric = summary_questions[q]
            label = metric.replace("_", " ").capitalize()
            st.success(f"{label} is ${summary[metric]:,.2f}.")

        elif q == "what is the profit margin":
            st.success(
                f"The profit margin is {summary['profit_margin_pct']:.2f}%."
            )

        else:
            st.warning(
                "Question not supported. Please try one of the examples below."
            )

    except requests.RequestException as e:
        st.error(f"Analysis failed: {e}")

st.markdown("**Example questions:**")

examples = [
    "Which product generated the most revenue?",
    "Which month had the highest profit?",
    "What is the best-selling product?",
    "Which category is the most profitable?",
    "What is the total revenue?",
    "What is the total profit?",
    "What is the profit margin?"
]

for example in examples:
    st.write(f"- {example}")

st.divider()

with st.expander("View Sales Dataset"):
    st.dataframe(sales_data)
    st.caption(
        f"Showing {len(sales_data):,} of "
        f"{summary['records']:,} matching records."
    )
    