"""주가 추이 계산과 '오늘 볼 종목' 고르기."""

import pandas as pd

BENCH = "XBI"
MAX_PICKS = 12


def _ret(s, n):
    return (s.iloc[-1] / s.iloc[-1 - n] - 1) * 100 if len(s) > n else None


def trend(close, ticker, session):
    """한 종목의 주가 추이. 해당 거래일 값이 없으면 None."""
    if ticker not in close:
        return None
    s = close[ticker].loc[:session].dropna()
    if s.empty or s.index[-1] != session:
        return None
    before = s.loc[:f"{session.year - 1}-12-31"]
    year = s.iloc[-252:]
    sma = s.iloc[-200:].mean() if len(s) >= 200 else None
    return {"price": float(s.iloc[-1]), "days": len(s),
            "d1": _ret(s, 1), "w1": _ret(s, 5), "m1": _ret(s, 21), "m3": _ret(s, 63),
            "ytd": (s.iloc[-1] / before.iloc[-1] - 1) * 100 if len(before) else None,
            "off_high": (s.iloc[-1] / year.max() - 1) * 100,
            "vs200": (s.iloc[-1] / sma - 1) * 100 if sma else None}


def price_signals(close, volume, ticker, session):
    """주가 신호 [(점수, 문구)]. 매일 같은 신호가 반복되지 않도록 '새로 생긴 날'에만 낸다."""
    s = close[ticker].loc[:session].dropna()
    if len(s) < 30 or s.index[-1] != session:
        return []
    out, d = [], s.pct_change().dropna() * 100
    today, sigma = d.iloc[-1], d.iloc[-61:-1].std()
    if (abs(today) >= 4 and abs(today) >= 2 * sigma) or abs(today) >= 10:
        out.append((3 + min(abs(today) / 10, 3), f"하루 {today:+.1f}% — 평소 하루 변동폭({sigma:.1f}%)의 {abs(today) / sigma:.1f}배"))
    v = volume[ticker].loc[:session].dropna()
    if len(v) > 21 and v.index[-1] == session:
        base = v.iloc[-21:-1].mean()
        if base and v.iloc[-1] >= 2.5 * base:
            out.append((2, f"거래량이 20일 평균의 {v.iloc[-1] / base:.1f}배"))
    year = s.iloc[-252:]
    span = "52주" if len(s) >= 252 else "상장 후"
    if len(s) >= 40:
        prev = year.iloc[:-1]
        if s.iloc[-1] > prev.max() and prev.idxmax() < year.index[-20]:
            out.append((2, f"{span} 최고가 경신(한 달 만에 처음)"))
        if s.iloc[-1] < prev.min() and prev.idxmin() < year.index[-20]:
            out.append((2.5, f"{span} 최저가 경신(한 달 만에 처음)"))
    if len(s) >= 210:
        gap = (s / s.rolling(200).mean() - 1).iloc[-11:]
        if gap.iloc[-1] > 0 and (gap.iloc[:-1] < 0).all():
            out.append((2, "200일 평균선을 위로 돌파"))
        if gap.iloc[-1] < 0 and (gap.iloc[:-1] > 0).all():
            out.append((2, "200일 평균선 아래로 이탈"))
    b = close[BENCH].loc[:session].dropna()
    rel = ((s / s.shift(5)) - (b / b.shift(5)).reindex(s.index)) * 100
    if len(rel.dropna()) > 6 and abs(rel.iloc[-1]) >= 15 and (rel.iloc[-6:-1].abs() < 15).all():
        out.append((1.5, f"1주일간 바이오 ETF({BENCH})보다 {rel.iloc[-1]:+.0f}%p"))
    return out


SERIOUS = {"1.03", "2.01", "3.01", "4.02", "5.01"}  # 파산, 인수 완료, 상장 유지, 재무제표 신뢰 불가, 지배권 변경


def filing_signals(filings):
    """새 공시 가운데 중요한 것만."""
    big = [f for f in filings if f["big"]]
    if not big:
        return []
    top = any(f["earnings"] or SERIOUS & set(f["codes"]) for f in big)
    return [(4 if top else 3, "새 공시: " + ", ".join(dict.fromkeys(f["title"] for f in big)))]


def picks(rows):
    """점수 합이 높은 순. (표에 실을 종목, 이름만 적을 나머지)"""
    hit = [r for r in rows if r["signals"]]
    hit.sort(key=lambda r: -sum(s for s, _ in r["signals"]))
    return hit[:MAX_PICKS], hit[MAX_PICKS:]


def standing(rows):
    """매일 새로 생기는 신호는 아니지만 계속 주의할 상태."""
    out = []
    for r in rows:
        why = []
        if r["t"] and r["t"]["price"] < 1:
            why.append(f"주가 {r['t']['price']:.2f}달러 — 거래소 상장 유지 기준(1달러)보다 낮음")
        run = r["m"].get("runway")
        if run and run[0] < 1:
            why.append(f"지금 지출 속도면 현금이 약 {run[0] * 12:.0f}개월분")
        if why:
            out.append((r, why))
    return out


def layer_index(close, tickers, session, days=126):
    """계층별 동일 비중 지수(시작=100). 도중에 상장한 종목은 상장일부터 평균에 넣는다."""
    c = close.loc[:session, [t for t in tickers if t in close]].iloc[-days - 1:]
    r = c.pct_change(fill_method=None).mean(axis=1).fillna(0)
    return (1 + r).cumprod() * 100
