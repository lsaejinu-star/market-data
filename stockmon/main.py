"""전체 순서: 관심 목록 읽기 → 시세·재무·공시 수집 → 신호·지표 계산 → 메일 발송.

환경변수
  STOCK_WATCHLIST : 관심 목록(Secret). 형식은 parse() 참고
  STOCK_MAIL_TO   : 받는 주소(Secret, 쉼표로 구분)
  GMAIL_USER, GMAIL_APP_PASSWORD : 보내는 Gmail(투자 브리프와 같은 값)
  STOCK_TEST=1    : 제목에 [시험]을 붙이고 휴장일에도 보낸다
  STOCK_LAST=1    : 이날의 마지막 시도 — 실패하면 알림 메일을 보낸다
  STOCK_OUT=폴더  : 메일을 보내지 않고 HTML·그림을 그 폴더에 저장(화면 확인용)
"""

import os
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from . import mail, render, sec, signals, value, yahoo

NY = ZoneInfo("America/New_York")


def log(msg):
    print(f"[stock] {msg}", flush=True)  # 공개 로그: 건수만


def parse(text):
    """관심 목록.
    [L1] 계층 이름
    티커 | SEC 회사번호(CIK) | 회사 이름 | 구분
    """
    layers, rows, layer = {}, [], None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            key, _, nm = line[1:].partition("]")
            layer = key.strip()
            layers[layer] = nm.strip()
            continue
        cells = [c.strip() for c in line.split("|")] + ["", "", ""]
        if layer is None or not cells[1].isdigit():
            raise ValueError("관심 목록 형식 오류")
        rows.append({"layer": layer, "ticker": cells[0].upper(), "cik": int(cells[1]), "name": cells[2], "tag": cells[3]})
    if not rows:
        raise ValueError("관심 목록이 비어 있음")
    return layers, rows


def session_day(now=None):
    """가장 최근에 끝난 미국 정규장 날짜(휴장일은 시세를 받은 뒤 따로 확인)."""
    now = (now or datetime.now(timezone.utc)).astimezone(NY)
    d = now.date() if (now.hour, now.minute) >= (16, 20) else now.date() - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def official(row):
    try:
        facts, recent = sec.fetch(row["cik"])
        return row["ticker"], sec.financials(facts), recent
    except Exception:
        return row["ticker"], None, None


def earnings_day(yh, session):
    ts = yh.get("earningsTimestampStart")
    if not ts:
        return None
    d = datetime.fromtimestamp(ts, NY).date()
    return d if session < d <= session + timedelta(days=14) else None


def notes(rows, no_sec, no_yahoo):
    out = ["주가는 야후 파이낸스 수정 종가, 재무는 미국 증권거래위원회(SEC) 공시 자료를 우선 쓰고 빈칸만 야후로 채웠습니다.",
           "PER은 야후의 1년 예상 이익 기준, 나머지 배수와 이익률은 최근 4개 분기 합계 기준, 매출 성장은 최근 분기의 전년 같은 분기 대비입니다.",
           "버틸 기간은 보유 현금을 영업현금 유출로 나눈 값입니다. 최근 4개 분기와 최근 분기 속도를 각각 적용해 범위로 적었습니다. 회사가 밝힌 자금 계획과는 다를 수 있습니다.",
           "연 매출 5,000만 달러 미만이면 EV/매출과 매출 성장은 의미가 작아 비워 두었습니다."]
    names = lambda f: ", ".join(r["ticker"] for r in rows if f(r))
    for text, f in ((f"재무를 야후 자료로 계산한 종목(SEC에 분기 자료 없음)", lambda r: r["m"]["source"] == "야후"),
                    ("만기 1년 초과 유가증권을 현금에 더한 종목", lambda r: r["m"]["cash_long"]),
                    ("*표: 상장한 지 얼마 안 돼 올해 누적 현금흐름을 1년치로 환산한 종목", lambda r: r["m"]["annualized"]),
                    ("SEC와 야후의 매출 또는 현금이 달라 확인이 필요한 종목", lambda r: r["m"]["mismatch"]),
                    ("시세를 받지 못한 종목", lambda r: not r["t"]),
                    ("SEC 자료를 받지 못한 종목(새 공시도 빠짐)", lambda r: r["ticker"] in no_sec),
                    ("야후 재무를 받지 못한 종목(예상 PER 없음)", lambda r: r["ticker"] in no_yahoo)):
        if names(f):
            out.append(f"{text}: {names(f)}")
    out.append("규칙에 따라 자동 계산한 참고 자료이며 매수·매도 권유가 아닙니다.")
    return out


def plain(session, picked, watch):
    lines = [f"{render.day(session)} 미국 마감 기준", "", "오늘 볼 종목"]
    lines += [f"- {r['ticker']}: " + " / ".join(x for _, x in r["signals"]) for r in picked] or ["- 새 신호 없음"]
    if watch:
        lines += ["", "계속 주의할 종목"] + [f"- {r['ticker']}: " + ", ".join(w) for r, w in watch]
    return "\n".join(lines)


def run():
    test, out = os.environ.get("STOCK_TEST") == "1", os.environ.get("STOCK_OUT")
    layers, rows = parse(os.environ.get("STOCK_WATCHLIST", ""))
    if not out and not mail.recipients():
        raise ValueError("받는 주소가 비어 있음")
    tickers, day = [r["ticker"] for r in rows], session_day()
    log(f"관심 종목 {len(rows)}개, 거래일 {day}")

    close, volume = yahoo.prices(tickers + ["XBI", "SPY"])
    last = close["SPY"].dropna().index.max() if "SPY" in close else None
    if last is None or pd.isna(last):
        raise RuntimeError("시세 수집 실패")
    if last.date() < day:
        if not (test or out):
            log("미국 휴장일(또는 시세 미갱신) → 보내지 않음")
            return False
        day = last.date()
    session = pd.Timestamp(day)
    bench, spy = signals.trend(close, "XBI", session), signals.trend(close, "SPY", session)
    if not bench or not spy:
        raise RuntimeError("기준 ETF 시세 없음")

    with ThreadPoolExecutor(3) as ex:  # SEC 권장 한도(초당 10회) 안쪽
        public = {t: (f, r) for t, f, r in ex.map(official, rows)}
    yh = yahoo.fundamentals(tickers)
    prev = close["SPY"].loc[:session].dropna().index[-2]
    since = datetime(prev.year, prev.month, prev.day, 17, 0, tzinfo=NY).astimezone(timezone.utc)
    for r in rows:
        t = r["ticker"]
        facts, recent = public[t]
        r["t"] = signals.trend(close, t, session)
        r["m"] = value.compute(r["layer"], r["t"]["price"] if r["t"] else None, facts or {}, yh.get(t) or {})
        r["filings"] = sec.filings(recent, r["cik"], since) if recent else []
        r["signals"] = signals.filing_signals(r["filings"]) + (signals.price_signals(close, volume, t, session) if r["t"] else [])
    no_sec, no_yahoo = {t for t, v in public.items() if v[0] is None}, {t for t in tickers if not yh.get(t)}
    priced = sum(bool(r["t"]) for r in rows)
    log(f"시세 {priced}/{len(rows)}, SEC {len(rows) - len(no_sec)}/{len(rows)}, 야후 재무 {len(rows) - len(no_yahoo)}/{len(rows)}")
    if priced < len(rows) * 0.8:
        raise RuntimeError("시세가 20% 넘게 빠짐")

    picked, more = signals.picks(rows)
    watch = signals.standing(rows)
    filings = [(r["ticker"], f) for r in rows for f in r["filings"]]
    filings.sort(key=lambda x: not x[1]["big"])
    upcoming = sorted((d, r["ticker"], bool((yh.get(r["ticker"]) or {}).get("isEarningsDateEstimate"))) for r in rows
                      if (d := earnings_day(yh.get(r["ticker"]) or {}, day)))
    log(f"오늘 볼 종목 {len(picked) + len(more)}개, 새 공시 {len(filings)}건")

    image = None
    try:
        series = {k: signals.layer_index(close, [r["ticker"] for r in rows if r["layer"] == k], session) for k in layers}
        image = render.chart(series, signals.layer_index(close, ["XBI"], session))
    except Exception as e:  # 그림이 실패해도 표는 보낸다
        log(f"그림 생략: {type(e).__name__}")
    html = render.build(day, layers, rows, bench, spy, picked, more, watch, filings, upcoming, notes(rows, no_sec, no_yahoo),
                        ("chart.png" if out else "cid:chart") if image else None)
    subject = f"{'[시험] ' if test else ''}[종목 모니터링] {render.day(day)} 미국 마감 — " + (f"오늘 볼 종목 {len(picked) + len(more)}개" if picked else "새 신호 없음")
    if out:
        Path(out).mkdir(parents=True, exist_ok=True)
        Path(out, "report.html").write_text(html, encoding="utf-8")
        if image:
            Path(out, "chart.png").write_bytes(image)
        log("파일로 저장(메일 보내지 않음)")
        return False
    log(f"메일 발송 완료: {mail.send(subject, plain(day, picked, watch), html, image)}곳")
    return True


def main():
    try:
        sent = run()
    except Exception as e:
        # 오류 문구에는 종목명이나 메일 주소가 섞일 수 있어 종류와 위치만 남긴다
        at = traceback.extract_tb(e.__traceback__)[-1]
        why = str(e) if type(e) in (ValueError, RuntimeError) and Path(at.filename).parent.name == "stockmon" else ""
        log(f"실패: {type(e).__name__} {Path(at.filename).name}:{at.lineno} {why}")
        if os.environ.get("STOCK_LAST") == "1" and mail.recipients() and not os.environ.get("STOCK_OUT"):
            try:
                body = (f"오늘 종목 모니터링 메일을 만들지 못했습니다. 다음 거래일에 자동으로 다시 시도합니다.\n원인: {type(e).__name__} {why}\n"
                        "실행 기록: https://github.com/lsaejinu-star/market-data/actions/workflows/stock-monitor.yml")
                mail.send("[종목 모니터링] 오늘 메일 생성 실패", body, "<p>" + body.replace("\n", "<br>") + "</p>")
            except Exception as e2:
                log(f"알림 메일도 실패: {type(e2).__name__}")
        sys.exit(1)
    if sent and os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fp:
            fp.write("sent=true\n")


if __name__ == "__main__":
    main()
