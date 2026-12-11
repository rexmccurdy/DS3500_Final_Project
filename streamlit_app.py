import streamlit as st
import pandas as pd
import requests
import plotly.express as px

API_URL = "http://127.0.0.1:8000"

REQUIRED_COLUMNS = ["date", "product", "category", "units_sold", "revenue", "cost"]
NUMERIC_COLUMNS = ["units_sold", "revenue", "cost"]

st.set_page_config(
    page_title="Business Sales Analytics",
    layout="wide"
)

st.title("Business Sales Analytics")
st.write("Upload and explore your business sales data.")

uploaded_file = st.file_uploader(
    "Upload a CSV file",
    type=["csv"]
)

st.sidebar.header("Data Processing Options")

remove_duplicates = st.sidebar.checkbox("Remove duplicate rows", value=True)

missing_choice = st.sidebar.selectbox(
    "Missing values",
    ["Fill with 0", "Drop rows", "Leave as is"]
)

remove_outliers = st.sidebar.checkbox("Remove outliers", value=False)
outlier_columns, outlier_method, outlier_threshold = [], "iqr", 1.5

if remove_outliers:
    header_columns = []
    if uploaded_file is not None:
        try:
            header_columns = pd.read_csv(uploaded_file).select_dtypes("number").columns.tolist()
        except Exception:
            pass
        uploaded_file.seek(0)

    outlier_columns = st.sidebar.multiselect(
        "Columns to check for outliers",
        options=header_columns,
        help="Only numeric columns can be checked. Use the column names from your file."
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
            "enabled": missing_choice != "Leave as is",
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

if uploaded_file is not None:
    try:
        requests.post(
            f"{API_URL}/upload",
            params={"strict": "false"},
            files={"file": (uploaded_file.name, uploaded_file.getvalue(), "text/csv")}
        ).raise_for_status()
        requests.post(f"{API_URL}/process", json=process_config).raise_for_status()
        response = requests.get(f"{API_URL}/data", params={"limit": 1000000})
        response.raise_for_status()
        df = pd.DataFrame(response.json()["data"])
    except requests.RequestException as e:
        st.error(f"API request failed: {e}")
        st.stop()

    if df.empty:
        st.warning("The uploaded dataset is empty.")
        st.stop()

    unmapped = [col for col in REQUIRED_COLUMNS if col not in df.columns]

    # A new file resets the mapping: nothing to ask if every column is present
    if st.session_state.get("mapping_file") != uploaded_file.file_id:
        st.session_state["mapping_file"] = uploaded_file.file_id
        st.session_state["mapping"] = None if unmapped else {}

    if st.session_state["mapping"] is None:
        st.subheader("Match Your Columns")
        st.write(
            "Some columns this dashboard uses were not found. "
            "Pick the matching column from your data, or N/A to skip it."
        )

        st.caption("First 5 rows of your data:")
        st.dataframe(df.head(5))

        usable = [c for c in df.columns if c != "id"]
        numeric = [c for c in df.select_dtypes("number").columns if c != "id"]

        with st.form("column_mapping"):
            choices = {
                col: st.selectbox(
                    f"Which column is '{col}'?",
                    ["N/A"] + (numeric if col in NUMERIC_COLUMNS else usable)
                )
                for col in unmapped
            }
            submitted = st.form_submit_button("Continue")

        if submitted:
            st.session_state["mapping"] = choices
            st.rerun()
        st.stop()

    for required, chosen in st.session_state["mapping"].items():
        if chosen != "N/A":
            df[required] = df[chosen]

    def needs(what, *columns, where=st):
        """Return True if all columns exist; otherwise show a message and return False."""
        missing = [c for c in columns if c not in df.columns]
        if missing:
            where.info(f"{', '.join(missing)} column(s) needed for {what}")
            return False
        return True

    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"])

    st.sidebar.header("Dashboard Filters")

    if "category" in df.columns:
        selected_categories = st.sidebar.multiselect(
            "Select Categories",
            options=sorted(df["category"].unique()),
            default=sorted(df["category"].unique())
        )

    if "product" in df.columns:
        selected_products = st.sidebar.multiselect(
            "Select Products",
            options=sorted(df["product"].unique()),
            default=sorted(df["product"].unique())
        )

    if "date" in df.columns:
        date_range = st.sidebar.date_input(
            "Select Date Range",
            value=(df["date"].min().date(),
                   df["date"].max().date())
        )

    if "category" in df.columns:
        df = df[df["category"].isin(selected_categories)]

    if "product" in df.columns:
        df = df[df["product"].isin(selected_products)]

    if "date" in df.columns and len(date_range) == 2:
        df = df[
            (df["date"].dt.date >= date_range[0])
            & (df["date"].dt.date <= date_range[1])
        ]

    if df.empty:
        st.warning("No data matches your selected filters.")
        st.stop()
    st.success("File uploaded successfully!")

    st.subheader("Business Performance Overview")

    col1, col2, col3, col4 = st.columns(4)

    if needs("this metric", "revenue", where=col1):
        col1.metric("Total Revenue", f"${df['revenue'].sum():,.2f}")

    if needs("this metric", "cost", where=col2):
        col2.metric("Total Cost", f"${df['cost'].sum():,.2f}")

    if needs("this metric", "revenue", "cost", where=col3):
        col3.metric("Total Profit", f"${df['revenue'].sum() - df['cost'].sum():,.2f}")

    if needs("this metric", "units_sold", where=col4):
        col4.metric("Units Sold", f"{df['units_sold'].sum():,}")

    st.subheader("Revenue by Category")

    if needs("this graph", "category", "revenue"):
        category_revenue = df.groupby(
            "category", as_index=False
        )["revenue"].sum()

        fig = px.pie(
            category_revenue,
            names="category",
            values="revenue",
            hole=0.4
        )

        st.plotly_chart(fig)

    st.subheader("Monthly Financial Trends")

    if needs("this graph", "date", "revenue", "cost"):
        df["month"] = df["date"].dt.strftime("%Y-%m")
        df["profit"] = df["revenue"] - df["cost"]

        monthly_data = df.groupby(
            "month", as_index=False
        )[["revenue", "profit"]].sum()

        fig = px.line(
            monthly_data,
            x="month",
            y=["revenue", "profit"],
            markers=True,
            title="Monthly Revenue and Profit",
            labels={"value": "Amount ($)", "month": "Month"}
        )

        st.plotly_chart(fig)

    st.subheader("Top 5 Products by Revenue")

    if needs("this graph", "product", "revenue"):
        top_products = df.groupby(
            "product", as_index=False
        )["revenue"].sum()

        top_products = top_products.nlargest(5, "revenue")

        fig = px.bar(
            top_products,
            x="product",
            y="revenue",
            color="product",
            title="Top 5 Revenue-Generating Products"
        )

        st.plotly_chart(fig)

    st.divider()
    st.subheader("Ask a Question About Your Data")

    question = st.text_input(
        "Enter your business question",
        placeholder="Which product generated the most revenue?"
    )

    if st.button("Analyze"):
        if question.strip():
            st.info("Backend integration coming soon.")
        else:
            st.warning("Please enter a question.")

    st.markdown("**Example questions:**")
    st.write("- Which product generated the most revenue?")
    st.write("- Which month had the highest profit?")
    st.write("- What is the best-selling product?")
    st.write("- Which category is the most profitable?")

    st.divider()


    with st.expander("View Sales Dataset"):
        st.dataframe(df)
        st.caption(f"Total records: {len(df)}")
