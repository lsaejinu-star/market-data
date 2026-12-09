"""한국은행 ECOS Open API에서 주담대 관련 공식 통계를 받는다.

통계표·항목 코드는 추정으로 박아 두지 않고, 항목 이름으로 찾는다(코드가 달라도 동작하도록).
먼저 알려진 통계표 코드에서 찾고, 없으면 통계표 목록에서 이름으로 다시 찾는다.
찾지 못한 지표는 status를 'not_found'로 남기고, 값을 추정하지 않는다.
"""

import os
import re
from datetime import datetime, timedelta, timezone

import requests

KST = timezone(timedelta(hours=9))
BASE = "https://ecos.bok.or.kr/api"

# key: (설명, 주기, 우선 시도할 통계표 코드, 통계표 이름 키워드, 항목 이름 정규식)
SERIES = {
    "base_rate": ("한국은행 기준금리", "D", ["722Y001"], ["기준금리"], r"^한국은행\s*기준금리$"),
    "ktb3y": ("국고채 3년", "D", ["817Y002"], ["시장금리", "일별"], r"^국고채\s*\(?3년\)?$"),
    "ktb5y": ("국고채 5년", "D", ["817Y002"], ["시장금리", "일별"], r"^국고채\s*\(?5년\)?$"),
    "bank_bond5y": ("은행채 5년", "D", ["817Y002"], ["시장금리", "일별"], r"은행채.*5년"),
    "hh_loan_rate": ("예금은행 가계대출 금리(신규취급액)", "M", ["121Y006"], ["예금은행", "대출금리", "신규취급액"], r"^가계대출$"),
    "mortgage_rate": ("예금은행 주택담보대출 금리(신규취급액)", "M", ["121Y006"], ["예금은행", "대출금리", "신규취급액"], r"^주택담보대출$"),
    "cofix_new": ("COFIX(신규취급액 기준)", "M", [], ["COFIX"], r"신규취급액"),
}


class Ecos:
    def __init__(self, key=None, session=None):
        self.key = (key or os.environ.get("ECOS_API_KEY", "")).strip()
        self.s = session or requests.Session()
        self._tables = None
        self._items = {}

    def _get(self, *parts):
        url = "/".join([BASE, parts[0], self.key, "json", "kr", *map(str, parts[1:])])
        data = self.s.get(url, timeout=30).json()
        if not isinstance(data, dict):
            raise ValueError("ECOS 응답 형식 오류")
        body = data.get(parts[0])
        if body is None:
            res = data.get("RESULT", {})
            if res.get("CODE") == "INFO-200":  # 해당 데이터 없음
                return []
            raise ValueError(f"ECOS {res.get('CODE')}: {res.get('MESSAGE', '')[:120]}")
        return body.get("row", [])

    def items(self, stat):
        if stat not in self._items:
            self._items[stat] = self._get("StatisticItemList", 1, 1000, stat)
        return self._items[stat]

    def tables(self):
        if self._tables is None:
            self._tables = self._get("StatisticTableList", 1, 10000)
        return self._tables

    def find(self, cycle, codes, keywords, pattern):
        """(통계표 코드, 항목 코드, 항목 이름)을 찾는다."""
        rx = re.compile(pattern)

        def search(stats):
            for stat in stats:
                try:
                    rows = self.items(stat)
                except Exception:  # noqa: BLE001
                    continue
                for it in rows:
                    if it.get("CYCLE") == cycle and rx.search((it.get("ITEM_NAME") or "").strip()):
                        return stat, it["ITEM_CODE"], it["ITEM_NAME"].strip()
            return None

        hit = search(codes)
        if hit:
            return hit
        # 알려진 코드에 없으면 통계표 이름으로 다시 찾는다
        more = [t["STAT_CODE"] for t in self.tables()
                if t.get("STAT_CODE") not in codes
                and all(k.lower() in (t.get("STAT_NAME") or "").lower() for k in keywords)]
        return search(more[:15])

    def latest(self, stat, cycle, item, n=2):
        now = datetime.now(KST)
        if cycle == "D":
            start, end = (now - timedelta(days=45)).strftime("%Y%m%d"), now.strftime("%Y%m%d")
        else:
            start, end = (now - timedelta(days=400)).strftime("%Y%m"), now.strftime("%Y%m")
        rows = self._get("StatisticSearch", 1, 500, stat, cycle, start, end, item)
        rows = sorted((r for r in rows if r.get("DATA_VALUE") not in (None, "")), key=lambda r: r["TIME"])
        return rows[-n:]


def _fmt_time(t):
    return f"{t[:4]}-{t[4:6]}-{t[6:]}" if len(t) == 8 else f"{t[:4]}-{t[4:6]}"


def collect(ecos=None):
    """지표별 {status, value, date, prev_value, prev_date, source} 를 돌려준다."""
    ecos = ecos or Ecos()
    out = {}
    if not ecos.key:
        return {k: {"label": v[0], "status": "no_key"} for k, v in SERIES.items()}
    for k, (label, cycle, codes, kws, pat) in SERIES.items():
        rec = {"label": label, "status": "not_found"}
        try:
            hit = ecos.find(cycle, codes, kws, pat)
            if hit:
                stat, item, name = hit
                rows = ecos.latest(stat, cycle, item)
                if rows:
                    last = rows[-1]
                    rec.update(status="ok", value=float(last["DATA_VALUE"]), date=_fmt_time(last["TIME"]),
                               unit=last.get("UNIT_NAME"), source=f"한국은행 ECOS {stat}/{item} {name}")
                    if len(rows) > 1:
                        rec.update(prev_value=float(rows[-2]["DATA_VALUE"]), prev_date=_fmt_time(rows[-2]["TIME"]))
                else:
                    rec["status"] = "no_data"
        except Exception as e:  # noqa: BLE001
            rec["status"] = f"error: {e.__class__.__name__}: {str(e)[:120]}".replace(ecos.key, "***")
        out[k] = rec
    return out
