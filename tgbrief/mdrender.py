"""덱(JSON) → 옵시디언용 마크다운.

HTML 슬라이드(render.py)와 같은 내용을 옵시디언에서 읽기 좋게 옮긴다.
- 맨 위 속성(frontmatter): 날짜·아침/저녁·언급 종목·태그 → 옵시디언 검색·Dataview로 모아 보기
- 💡 투자 아이디어 = tip 콜아웃, 핵심 = abstract 콜아웃, 긴 수치표 = 접힌 콜아웃
- 차트는 이미지 대신 막대 문자(▇)가 들어간 표로 옮긴다(이미지 파일 없이 iPad에서도 가볍게)
"""

import re

from .render import REF

TICKER = re.compile(r"(?<![A-Za-z0-9$.])\$?([A-Z]{2,5})(?![A-Za-z0-9])")
# 대문자 약어 중 종목이 아닌 것
NOT_TICKER = set("""AI ETF ETFS CPI PPI PCE GDP FOMC FED ECB BOJ BOE PBOC USD KRW JPY EUR CNY EPS YOY QOQ MOM CEO CFO IPO
US USA UK EU KST EST UTC HBM DRAM NAND GPU CPU ASIC TPU AR VR XR EV ESS LNG OPEC WTI IEA SEC DOJ FTC IRA CHIPS NATO
API SaaS IT PC ROE ROA PER PBR PSR EBIT EBITDA FCF OPM CAPEX OPEX TAM YTD ATH M2 QT QE BP BPS PT TP OK NO VS AND THE
FOR TOP NEW NOW ESG IMF OECD BIS ISM PMI NFP JOLTS ADP CB UMICH NAHB VIX MOVE DXY HY IG CDS OIS SOFR EFFR CME CBOE
NYSE AMEX KOSPI KOSDAQ SPX NDX SOX RUT DJI KRX DART LLM AGI GPT CUDA CXL PCIE SSD HDD CPO AOC DSP OSAT CoWoS TSV
ASP EML VCSEL GM OP NP DPS MAU DAU ARPU LTV CAC KPI TBD TBA ETA FY CY Q1 Q2 Q3 Q4 H1 H2 AM PM""".split())


def _t(text):
    """본문 텍스트: 근거 글 번호 제거, 줄바꿈 정리(**굵게**는 마크다운 그대로)."""
    return REF.sub("", text or "").strip()


def _cell(text):
    return _t(str(text)).replace("|", "\\|").replace("\n", "<br>")


def _table(headers, rows, prefix=""):
    o = [prefix + "| " + " | ".join(_cell(h) for h in headers) + " |",
         prefix + "|" + "---|" * len(headers)]
    for r in rows:
        r = list(r) + [""] * (len(headers) - len(r))
        o.append(prefix + "| " + " | ".join(_cell(c) for c in r[:len(headers)]) + " |")
    return o


def _num(v, unit, signed):
    s = (f"{v:+,.2f}" if signed else f"{v:,.2f}").rstrip("0").rstrip(".") if abs(v) < 100 else (f"{v:+,.0f}" if signed else f"{v:,.0f}")
    return s + (unit if unit in ("%", "%p", "bp") else (" " + unit if unit else ""))


def chart(c):
    items = [i for i in c.get("items", []) if isinstance(i.get("value"), (int, float))]
    if not items:
        return []
    unit = c.get("unit", "")
    if c.get("kind") == "stack":
        tot = sum(max(i["value"], 0) for i in items) or 1
        rows = [(i["label"], "▇" * max(1, round(max(i["value"], 0) / tot * 20)), f"{i['value']:g}{unit} ({max(i['value'], 0) / tot * 100:.0f}%)")
                for i in items]
    else:
        level = c.get("kind") == "level"
        mx = max(abs(i["value"]) for i in items) or 1
        rows = []
        for i in items:
            v = i["value"]
            bar = ("🟥" if v >= 0 else "🟦") if not level else ""
            rows.append((i["label"], bar + "▇" * max(1, round(abs(v) / mx * 12)), _num(v, unit, not level)))
    return [f"**📊 {_t(c.get('title', ''))}**", ""] + _table(["항목", "", "값"], rows) + [""]


def slide(s, n):
    o = [f"### {n}. {_t(s['title'])}"]
    if s.get("tag"):
        o.append(f"*{_t(s['tag'])}*")
    o.append("")
    if s.get("key"):
        o += ["> [!abstract] 핵심", f"> {_t(s['key'])}", ""]
    if s.get("kpis"):
        mark = {"up": "🔺", "down": "🔻"}
        o.append(" · ".join(f"{mark.get(k.get('tone'), '')}**{_t(k['v'])}** {_t(k['l'])}" for k in s["kpis"]))
        o.append("")

    def boxes():
        for b in s.get("boxes") or []:
            title = _t(b["title"])
            if title.startswith("💡"):
                o.append(f"> [!tip] {title}")
                o.extend(f"> - {_t(x)}" for x in b["bullets"])
            else:
                o.append(f"**{title}**")
                o.extend(f"- {_t(x)}" for x in b["bullets"])
            o.append("")

    def charts():
        for c in s.get("charts") or []:
            o.extend(chart(c))

    # 투자 아이디어 박스가 있으면 차트보다 먼저
    if s.get("boxes") and s["boxes"][0]["title"].startswith("💡"):
        boxes(); charts()
    else:
        charts(); boxes()
    if s.get("table_headers") and s.get("table_rows"):
        if s.get("fold_table"):
            o += [f"> [!note]- 수치표 펼치기 ({len(s['table_rows'])}행)"] + _table(s["table_headers"], s["table_rows"], "> ")
        else:
            o += _table(s["table_headers"], s["table_rows"])
        o.append("")
    if s.get("deep") or s.get("calc") or s.get("so_what"):
        o += ["#### 🔍 상세 해설", ""]
        for d in s.get("deep") or []:
            o += [f"**{_t(d['lead'])}** {_t(d['text'])}", ""]
        if s.get("calc"):
            o += ["**🧮 숫자로 따져보기**"] + [f"- {_t(c)}" for c in s["calc"]] + [""]
        if s.get("so_what"):
            o += ["> [!success] So what", f"> {_t(s['so_what'])}", ""]
    if s.get("sources"):
        o += [f"<small>근거: {_t(s['sources'])}</small>", ""]
    return o


def tickers(sections):
    """덱 전체에서 미국 종목 티커로 보이는 대문자 약어를 모은다(frontmatter용)."""
    seen = {}
    for _, deck, _, _ in sections:
        for s in deck.get("slides", []):
            txt = " ".join([s.get("title", ""), s.get("key", "")]
                           + [b["title"] + " " + " ".join(b["bullets"]) for b in s.get("boxes") or []]
                           + [" ".join(map(str, r)) for r in s.get("table_rows") or []])
            for m in TICKER.findall(txt):
                if m not in NOT_TICKER and m.upper() not in NOT_TICKER:
                    seen[m] = seen.get(m, 0) + 1
    return [k for k, _ in sorted(seen.items(), key=lambda kv: -kv[1])][:30]


def page(title, date_label, stats, sections, notes, *, date, slot_ko, light=False):
    """sections: [(tag, deck, links, sid)] — render.page와 같은 입력."""
    tk = tickers(sections)
    o = ["---",
         f"date: {date}",
         f"slot: {slot_ko}",
         "type: 투자브리프",
         f'period: "{date_label}"',
         f"tickers: [{', '.join(tk)}]",
         f"tags: [투자브리프, {slot_ko}브리프" + (", 간이" if light else "") + "]",
         "---", "",
         f"# {title}", "",
         f"> {date_label}",
         "> " + " · ".join(f"**{v}** {l}" for v, l in stats), ""]
    if len(sections) > 1:
        o += ["**목차**"] + [f"{i}. [[#{tag}]]" for i, (tag, _, _, _) in enumerate(sections, 1)] + [""]
    n = 1
    for tag, deck, _, _ in sections:
        o += ["---", "", f"## {tag}", ""]
        if deck.get("headline"):
            o += [f"**{_t(deck['headline'])}**", ""]
        if deck.get("summary"):
            o += ["> [!summary] 3분 요약"] + [f"> {i}. {_t(x)}" for i, x in enumerate(deck["summary"], 1)] + [""]
        for s in deck.get("slides", []):
            o += slide(s, n)
            n += 1
    o += ["---", "", "## 수집·분석 범위", ""] + [f"- {x}" for x in notes] + [""]
    return "\n".join(o)
