"""덱(JSON) → 옵시디언용 마크다운.

HTML 슬라이드(render.py)와 같은 내용을 옵시디언에서 읽기 좋게 옮긴다.
- 맨 위 속성(frontmatter): 날짜·아침/저녁·언급 종목·태그 → 옵시디언 검색·Dataview로 모아 보기
- 증권사 리포트 톤: 이모지·장식 없이 남색·회색만, 빨강/파랑은 상승·하락 숫자에만
- 핵심·투자 아이디어·시사점·수치표 = brief-* 콜아웃, 모양은 함께 올리는 CSS 스니펫(.obsidian/snippets/daily-brief.css)이
  cssclasses: daily-brief 노트에만 적용
- 차트는 SVG 그림으로 만들어 첨부 폴더(98. Attachments)에 따로 저장하고 본문에 ![[...]]로 넣는다
  (첨부 폴더를 주지 않으면 막대 문자 ▇ 표로 대신)
"""

import html
import re
from pathlib import Path

from .render import REF

TICKER = re.compile(r"(?<![A-Za-z0-9$.])\$?([A-Z]{2,5})(?![A-Za-z0-9])")
# 대문자 약어 중 종목이 아닌 것
NOT_TICKER = set("""AI ETF ETFS CPI PPI PCE GDP FOMC FED ECB BOJ BOE PBOC USD KRW JPY EUR CNY EPS YOY QOQ MOM CEO CFO IPO
US USA UK EU KST EST UTC HBM DRAM NAND GPU CPU ASIC TPU AR VR XR EV ESS LNG OPEC WTI IEA SEC DOJ FTC IRA CHIPS NATO
API SaaS IT PC ROE ROA PER PBR PSR EBIT EBITDA FCF OPM CAPEX OPEX TAM YTD ATH M2 QT QE BP BPS PT TP OK NO VS AND THE
FOR TOP NEW NOW ESG IMF OECD BIS ISM PMI NFP JOLTS ADP CB UMICH NAHB VIX MOVE DXY HY IG CDS OIS SOFR EFFR CME CBOE
NYSE AMEX KOSPI KOSDAQ SPX NDX SOX RUT DJI KRX DART LLM AGI GPT CUDA CXL PCIE SSD HDD CPO AOC DSP OSAT CoWoS TSV
ASP EML VCSEL GM OP NP DPS MAU DAU ARPU LTV CAC KPI TBD TBA ETA FY CY Q1 Q2 Q3 Q4 H1 H2 AM PM""".split())


SNIPPET_PATH = ".obsidian/snippets/daily-brief.css"
SNIPPET = (Path(__file__).with_name("obsidian_brief.css")).read_text(encoding="utf-8")
EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D]")


def _plain(text):
    """제목용: 이모지 제거."""
    return re.sub(r"\s{2,}", " ", EMOJI.sub("", _t(text))).strip(" -—:·")


def _t(text):
    """본문 텍스트: 근거 글 번호 제거, 줄바꿈 정리(**굵게**는 마크다운 그대로)."""
    return REF.sub("", text or "").strip()


def _cell(text):
    return _t(str(text)).replace("|", "\\|").replace("\n", "<br>")


NUMERIC = re.compile(r"^[~≈약]?\s*[▲▼↑↓+\-−±]?\s*[$₩€¥]?\s*\d[\d,]*(\.\d+)?\s*"
                     r"(%p?|bp|bps|배|x|X|원|달러|억|조|만|천|억원|조원|억달러|B|M|K|T|pt|p)?"
                     r"(\s*[→~/\-–]\s*[▲▼+\-−]?[$₩]?\d[\d,]*(\.\d+)?\s*(%p?|bp|배|x|원|억|조|B|M|pt)?)?$")


def _is_num(text):
    t = re.sub(r"<[^>]+>|\*\*", "", _t(str(text))).strip()
    return bool(t) and bool(NUMERIC.match(t))


def _table(headers, rows, prefix=""):
    """증권사 표 규칙: 숫자 열은 오른쪽, 글자 열은 왼쪽 정렬(열마다 자동 판별)."""
    n = len(headers)
    rows = [list(r)[:n] + [""] * (n - len(r)) for r in rows]
    align = []
    for j in range(n):
        vals = [r[j] for r in rows if _t(str(r[j]))]
        num = j > 0 and vals and sum(map(_is_num, vals)) >= 0.6 * len(vals)
        align.append("---:" if num else ":---")
    o = [prefix + "| " + " | ".join(_cell(h) for h in headers) + " |",
         prefix + "|" + "|".join(align) + "|"]
    for r in rows:
        o.append(prefix + "| " + " | ".join(_cell(c) for c in r) + " |")
    return o


def _num(v, unit, signed):
    s = (f"{v:+,.2f}" if signed else f"{v:,.2f}").rstrip("0").rstrip(".") if abs(v) < 100 else (f"{v:+,.0f}" if signed else f"{v:,.0f}")
    return s + (unit if unit in ("%", "%p", "bp") else (" " + unit if unit else ""))


UP, DOWN, LEVEL = "#C8102E", "#2F5FB3", "#6B7C93"   # 빨강/파랑은 등락에만, 수준값은 회청색
CAT = ["#3E5C82", "#6F8BAD", "#9DB0C6", "#8A8F98", "#C5CED8"]  # 남색 계열 단계색
INK = "#8a8f98"  # 밝은·어두운 테마 모두에서 읽히는 회색


def svg_chart(c):
    """차트 하나 → 독립 SVG 문자열(가로 막대). 글꼴은 기기 기본 글꼴을 쓴다."""
    items = [i for i in c.get("items", []) if isinstance(i.get("value"), (int, float))]
    if not items:
        return None
    unit = c.get("unit", "")
    W, VW, RH, TOP = 680, 96, 30, 44
    tw = lambda x: sum(15 if ord(ch) > 0x2E80 else 8.5 for ch in x)   # 글자폭 추정(한글≈15, 영문≈8.5)

    def fit(x, room):
        x = _plain(str(x))
        if tw(x) <= room:
            return x
        while x and tw(x + "…") > room:
            x = x[:-1]
        return x.rstrip() + "…"
    LW = int(min(max(max(tw(_plain(str(i["label"]))) for i in items) + 22, 110), 280))
    font = 'font-family="-apple-system,\'Apple SD Gothic Neo\',\'Noto Sans KR\',\'Malgun Gothic\',sans-serif"'
    o = []
    if c.get("kind") == "stack":
        tot = sum(max(i["value"], 0) for i in items) or 1
        H = TOP + 40 + RH * len(items) + 10
        x = 16
        for k, i in enumerate(items):
            w = max(i["value"], 0) / tot * (W - 32)
            o.append(f'<rect x="{x:.1f}" y="{TOP}" width="{w:.1f}" height="24" fill="{CAT[k % len(CAT)]}"/>')
            x += w
        for k, i in enumerate(items):
            y = TOP + 40 + RH * k
            o.append(f'<rect x="16" y="{y + 6}" width="14" height="14" fill="{CAT[k % len(CAT)]}"/>'
                     f'<text x="38" y="{y + 18}" fill="{INK}" font-size="15">{html.escape(fit(i["label"], W - 200))}</text>'
                     f'<text x="{W - 16}" y="{y + 18}" fill="{INK}" font-size="15" font-weight="700" text-anchor="end">'
                     f'{i["value"]:g}{html.escape(unit)}' + ("" if unit == "%" else f' ({max(i["value"], 0) / tot * 100:.0f}%)') + '</text>')
    else:
        level = c.get("kind") == "level"
        mx = max(abs(i["value"]) for i in items) or 1
        neg = any(i["value"] < 0 for i in items) and not level
        area = W - LW - VW - 16
        pos = any(i["value"] > 0 for i in items)
        zero, scale = (LW + area / 2, area / 2 / mx) if neg and pos else ((LW + area, area / mx) if neg else (LW, area / mx))
        H = TOP + RH * len(items) + 10
        if neg:
            o.append(f'<line x1="{zero:.1f}" y1="{TOP - 4}" x2="{zero:.1f}" y2="{H - 6}" stroke="{INK}" stroke-width="1" opacity=".5"/>')
        for k, i in enumerate(items):
            v = i["value"]; y = TOP + RH * k
            w = max(abs(v) * scale, 2)
            color = LEVEL if level else (UP if v >= 0 else DOWN)
            bx = zero - w if v < 0 else zero
            o.append(f'<text x="{LW - 10}" y="{y + 19}" fill="{INK}" font-size="15" text-anchor="end">{html.escape(fit(i["label"], LW - 18))}</text>'
                     f'<rect x="{bx:.1f}" y="{y + 8}" width="{w:.1f}" height="13" fill="{color}"/>'
                     f'<text x="{W - 12}" y="{y + 19}" fill="{color if not level else INK}" font-size="15" font-weight="700" '
                     f'text-anchor="end">{html.escape(_num(v, unit, not level))}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" {font}>'
            f'<text x="16" y="26" fill="{INK}" font-size="15" font-weight="600">{html.escape(_plain(c.get("title", "")))}</text>'
            f'<line x1="16" y1="34" x2="{W - 16}" y2="34" stroke="{INK}" stroke-width=".6" opacity=".45"/>'
            + "".join(o) + "</svg>")


class Assets:
    """차트 SVG를 첨부 폴더에 모은다. files = {보관함 경로: SVG 문자열}."""

    def __init__(self, folder, prefix):
        self.folder, self.prefix, self.files = folder, prefix, {SNIPPET_PATH: SNIPPET}
        self.n = 0

    def add(self, c):
        svg = svg_chart(c)
        if not svg:
            return None
        self.n += 1
        path = f"{self.folder}/{self.prefix}_{self.n:02d}.svg"
        self.files[path] = svg
        return path


def chart(c, assets=None):
    if assets:
        path = assets.add(c)
        if path:
            return [f"![[{path}]]", ""]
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
    return [f"**{_plain(c.get('title', ''))}**", ""] + _table(["항목", "", "값"], rows) + [""]


def _idea_title(title):
    t = _plain(title)
    return t if t.startswith("투자 아이디어") else f"투자 아이디어 — {t}"


def slide(s, n, assets=None):
    o = [f"### {n}. {_plain(s['title'])}"]
    if s.get("tag"):
        o.append(f'<span class="brief-tag">{html.escape(_plain(s["tag"]))}</span>')
    o.append("")
    if s.get("key"):
        o += ["> [!brief-key] 핵심", f"> {_t(s['key'])}", ""]
    if s.get("kpis"):
        cls = {"up": "up", "down": "down"}
        o += ["> [!brief-kpi] 주요 수치"] + _table(
            ["지표", "수치"],
            [[_t(k["l"]),
              (f'<span class="{cls[k["tone"]]}">{html.escape(_t(k["v"]))}</span>' if k.get("tone") in cls else _t(k["v"]))]
             for k in s["kpis"]], "> ") + [""]

    def is_idea(b):
        return "💡" in b["title"][:3] or _plain(b["title"]).startswith("투자 아이디어")

    def is_warn(b):
        return b["title"].startswith("⚠")

    # 원문 대조 정정: 본문을 읽기 전에 보이도록 핵심 바로 아래 경고 상자로
    for b in [b for b in s.get("boxes") or [] if is_warn(b)]:
        o.append("> [!brief-warn] 원문 대조 정정 — 아래 본문 중 원문과 다르게 쓰인 부분")
        o.extend(f"> - {_t(x)}" for x in b["bullets"])
        o.append("")

    def boxes():
        for b in s.get("boxes") or []:
            if is_warn(b):
                continue
            if is_idea(b):
                o.append(f"> [!brief-idea] {_idea_title(b['title'])}")
                o.extend(f"> - {_t(x)}" for x in b["bullets"])
            else:
                o.extend([f"**{_plain(b['title'])}**", ""])
                o.extend(f"- {_t(x)}" for x in b["bullets"])
            o.append("")

    def charts():
        for c in s.get("charts") or []:
            o.extend(chart(c, assets))

    # 투자 아이디어가 있으면 차트보다 먼저
    if s.get("boxes") and is_idea(next((b for b in s["boxes"] if not is_warn(b)), {"title": ""})):
        boxes(); charts()
    else:
        charts(); boxes()
    if s.get("table_headers") and s.get("table_rows"):
        if s.get("fold_table"):
            label = s.get("fold_label") or f"수치표 ({len(s['table_rows'])}행)"
            o += [f"> [!brief-table]- {label}"] + _table(s["table_headers"], s["table_rows"], "> ")
        else:
            o += _table(s["table_headers"], s["table_rows"])
        o.append("")
    if s.get("deep") or s.get("calc") or s.get("so_what"):
        o += ["#### 상세 해설", ""]
        for d in s.get("deep") or []:
            o += [f"**{_plain(d['lead'])}** {_t(d['text'])}", ""]
        if s.get("calc"):
            o += ["**수치 점검**", ""] + [f"- {_t(c)}" for c in s["calc"]] + [""]
        if s.get("so_what"):
            o += ["> [!brief-point] 시사점", f"> {_t(s['so_what'])}", ""]
    if s.get("sources"):
        o += [f'<span class="brief-src">근거: {html.escape(_t(s["sources"]))}</span>', ""]
    if s.get("links"):  # 근거 글 원문(텔레그램) 링크 — 접어 두고 필요할 때 펼쳐 확인
        o += [f"> [!brief-table]- 원문 보기 ({len(s['links'])}건)"] + [f"> - {x}" for x in s["links"]] + [""]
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


def page(title, date_label, stats, sections, notes, *, date, slot_ko, light=False, assets=None):
    """sections: [(tag, deck, links, sid)] — render.page와 같은 입력. assets(Assets)를 주면 차트를 SVG 첨부로."""
    tk = tickers(sections)
    o = ["---",
         f"date: {date}",
         f"slot: {slot_ko}",
         "type: 투자브리프",
         "category: 02. Daily Brief",
         f'period: "{date_label}"',
         f"tickers: [{', '.join(tk)}]",
         f"tags: [투자브리프, {slot_ko}브리프" + (", 간이" if light else "") + "]",
         "cssclasses: [daily-brief]",
         "---", "",
         f"# {title}", "",
         f'<div class="brief-meta">{html.escape(date_label)}<br>'
         + " · ".join(f"{html.escape(l)} <b>{html.escape(v)}</b>" for v, l in stats) + "</div>", ""]
    if len(sections) > 1:
        o += ["**목차**"] + [f"{i}. [[#{tag}]]" for i, (tag, _, _, _) in enumerate(sections, 1)] + [""]
    n = 1
    for tag, deck, _, _ in sections:
        o += [f"## {tag}", ""]
        if deck.get("headline"):
            o += [f"**{_plain(deck['headline'])}**", ""]
        if deck.get("summary"):
            o += ["> [!brief-key] 요약"] + [f"> {i}. {_t(x)}" for i, x in enumerate(deck["summary"], 1)] + [""]
        for s in deck.get("slides", []):
            o += slide(s, n, assets)
            n += 1
    o += ["## 수집·분석 범위", ""] + [f"- <span class=\"brief-note\">{html.escape(x)}</span>" for x in notes] + [""]
    return "\n".join(o)
