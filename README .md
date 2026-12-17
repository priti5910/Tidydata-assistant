# TidyData: Data Cleaning Assistant

**Tidy data** means each column is one thing, each row is one record and each cell holds one clean value.
TidyData is a web app that scans a messy CSV or Excel file, shows the problems it finds,
lets you choose the fixes, and gives you a clean file and a log of every change.

**Tools:** Python, pandas, Streamlit

## Screenshots
**Upload, preview and fix choices**

![Upload and problems found](screenshot-upload.png)

**Result: before and after, change log and downloads**

![Cleaning result](screenshot-result.png)

## What it detects
| Problem | Example |
|---|---|
| Missing values | empty city or price |
| Duplicate rows | the same order twice |
| Numbers stored as text | `₹18,000` |
| Mixed date formats | `2026-03-04` and `04/03/2026` |
| Inconsistent text | `mumbai`, `MUMBAI`, ` Mumbai ` |
| Possible outliers | quantity of 500 (IQR rule) |

## How it works
1. `find_problems()` scans the data and lists the problems.
2. You choose a fix for each one in the sidebar (for example median or "Unknown" for empty cells).
3. `clean()` applies the fixes in a fixed order: formats, duplicates, outliers, then empty cells.
4. The app re-scans the cleaned file and shows "Problems left".
5. You download the cleaned CSV and the cleaning log. Your original file is never changed.

## How to run
```
pip install -r requirements.txt
streamlit run app.py
```
Run it from inside this folder, so the white theme in `.streamlit/config.toml` is used.
Then upload `messy_sales.csv` to try it.

## Files
| File | Purpose |
|---|---|
| `app.py` | All the code: detection, cleaning and the screen |
| `messy_sales.csv` | Made-up sample data with deliberate problems |
| `requirements.txt` | Libraries needed |
| `.streamlit/config.toml` | White theme |
| `screenshot-upload.png`, `screenshot-result.png` | Screenshots shown above |

## Limits
- Empty cells are filled with one value for the whole column (for example the overall median price).
- Slash dates are read as day/month/year or month/day/year, whichever you choose.
- Only the six problem types above are detected.
