import pytest
from streamlit.testing.v1 import AppTest

g = {}
exec(open("app.py").read().split("# ---------- app ----------")[0], g)


def parse(text):
    df = g["deep_clean"](g["load"]("t.csv", text.encode()))[0]
    return df, g["kinds"](df)


def test_small_monthly_file():
    _, (num, _, _) = parse("Month,Sales\n" + "\n".join(f"M{i},{1000 + i * 37}" for i in range(12)))
    assert num == ["Sales"]


def test_semicolon():
    _, (num, _, _) = parse("Region;Sales\nWest;10\nEast;20\nWest;30\nEast;25")
    assert num == ["Sales"]


def test_messy_money():
    df, (num, _, _) = parse('My Report,,\n,,\nRegion,Sales,Date\nWest,"$1,200",2026-01-05\nwest,N/A,2026-02-05\nEast,$900,2026-03-05\nEast,$800,2026-04-05')
    assert num == ["Sales"] and df["Sales"].sum() == 2900


def test_leading_zeros_kept():
    df, _ = parse("Code,Sales\n007,5\n008,5\n009,7\n007,9")
    assert df["Code"].iloc[0] == "007"


@pytest.mark.parametrize("code", [
    "x = pd.io.common.os\nresult = x.getcwd()", "np.savetxt('x', [1])\nresult = 1", "p = pd\nresult = 1",
    "result = df.agg('to_csv')", "df.to_csv('x')\nresult = 1", "import os", "result = ().__class__"])
def test_unsafe_code_blocked(code):
    with pytest.raises(ValueError):
        g["run_code"](code, g["demo"]())


def test_normal_code_runs():
    r = g["run_code"]("result = df.groupby('Region')['Sales'].sum().round(2)", g["demo"]())
    assert len(r) == 5
    assert len(g["run_code"]("result = df.groupby(df['Order Date'].dt.to_period('M'))['Sales'].sum()", g["demo"]())) == 24


def test_chat_matching():
    df = g["demo"]()
    ask = lambda q: g["ask"](q, df, "Sales", "Region", "Order Date", ["Sales"], ["Region"], ["INS"], ["WEAK"], ["SUG"])[0]
    assert "rows 2,500" in ask("how many transactions are there")
    assert "INS" in ask("give me a summary")


@pytest.mark.parametrize("public", ["0", "1"])
def test_app_runs(monkeypatch, public):
    monkeypatch.setenv("PUBLIC_DEMO", public)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret-test-value")
    at = AppTest.from_file("app.py", default_timeout=90).run()
    assert not at.exception
    assert all(t.value != "secret-test-value" for t in at.text_input)
    at.chat_input[0].set_value("top 3 region").run() if public == "1" else None
    assert not at.exception
