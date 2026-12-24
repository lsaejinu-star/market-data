"""종목별 핵심 지표 계산. 재무는 SEC 공식 자료를 먼저 쓰고, 없는 값만 야후로 채운다.

유형별 핵심 지표
  이익 기업   : 예상 PER · EV/EBITDA · 잉여현금흐름 수익률
  성장 기업   : EV/매출 · 매출 성장률 · 영업이익률
  임상 바이오 : 현금(장기 유가증권 포함) · 현금 소진액 · 버틸 기간
"""

from datetime import date

KIND = {"profit": "이익", "growth": "성장", "bio": "임상"}
CASH_LAYER = "L4"        # 이 계층은 현금 중심으로 본다
MIN_SALES = 50e6         # 연 매출이 이보다 작으면 EV/매출은 의미가 없어 표시하지 않는다


def _growth(now, ago):
    return (now / ago - 1) * 100 if now is not None and ago and ago > 0 else None


def _gap(a, b):
    return (date.fromisoformat(a) - date.fromisoformat(b)).days if a and b else None


def compute(layer, price, sec, yh):
    """price: 최근 종가, sec: sec.financials() 결과, yh: yahoo.fundamentals() 결과(실패 시 빈 dict)."""
    m = {}
    gap = _gap(yh.get("end"), sec.get("end"))
    use_yahoo = bool(yh.get("end")) and (not sec.get("end") or gap > 20)  # SEC에 최근 분기가 없으면(해외 기업) 재무는 모두 야후
    same = gap is not None and abs(gap) <= 10
    src, alt = (yh, {}) if use_yahoo else (sec, yh if same else {})  # 같은 분기일 때만 빈칸을 섞어 채운다

    def pick(key):
        v = src.get(key)
        return v if v is not None else alt.get(key)

    m["end"], m["source"] = src.get("end"), "야후" if use_yahoo else "SEC"
    estimated = not use_yahoo and sec.get("op_cash_how") == "annualized"
    op_cash = alt["op_cash"] if estimated and alt.get("op_cash") is not None else pick("op_cash")
    m["annualized"] = estimated and alt.get("op_cash") is None  # 신규 상장사: 4개 분기 자료가 없어 누적값을 1년치로 환산
    rev = pick("revenue")
    if rev is None and (use_yahoo or same):
        rev = yh.get("totalRevenue")
    capex, op_inc = pick("capex"), pick("op_income")

    m["mcap"] = yh.get("marketCap") or (price * sec["shares"] if price and sec.get("shares") else None)
    short = yh.get("totalCash") if (same or use_yahoo) and yh.get("totalCash") else sec.get("cash_short")
    m["cash_long"] = 0 if use_yahoo else sec.get("cash_long") or 0
    m["cash"] = short + m["cash_long"] if short is not None else None
    debt = yh.get("totalDebt") if yh.get("totalDebt") is not None else sec.get("debt")
    m["ev"] = m["mcap"] + (debt or 0) - m["cash"] if m["mcap"] and m["cash"] is not None and (yh or debt is not None) else None

    fpe = yh.get("forwardPE")
    m["fpe"] = float(fpe) if isinstance(fpe, (int, float)) else None
    ebitda = yh.get("ebitda")
    if ebitda is None and sec.get("op_income") is not None and sec.get("deprec") is not None:
        ebitda = sec["op_income"] + sec["deprec"]
    m["ebitda"] = ebitda
    m["ev_ebitda"] = m["ev"] / ebitda if m["ev"] is not None and ebitda and ebitda > 0 else None
    fcf = op_cash - capex if op_cash is not None and capex is not None else yh.get("freeCashflow")
    m["fcf_yield"] = fcf / m["mcap"] * 100 if fcf is not None and m["mcap"] else None

    big = rev is not None and rev >= MIN_SALES
    m["revenue"] = rev
    m["ev_sales"] = m["ev"] / rev if big and m["ev"] is not None else None
    growth = _growth(pick("revenue_q"), pick("revenue_q1y"))
    if growth is None and yh.get("revenueGrowth") is not None and (use_yahoo or same):
        growth = yh["revenueGrowth"] * 100
    m["growth"] = growth if big else None
    m["op_margin"] = op_inc / rev * 100 if big and op_inc is not None else None

    # 현금으로 버틸 기간: 최근 4개 분기 지출 기준과 최근 분기 지출 속도 기준을 함께 낸다
    q = pick("op_cash_q")
    m["op_cash"], m["op_cash_q"] = op_cash, q
    m["self_funded"] = op_cash is not None and op_cash >= 0
    years = [m["cash"] / -x for x in (op_cash, q * 4 if q is not None else None)
             if x is not None and x < 0 and m["cash"] is not None] if op_cash is not None and op_cash < 0 else []
    m["runway"] = (min(years), max(years)) if years else None

    if layer == CASH_LAYER:
        m["kind"] = "bio"
    elif m["self_funded"] and (0 < m["fpe"] <= 100 if m["fpe"] is not None else (op_inc or pick("net_income") or 0) > 0):
        m["kind"] = "profit"
    else:
        m["kind"] = "growth"

    # 최근 분기 성적(실적·공시가 나온 날 표에 쓴다)
    def margin(num, den):
        a, b = pick(num), pick(den)
        return a / b * 100 if a is not None and b and b >= MIN_SALES / 4 else None
    m["q"] = {"revenue": pick("revenue_q"), "growth": growth,
              "gross": margin("gross_q", "revenue_q"), "gross_1y": margin("gross_q1y", "revenue_q1y"),
              "op": margin("op_income_q", "revenue_q"), "op_1y": margin("op_income_q1y", "revenue_q1y"),
              "net": pick("net_income_q"), "net_1y": pick("net_income_q1y"), "op_cash": q}

    # 두 자료가 어긋나는지 점검
    m["mismatch"] = []
    if same:
        a, b = sec.get("revenue") if sec.get("revenue_how") == "ttm" else None, yh.get("totalRevenue")
        if a and b and abs(a / b - 1) > 0.05:
            m["mismatch"].append("매출")
        a, b = sec.get("cash_only"), yh.get("totalCash")
        if a and b and b < a * 0.95:
            m["mismatch"].append("현금")
    return m
