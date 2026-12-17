"""TidyData - Data Cleaning Assistant. Run with:  streamlit run app.py

Flow:  upload -> find_problems() -> user picks fixes -> clean() -> re-check -> download
"""
import io
import os

import pandas as pd
import streamlit as st

# =====================================================================
# PART 1: FIND PROBLEMS
# =====================================================================


def to_number(series):
    """Turn text like '₹18,000' into a number. Values that cannot be read become empty."""
    text = series.astype(str).str.replace("₹", "", regex=False).str.replace(",", "", regex=False)
    return pd.to_numeric(text, errors="coerce")


def find_problems(df):
    """Scan the table. Returns a list of (problem, column, details)."""
    found = []

    for col in df.columns:                                     # 1. missing values
        missing = int(df[col].isna().sum())
        if missing:
            found.append(("Missing values", col, f"{missing} rows ({missing * 100 / len(df):.1f}%)"))

    if df.duplicated().sum():                                  # 2. duplicate rows
        found.append(("Duplicate rows", "all columns", f"{int(df.duplicated().sum())} rows"))

    for col in df.columns:
        if pd.api.types.is_numeric_dtype(df[col]):
            continue                                           # the next checks are for text columns
        text = df[col].dropna().astype(str)

        if to_number(text).notna().mean() > 0.8:               # 3. numbers stored as text
            odd = text[text.str.contains("₹|,")]
            if len(odd):
                found.append(("Numbers stored as text", col, f"{len(odd)} values like '{odd.iloc[0]}'"))
            continue

        if "date" in col.lower():                              # 4. mixed date formats
            iso = text.str.match(r"^\d{4}-\d{2}-\d{2}$").sum()
            slash = text.str.match(r"^\d{2}/\d{2}/\d{4}$").sum()
            if iso and slash:
                found.append(("Mixed date formats", col, f"{iso} rows as 2026-03-04, {slash} rows as 04/03/2026"))
            continue

        spellings = text.nunique()                             # 5. same word, different spelling
        real = text.str.strip().str.lower().nunique()
        if real < spellings:
            found.append(("Inconsistent text", col, f"{spellings} spellings for {real} different values"))

    for col in df.columns:                                     # 6. outliers (IQR rule)
        values = df[col] if pd.api.types.is_numeric_dtype(df[col]) else to_number(df[col])
        values = values.dropna()
        if col == "order_id" or values.nunique() < 3:
            continue
        q1, q3 = values.quantile(0.25), values.quantile(0.75)
        low, high = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
        count = int(((values < low) | (values > high)).sum())
        if 0 < count <= 0.05 * len(values):                    # over 5% is probably a real group, not an error
            found.append(("Possible outliers", col, f"{count} values outside {low:.0f} to {high:.0f}"))
    return found


# =====================================================================
# PART 2: CLEAN
# =====================================================================


def clean(df, c):
    """Apply the user's choices `c` to a copy of the data. Returns (cleaned data, log)."""
    df, log = df.copy(), []

    # Step A: fix formats first
    for col in c["text_cols"]:
        before = df[col].dropna().nunique()
        df[col] = df[col].str.strip().str.title()
        log.append(f"{col}: made text consistent ({before} spellings -> {df[col].dropna().nunique()})")

    for col in c["number_cols"]:
        empty_before = df[col].isna().sum()
        df[col] = to_number(df[col])
        log.append(f"{col}: converted text such as '₹18,000' to numbers "
                   f"({df[col].isna().sum() - empty_before} values could not be read)")

    for col in c["date_cols"]:
        empty_before = df[col].isna().sum()
        slash_format = "%d/%m/%Y" if c["day_first"] else "%m/%d/%Y"
        iso = pd.to_datetime(df[col], format="%Y-%m-%d", errors="coerce")
        slash = pd.to_datetime(df[col], format=slash_format, errors="coerce")
        df[col] = iso.fillna(slash)
        log.append(f"{col}: made one date format ({df[col].isna().sum() - empty_before} dates could not be read)")

    # Step B: remove duplicates
    if c["remove_dups"]:
        before = len(df)
        df = df.drop_duplicates()
        log.append(f"Removed {before - len(df)} duplicate rows")

    # Step C: outliers become empty cells, so Step D can fill them
    for col in c["outlier_cols"]:
        q1, q3 = df[col].quantile(0.25), df[col].quantile(0.75)
        low, high = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
        bad = (df[col] < low) | (df[col] > high)
        df.loc[bad, col] = float("nan")
        log.append(f"{col}: marked {int(bad.sum())} outliers outside {low:.0f} to {high:.0f} as empty")

    # Step D: fill empty cells
    for col, method in c["fill"].items():
        empty = int(df[col].isna().sum())
        if method is None or empty == 0:
            continue
        if method == "drop":
            df = df.dropna(subset=[col])
            log.append(f"{col}: removed {empty} rows with no value")
            continue
        if method in ("median", "mean"):
            value, how = getattr(df[col], method)(), method
        elif method == "mode":
            value, how = df[col].mode()[0], "most common value"
        else:
            value, how = method, f"'{method}'"
        df[col] = df[col].fillna(value)
        log.append(f"{col}: filled {empty} empty values with {how}")

    # Step E: show whole numbers without ".0"
    for col in set(c["number_cols"]) | set(c["fill"]):
        if pd.api.types.is_float_dtype(df[col]) and (df[col].dropna() % 1 == 0).all():
            df[col] = df[col].astype("Int64")
    return df, log


# =====================================================================
# PART 3: SCREEN
# =====================================================================
st.set_page_config(page_title="TidyData", page_icon="🧹", layout="wide")
st.title("🧹 TidyData")
st.caption("Data Cleaning Assistant: upload a messy file, review the problems, choose the fixes and download tidy data.")

with st.sidebar:
    st.header("1. Upload")
    upload = st.file_uploader("CSV or Excel file", type=["csv", "xlsx"])

if upload is None:
    st.info("Upload a file in the sidebar to begin. You can try `messy_sales.csv`.")
    st.stop()

try:
    if upload.name.lower().endswith(".xlsx"):
        df = pd.read_excel(upload, engine="openpyxl")
    else:
        try:
            df = pd.read_csv(upload)
        except UnicodeDecodeError:
            upload.seek(0)
            df = pd.read_csv(upload, encoding="latin-1")
except Exception as error:
    st.error(f"Could not read this file: {error}")
    st.stop()
if df.empty:
    st.error("The file has no rows.")
    st.stop()

file_id = (upload.name, upload.size)
problems = find_problems(df)

st.subheader("Your data")
st.caption(f"{len(df)} rows and {len(df.columns)} columns")
st.dataframe(df.head(10), hide_index=True)

st.subheader("Problems found")
if not problems:
    st.success("No problems found. This file is already clean.")
    st.stop()
st.dataframe(pd.DataFrame(problems, columns=["Problem", "Column", "Details"]), hide_index=True)

# ---- Sidebar: the user chooses the fixes ----
cols_with = {}
for problem, column, _ in problems:
    cols_with.setdefault(problem, []).append(column)

with st.sidebar:
    st.header("2. Choose fixes")
    choices = {"remove_dups": False, "day_first": True}

    if "Duplicate rows" in cols_with:
        choices["remove_dups"] = st.checkbox("Remove duplicate rows", value=True)
    choices["text_cols"] = [c for c in cols_with.get("Inconsistent text", [])
                            if st.checkbox(f"{c}: make text consistent", value=True)]
    choices["number_cols"] = [c for c in cols_with.get("Numbers stored as text", [])
                              if st.checkbox(f"{c}: convert text to numbers", value=True)]
    choices["date_cols"] = [c for c in cols_with.get("Mixed date formats", [])
                            if st.checkbox(f"{c}: use one date format", value=True)]
    if choices["date_cols"]:
        pick = st.radio("Dates like 04/03/2026 mean:", ["Day first: 4 March", "Month first: 3 April"])
        choices["day_first"] = pick.startswith("Day")

    choices["outlier_cols"] = [c for c in cols_with.get("Possible outliers", [])
                               if st.selectbox(f"{c}: possible outliers",
                                               ["Mark as empty, then fill", "Leave as they are"],
                                               key=f"out_{c}").startswith("Mark")]

    def kind_of(col):
        if col in choices["date_cols"] or "date" in col.lower():
            return "date"
        if pd.api.types.is_numeric_dtype(df[col]) or col in choices["number_cols"]:
            return "number"
        return "text"

    FILL_OPTIONS = {
        "number": {"Median": "median", "Mean": "mean", "Most common value": "mode",
                   "Remove those rows": "drop", "Leave empty": None},
        "text": {"Unknown": "Unknown", "Most common value": "mode",
                 "Remove those rows": "drop", "Leave empty": None},
        "date": {"Remove those rows": "drop", "Leave empty": None},
    }
    choices["fill"] = {}
    for col in dict.fromkeys(cols_with.get("Missing values", []) + choices["outlier_cols"]):
        options = FILL_OPTIONS[kind_of(col)]
        picked = st.selectbox(f"{col}: fill empty values with", list(options), key=f"fill_{col}")
        choices["fill"][col] = options[picked]

    run = st.button("🧹 Clean my data", type="primary", use_container_width=True)

if run:
    cleaned, log = clean(df, choices)
    st.session_state["result"] = {"id": file_id, "df": cleaned, "log": log}

# ---- Result ----
result = st.session_state.get("result")
if result and result["id"] == file_id:
    cleaned, log = result["df"], result["log"]
    csv_text = cleaned.to_csv(index=False)
    left_over = find_problems(pd.read_csv(io.StringIO(csv_text)))   # re-check the file you download

    st.divider()
    st.subheader("Result")
    a, b, c, d = st.columns(4)
    a.metric("Rows", len(cleaned), len(cleaned) - len(df), delta_color="off")
    empty_now, empty_before = int(cleaned.isna().sum().sum()), int(df.isna().sum().sum())
    b.metric("Empty cells", empty_now, empty_now - empty_before, delta_color="inverse")
    c.metric("Duplicate rows", int(cleaned.duplicated().sum()),
             int(cleaned.duplicated().sum() - df.duplicated().sum()), delta_color="inverse")
    d.metric("Problems left", len(left_over), len(left_over) - len(problems), delta_color="inverse")

    tab_log, tab_compare = st.tabs(["What was changed", "Before and after"])
    with tab_log:
        st.markdown("\n".join(f"- {line}" for line in log) or "- Nothing was changed")
        if left_over:
            st.warning("Problems still in the cleaned file (you chose to leave them):")
            st.dataframe(pd.DataFrame(left_over, columns=["Problem", "Column", "Details"]), hide_index=True)
        else:
            st.success("No problems left in the cleaned file.")
    with tab_compare:
        before_col, after_col = st.columns(2)
        before_col.markdown("**Before**")
        before_col.dataframe(df.head(10), hide_index=True)
        after_col.markdown("**After**")
        after_col.dataframe(cleaned.head(10), hide_index=True)

    name = os.path.splitext(upload.name)[0]
    d1, d2, _ = st.columns([1, 1, 2])
    d1.download_button("⬇️ Cleaned CSV", csv_text.encode("utf-8-sig"),
                       file_name=f"cleaned_{name}.csv", mime="text/csv")
    d2.download_button("⬇️ Cleaning log", "\n".join(log).encode("utf-8"),
                       file_name=f"cleaning_log_{name}.txt", mime="text/plain")
