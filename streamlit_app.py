import streamlit as st
import pandas as pd
import requests
import plotly.express as px

API_URL = "http://127.0.0.1:8000"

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

if uploaded_file is not None:
    try:
        requests.post(
            f"{API_URL}/upload",
            files={"file": (uploaded_file.name, uploaded_file.getvalue(), "text/csv")}
        ).raise_for_status()
        requests.post(f"{API_URL}/process", json={}).raise_for_status()
        response = requests.get(f"{API_URL}/data", params={"limit": 1000000})
        response.raise_for_status()
        df = pd.DataFrame(response.json()["data"])
    except requests.RequestException as e:
        st.error(f"API request failed: {e}")
        st.stop()

    if df.empty:
        st.warning("The uploaded dataset is empty.")
        st.stop()

    df["date"] = pd.to_datetime(df["date"])

    st.sidebar.header("Dashboard Filters")

    selected_categories = st.sidebar.multiselect(
        "Select Categories",
        options=sorted(df["category"].unique()),
        default=sorted(df["category"].unique())
    )

    selected_products = st.sidebar.multiselect(
        "Select Products",
        options=sorted(df["product"].unique()),
        default=sorted(df["product"].unique())
    )

    date_range = st.sidebar.date_input(
        "Select Date Range",
        value=(df["date"].min().date(),
               df["date"].max().date())
    )

    df = df[
        df["category"].isin(selected_categories)
        & df["product"].isin(selected_products)
    ]

    if len(date_range) == 2:
        df = df[
            (df["date"].dt.date >= date_range[0])
            & (df["date"].dt.date <= date_range[1])
        ]

    if df.empty:
        st.warning("No data matches your selected filters.")
        st.stop()
    st.success("File uploaded successfully!")

    st.subheader("Business Performance Overview")

    total_revenue = df["revenue"].sum()
    total_cost = df["cost"].sum()
    total_profit = total_revenue - total_cost
    total_units = df["units_sold"].sum()

    col1, col2, col3, col4 = st.columns(4)

    col1.metric("Total Revenue", f"${total_revenue:,.2f}")
    col2.metric("Total Cost", f"${total_cost:,.2f}")
    col3.metric("Total Profit", f"${total_profit:,.2f}")
    col4.metric("Units Sold", f"{total_units:,}")

    st.subheader("Revenue by Category")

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
