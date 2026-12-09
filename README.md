# InsightBot: a data chatbot that shows its work

Upload any business dataset (CSV or Excel) and InsightBot gives you charts, insights, weak points and suggested actions. Then ask it questions in plain English.

![Charts](docs/charts.png)

## What makes it different from a general chatbot

| General chatbot | InsightBot |
|---|---|
| Answers from training knowledge | Answers only from **your** dataset |
| Can invent numbers | Every number is **calculated with pandas** |
| Text only | Text + chart + suggested action |
| You cannot check how it got the answer | **"How I calculated this"** shows the exact code and result table |

## Features

- **Auto-cleaning with a log:** finds the real header under title rows, trims spaces, turns `N/A` and `?` into blanks, converts `$1,200` text to numbers, unifies labels (west / WEST), removes duplicates and flags outliers. It never invents numbers, and every fix is listed in the **Clean & EDA** tab.
- **EDA tab:** before/after counts, missing values per column, summary statistics, distributions and top categories.
- **Auto-understanding:** detects numeric, category and date columns and picks a main metric (you can override it).
- **Recommended charts:** trend, ranked bars, donut, box plot, heatmap, correlation matrix, each with a "why this chart" note.
- **Insights:** totals, top and bottom segments, Pareto share, growth, seasonality, margins, outliers, correlations.
- **Weak points:** dependence on one segment, declining trend, loss-making rows, low-margin segments, missing data, duplicates.
- **Suggestions:** an action for each weak point, plus a downloadable report.
- **Ask InsightBot:**
  - *Basic mode (no key):* answers common questions (top/worst segments, trend, outliers, missing values, weak points, what to do).
  - *AI mode (API key):* an LLM writes pandas code for your question, the code runs locally on your data, and the LLM explains the real result in plain English. Supports follow-up questions and retries if its code fails.

![Ask InsightBot](docs/ask.png)

## How AI mode works

```
Question -> LLM writes pandas code -> safety filter -> runs on your data -> real numbers -> LLM explains in plain English
```

The generated code is checked against a blocklist (no imports, file access or network) and runs with restricted builtins. This is a prototype guard, not a full sandbox. Do not expose the app publicly with untrusted users.

## Run it

```bash
git clone https://github.com/Zayd-Analytics/insightbot.git
cd insightbot
pip install -r requirements.txt
streamlit run app.py
```

With no file uploaded, a demo retail dataset loads. Try `sample_data/retail_sample.csv` (clean, synthetic) and `sample_data/messy_sample.csv` (title rows, `$` text, mixed casing, `N/A` placeholders and duplicates) to watch the cleaner work.

**AI mode:** paste an API key in the sidebar (Anthropic or Google Gemini), or set `ANTHROPIC_API_KEY` / `GEMINI_API_KEY` as an environment variable. Never commit a key.

## Limitations

- Works on clean tabular data with at least one numeric column. Files with title rows above the headers need tidying first.
- Insights are rule-based, so they flag patterns but do not explain causes.
- In AI mode, column names, 3 sample rows and summary insights are sent to the API. Do not use private data.
- Basic mode matches keywords, so open-ended questions need AI mode.

## Built with

Python, Streamlit, pandas, NumPy, Plotly.

## Author

Mohd Zayd Quadri, Business Analytics student, Hyderabad. [GitHub](https://github.com/Zayd-Analytics)
