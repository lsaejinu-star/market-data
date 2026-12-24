"""모니터링 결과 → 메일용 HTML(아웃룩·네이버에서 깨지지 않게 표와 인라인 스타일만 사용)과 계층별 추이 그림."""

import io
from datetime import date
from html import escape
from statistics import median

from .value import KIND

UP, DOWN, INK, SUB, LINE, BAND = "#c0392b", "#1f5fbf", "#1f2933", "#7b8794", "#d9dee4", "#eef2f6"
FONT = "font-family:Malgun Gothic,Apple SD Gothic Neo,sans-serif"  # 속성을 작은따옴표로 감싸므로 여기에는 따옴표를 쓰지 않는다
DASH = "<font color='#aab2bb'>–</font>"
WD = "월화수목금토일"


def day(d):
    return f"{d.month}/{d.day}({WD[d.weekday()]})"


# ---------- 숫자 표기 ----------

def pct(x, digits=1, unit="%"):
    """등락: 상승 빨강, 하락 파랑."""
    if x is None:
        return DASH
    t = f"{x:+.{digits}f}{unit}"
    if float(f"{x:.{digits}f}") == 0:
        return f"{abs(x):.{digits}f}{unit}"
    return f"<font color='{UP if x > 0 else DOWN}'>{t}</font>"


def whole(x):
    """소수점 없는 비율(-0% 방지)."""
    return DASH if x is None else f"{round(x)}%"


def eok(x):
    """달러 → 억 달러."""
    if x is None:
        return DASH
    v = x / 1e8
    return f"{v:,.0f}" if abs(v) >= 100 else f"{v:,.1f}" if abs(v) >= 1 else f"{v:.2f}"


def times(x, bad="적자"):
    if x is None:
        return DASH
    return bad if x <= 0 else "100배 초과" if x > 100 and bad == "적자" else f"{x:,.1f}배"


def years(run, star=False):
    if not run:
        return DASH
    lo, hi = run
    s = "*" if star else ""
    if lo < 1:
        a, b = round(lo * 12), round(hi * 12)
        return f"<font color='{UP}'>약 {a}개월</font>{s}" if a == b or hi >= 1 and round(hi, 1) == round(lo, 1) else f"<font color='{UP}'>{a}개월~{hi:.1f}년</font>{s}"
    if lo >= 10:
        return f"10년 이상{s}"
    top = "10년 이상" if hi >= 10 else f"{hi:.1f}년"
    return f"{lo:.1f}년{s}" if f"{lo:.1f}" == f"{hi:.1f}" else f"{lo:.1f}~{top}{s}"


# ---------- 표 ----------

def table(head, rows, left=1):
    """head: 제목 칸, rows: 셀 문자열 목록. 앞 left개 열은 왼쪽, 나머지는 오른쪽 정렬."""
    h = "".join(f"<td align='{'left' if i < left else 'right'}'><b>{c}</b></td>" for i, c in enumerate(head))
    body = []
    for n, r in enumerate(rows):
        bg = " bgcolor='#f8fafc'" if n % 2 else ""
        body.append(f"<tr{bg}>" + "".join(f"<td align='{'left' if i < left else 'right'}'>{c}</td>" for i, c in enumerate(r)) + "</tr>")
    return (f"<table width='100%' cellpadding='5' cellspacing='0' style='border-collapse:collapse;border-top:2px solid {INK};border-bottom:1px solid {LINE};"
            f"font-size:12px;color:{INK};white-space:nowrap;{FONT}'><tr bgcolor='{BAND}'>{h}</tr>{''.join(body)}</table>")


def name(r, tag=True):
    t = f" <font color='{SUB}'>{escape(r['name'])}{' · ' + escape(r['tag']) if tag and r['tag'] else ''}</font>"
    return f"<b>{escape(r['ticker'])}</b>{t}"


def h2(text):
    return (f"<table width='100%' cellpadding='8' cellspacing='0' style='margin-top:28px'><tr><td bgcolor='#243447' style='color:#ffffff;"
            f"font-size:16px;font-weight:bold;{FONT}'>{text}</td></tr></table>")


def h3(text):
    return f"<p style='margin:16px 0 6px;font-size:14px;font-weight:bold;color:{INK}'>{text}</p>"


def p(text, color=INK, size=13):
    return f"<p style='margin:6px 0;font-size:{size}px;line-height:1.7;color:{color};word-break:keep-all'>{text}</p>"


def bullets(items):
    return "".join(p(f"• {x}") for x in items)


# ---------- 계층별 해설(계산값만 문장으로) ----------

def _mid(rows, key):
    v = [r["t"][key] for r in rows if r["t"] and r["t"][key] is not None]
    return median(v) if v else None


def price_note(rows, bench):
    ok = [r for r in rows if r["t"] and r["t"]["m1"] is not None]
    if not ok:
        return []
    ok.sort(key=lambda r: r["t"]["m1"])
    m1, m3 = _mid(rows, "m1"), _mid(rows, "m3")
    s = f"<b>주가</b> 1개월 중앙값 {pct(m1)}"
    if m3 is not None and bench["m3"] is not None:
        s += f", 3개월 {pct(m3)} (XBI보다 {pct(m3 - bench['m3'], 1, '%p')})"
    s += f". 1개월 기준 가장 강한 종목은 {ok[-1]['ticker']}({pct(ok[-1]['t']['m1'])}), 가장 약한 종목은 {ok[0]['ticker']}({pct(ok[0]['t']['m1'])})."
    return [s]


def value_note(rows):
    out = []
    if rows and rows[0]["m"]["kind"] == "bio":
        short = sorted((r for r in rows if r["m"]["runway"] and r["m"]["runway"][0] < 2), key=lambda r: r["m"]["runway"][0])
        if short:
            out.append("<b>현금</b> 지금 지출 속도로 2년을 못 버티는 곳: " + ", ".join(f"{r['ticker']} {years(r['m']['runway'], r['m']['annualized'])}" for r in short) + ".")
        rich = [r["ticker"] for r in rows if r["m"]["cash"] and r["m"]["mcap"] and r["m"]["cash"] >= r["m"]["mcap"]]
        if rich:
            out.append(f"<b>시가총액이 보유 현금보다 작은 곳</b>: {', '.join(rich)}.")
        return out
    prof = sorted((r for r in rows if r["m"]["kind"] == "profit" and r["m"]["fpe"]), key=lambda r: r["m"]["fpe"])
    if len(prof) >= 2:
        out.append(f"<b>이익 기업</b> 예상 PER 중앙값 {median(r['m']['fpe'] for r in prof):.1f}배. 가장 낮은 곳은 {prof[0]['ticker']}({prof[0]['m']['fpe']:.1f}배), "
                   f"가장 높은 곳은 {prof[-1]['ticker']}({prof[-1]['m']['fpe']:.1f}배).")
    grow = [r for r in rows if r["m"]["kind"] == "growth" and r["m"]["ev_sales"] is not None]
    if grow:
        grow.sort(key=lambda r: -(r["m"]["growth"] or -999))
        out.append("<b>성장 기업</b> 매출 성장과 EV/매출: " + ", ".join(f"{r['ticker']} {pct(r['m']['growth'], 0)}·{r['m']['ev_sales']:.1f}배" for r in grow) + ".")
    run = [r for r in rows if r["m"]["kind"] == "growth" and r["m"]["runway"]]
    if run:
        run.sort(key=lambda r: r["m"]["runway"][0])
        out.append("<b>현금으로 버틸 기간</b>(영업에서 현금이 나가는 곳): " + ", ".join(f"{r['ticker']} {years(r['m']['runway'], r['m']['annualized'])}" for r in run) + ".")
    return out


def price_table(rows, bench):
    body = []
    for r in rows:
        t = r["t"]
        if not t:
            body.append([name(r)] + [DASH] * 8)
            continue
        rel = t["m3"] - bench["m3"] if t["m3"] is not None and bench["m3"] is not None else None
        body.append([name(r), f"{t['price']:,.2f}", pct(t["d1"]), pct(t["w1"]), pct(t["m1"]), pct(t["m3"]), pct(t["ytd"]), f"{t['off_high']:.0f}%" if t["off_high"] < -0.5 else "최고가", pct(t["vs200"], 0), pct(rel, 0, "%p")])
    return table(["종목", "종가($)", "1일", "1주", "1개월", "3개월", "연초 대비", "1년 고점 대비", "200일선 대비", "XBI 대비(3개월)"], [b + [DASH] * (10 - len(b)) for b in body])


KEY = {"profit": {"fpe", "ev_ebitda", "fcf"}, "growth": {"ev_sales", "growth", "margin"}}


def value_table(rows):
    if rows[0]["m"]["kind"] == "bio":
        body = []
        for r in rows:
            m = r["m"]
            ratio = f"{m['cash'] / m['mcap'] * 100:.0f}%" if m["cash"] is not None and m["mcap"] else DASH
            run = "영업현금 유입" if m["self_funded"] else years(m["runway"], m["annualized"])
            body.append([name(r), eok(m["mcap"]), f"<b>{eok(m['cash'])}</b>", ratio, f"{eok(m['op_cash'])}{'*' if m['annualized'] else ''}", eok(m["op_cash_q"]), f"<b>{run}</b>",
                         times(m["ev_sales"], "현금>시총"), pct(m["growth"], 0)])
        return table(["종목", "시가총액", "현금", "현금/시총", "영업현금(1년)", "영업현금(최근 분기)", "버틸 기간", "EV/매출", "매출 성장"], body)
    body = []
    for r in rows:
        m, key = r["m"], KEY[r["m"]["kind"]]
        cells = {"fpe": times(m["fpe"]), "ev_ebitda": times(m["ev_ebitda"]) if m["ev_ebitda"] is not None else ("적자" if m["ebitda"] is not None and m["ebitda"] <= 0 else DASH),
                 "fcf": f"{m['fcf_yield']:.1f}%" if m["fcf_yield"] is not None else DASH, "ev_sales": times(m["ev_sales"], "현금>시총"),
                 "growth": pct(m["growth"]), "margin": whole(m["op_margin"])}
        body.append([name(r), KIND[m["kind"]], eok(m["mcap"])] + [f"<b>{v}</b>" if k in key else f"<font color='{SUB}'>{v}</font>" for k, v in cells.items()])
    return table(["종목", "유형", "시가총액", "예상 PER", "EV/EBITDA", "현금흐름 수익률", "EV/매출", "매출 성장", "영업이익률"], body, left=2)


def earnings_table(rows, session):
    body = []
    for r in rows:
        m, q = r["m"], r["m"]["q"]
        old = m["end"] and (session - date.fromisoformat(m["end"])).days > 100

        def chg(a, b):
            return DASH if a is None else whole(a) + (f" ({pct(a - b, 0, '%p')})" if b is not None else "")
        body.append([name(r, False), (m["end"] or "–") + (" (직전 분기)" if old else ""), eok(q["revenue"]), pct(q["growth"]), chg(q["gross"], q["gross_1y"]), chg(q["op"], q["op_1y"]), eok(q["net"]), eok(q["op_cash"])])
    return table(["종목", "분기 말", "매출", "전년 대비", "매출총이익률", "영업이익률", "순이익", "영업현금"], body, left=2)


# ---------- 계층별 추이 그림 ----------

def chart(series, bench):
    """계층별 작은 그림 6개: 진한 선=계층 평균, 회색 선=XBI (시작=0%). 글자는 영문·숫자만 써서 글꼴 문제를 피한다."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    n = len(series)
    cols = 3
    fig, axes = plt.subplots((n + cols - 1) // cols, cols, figsize=(9.2, 2.15 * ((n + cols - 1) // cols)), sharex=True, sharey=True, dpi=160, squeeze=False)
    for ax, (key, s) in zip(axes.flat, series.items()):
        ax.axhline(0, color="#c3cad2", lw=0.8)
        ax.plot(bench.index, bench - 100, color="#a9b2bc", lw=1.4)
        ax.plot(s.index, s - 100, color="#243447", lw=2)
        ax.set_title(key, loc="left", fontsize=11, fontweight="bold", color=INK)
        ax.set_title(f"{s.iloc[-1] - 100:+.0f}%  vs XBI {bench.iloc[-1] - 100:+.0f}%", loc="right", fontsize=9, color="#52606d")
        ax.grid(axis="y", color="#e8ecf0", lw=0.7)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color("#c3cad2")
        ax.tick_params(colors="#7b8794", labelsize=8, length=0)
        ax.yaxis.set_major_formatter(lambda v, _: f"{v:+.0f}%" if v else "0%")
        ax.xaxis.set_major_locator(matplotlib.dates.MonthLocator())
        ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%b"))
    for ax in list(axes.flat)[n:]:
        ax.set_visible(False)
    fig.tight_layout(h_pad=1.4, w_pad=1.6)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor="white")
    plt.close(fig)
    return buf.getvalue()


# ---------- 메일 전체 ----------

def build(session, layers, rows, bench, spy, picked, more, watch, filings, upcoming, notes, image_src):
    """layers: {키: 이름}, rows: 종목별 결과."""
    parts = []
    head = f"{session.month}월 {session.day}일({WD[session.weekday()]}) 미국 마감 기준 · {len(rows)}개 종목"
    parts.append(f"<p style='margin:0;font-size:22px;font-weight:bold;color:{INK}'>AI 신약개발 밸류체인 모니터링</p>" + p(head, SUB))
    parts.append(p(f"바이오 ETF(XBI) {pct(bench['d1'])} · S&amp;P500 ETF(SPY) {pct(spy['d1'])}"))

    parts.append(h2("오늘 볼 종목"))
    if picked:
        body = [[f"<b>{escape(r['ticker'])}</b> <font color='{SUB}'>{escape(r['name'])} · {r['layer']}</font>", pct(r["t"]["d1"]) if r["t"] else DASH,
                 "<br>".join(escape(x) for _, x in r["signals"])] for r in picked]
        t = table(["종목", "1일", "왜 봐야 하나"], body, left=3)
        parts.append(t.replace("white-space:nowrap;", ""))
        if more:
            parts.append(p(f"이 밖에 기준에 걸린 종목: {', '.join(r['ticker'] for r in more)}", SUB))
    else:
        parts.append(p("새로 눈에 띄는 주가 신호나 중요 공시가 없는 날입니다."))
    moved = sorted((r for r in rows if r["t"] and r["t"]["d1"] is not None), key=lambda r: r["t"]["d1"])
    if len(moved) >= 6:
        f = lambda rs: ", ".join(f"{r['ticker']} {pct(r['t']['d1'])}" for r in rs)
        parts.append(bullets([f"많이 오른 종목: {f(moved[:-4:-1])}", f"많이 내린 종목: {f(moved[:3])}"]))
    if watch:
        parts.append(h3("계속 주의할 종목"))
        parts.append(bullets([f"<b>{escape(r['ticker'])}</b> {escape(r['name'])}: " + ", ".join(escape(w) for w in why) for r, why in watch]))

    fresh = [r for r in rows if any(f["earnings"] for f in r["filings"])]
    if fresh:
        parts.append(h3("새로 나온 실적 (단위: 억 달러, 괄호는 1년 전과 차이)"))
        parts.append(earnings_table(fresh, session))
    if filings:
        parts.append(h3(f"새 공시 {len(filings)}건"))
        by = {}
        for tk, f in filings:
            by.setdefault(tk, []).append(f"<a href='{escape(f['url'])}' style='color:{DOWN}'>{escape(f['title'])}</a> <font color='{SUB}'>{escape(f['form'])}</font>")
        parts.append(bullets([f"<b>{escape(tk)}</b> " + ", ".join(v[:4]) + (f" 외 {len(v) - 4}건" if len(v) > 4 else "") for tk, v in by.items()]))
    if upcoming:
        parts.append(h3("2주 안에 실적 발표 예정"))
        parts.append(p(", ".join(f"<b>{escape(tk)}</b> {day(d)}{' 추정' if est else ''}" for d, tk, est in upcoming)))

    parts.append(h2("계층별 흐름"))
    body = []
    for k, nm in layers.items():
        rs = [r for r in rows if r["layer"] == k]
        body.append([f"<b>{k}</b> <font color='{SUB}'>{escape(nm)} · {len(rs)}개</font>"] + [pct(_mid(rs, x)) for x in ("d1", "w1", "m1", "m3", "ytd")])
    body.append([f"<b>XBI</b> <font color='{SUB}'>바이오 ETF</font>"] + [pct(bench[x]) for x in ("d1", "w1", "m1", "m3", "ytd")])
    parts.append(table(["계층(종목 중앙값)", "1일", "1주", "1개월", "3개월", "연초 대비"], body))
    if image_src:
        parts.append(p("최근 6개월 수익률. 진한 선은 계층 안 종목을 같은 비중으로 담았을 때, 회색 선은 XBI입니다.", SUB, 12))
        parts.append(f"<img src='{image_src}' width='880' style='width:100%;max-width:880px;height:auto;display:block' alt='계층별 6개월 수익률과 XBI 비교 그림'>")

    for k, nm in layers.items():
        rs = [r for r in rows if r["layer"] == k]
        parts.append(h2(f"{k} · {escape(nm)}"))
        parts.append(bullets(price_note(rs, bench) + value_note(rs)))
        parts.append(h3("주가 추이"))
        parts.append(price_table(rs, bench))
        bio = rs[0]["m"]["kind"] == "bio"
        parts.append(h3("가치평가 (금액 단위: 억 달러)" + ("" if bio else " — 굵은 숫자가 유형별 핵심 지표")))
        parts.append(value_table(rs))

    parts.append(h2("계산 기준과 자료 상태"))
    parts.append("".join(p(f"• {x}", "#52606d", 12) for x in notes))
    inner = "".join(parts)
    return (f"<!DOCTYPE html><html lang='ko'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width'><meta name='color-scheme' content='light'></head>"
            f"<body style='margin:0;padding:0;background:#ffffff'><table align='center' width='920' cellpadding='20' cellspacing='0' style='max-width:920px;{FONT}'><tr><td>{inner}</td></tr></table></body></html>")
