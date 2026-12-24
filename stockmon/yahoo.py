"""야후 파이낸스: 일별 시세, 시가총액, 예상 PER, 분기 재무(SEC에 없는 해외 기업용)."""

import contextlib
import io
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pandas as pd
import yfinance as yf

logging.getLogger("yfinance").setLevel(logging.CRITICAL)  # 공개 로그에 종목명이 찍히지 않게

INFO = ["marketCap", "forwardPE", "ebitda", "totalCash", "totalDebt", "totalRevenue", "operatingCashflow", "freeCashflow", "revenueGrowth",
        "mostRecentQuarter", "currency", "financialCurrency", "earningsTimestampStart", "isEarningsDateEstimate"]


def prices(tickers):
    """(종가, 거래량) 표. 빠진 종목은 한 종목씩 다시 받는다."""
    close, volume = pd.DataFrame(), pd.DataFrame()
    for wait in (0, 20, 60):
        time.sleep(wait)
        try:
            d = yf.download(tickers, period="14mo", auto_adjust=True, progress=False, threads=True)
            close, volume = d["Close"], d["Volume"]
        except Exception as e:
            print(f"[stock] 시세 재시도: {type(e).__name__}", flush=True)
            continue
        if close.notna().any().sum() >= len(tickers) * 0.5:
            break
    last = close.dropna(how="all").index.max() if len(close) else None
    for t in tickers:
        if t not in close or close[t].dropna().empty or close[t].dropna().index[-1] != last:
            try:
                h = yf.Ticker(t).history(period="14mo", auto_adjust=True)
                h.index = h.index.tz_localize(None).normalize()
                if len(h):
                    close, volume = close.drop(columns=t, errors="ignore"), volume.drop(columns=t, errors="ignore")
                    close, volume = close.join(h["Close"].rename(t), how="outer"), volume.join(h["Volume"].rename(t), how="outer")
            except Exception:
                pass
    return close, volume


def _sum4(df, rows):
    """최근 4개 분기 합과 (최근 분기, 1년 전 분기)."""
    for name in rows:
        if df is None or name not in df.index:
            continue
        s = df.loc[name].dropna().sort_index(ascending=False)
        if len(s) < 4 or (s.index[0] - s.index[3]).days > 290:
            continue
        ago = next((float(v) for d, v in s.items() if abs((s.index[0] - d).days - 365) <= 12), None)
        return float(s.iloc[:4].sum()), float(s.iloc[0]), ago
    return None, None, None


def _one(t):
    for wait in (0, 5, 20):
        time.sleep(wait)
        try:
            k = yf.Ticker(t)
            raw = k.info or {}
            if not raw.get("marketCap"):
                continue
            out = {f: raw.get(f) for f in INFO}
            inc, cf = k.quarterly_income_stmt, k.quarterly_cashflow
            for key, df, rows in (("revenue", inc, ["Total Revenue"]), ("op_income", inc, ["Operating Income"]),
                                  ("gross", inc, ["Gross Profit"]), ("net_income", inc, ["Net Income"]),
                                  ("op_cash", cf, ["Operating Cash Flow"]), ("capex", cf, ["Capital Expenditure"])):
                out[key], out[key + "_q"], out[key + "_q1y"] = _sum4(df, rows)
            if out["capex"] is not None:
                out["capex"] = abs(out["capex"])
            mrq = out["mostRecentQuarter"]
            out["end"] = datetime.fromtimestamp(mrq, timezone.utc).date().isoformat() if mrq else None
            return t, out
        except Exception:
            continue
    return t, {}


def fundamentals(tickers):
    quiet = io.StringIO()  # 야후 오류 문구에 종목명이 섞일 수 있어 로그로 내보내지 않는다
    with contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet), ThreadPoolExecutor(4) as ex:
        return dict(ex.map(_one, tickers))
