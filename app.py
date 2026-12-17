import ast, builtins, csv, html, io, os, re, warnings
import requests
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

INK, INDIGO, TEAL, AMBER, RED = "#14213D", "#3A4FD7", "#1B998B", "#F4A300", "#D64545"
PUBLIC = os.environ.get("PUBLIC_DEMO") == "1"  # set on any shared deployment: switches AI mode off
PAL = [INDIGO, TEAL, AMBER, "#7B5CD6", "#E56B9A", "#4DA3FF", "#8CB369", "#F08A4B"]
KEYS = ["revenue", "sales", "profit", "amount", "income", "total", "spend", "cost", "units", "quantity", "qty", "price"]

st.set_page_config(page_title="InsightBot", page_icon="📈", layout="wide")
px.defaults.template = "simple_white"
px.defaults.color_discrete_sequence = PAL
st.markdown("""<style>
@import url('https://fonts.googleapis.com/css2?family=Manrope:wght@400;600;800&display=swap');
html, body, .stApp, [class*="css"] { font-family:'Manrope',sans-serif; }
.stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"], [data-testid="stHeader"] { background:#F6F7F9 !important; }
[data-testid="stSidebar"], [data-testid="stSidebar"] > div { background:#FFFFFF !important; border-right:1px solid #E3E7EE; }
.stApp :is(h1,h2,h3,h4,p,label,li,small,span,div[data-testid="stMarkdownContainer"],[data-testid="stWidgetLabel"] p,[data-testid="stCaptionContainer"]) { color:#14213D !important; }
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p { color:#5A6578 !important; }
button[role="tab"] p { color:#5A6578 !important; font-weight:600; }
button[role="tab"][aria-selected="true"] p { color:#3A4FD7 !important; }
[data-baseweb="select"] > div, [data-baseweb="input"] > div, [data-baseweb="input"] input, [data-testid="stFileUploaderDropzone"] { background:#FFFFFF !important; border-color:#C9D0DC !important; color:#14213D !important; }
[data-baseweb="select"] *, [data-testid="stFileUploader"] * { color:#14213D !important; }
[data-baseweb="popover"] [role="listbox"], [data-baseweb="menu"], [data-baseweb="popover"] ul { background:#FFFFFF !important; }
[data-baseweb="popover"] li, [data-baseweb="popover"] li * { color:#14213D !important; background:#FFFFFF !important; }
[data-baseweb="popover"] li:hover, [data-baseweb="popover"] li[aria-selected="true"] { background:#E8EBFB !important; }
.stButton button, .stDownloadButton button, [data-testid="stFileUploader"] button { background:#FFFFFF !important; border:1px solid #C9D0DC !important; }
.stDownloadButton button *, .stButton button *, [data-testid="stFileUploader"] button * { color:#14213D !important; }
[data-testid="stChatMessage"] { background:#FFFFFF !important; border-left:4px solid #3A4FD7; }
.hero { padding:8px 0 18px; }
.hero h1 { font-size:2.6rem; font-weight:800; letter-spacing:-0.03em; margin:0; }
.hero p { font-size:1.05rem; margin:4px 0 0; color:#4A5568 !important; }
.kpi { background:#FFFFFF; border-bottom:3px solid #3A4FD7; padding:14px 16px; }
.kpi b { font-size:1.7rem; font-weight:800; display:block; color:#14213D !important; }
.kpi span { font-size:.85rem; color:#5A6578 !important; }
.row { background:#FFFFFF; padding:12px 16px; margin:8px 0; border-left:5px solid #3A4FD7; font-size:.98rem; line-height:1.5; }
.row b { color:#14213D !important; }
.row.weak { border-left-color:#D64545; }
.row.act { border-left-color:#1B998B; }
.why { font-size:.85rem; margin:-6px 0 14px; color:#5A6578 !important; }
.tblwrap { overflow:auto; max-height:520px; background:#FFFFFF; }
.tbl { border-collapse:collapse; width:100%; font-size:.85rem; }
.tbl th { background:#14213D; color:#FFFFFF !important; text-align:left; padding:6px 10px; position:sticky; top:0; }
.tbl td { padding:5px 10px; border-bottom:1px solid #E3E7EE; color:#14213D !important; }
</style>""", unsafe_allow_html=True)


# ---------- data loading & understanding ----------
@st.cache_data(show_spinner=False)
def load(name, raw):
    if name.lower().endswith((".xlsx", ".xls")):
        return pd.read_excel(io.BytesIO(raw), header=None)
    for enc in ("utf-8-sig", "latin-1"):
        try:
            text = raw.decode(enc)
            head = "\n".join([x for x in text.splitlines() if x.strip()][:20])
            sep = max(",;\t|", key=head.count)
            rows = list(csv.reader(io.StringIO(text), delimiter=sep))
            break
        except Exception:
            rows = None
    if not rows:
        raise ValueError("Could not read this file as CSV or Excel.")
    w = max(len(r) for r in rows)
    return pd.DataFrame([r + [None] * (w - len(r)) for r in rows], dtype=object).replace(r"^\s*$", np.nan, regex=True)


def clean(df):
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    df = df.dropna(how="all").dropna(axis=1, how="all")
    for c in df.select_dtypes(include=["object", "string"]).columns:
        s = df[c].dropna().astype(str).str.strip()
        if s.empty or s.str.match(r"^0\d+$").any():
            continue
        n = pd.to_numeric(s.str.replace(r"^\((.*)\)$", r"-\1", regex=True).str.replace(r"[$,€₹%\s]", "", regex=True), errors="coerce")
        if n.notna().mean() > 0.9:
            df[c] = n.reindex(df.index)
            continue
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            d = pd.to_datetime(s, errors="coerce")
        if d.notna().mean() > 0.9 and d.nunique() > 1:
            df[c] = d.reindex(df.index)
    return df


MISS = {"n/a", "na", "null", "none", "nan", "-", "--", "?", "missing", "#n/a", "not available"}


def deep_clean(raw):
    """Cleans messy data safely and logs every fix. Never invents numbers."""
    log, df = [], raw.copy()
    if pd.api.types.is_integer_dtype(df.columns):
        df = df.dropna(how="all").dropna(axis=1, how="all").reset_index(drop=True)
        cnt = df.head(15).notna().sum(axis=1)
        h = next((i for i in range(len(cnt)) if cnt.iloc[i] >= 0.6 * cnt.max()), 0)
        names, seen = [], {}
        for j, x in enumerate(df.iloc[h]):
            nm = str(x).strip() if pd.notna(x) else f"column_{j + 1}"
            seen[nm] = seen.get(nm, 0) + 1
            names.append(nm if seen[nm] == 1 else f"{nm}_{seen[nm]}")
        df.columns = names
        df = df.iloc[h + 1:].reset_index(drop=True).infer_objects()
        log.append(("Header", f"Header found on row {h + 1}; skipped {h} title row(s)." if h else "Header detected on the first row."))
    fixed = toks = 0
    for c in df.select_dtypes(include=["object", "string"]).columns:
        s = df[c].astype("string")
        t = s.str.strip().str.replace(r"\s+", " ", regex=True)
        isn = t.str.lower().isin(MISS).fillna(False)
        toks += int(isn.sum())
        t = t.mask(isn | (t == ""))
        chg = (s.fillna("") != t.fillna("")).fillna(False)
        fixed += int((chg & ~isn & s.notna()).sum())
        df[c] = t.astype(object).where(t.notna(), np.nan)
    miss0, mpct, rows0, cols0 = int(df.isna().sum().sum()), df.isna().mean(), len(df), df.shape[1]
    before = df.dtypes.astype(str)
    df = clean(df)
    conv = [c for c in df.columns if c in before.index and before[c] == "object" and not pd.api.types.is_object_dtype(df[c])]
    if conv:
        log.append(("Types", f"Converted text to real numbers or dates in: {', '.join(conv[:6])}."))
    if fixed:
        log.append(("Spaces", f"Trimmed extra spaces in {fixed:,} cells."))
    if toks:
        log.append(("Placeholders", f"Turned {toks:,} placeholders like N/A or ? into real blanks."))
    case = 0
    for c in df.select_dtypes(include=["object", "string"]).columns:
        if 1 < df[c].nunique() <= 50:
            lo = df[c].dropna().astype(str)
            best = lo.groupby(lo.str.lower()).agg(lambda x: x.value_counts().idxmax())
            new = df[c].map(lambda v: best.get(str(v).lower(), v) if pd.notna(v) else v)
            case += int((new.astype(str) != df[c].astype(str)).sum())
            df[c] = new
    if case:
        log.append(("Labels", f"Unified {case:,} inconsistent labels (for example west, WEST and West )."))
    d = int(df.duplicated().sum())
    df = df.drop_duplicates().reset_index(drop=True)
    if d:
        log.append(("Duplicates", f"Removed {d:,} duplicate rows."))
    dropc = [c for c in df.columns if df[c].isna().mean() > 0.5]
    if dropc:
        df = df.drop(columns=dropc)
        log.append(("Empty columns", f"Dropped columns that were over 50% empty: {', '.join(dropc)}."))
    fills = {c: int(df[c].isna().sum()) for c in df.select_dtypes(include=["object", "string"]).columns if df[c].isna().any()}
    for c in fills:
        df[c] = df[c].fillna("Unknown")
    if fills:
        log.append(("Blank labels", f"Filled {sum(fills.values()):,} blank labels with 'Unknown' in: {', '.join(fills)}."))
    nm = {c: int(df[c].isna().sum()) for c in df.select_dtypes(include="number").columns if df[c].isna().any()}
    if nm:
        log.append(("Blank numbers", f"Left {sum(nm.values()):,} blank numbers as blanks in {', '.join(nm)}. I never invent numbers."))
    ol = {}
    for c in df.select_dtypes(include="number").columns[:10]:
        q1, q3 = df[c].quantile([0.25, 0.75])
        k = int(((df[c] < q1 - 1.5 * (q3 - q1)) | (df[c] > q3 + 1.5 * (q3 - q1))).sum())
        if k:
            ol[c] = k
    if ol:
        top = sorted(ol.items(), key=lambda x: -x[1])[:3]
        log.append(("Outliers", "Flagged but kept: " + ", ".join(f"{k:,} in {c}" for c, k in top) + ". Check if they are real."))
    neg = {c: int((df[c] < 0).sum()) for c in df.select_dtypes(include="number").columns if re.search("unit|qty|quantity|price|sales|revenue", c, re.I) and (df[c] < 0).any()}
    if neg:
        log.append(("Negatives", "Negative values kept in: " + ", ".join(f"{c} ({k:,})" for c, k in neg.items()) + ". Could be returns or errors."))
    stats = dict(rows0=rows0, rows1=len(df), cols0=cols0, cols1=df.shape[1], miss0=miss0, miss1=int(df.isna().sum().sum()), dup=d, mpct=mpct)
    return df, log, stats


def kinds(df):
    num, cats, dts = [], [], []
    for c in df.columns:
        s = df[c]
        if pd.api.types.is_datetime64_any_dtype(s):
            dts.append(c)
        elif pd.api.types.is_bool_dtype(s):
            cats.append(c)
        elif pd.api.types.is_numeric_dtype(s):
            idlike = re.search(r"(^|[\s_])(id|code|zip|pin|phone|index|no)($|[\s_])", c, re.I)
            counter = len(s) > 2 and s.is_unique and s.diff().dropna().eq(1).all() and not any(k in c.lower() for k in KEYS)
            if not idlike and not counter and c.lower() != "year":
                num.append(c)
        elif 1 < s.nunique() <= min(50, max(2, len(s) // 2)):
            cats.append(c)
    return num, cats, dts


def pick_metric(num):
    for k in KEYS:
        for c in num:
            if k in c.lower():
                return c
    return num[0]


def fmt(x):
    a = abs(x)
    for d, s in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if a >= d:
            return f"{x / d:.2f}{s}"
    return f"{x:,.0f}" if a >= 100 else f"{x:,.2f}"


def monthly(df, dtc, m):
    d = df.dropna(subset=[dtc])
    t = d.groupby(d[dtc].dt.to_period("M"))[m].sum()
    t.index = t.index.to_timestamp()
    return t


# ---------- insight engine ----------
def analyse(df, m, cat, dtc, num):
    ins, weak, sug = [], [], []
    tot, mean, med = df[m].sum(), df[m].mean(), df[m].median()
    ins.append(f"Total **{m}** is **{fmt(tot)}** over {len(df):,} rows (average {fmt(mean)}, median {fmt(med)}).")
    if med > 0 and mean > 1.5 * med:
        ins.append(f"The average is far above the median, so a few very large values pull **{m}** up. Report the median as well.")

    if cat:
        g = df.groupby(cat)[m].sum().drop("Unknown", errors="ignore").sort_values(ascending=False)
        if len(g) > 1 and g.sum() > 0:
            share = g.iloc[0] / g.sum()
            ins.append(f"**{g.index[0]}** leads {cat} with {fmt(g.iloc[0])} ({share:.0%} of total). **{g.index[-1]}** is last with {fmt(g.iloc[-1])}.")
            k = max(1, int(np.ceil(len(g) * 0.2)))
            ins.append(f"Top {k} of {len(g)} {cat} values bring in **{g.iloc[:k].sum() / g.sum():.0%}** of {m} (Pareto check).")
            if share > 0.4:
                weak.append(f"Heavy dependence on **{g.index[0]}**: {share:.0%} of {m}. If it slips, the whole business feels it.")
                sug.append(f"Reduce reliance on {g.index[0]} by growing {', '.join(map(str, g.index[1:3]))}.")
            weak.append(f"**{g.index[-1]}** is the weakest {cat} with only {g.iloc[-1] / g.sum():.1%} of {m}.")
            sug.append(f"Audit {g.index[-1]}: fix pricing, targeting or stock, or stop spending there.")

    if dtc:
        t = monthly(df, dtc, m)
        if len(t) >= 4:
            h = len(t) // 2
            a, b = t.iloc[:h].mean(), t.iloc[h:].mean()
            if a > 0:
                ch = b / a - 1
                ins.append(f"Second half of the period averages **{ch:+.0%}** vs the first half in monthly {m}.")
                if ch < -0.05:
                    weak.append(f"Monthly {m} is **declining** ({ch:+.0%} between halves).")
                    sug.append("Find when the drop started and compare that month's campaigns, prices and stock against earlier months.")
                elif ch > 0.05:
                    sug.append(f"Growth is real ({ch:+.0%}). Double down on what changed in the recent months.")
            ins.append(f"Best month: **{t.idxmax():%b %Y}** ({fmt(t.max())}). Weakest month: **{t.idxmin():%b %Y}** ({fmt(t.min())}).")
            if len(t) >= 12:
                pm = t.groupby(t.index.month).mean().idxmax()
                ins.append(f"Seasonal peak: **{pd.Timestamp(2000, pm, 1):%B}**. Stock and campaigns should peak before it.")
                sug.append(f"Plan inventory and promotions ahead of {pd.Timestamp(2000, pm, 1):%B}.")

    pc = next((c for c in num if re.search("profit|margin", c, re.I)), None)
    sc = next((c for c in num if re.search("sales|revenue", c, re.I) and c != pc), None)
    if pc:
        neg = (df[pc] < 0).mean()
        if neg > 0:
            weak.append(f"**{neg:.1%}** of rows have negative **{pc}** (loss-making transactions).")
            sug.append("List the loss-making rows, find the common product, discount or region, and fix or drop it.")
    if pc and sc and cat:
        a = df.groupby(cat)[[pc, sc]].sum().drop("Unknown", errors="ignore")
        mg = (a[pc] / a[sc]).replace([np.inf, -np.inf], np.nan).dropna().sort_values()
        if len(mg) > 1:
            ins.append(f"Margin ({pc}/{sc}) is best for **{mg.index[-1]}** ({mg.iloc[-1]:.0%}) and worst for **{mg.index[0]}** ({mg.iloc[0]:.0%}).")
            if mg.iloc[0] < 0.5 * mg.median():
                weak.append(f"**{mg.index[0]}** earns a margin of {mg.iloc[0]:.0%}, far below the typical {mg.median():.0%}.")
                sug.append(f"Raise prices or cut discounts on {mg.index[0]}; push {mg.index[-1]} where margin is strongest.")

    q1, q3 = df[m].quantile([0.25, 0.75])
    out = ((df[m] < q1 - 1.5 * (q3 - q1)) | (df[m] > q3 + 1.5 * (q3 - q1))).sum()
    if out:
        ins.append(f"**{out:,}** outliers in {m} ({out / len(df):.1%} of rows). Check whether they are real bulk deals or data errors.")

    others = [c for c in num if c != m]
    if others:
        cm = df[[m] + others].corr()[m].drop(m).dropna()
        if len(cm) and cm.abs().max() > 0.6:
            c = cm.abs().idxmax()
            ins.append(f"**{c}** moves strongly with {m} (correlation {cm[c]:+.2f}). Correlation is not causation, test before acting.")

    miss = df.isna().mean()
    miss = miss[miss > 0.05]
    if len(miss):
        weak.append(f"Data quality: {', '.join(f'**{c}** ({v:.0%})' for c, v in miss.items())} have over 5% missing values.")
        sug.append("Fix data collection for the columns with missing values before trusting any model on them.")
    dup = df.duplicated().sum()
    if dup:
        weak.append(f"**{dup:,}** duplicate rows may be inflating totals.")
        sug.append("Remove duplicate rows and recheck the totals.")

    if not weak:
        weak.append("No major red flags found by the automatic checks. Review the charts manually for subtler issues.")
    if not sug:
        sug.append("Keep tracking these metrics monthly and set targets for the weakest segment.")
    return ins, weak, sug


# ---------- charts ----------
def style(fig, h=380):
    fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", height=h,
                      margin=dict(l=10, r=10, t=50, b=10), title_font=dict(size=16), font=dict(family="Manrope, Arial, sans-serif", color="#14213D"))
    return fig


def hbar(g, title):
    fig = px.bar(x=g.values, y=g.index.astype(str), orientation="h", title=title, color=g.values,
                 color_continuous_scale=[[0, "#C9D0F5"], [1, INDIGO]], labels={"x": "", "y": ""})
    fig.update_yaxes(autorange="reversed")
    fig.update_coloraxes(showscale=False)
    return style(fig)


def charts(df, m, cat, dtc, num, cats):
    out = []
    if dtc:
        t = monthly(df, dtc, m)
        fig = px.area(x=t.index, y=t.values, title=f"{m} by month", labels={"x": "", "y": m})
        fig.update_traces(line_color=INDIGO, fillcolor="rgba(58,79,215,.15)")
        out.append((style(fig), "Date column found, so a line over time is the right chart for trend and seasonality."))
    if cat:
        g = df.groupby(cat)[m].sum().sort_values(ascending=False)
        out.append((hbar(g.head(10), f"Top {cat} by {m}"), f"{cat} is a category, so a ranked horizontal bar compares groups clearly."))
        if len(g) <= 6:
            fig = px.pie(values=g.values, names=g.index.astype(str), hole=0.55, title=f"Share of {m} by {cat}", color_discrete_sequence=PAL)
            out.append((style(fig), "Only a few categories, so a donut works for showing share of total."))
        top = g.head(8).index
        fig = px.box(df[df[cat].isin(top)], x=cat, y=m, title=f"{m} spread within each {cat}", color=cat, color_discrete_sequence=PAL)
        fig.update_layout(showlegend=False)
        out.append((style(fig), "A box plot shows spread and outliers per group, not only the total."))
    fig = px.histogram(df, x=m, nbins=30, marginal="box", title=f"Distribution of {m}", color_discrete_sequence=[INDIGO])
    out.append((style(fig), "A histogram shows how values are distributed and whether it is skewed."))
    if len(cats) >= 2:
        c1, c2 = cats[0], cats[1]
        if df[c1].nunique() <= 15 and df[c2].nunique() <= 15:
            pv = df.pivot_table(index=c1, columns=c2, values=m, aggfunc="sum")
            fig = px.imshow(pv, aspect="auto", color_continuous_scale="Blues", title=f"{m}: {c1} x {c2}", text_auto=".2s")
            out.append((style(fig), "Two categories, so a heatmap reveals strong and weak combinations."))
    if len(num) >= 3:
        fig = px.imshow(df[num].corr(), text_auto=".2f", color_continuous_scale="RdBu_r", zmin=-1, zmax=1, title="Correlation between numeric columns")
        out.append((style(fig), "Several numeric columns, so a correlation matrix shows which ones move together."))
    return out


# ---------- chat ----------
def ask(q, df, m, cat, dtc, num, cats, ins, weak, sug):
    ql = q.lower()
    m = next((c for c in num if c.lower() in ql), m)
    cat = next((c for c in cats if c.lower() in ql), cat)
    k = re.search(r"\b(?:top|bottom|best|worst)\s+(\d+)\b", ql)
    n = int(k.group(1)) if k else 5
    if re.search(r"\b(suggest\w*|recommend\w*|should|improv\w*|actions?|advice)\b", ql):
        return "Here is what I would do:\n\n" + "\n".join(f"{i + 1}. {s}" for i, s in enumerate(sug)), None
    if re.search(r"\b(weak\w*|problems?|risks?|issues?|dangers?)\b", ql):
        return "Weak points I found:\n\n" + "\n".join(f"- {w}" for w in weak), None
    if cat and re.search(r"\b(worst|lowest|bottom|least|poor\w*)\b", ql):
        g = df.groupby(cat)[m].sum().sort_values().head(n)
        return f"Bottom {len(g)} {cat} by {m}: " + ", ".join(f"**{i}** ({fmt(v)})" for i, v in g.items()), hbar(g, f"Bottom {cat} by {m}")
    if cat and re.search(r"\b(top|best|highest|most|leading)\b", ql):
        g = df.groupby(cat)[m].sum().sort_values(ascending=False).head(n)
        return f"Top {len(g)} {cat} by {m}: " + ", ".join(f"**{i}** ({fmt(v)})" for i, v in g.items()), hbar(g, f"Top {cat} by {m}")
    if dtc and re.search(r"trend|over time|month|growth|season", ql):
        t = monthly(df, dtc, m)
        fig = px.area(x=t.index, y=t.values, title=f"{m} by month", labels={"x": "", "y": m})
        fig.update_traces(line_color=INDIGO, fillcolor="rgba(58,79,215,.15)")
        return f"Best month **{t.idxmax():%b %Y}**, weakest **{t.idxmin():%b %Y}**.", style(fig)
    if re.search(r"\b(summary|summari[sz]e|overview)\b", ql):
        return "\n".join(f"- {i}" for i in ins), None
    if re.search(r"missing|null|empty|quality", ql):
        ms = df.isna().sum()
        ms = ms[ms > 0]
        return ("Missing values: " + ", ".join(f"**{c}** ({v})" for c, v in ms.items())) if len(ms) else "No missing values found.", None
    if re.search(r"correl|relationship|related", ql):
        return next((i for i in ins if "correlation" in i), "No strong correlation with the main metric."), None
    if re.search(r"outlier|unusual|anomal", ql):
        return next((i for i in ins if "outlier" in i), "No outliers found by the IQR rule."), None
    if re.search(r"\b(total|sum|average|mean|median|count)\b|how many", ql):
        return f"**{m}**: total {fmt(df[m].sum())}, average {fmt(df[m].mean())}, median {fmt(df[m].median())}, rows {len(df):,}.", None
    return ("I can answer questions like: *top 5 " + (cat or "category") + "*, *worst " + (cat or "category") +
            "*, *trend*, *total " + m + "*, *outliers*, *missing values*, *weak points*, *what should I do*."), None


# ---------- AI brain: question -> pandas code -> real numbers -> plain-English answer ----------
SAFE = {k: getattr(builtins, k) for k in "abs all any bool dict enumerate float int len list max min range round set sorted str sum tuple zip".split()}
PD_OK = set("to_datetime to_numeric cut qcut concat merge Series DataFrame Timestamp Timedelta DateOffset Grouper NA NaT isna notna unique crosstab pivot_table date_range Period".split())
NP_OK = set("nan inf mean median std sum where round abs log log1p sqrt percentile maximum minimum select array isfinite isnan floor ceil".split())
TO_OK = {"to_period", "to_timestamp", "to_frame", "to_list", "to_dict", "to_numeric", "to_datetime"}
DENY = set("io os sys compat core lib util api eval query pipe format format_map dump dumps tofile save savez savetxt load loadtxt memmap system popen ctypes ctypeslib testing errors plot style".split())


def bad_name(x):
    return x.startswith(("_", "read_")) or (x.startswith("to_") and x not in TO_OK) or x in DENY


def check_code(code):
    """Allow-list for pd/np, deny-list elsewhere. Lowers risk; it is NOT a sandbox."""
    tree = ast.parse(code)
    bases = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            if bad_name(node.attr):
                raise ValueError("Blocked: the code tried something unsafe.")
            if isinstance(node.value, ast.Name) and node.value.id in ("pd", "np"):
                if node.attr not in (PD_OK if node.value.id == "pd" else NP_OK):
                    raise ValueError("Blocked: that pandas/numpy function is not allowed.")
                bases.add(node.value)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.While, ast.ClassDef)):
            raise ValueError("Blocked: statement not allowed.")
        if isinstance(node, ast.Name) and (node.id.startswith("_") or (node.id in ("pd", "np") and node not in bases)):
            raise ValueError("Blocked: the code tried something unsafe.")
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and bad_name(node.value):
            raise ValueError("Blocked: the code tried something unsafe.")


def llm(system, user, cfg):
    prov, key, model = cfg
    if prov.startswith("Anthropic"):
        r = requests.post("https://api.anthropic.com/v1/messages", timeout=90,
                          headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                          json={"model": model, "max_tokens": 1500, "system": system, "messages": [{"role": "user", "content": user}]})
        if r.status_code != 200:
            raise RuntimeError(f"API error {r.status_code}: {r.text[:200]}")
        return "".join(x.get("text", "") for x in r.json()["content"])
    r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", timeout=90,
                      headers={"x-goog-api-key": key},
                      json={"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": user}]}]})
    if r.status_code != 200:
        raise RuntimeError(f"API error {r.status_code}: {r.text[:200]}")
    return r.json()["candidates"][0]["content"]["parts"][0]["text"]


def context(df, m, cat, dtc, num, cats, dts, ins, weak, sug):
    cols = "\n".join(f"- {c} ({'numeric' if c in num else 'date' if c in dts else 'category' if c in cats else 'other'})"
                     + (f", values: {list(df[c].dropna().unique()[:15])}" if c in cats else "") for c in df.columns)
    return (f"ROWS: {len(df)}\nMAIN METRIC: {m}\nCOLUMNS:\n{cols}\nSAMPLE ROWS:\n{df.head(3).to_string()}\n"
            "INSIGHTS:\n" + "\n".join(ins) + "\nWEAK POINTS:\n" + "\n".join(weak) + "\nSUGGESTIONS:\n" + "\n".join(sug))


def get_code(raw):
    mt = re.search(r"<code>(.*?)</code>", raw, re.S)
    return re.sub(r"```(python)?", "", mt.group(1)).strip() if mt else ""


def run_code(code, df):
    check_code(code)
    g = {"__builtins__": SAFE, "df": df.copy(), "pd": pd, "np": np}
    exec(code, g)
    if "result" not in g:
        raise ValueError("The code did not assign a `result`.")
    return g["result"]


def auto_fig(res, title):
    if isinstance(res, pd.DataFrame):
        if res.shape[1] == 1:
            res = res.iloc[:, 0]
        elif res.shape[1] == 2 and pd.api.types.is_numeric_dtype(res.iloc[:, 1]):
            res = res.set_index(res.columns[0]).iloc[:, 0]
        else:
            return None
    if not (isinstance(res, pd.Series) and 2 <= len(res) <= 30 and pd.api.types.is_numeric_dtype(res)):
        return None
    if isinstance(res.index, pd.MultiIndex):
        res.index = res.index.map(lambda t: " / ".join(map(str, t)))
    if isinstance(res.index, pd.PeriodIndex):
        res.index = res.index.to_timestamp()
    if pd.api.types.is_datetime64_any_dtype(res.index):
        fig = px.line(x=res.index, y=res.values, title=title, labels={"x": "", "y": ""}, markers=True)
        fig.update_traces(line_color=INDIGO)
        return style(fig)
    return hbar(res, title)


def agent(q, df, ctx, hist, cfg):
    sysm = ("You are a careful business data analyst. Write pandas code that answers the question using the DataFrame `df` (pd and np are also available). "
            "Rules: no imports, no file or network access. Assign the final answer to `result` (a scalar, Series or DataFrame, at most 30 rows, numbers rounded to 2 decimals). "
            "Use the exact column names and category values from the context. For months use df[col].dt.to_period('M'). "
            "Reply with ONLY <code>...</code>. If the question needs no calculation (advice, strategy, explanation), reply <code></code>.")
    mem = "\n".join(f"Q: {h['q']}\nCODE: {h['code']}" for h in hist[-3:] if h.get("code"))
    p = f"{ctx}\n\nEARLIER QUESTIONS:\n{mem}\n\nQUESTION: {q}"
    code, res, err = get_code(llm(sysm, p, cfg)), None, None
    if code:
        for _ in range(2):
            try:
                res, err = run_code(code, df), None
                break
            except Exception as e:
                err = str(e)
                code = get_code(llm(sysm, p + f"\n\nYour previous code failed:\n{code}\nError: {err}\nFix it.", cfg))
        if err:
            res = None
    shown = "" if res is None else (res.to_string() if hasattr(res, "to_string") else str(res))[:3000]
    ans = llm("You are InsightBot, a sharp business analyst. Answer in plain English in 2 to 5 sentences. Use ONLY numbers from RESULT or the context, never invent figures. "
              "If RESULT is empty because the question needs advice, answer from INSIGHTS, WEAK POINTS and SUGGESTIONS. Use **bold** for key numbers. "
              "Finish with one short line starting 'Suggestion:' when useful.", f"{ctx}\n\nQUESTION: {q}\n\nRESULT:\n{shown or '(none)'}", cfg)
    return ans, res, code


def answer(q, df, m, cat, dtc, num, cats, ins, weak, sug, ctx, hist, cfg):
    res = code = fig = None
    try:
        if cfg:
            ans, res, code = agent(q, df, ctx, hist, cfg)
            fig = auto_fig(res, q[:60]) if res is not None else None
        else:
            ans, fig = ask(q, df, m, cat, dtc, num, cats, ins, weak, sug)
    except Exception as e:
        ans, fig = ask(q, df, m, cat, dtc, num, cats, ins, weak, sug)
        ans = f"AI call failed ({str(e)[:150]}). Basic mode answered instead:\n\n{ans}"
    return {"q": q, "ans": ans, "fig": fig, "res": res, "code": code}


def render(h, key, user=True):
    if user:
        with st.chat_message("user"):
            st.write(h["q"])
    with st.chat_message("assistant"):
        st.markdown(h["ans"])
        if h["fig"] is not None:
            st.plotly_chart(h["fig"], width="stretch", theme=None, key=key)
        if h["code"]:
            with st.expander("How I calculated this"):
                st.code(h["code"], language="python")
                r = h["res"]
                fr = r.to_frame() if isinstance(r, pd.Series) else r if isinstance(r, pd.DataFrame) else None
                if fr is not None:
                    st.markdown('<div class="tblwrap">' + fr.head(30).round(2).to_html(classes="tbl", border=0) + "</div>", unsafe_allow_html=True)
                elif r is not None:
                    st.write(r)


def report(name, ins, weak, sug):
    f = lambda xs: "\n".join(f"- {x}" for x in xs)
    return f"# InsightBot report: {name}\n\n## Insights\n{f(ins)}\n\n## Weak points\n{f(weak)}\n\n## Suggestions\n{f(sug)}\n"


def demo():
    r = np.random.default_rng(7)
    n = 2500
    d = pd.to_datetime("2023-01-01") + pd.to_timedelta(r.integers(0, 730, n), unit="D")
    reg = r.choice(["West", "South", "Northeast", "Midwest", "Southeast"], n, p=[.34, .22, .18, .14, .12])
    prod = r.choice(["Street Footwear", "Athletic Footwear", "Apparel", "Accessories"], n, p=[.35, .25, .28, .12])
    ret = r.choice(["Foot Locker", "Amazon", "Kohl's", "Walmart"], n)
    units = r.integers(5, 400, n)
    price = pd.Series(prod).map({"Street Footwear": 55, "Athletic Footwear": 65, "Apparel": 40, "Accessories": 22}).values * r.uniform(.8, 1.2, n)
    sales = units * price
    sales = np.where((reg == "West") & (d > pd.Timestamp("2024-06-01")), sales * .55, sales)
    mg = pd.Series(prod).map({"Street Footwear": .45, "Athletic Footwear": .38, "Apparel": .35, "Accessories": .18}).values + r.normal(0, .08, n)
    mg = np.where((reg == "Midwest") & (prod == "Accessories"), -.12, mg)
    return pd.DataFrame({"Order Date": d, "Region": reg, "Product": prod, "Retailer": ret, "Units Sold": units,
                         "Sales": sales.round(2), "Operating Profit": (sales * mg).round(2)})


# ---------- app ----------
st.markdown('<div class="hero"><h1>InsightBot</h1><p>Upload any business dataset. Get charts, insights, weak points and next steps in seconds. Every number is calculated from your data, never guessed.</p></div>', unsafe_allow_html=True)

with st.sidebar:
    st.header("Your data")
    f = st.file_uploader("Upload CSV or Excel", type=["csv", "xlsx", "xls"])
    st.caption("No file? A demo retail dataset loads automatically.")

try:
    raw, name = (load(f.name, f.getvalue()), f.name) if f else (demo(), "Demo retail dataset")
except Exception as e:
    st.error(f"{e} Check that the file is a valid CSV or Excel table.")
    st.stop()

df, clog, cst = deep_clean(raw)
num, cats, dts = kinds(df)
if not num:
    st.error("No numeric columns found. InsightBot needs at least one numeric column (sales, amount, quantity...).")
    st.stop()

with st.sidebar:
    st.subheader("What to analyse")
    m = st.selectbox("Main metric", num, index=num.index(pick_metric(num)))
    dcat = next((c for c in cats if 3 <= df[c].nunique() <= 20), cats[0] if cats else None)
    cat = st.selectbox("Group by", cats, index=cats.index(dcat)) if cats else None
    dtc = st.selectbox("Date column", dts) if dts else None

ins, weak, sug = analyse(df, m, cat, dtc, num)
with st.sidebar:
    st.download_button("Download report (.md)", report(name, ins, weak, sug), "insightbot_report.md")
    st.subheader("AI brain")
    key = prov = model = ""
    if PUBLIC:
        st.caption("Public demo: AI mode is off. Run it locally to use your own API key.")
    else:
        prov = st.selectbox("Provider", ["Anthropic (Claude)", "Google Gemini"])
        ia = prov.startswith("A")
        typed = st.text_input("API key", type="password", key=f"k{ia}")
        key = typed or os.environ.get("ANTHROPIC_API_KEY" if ia else "GEMINI_API_KEY", "")
        model = st.text_input("Model", "claude-haiku-5-5" if ia else "gemini-3.5-flash-lite", key=f"m{ia}")
        st.caption("Without a key, the bot still answers common questions in basic mode.")
cfg = (prov, key.strip(), model.strip()) if key.strip() else None

miss = df.isna().mean().mean() * 100
quality = max(0, 100 - miss - df.duplicated().mean() * 100)
for col, (v, l) in zip(st.columns(4), [(f"{len(df):,}", f"rows in {name}"), (str(df.shape[1]), "columns"),
                                       (fmt(df[m].sum()), f"sum of {m}"), (f"{quality:.0f}%", "data quality")]):
    col.markdown(f'<div class="kpi"><b>{html.escape(v)}</b><span>{html.escape(l)}</span></div>', unsafe_allow_html=True)
st.write("")

ctx = context(df, m, cat, dtc, num, cats, dts, ins, weak, sug)
b = lambda t: re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(str(t)))
tc, t1, t2, t3, t4, t5, t6 = st.tabs(["Clean & EDA", "Charts", "Insights", "Weak points", "Suggestions", "Ask InsightBot", "Data"])

with tc:
    for col, (v, l) in zip(st.columns(4), [(f"{cst['rows0']:,} to {cst['rows1']:,}", "rows (found, kept)"), (f"{cst['miss0']:,}", "missing cells found"),
                                           (f"{cst['dup']:,}", "duplicate rows removed"), (f"{cst['cols0']} to {cst['cols1']}", "columns (found, kept)")]):
        col.markdown(f'<div class="kpi"><b>{html.escape(v)}</b><span>{html.escape(l)}</span></div>', unsafe_allow_html=True)
    st.markdown("#### What I fixed")
    for ttl, txt in clog:
        st.markdown(f'<div class="row act"><b>{ttl}:</b> {b(txt)}</div>', unsafe_allow_html=True)
    if not clog:
        st.markdown('<div class="row act">The data was already clean. Nothing needed fixing.</div>', unsafe_allow_html=True)
    st.markdown("#### Exploratory data analysis")
    mp = cst["mpct"][cst["mpct"] > 0].sort_values(ascending=False).head(10) * 100
    if len(mp):
        st.plotly_chart(hbar(mp, "Missing values found, % per column"), width="stretch", theme=None, key="eda_miss")
    st.markdown("**Summary statistics**")
    st.markdown('<div class="tblwrap">' + df[num].describe().T.round(2).to_html(classes="tbl", border=0) + "</div>", unsafe_allow_html=True)
    ec = [px.histogram(df, x=c, nbins=30, title=f"Distribution of {c}", color_discrete_sequence=[INDIGO]) for c in num[:4]]
    ec += [hbar(df[c].value_counts().head(8), f"Top values in {c}") for c in cats[:2]]
    for i in range(0, len(ec), 2):
        for j, (col, fg) in enumerate(zip(st.columns(2), ec[i:i + 2])):
            col.plotly_chart(style(fg), width="stretch", theme=None, key=f"eda_{i + j}")
with t1:
    cs = charts(df, m, cat, dtc, num, cats)
    for i in range(0, len(cs), 2):
        for col, (fig, why) in zip(st.columns(2), cs[i:i + 2]):
            with col:
                st.plotly_chart(fig, width="stretch", theme=None, key=f"c{i}{why[:6]}")
                st.markdown(f'<div class="why">Why this chart: {why}</div>', unsafe_allow_html=True)
with t2:
    for x in ins:
        st.markdown(f'<div class="row">{b(x)}</div>', unsafe_allow_html=True)
    if cfg and st.button("Write executive summary"):
        try:
            st.markdown(llm("You are a business analyst. Write a 4-sentence executive summary for a manager. Use only facts from the context, no invented numbers.", ctx, cfg))
        except Exception as e:
            st.error(f"AI call failed: {str(e)[:150]}")
with t3:
    for x in weak:
        st.markdown(f'<div class="row weak">{b(x)}</div>', unsafe_allow_html=True)
with t4:
    for x in sug:
        st.markdown(f'<div class="row act">{b(x)}</div>', unsafe_allow_html=True)
with t5:
    st.caption("AI mode is ON. Ask anything about your data." if cfg else "Basic mode: ask about top or worst groups, trends, risks and totals.")
    if st.session_state.get("ds") != name:
        st.session_state.update(ds=name, hist=[])
    hist = st.session_state.setdefault("hist", [])
    sg = ([f"Which {cat} has the highest {m}?"] if cat else []) + ([f"Show {m} trend by month"] if dtc else []) + ["What are the biggest risks in this data?", "What should the company do next?"]
    for col, t in zip(st.columns(len(sg)), sg):
        col.button(t, key="s" + t, on_click=lambda x=t: st.session_state.update(pending=x), width="stretch")
    box = st.container()
    q = st.chat_input("Ask anything about your data...") or st.session_state.pop("pending", None)
    with box:
        for n_, h in enumerate(hist):
            render(h, f"m{n_}")
        if q:
            with st.chat_message("user"):
                st.write(q)
            with st.spinner("Analysing your data..."):
                h = answer(q, df, m, cat, dtc, num, cats, ins, weak, sug, ctx, hist, cfg)
            hist.append(h)
            render(h, f"m{len(hist) - 1}", user=False)
with t6:
    st.markdown('<div class="tblwrap">' + df.head(200).to_html(classes="tbl", border=0, index=False) + "</div>", unsafe_allow_html=True)
    st.caption("Detected columns: numeric = " + ", ".join(num) + " | categories = " + ", ".join(cats) + " | dates = " + ", ".join(dts))
