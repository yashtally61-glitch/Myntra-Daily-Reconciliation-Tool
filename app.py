import streamlit as st
import pandas as pd
import numpy as np
import io
from datetime import datetime

st.set_page_config(
    page_title="Myntra Seller Charge Validator",
    page_icon="🛍️",
    layout="wide"
)

# ── Styling ────────────────────────────────────────────────────────────────────
st.markdown("""
<style>
    .block-container { padding-top: 1.5rem; }
    .metric-card {
        background: #f8f9fa;
        border-radius: 10px;
        padding: 16px 20px;
        border-left: 4px solid #4f46e5;
    }
    .metric-card h3 { margin: 0; font-size: 13px; color: #6b7280; }
    .metric-card h2 { margin: 4px 0 0; font-size: 26px; }
    .stDataFrame { border-radius: 8px; }
    .section-header {
        font-size: 15px;
        font-weight: 600;
        color: #1f2937;
        margin: 1.2rem 0 0.4rem;
        border-bottom: 1px solid #e5e7eb;
        padding-bottom: 6px;
    }
</style>
""", unsafe_allow_html=True)

# ── Condition sheet helpers ────────────────────────────────────────────────────
@st.cache_data
def load_condition(file_bytes):
    df = pd.read_excel(io.BytesIO(file_bytes))
    df.columns = [
        'Category', 'Comm_Min', 'Comm_Max', 'Comm_Pct',
        'GT_Min', 'GT_Max', 'GT_Charges',
        'Fix_Min', 'Fix_Max', 'Fix_Fee'
    ]
    return df

def lookup(cond_df, category, selling_price):
    rows = cond_df[
        (cond_df['Category'].str.lower() == str(category).lower()) &
        (cond_df['Comm_Min'] <= selling_price) &
        (cond_df['Comm_Max'] > selling_price)
    ]
    if rows.empty:
        return None, None, None, None
    r = rows.iloc[0]
    return float(r['Comm_Pct']), float(r['GT_Charges']), float(r['Fix_Fee']), r['Category']

# ── Order report helpers ───────────────────────────────────────────────────────
ORDER_STATUS_MAP = {
    'C':   'Cancelled',
    'F':   'Forward / Delivered',
    'SH':  'Shipped',
    'PK':  'Packed',
    'RTO': 'Return to Origin',
    'WP':  'Waiting for Pickup',
}

@st.cache_data
def load_orders(file_bytes, is_excel: bool):
    if is_excel:
        df = pd.read_excel(io.BytesIO(file_bytes))
    else:
        df = pd.read_csv(io.BytesIO(file_bytes))
    df.columns = df.columns.str.strip().str.lower()
    return df

def validate(orders_df, cond_df):
    result = orders_df.copy()

    # Normalise column names that may differ
    col_map = {
        'article type': 'article_type',
        'articletype':  'article_type',
        'seller price': 'seller_price',
        'sellerprice':  'seller_price',
        'gt charges':   'gt_charges',
        'gtcharges':    'gt_charges',
        'final amount': 'final_amount',
        'finalamount':  'final_amount',
        'total mrp':    'total_mrp',
        'totalmrp':     'total_mrp',
        'order status': 'order_status',
        'orderstatus':  'order_status',
        'po_type':      'po_type',
    }
    result.rename(columns={k: v for k, v in col_map.items() if k in result.columns}, inplace=True)

    exp_comm, exp_gt, exp_fix, exp_comm_pct = [], [], [], []
    for _, row in result.iterrows():
        sp = row.get('seller_price', 0) or 0
        at = row.get('article_type', '')
        cp, gt, ff, _ = lookup(cond_df, at, float(sp))
        exp_comm.append(round(float(sp) * cp, 2) if cp is not None else np.nan)
        exp_gt.append(gt)
        exp_fix.append(ff)
        exp_comm_pct.append(f"{cp*100:.1f}%" if cp is not None else "N/A")

    result['expected_comm_pct'] = exp_comm_pct
    result['expected_gt']       = exp_gt
    result['expected_fix_fee']  = exp_fix
    result['expected_commission'] = exp_comm

    result['gt_ok']  = result['gt_charges'].astype(float) == pd.to_numeric(result['expected_gt'], errors='coerce')
    result['gt_diff'] = result['gt_charges'].astype(float) - pd.to_numeric(result['expected_gt'], errors='coerce')

    return result

# ── UI ─────────────────────────────────────────────────────────────────────────
st.title("🛍️ Myntra Seller Charge Validator")
st.caption("Upload your Myntra Seller Orders Report (CSV or Excel) + the Charge Condition sheet (Excel) to validate GT Charges, Fix Fee, and Commission against the official rate card.")

st.markdown("---")
col_up1, col_up2 = st.columns(2)

with col_up1:
    st.markdown("#### 📦 Seller Orders Report")
    order_file = st.file_uploader("CSV or Excel export from Myntra seller panel", type=["csv", "xlsx", "xls"], key="orders")

with col_up2:
    st.markdown("#### 📋 Charge Condition Sheet")
    cond_file = st.file_uploader("Excel file with category-wise charge slabs", type=["xlsx", "xls"], key="cond")

if not order_file or not cond_file:
    st.info("👆 Upload both files above to begin analysis.")
    st.stop()

# ── Load & Validate ────────────────────────────────────────────────────────────
with st.spinner("Processing files…"):
    cond_bytes  = cond_file.read()
    order_bytes = order_file.read()
    is_excel    = order_file.name.endswith((".xlsx", ".xls"))

    try:
        cond_df   = load_condition(cond_bytes)
        orders_df = load_orders(order_bytes, is_excel)
        result_df = validate(orders_df, cond_df)
    except Exception as e:
        st.error(f"❌ Error processing files: {e}")
        st.stop()

# ── Sidebar Filters ────────────────────────────────────────────────────────────
with st.sidebar:
    st.header("🔍 Filters")

    statuses = result_df.get('order_status', pd.Series(dtype=str)).dropna().unique().tolist()
    status_labels = {k: f"{k} – {ORDER_STATUS_MAP.get(k, k)}" for k in statuses}
    sel_status = st.multiselect(
        "Order Status",
        options=statuses,
        default=statuses,
        format_func=lambda x: status_labels.get(x, x)
    )

    article_types = sorted(result_df.get('article_type', pd.Series(dtype=str)).dropna().unique().tolist())
    sel_at = st.multiselect("Article Type", options=article_types, default=article_types)

    po_types = result_df.get('po_type', pd.Series(dtype=str)).dropna().unique().tolist()
    sel_po = st.multiselect("PO Type", options=po_types, default=po_types)

    show_mismatch_only = st.toggle("Show GT mismatches only", value=False)

    st.markdown("---")
    st.caption(f"Total records loaded: **{len(result_df):,}**")

# Apply filters
filt = result_df.copy()
if 'order_status' in filt.columns and sel_status:
    filt = filt[filt['order_status'].isin(sel_status)]
if 'article_type' in filt.columns and sel_at:
    filt = filt[filt['article_type'].isin(sel_at)]
if 'po_type' in filt.columns and sel_po:
    filt = filt[filt['po_type'].isin(sel_po)]
if show_mismatch_only:
    filt = filt[~filt['gt_ok'].fillna(True)]

# ── KPI Cards ──────────────────────────────────────────────────────────────────
st.markdown("### 📊 Summary")
k1, k2, k3, k4, k5 = st.columns(5)

total        = len(filt)
gt_ok        = int(filt['gt_ok'].sum())
gt_bad       = total - gt_ok
gt_overcharge = filt['gt_diff'].fillna(0).sum()
delivered    = int((filt.get('order_status', pd.Series()) == 'F').sum()) if 'order_status' in filt.columns else 0

with k1:
    st.metric("Total Orders (filtered)", f"{total:,}")
with k2:
    st.metric("GT Charges ✅ Correct", f"{gt_ok:,}", delta=None)
with k3:
    st.metric("GT Charges ❌ Mismatch", f"{gt_bad:,}", delta=None)
with k4:
    color = "🔴" if gt_overcharge > 0 else "🟢"
    st.metric(f"{color} GT Overcharge (₹)", f"₹{gt_overcharge:,.0f}")
with k5:
    st.metric("Delivered Orders", f"{delivered:,}")

st.markdown("---")

# ── Tabs ───────────────────────────────────────────────────────────────────────
tab1, tab2, tab3, tab4 = st.tabs(["📋 Validated Orders", "⚠️ Charge Mismatches", "📈 Analytics", "📖 Condition Sheet"])

# ── Tab 1: All orders ──────────────────────────────────────────────────────────
with tab1:
    st.markdown('<p class="section-header">All Orders with Validation Columns</p>', unsafe_allow_html=True)

    display_cols = [
        'order release id', 'article_type', 'po_type', 'order_status',
        'seller_price', 'gt_charges', 'expected_gt', 'gt_ok', 'gt_diff',
        'expected_comm_pct', 'final_amount', 'total_mrp'
    ]
    display_cols = [c for c in display_cols if c in filt.columns]
    show_df = filt[display_cols].copy()

    show_df['gt_ok'] = show_df['gt_ok'].map({True: '✅', False: '❌'})

    def highlight_gt(row):
        color = ''
        if row.get('gt_ok') == '❌':
            color = 'background-color: #fef2f2'
        return [color] * len(row)

    st.dataframe(
        show_df.style.apply(highlight_gt, axis=1),
        use_container_width=True,
        height=460
    )

    buf = io.BytesIO()
    filt.to_excel(buf, index=False)
    st.download_button("⬇️ Download Full Validated Sheet (Excel)", buf.getvalue(),
                       file_name="myntra_validated_orders.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# ── Tab 2: Mismatches ──────────────────────────────────────────────────────────
with tab2:
    mismatches = filt[~filt['gt_ok'].fillna(True)].copy()
    st.markdown(f'<p class="section-header">GT Charge Mismatches — {len(mismatches):,} orders</p>', unsafe_allow_html=True)

    if mismatches.empty:
        st.success("🎉 No GT charge mismatches found in the filtered data!")
    else:
        mismatch_cols = [
            'order release id', 'article_type', 'po_type', 'order_status',
            'seller_price', 'gt_charges', 'expected_gt', 'gt_diff'
        ]
        mismatch_cols = [c for c in mismatch_cols if c in mismatches.columns]
        st.dataframe(mismatches[mismatch_cols].reset_index(drop=True), use_container_width=True, height=400)

        # Category-wise mismatch summary
        st.markdown('<p class="section-header">Mismatch Summary by Category</p>', unsafe_allow_html=True)
        if 'article_type' in mismatches.columns:
            summary = mismatches.groupby('article_type').agg(
                Orders=('gt_diff', 'count'),
                Total_GT_Diff=('gt_diff', 'sum'),
                Avg_GT_Diff=('gt_diff', 'mean')
            ).round(2).reset_index()
            summary.columns = ['Article Type', 'Orders', 'Total GT Diff (₹)', 'Avg GT Diff (₹)']
            st.dataframe(summary.sort_values('Total GT Diff (₹)', ascending=False), use_container_width=True)

        buf2 = io.BytesIO()
        mismatches.to_excel(buf2, index=False)
        st.download_button("⬇️ Download Mismatch Report (Excel)", buf2.getvalue(),
                           file_name="myntra_gt_mismatches.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# ── Tab 3: Analytics ───────────────────────────────────────────────────────────
with tab3:
    st.markdown('<p class="section-header">Order Status Distribution</p>', unsafe_allow_html=True)
    if 'order_status' in filt.columns:
        status_counts = filt['order_status'].map(ORDER_STATUS_MAP).value_counts().reset_index()
        status_counts.columns = ['Status', 'Count']
        st.bar_chart(status_counts.set_index('Status'))

    col_a, col_b = st.columns(2)

    with col_a:
        st.markdown('<p class="section-header">Revenue by Article Type (Final Amount)</p>', unsafe_allow_html=True)
        if 'article_type' in filt.columns and 'final_amount' in filt.columns:
            rev_at = filt.groupby('article_type')['final_amount'].sum().sort_values(ascending=False).reset_index()
            rev_at.columns = ['Article Type', 'Total Final Amount (₹)']
            st.dataframe(rev_at, use_container_width=True, hide_index=True)

    with col_b:
        st.markdown('<p class="section-header">GT Charge Mismatch by Article Type</p>', unsafe_allow_html=True)
        if 'article_type' in filt.columns:
            mismatch_by_at = filt[~filt['gt_ok'].fillna(True)].groupby('article_type').agg(
                Mismatches=('gt_diff', 'count'),
                Total_Overcharge=('gt_diff', 'sum')
            ).reset_index()
            mismatch_by_at.columns = ['Article Type', 'Mismatches', 'Total Overcharge (₹)']
            if mismatch_by_at.empty:
                st.success("No mismatches.")
            else:
                st.dataframe(mismatch_by_at.sort_values('Total Overcharge (₹)', ascending=False),
                             use_container_width=True, hide_index=True)

    st.markdown('<p class="section-header">Top 10 Selling Price Buckets</p>', unsafe_allow_html=True)
    if 'seller_price' in filt.columns:
        filt['price_bucket'] = pd.cut(
            filt['seller_price'].astype(float),
            bins=[0, 300, 500, 700, 900, 1000, 2000, 99999],
            labels=['0–300', '301–500', '501–700', '701–900', '901–1000', '1001–2000', '2000+']
        )
        bucket_counts = filt['price_bucket'].value_counts().sort_index().reset_index()
        bucket_counts.columns = ['Price Bucket', 'Orders']
        st.bar_chart(bucket_counts.set_index('Price Bucket'))

    st.markdown('<p class="section-header">State-wise Order Volume (Top 15)</p>', unsafe_allow_html=True)
    if 'state' in filt.columns:
        state_cnt = filt['state'].value_counts().head(15).reset_index()
        state_cnt.columns = ['State', 'Orders']
        st.bar_chart(state_cnt.set_index('State'))

# ── Tab 4: Condition Sheet ─────────────────────────────────────────────────────
with tab4:
    st.markdown('<p class="section-header">Charge Condition Rate Card</p>', unsafe_allow_html=True)
    st.caption("This is the uploaded Myntra condition sheet defining GT Charges, Fix Fee, and Commission % per category and price slab.")

    filter_cat = st.selectbox("Filter by Category", ["All"] + sorted(cond_df['Category'].unique().tolist()))
    display_cond = cond_df if filter_cat == "All" else cond_df[cond_df['Category'] == filter_cat]

    display_cond_clean = display_cond.copy()
    display_cond_clean.columns = [
        'Category', 'Comm Min Price', 'Comm Max Price', 'Commission %',
        'GT Min Price', 'GT Max Price', 'GT Charges',
        'Fix Fee Min', 'Fix Fee Max', 'Fix Fee'
    ]
    display_cond_clean['Commission %'] = (display_cond_clean['Commission %'] * 100).round(1).astype(str) + '%'

    st.dataframe(display_cond_clean.reset_index(drop=True), use_container_width=True, hide_index=True)
