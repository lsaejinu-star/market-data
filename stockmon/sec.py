"""SEC(미국 증권거래위원회) 공식 자료: 재무 수치(XBRL)와 공시 목록.

야후에 빠지거나 다른 값(신규 상장사의 현금흐름, 만기 1년 초과 유가증권)을 여기서 채운다.
data.sec.gov만 쓴다(키 필요 없음). www.sec.gov는 자동 접속을 거절하므로 쓰지 않는다.
"""

import time
from datetime import date, datetime

import requests

UA = {"User-Agent": "market-data-research/1.0"}
BASE = "https://data.sec.gov"

REVENUE = ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
           "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet"]
OP_INCOME = ["OperatingIncomeLoss"]
GROSS = ["GrossProfit"]
NET_INCOME = ["NetIncomeLoss", "ProfitLoss"]
OP_CASH = ["NetCashProvidedByUsedInOperatingActivities",
           "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"]
CAPEX = ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"]
CASH = "CashAndCashEquivalentsAtCarryingValue"
SHORT_SEC = ["MarketableSecuritiesCurrent", "ShortTermInvestments", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"]
ALL_SEC = ["AvailableForSaleSecuritiesDebtSecurities", "MarketableSecurities"]
LONG_SEC = ["MarketableSecuritiesNoncurrent", "AvailableForSaleSecuritiesDebtSecuritiesNoncurrent"]
NONCURRENT = [["PropertyPlantAndEquipmentNet"], ["OperatingLeaseRightOfUseAsset"], ["Goodwill"],
              ["IntangibleAssetsNetExcludingGoodwill", "FiniteLivedIntangibleAssetsNet"]]
DEPRECIATION = ["DepreciationDepletionAndAmortization", "DepreciationAmortizationAndAccretionNet", "DepreciationAndAmortization"]
DEBT = [["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations", "LongTermDebt"],
        ["LongTermDebtCurrent", "DebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"]]


def _get(path):
    last = None
    for wait in (0, 3, 10):
        time.sleep(wait)
        try:
            r = requests.get(BASE + path, headers=UA, timeout=40)
            if r.status_code == 200:
                return r.json()
            last = f"HTTP {r.status_code}"
        except requests.RequestException as e:
            last = type(e).__name__
    raise RuntimeError(f"SEC 접속 실패: {last}")


def fetch(cik):
    """(재무 수치, 공시 목록)."""
    facts = _get(f"/api/xbrl/companyfacts/CIK{int(cik):010d}.json")["facts"]
    recent = _get(f"/submissions/CIK{int(cik):010d}.json")["filings"]["recent"]
    return facts, recent


# ---------- 재무 수치 ----------

def _d(s):
    return date.fromisoformat(s)


def _days(p):
    return (_d(p[1]) - _d(p[0])).days


def _flows(gaap, tags):
    """기간 값이 있는 항목 {(시작, 끝): 값}. 후보 중 가장 최근까지 있는 항목, 같으면 큰 값(총매출)을 고른다."""
    best, rank = {}, None
    for i, tag in enumerate(tags):
        rows = [x for x in gaap.get(tag, {}).get("units", {}).get("USD", []) if x.get("start")]
        if not rows:
            continue
        d = {}
        for x in sorted(rows, key=lambda x: x.get("filed", "")):  # 나중에 낸 값(정정 포함)이 우선
            d[(x["start"], x["end"])] = float(x["val"])
        end = max(e for _, e in d)
        size = max(abs(v) for (s, e), v in d.items() if e == end)
        key = (end, size if tags is REVENUE else -i)
        if rank is None or key > rank:
            best, rank = d, key
    return best


def _near(a, b, tol):
    return abs((_d(a) - _d(b)).days) <= tol


def _year_ago(a, b):
    """a가 b의 약 1년 전인가."""
    return abs((_d(b) - _d(a)).days - 365) <= 12


def ttm(d):
    """최근 4개 분기 합. 반환 (값, 끝 날짜, 방식) — 'ttm' 또는 신규 상장사처럼 전년 자료가 없으면 'annualized'."""
    if not d:
        return None
    end = max(e for _, e in d)
    here = sorted(((p, v) for p, v in d.items() if p[1] == end), key=lambda x: _days(x[0]))
    for p, v in here:
        if 350 <= _days(p) <= 380:
            return v, end, "ttm"
    cum = [(p, v) for p, v in here if _days(p) < 350]
    if not cum:
        return None
    (start, _), now = cum[-1]  # 회계연도 시작부터의 누적
    for (fs, fe), full in d.items():
        if 350 <= _days((fs, fe)) <= 380 and _near(fe, start, 10):
            for (ps, pe), prior in d.items():
                if _near(ps, fs, 10) and _year_ago(pe, end):
                    return full + now - prior, end, "ttm"
    n = _days((start, end))
    if n >= 170:  # 반기 이상 쌓였을 때만 1년치로 환산
        return now * 365 / n, end, "annualized"
    return None


def quarter(d, end):
    """end로 끝나는 한 분기 값. 현금흐름처럼 누적만 공시되는 항목은 앞 분기 누적을 뺀다."""
    for p, v in d.items():
        if p[1] == end and 80 <= _days(p) <= 105:
            return v
    for (s, e), v in d.items():
        if e == end and 105 < _days((s, e)) <= 380:
            for (s2, e2), v2 in d.items():
                if s2 == s and 80 <= (_d(end) - _d(e2)).days <= 105:
                    return v - v2
    return None


def _year_ago_end(d, end):
    ends = [e for _, e in d if _year_ago(e, end)]
    return max(ends) if ends else None


def _at(gaap, tag, end):
    rows = [x for x in gaap.get(tag, {}).get("units", {}).get("USD", []) if x["end"] == end and not x.get("start")]
    return float(max(rows, key=lambda x: x.get("filed", ""))["val"]) if rows else None


def _first(gaap, tags, end):
    for t in tags:
        v = _at(gaap, t, end)
        if v is not None:
            return v
    return None


def _long_securities(gaap, end):
    """만기 1년 초과 유가증권. 재무상태표의 비유동자산에 들어갈 자리가 없으면(주석용 숫자면) 더하지 않는다."""
    v = _first(gaap, LONG_SEC, end)
    total, cur = _at(gaap, "Assets", end), _at(gaap, "AssetsCurrent", end)
    if not v or total is None or cur is None:
        return 0.0
    room = total - cur - sum(_first(gaap, t, end) or 0 for t in NONCURRENT)
    return v if v <= room * 1.02 else 0.0


def financials(facts):
    """SEC 자료로 만든 재무 요약. 없는 값은 None."""
    gaap = facts.get("us-gaap") or {}
    out = {"end": None}
    if not gaap:  # 해외 기업(IFRS)은 분기 자료가 거의 없어 야후를 쓴다
        return out
    flows = {k: _flows(gaap, t) for k, t in
             {"revenue": REVENUE, "op_income": OP_INCOME, "gross": GROSS, "net_income": NET_INCOME, "op_cash": OP_CASH, "capex": CAPEX,
              "deprec": DEPRECIATION}.items()}
    ends = [max(e for _, e in d) for k, d in flows.items() if d and k in ("net_income", "op_cash")]
    end = max(ends) if ends else None
    out["end"] = end
    if not end:
        return out
    for k, d in flows.items():
        t = ttm(d) if d else None
        ok = t and t[1] == end  # 오래전에 끊긴 항목은 쓰지 않는다
        out[k] = t[0] if ok else None
        out[k + "_how"] = t[2] if ok else None
        out[k + "_q"] = quarter(d, end) if d else None
        prev = _year_ago_end(d, end) if d else None
        out[k + "_q1y"] = quarter(d, prev) if prev else None
    cash = _at(gaap, CASH, end)
    if cash is not None:
        out["cash_only"] = cash
        near = _first(gaap, SHORT_SEC, end)
        if near is None:  # 합계 항목은 현금성자산이 섞여 있을 수 있어, 현금보다 클 때만 따로 더한다
            total = _first(gaap, ALL_SEC, end) or 0
            near = total if total > cash else 0
        out["cash_short"] = cash + near
    out["cash_long"] = _long_securities(gaap, end)
    parts = [_first(gaap, t, end) for t in DEBT]
    out["debt"] = sum(x or 0 for x in parts) if any(x is not None for x in parts) else None
    shares = facts.get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", [])
    if shares:
        last = max(shares, key=lambda x: (x["end"], x.get("filed", "")))
        if _d(last["end"]) >= _d(end):  # 주식 종류가 여럿인 회사는 오래된 값만 남아 있는 경우가 있다
            out["shares"] = float(last["val"])
    return out


# ---------- 공시 ----------

ITEMS = {  # 8-K 항목: (한글 이름, 중요 여부)
    "1.01": ("주요 계약 체결", True), "1.02": ("주요 계약 해지", True), "1.03": ("파산·법정관리", True),
    "2.01": ("인수·매각 완료", True), "2.02": ("실적 발표", True), "2.03": ("채무 부담", False),
    "2.05": ("구조조정", True), "2.06": ("자산 손상", True), "3.01": ("상장 유지 기준·상장폐지 관련", True),
    "3.02": ("비공개 주식 발행", False), "3.03": ("주주 권리 변경", False), "4.01": ("감사인 변경", True),
    "4.02": ("과거 재무제표 신뢰 불가", True), "5.01": ("지배권 변경", True), "5.02": ("임원·이사 변경", False),
    "5.07": ("주주총회 결과", False), "7.01": ("회사 설명 자료", False), "8.01": ("기타 주요 소식", False),
}
FORMS = {
    "10-Q": ("분기 보고서", True), "10-K": ("연간 보고서", True), "20-F": ("연간 보고서(해외 기업)", True),
    "10-Q/A": ("분기 보고서 정정", True), "10-K/A": ("연간 보고서 정정", True),
    "NT 10-Q": ("분기 보고서 제출 지연", True), "NT 10-K": ("연간 보고서 제출 지연", True),
    "424B5": ("증권 추가 발행", True), "S-1": ("신주 발행 신고서", True), "S-3": ("증권 발행 준비 신고서", False), "S-3ASR": ("증권 발행 준비 신고서", False),
    "DEFM14A": ("합병 주총 자료", True), "PREM14A": ("합병 주총 자료(초안)", True), "SC TO-T": ("공개 매수", True),
    "SC 14D9": ("공개 매수 의견", True), "25-NSE": ("거래소 상장 해제", True), "15-12G": ("등록 말소", True),
    "SCHEDULE 13D": ("5% 이상 지분(경영 참여)", True), "SCHEDULE 13D/A": ("5% 이상 지분 변동(경영 참여)", False),
    "6-K": ("해외 기업 수시 공시", False),
}


def filings(recent, cik, since):
    """since(UTC datetime) 이후 접수된 주요 공시. 임원 거래(4, 144) 등 일상 서류는 뺀다."""
    out = []
    for i, form in enumerate(recent["form"]):
        at = datetime.fromisoformat(recent["acceptanceDateTime"][i].replace("Z", "+00:00"))
        if at <= since:
            break  # 최신순
        if form in ("8-K", "8-K/A"):
            codes = [c.strip() for c in (recent["items"][i] or "").split(",") if c.strip() and c.strip() != "9.01"]
            names = [ITEMS.get(c, (f"항목 {c}", False)) for c in codes] or [("수시 공시", False)]
            title, big = " · ".join(n for n, _ in names), any(b for _, b in names)
        elif form in FORMS:
            codes = []
            title, big = FORMS[form]
        else:
            continue
        acc = recent["accessionNumber"][i].replace("-", "")
        out.append({"form": form, "codes": codes, "title": title, "big": big, "report": recent["reportDate"][i],
                    "earnings": form in ("10-Q", "10-K", "20-F") or "2.02" in codes,
                    "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}/{recent['primaryDocument'][i]}"})
    return out
