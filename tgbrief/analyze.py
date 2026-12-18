"""채널 글 전수 요약(누락 방지) → 투자 브리프 덱, 리포트 갤러리 미장 리포트 선별·분석."""

import os
from collections import OrderedDict

from .llm import ANALYSIS_MODEL, SCREEN_MODEL, ask_json, image_block

# 전수 요약·원문 대조는 정확도가 중요해 소형 모델 대신 중형 모델을 기본으로 쓴다(환경변수로 변경 가능)
DIGEST_MODEL = os.environ.get("TG_DIGEST_MODEL") or "claude-sonnet-5-5"
AUDIT_MODEL = os.environ.get("TG_AUDIT_MODEL") or DIGEST_MODEL


def _obj(props, req=None):
    return {"type": "object", "properties": props,
            "required": req or list(props), "additionalProperties": False}


S = {"type": "string"}
SL = {"type": "array", "items": S}
IL = {"type": "array", "items": {"type": "integer"}}

CHART = _obj({
    "kind": {"type": "string", "enum": ["change", "level", "stack"]},
    "title": S, "unit": S,
    "items": {"type": "array", "items": _obj({"label": S, "value": {"type": "number"}})},
})
SLIDE = _obj({
    "tag": S, "title": S, "key": S,
    "kpis": {"type": "array", "items": _obj({"v": S, "l": S, "tone": {"type": "string", "enum": ["up", "down", "neutral"]}})},
    "charts": {"type": "array", "items": CHART},
    "boxes": {"type": "array", "items": _obj({"title": S, "bullets": SL})},
    "table_headers": SL,
    "table_rows": {"type": "array", "items": SL},
    "deep": {"type": "array", "items": _obj({"lead": S, "text": S})},
    "calc": SL,
    "so_what": S,
    "sources": S,
    "refs": IL,
})
DECK = _obj({"headline": S, "summary": SL, "slides": {"type": "array", "items": SLIDE}})

STYLE_RULES = """작성 규칙:
- 한국어. 독자는 미국·한국 주식에 투자하는 개인투자자. '뉴스 제목 나열'이 아니라 투자 아이디어 중심으로 깊이 있게.
- 각 슬라이드: tag(영문 대문자 섹션명), title(주장형 제목), key(핵심 한 문장), kpis(핵심 수치 2~5개, 상승=up 하락=down),
  charts(비교할 수치가 3개 이상이면 적극 사용. kind='change': 등락률·변화폭처럼 상승/하락 의미가 있는 값(항목 4~12개, 큰 순 정렬),
  kind='level': 응답률·점유율·확률·금액처럼 크기만 비교하는 값(상승/하락 의미 없음), kind='stack': 합이 100인 구성비(2~5개).
  unit에 '%','bp','달러' 등 단위. 값은 원문 숫자만),
  boxes(2~4개, 짧은 글머리표 3~6개), 필요하면 table_headers/table_rows(없으면 빈 배열),
  deep(상세 해설 문단 3~5개: lead=굵은 소제목, text=인과관계와 의미를 4~7문장으로 풀어쓴 해설),
  calc(원문 수치로 직접 계산해 해석한 항목, 없으면 빈 배열), so_what(투자자가 판단할 것 1~2문장),
  sources(근거 채널/증권사 이름만), refs(이 슬라이드 본문에 내용이 실제로 반영된 글 번호만 — 주제만 비슷하고 내용이 안 들어간 글은 넣지 말 것.
  refs에 없는 글은 '그 밖에 알아둘 소식'에 자동으로 한 줄씩 실리므로 억지로 넣지 말 것. 본문에는 번호를 쓰지 말 것).
- 본문 어디에도 (#12) 같은 글 번호를 쓰지 말 것. 근거 번호는 refs에만.
- 강조는 **굵게** 표기만 사용. 수치는 원문 그대로, 계산 근거는 calc에. 원문에 없는 사실을 지어내지 말 것.
- 왜곡 금지: 원문이 '추정·전망·루머·~설·관계자 발언'이면 그 성격을 그대로 밝힐 것(사실로 단정하지 말 것). 주체(누가)·방향(상승/하락)·시점·단위를 바꾸지 말 것.
  채널끼리 주장이 엇갈리면 한쪽만 고르지 말고 양쪽을 모두 적을 것.
- 일반론 금지: '~가 주목받고 있다', '변동성 확대 가능성' 같은 뭉뚱그린 문장 대신 근거 글의 구체 사실(누가·무엇을·얼마나·언제)을 담을 것.
- 투자 권유 표현 금지(매수하라 X). 상반된 시각이 있으면 함께 제시.
- 투자 아이디어 중심: 수치를 나열하지 말고 반드시 '그래서 어떤 기회·위험인가'로 연결한다. 숫자는 근거로만 쓰고,
  어떤 업종·종목(또는 ETF)이 수혜/피해를 볼 수 있는지, 그 논리가 맞다면 무엇이 확인돼야 하는지, 틀릴 수 있는 이유(리스크)를 함께 쓴다.
  boxes 중 하나는 제목을 '💡 투자 아이디어'로 하고 아이디어 2~4개를 '아이디어 → 근거 → 관련 업종·종목 → 확인할 점/리스크' 형식의 한 줄씩으로 쓴다.
- 전문용어 설명·풀이(괄호 안 용어 해설, 각주, 용어 정리 슬라이드)를 따로 붙이지 말 것.
- 중복 금지: 같은 사건·종목·테마는 덱 전체에서 한 슬라이드에서만 다룬다(여러 슬라이드로 쪼개거나 다른 슬라이드에서 되풀이하지 말 것).
  슬라이드 수를 늘리기보다 중요한 내용의 해설(deep·calc)을 길고 깊게 쓴다. 덜 중요한 내용은 짧게."""

CATEGORIES = ["매크로·금리", "정치·정책", "지정학·전쟁", "시장·수급", "실적·가이던스", "AI·반도체", "에너지·원자재",
              "기업 뉴스", "크립토", "한국 시장", "부동산", "투자 의견·전략", "기타"]

DIGEST_SCHEMA = _obj({"items": {"type": "array", "items": _obj({
    "no": {"type": "integer"},
    "category": {"type": "string", "enum": CATEGORIES},
    "importance": {"type": "integer", "enum": [1, 2, 3]},
    "line": S})}})


# ───────────────────────── 1) 전수 요약 (누락 방지) ─────────────────────────

def digest_posts(posts, chunk=40):
    """모든 글(과 본문이 이미지인 글의 이미지)을 빠짐없이 읽고 글마다 한 줄 요약·분류·중요도를 만든다."""
    out = {}
    for k in range(0, len(posts), chunk):
        part = posts[k:k + chunk]
        content = []
        for p in part:
            content.append({"type": "text", "text": f"## #{p['no']} [{p['title']}] {p['time']}\n{p['text'] or '(텍스트 없음 — 이미지 글)'}"})
            if p["photo"]:
                content += [{"type": "text", "text": f"[#{p['no']} 첨부 이미지]"}, image_block(p["photo"])]
        content.append({"type": "text", "text": (
            "위 글 각각에 대해 빠짐없이 하나씩 답하라(no=글 번호, 순서·번호를 바꾸지 말 것). "
            "line=투자자 관점의 요약. 누가·무엇을·수치·시점을 원문 그대로 담을 것(60~150자). "
            "이미지 글이면 이미지에 적힌 핵심 수치·종목·표 내용을 그대로 옮겨 적을 것(150~280자). 읽기 어려운 글자는 추측하지 말고 '(판독 불확실)'로 표시. "
            "원문이 추정·전망·루머면 line에도 '추정'·'루머' 등으로 표시. "
            "importance: 3=시장·종목에 의미 있는 사실/분석, 2=알아둘 만한 소식, "
            "1=내용 없는 잡담·인사·광고·채널 공지·설명 없는 링크만, 또는 같은 묶음 안 완전 동일 글의 재게시. 애매하면 2.")})
        try:
            res = ask_json(DIGEST_MODEL, "투자 텔레그램 글을 한 줄로 요약·분류하는 보조자.", content, DIGEST_SCHEMA, max_tokens=16000)
        except Exception as e:  # 이 묶음만 원문 앞부분으로 대체하고 나머지는 계속
            print(f"[digest] 묶음 {k // chunk + 1} 요약 실패({e.__class__.__name__}) → 원문 앞부분으로 대체", flush=True)
            continue
        for it in res["items"]:
            out[it["no"]] = it
    for p in posts:  # 혹시 응답에서 빠진 글은 원문 앞부분으로 채운다
        out.setdefault(p["no"], {"no": p["no"], "category": "기타", "importance": 2,
                                 "line": (p["text"] or "(이미지 글)")[:120].replace("\n", " ")})
    return out


# ───────────────────────── 2) 채널 브리프 ─────────────────────────

def channel_brief(posts, digests, with_macro=False, covered=""):
    corpus = []
    for p in posts:
        d = digests.get(p["no"]) or {"importance": 2, "line": (p["text"] or "(이미지 글)")[:120], "category": "기타"}
        body = p["text"] or "(텍스트 없음)"
        if p["photo"]:
            body += f"\n[이미지 내용 요약] {d['line']}"
        corpus.append(f"## #{p['no']} [{p['title']}] {p['time']} (중요도 {d['importance']})\n{body}")
    prompt = ("\n".join(corpus) + "\n\n"
              "위는 투자 텔레그램 채널들의 수집 구간 글 전부(#번호)다. 이를 '투자 아이디어 브리프' 덱으로 만들어라. "
              "채널별 나열 금지, 중복 내용은 하나의 아이디어로 합칠 것. 중요도 3인 글의 핵심 사실(수치·종목·사건·주장)은 빠짐없이 본문에 반영할 것"
              "(합칠 때도 각 글의 구체 수치·고유한 주장은 살릴 것).\n"
              + (("구성: ① 핵심 이벤트 해부(1장) ② 투자 아이디어 4~7개(아이디어당 1장. 같은 종목·테마·사건은 반드시 하나로 합칠 것. "
                  "중요한 아이디어일수록 deep 5~7문단·calc로 깊게) ③ 실적 상세 표(실적 글이 있을 때만 1장) ④ 한국 투자자 관점(1장). "
                  "Executive Summary·채널 운영자 비교·체크리스트·시장 수치·경제 일정 슬라이드는 만들지 말 것(리포트의 다른 섹션에 있음). "
                  "summary(3분 요약)는 3개 이내.\n"
                  + (f"[이미 다룬 주제 — 별도 슬라이드로 다시 만들지 말고, 새로 나온 관점·수치가 있을 때만 "
                     f"관련 아이디어 안에서 1~2문장으로 덧붙일 것. '직전 브리프에서 다룬 주제'는 그 이후 새 전개가 있을 때만 짧게 '직전 브리프 이후 변화'로 쓰고 없으면 생략. "
                     f"본문에 쓰지 않은 글은 refs에 넣지 말 것(별도 목록에 한 줄씩 자동으로 실림)]\n{covered}" if covered else "")) if with_macro else
                 ("구성: ① Executive Summary(아이디어 목록 표: 아이디어|한 줄 결론|방향) ② 시장 스냅샷(지수·업종·종목 등락은 change 차트로) "
                  "③ 핵심 이벤트 해부 ④ 투자 아이디어 6~10개(각각 별도 슬라이드, deep 해설 필수) ⑤ 실적 상세 표 "
                  "⑥ 한국 투자자 관점 ⑦ 채널 운영자 시각 비교 ⑧ 캘린더·점검 체크리스트."))
              + "\n\n" + STYLE_RULES)
    return ask_json(ANALYSIS_MODEL, "텔레그램 투자 채널을 읽고 투자 아이디어 브리프를 만드는 시니어 애널리스트.",
                    [{"type": "text", "text": prompt}], DECK, max_tokens=64000)


AUDIT_SCHEMA = _obj({
    "posts": {"type": "array", "items": _obj({
        "no": {"type": "integer"},
        "status": {"type": "string", "enum": ["full", "partial", "missing"]},
        "missing_point": S})},
    "errors": {"type": "array", "items": _obj({
        "slide": {"type": "integer"}, "claim": S, "source_no": {"type": "integer"}, "source_says": S})},
})


def _digest(p, digests):
    return digests.get(p["no"]) or {"no": p["no"], "category": "기타", "importance": 2,
                                    "line": (p["text"] or "(이미지 글)")[:120].replace("\n", " ")}


def _slide_text(s):
    parts = [s.get("title", ""), s.get("key", "")]
    parts += [f"{k['l']}: {k['v']}" for k in s.get("kpis") or []]
    parts += [f"[차트] {c.get('title', '')}: " + ", ".join(f"{i['label']} {i['value']}{c.get('unit', '')}" for i in c.get("items", []))
              for c in s.get("charts") or []]
    for b in s.get("boxes") or []:
        parts += [b["title"]] + [f"- {x}" for x in b["bullets"]]
    if s.get("table_rows"):
        parts += [" | ".join(s.get("table_headers") or [])] + [" | ".join(map(str, r)) for r in s["table_rows"]]
    parts += [f"{d['lead']} {d['text']}" for d in s.get("deep") or []]
    parts += s.get("calc") or []
    parts.append(s.get("so_what", ""))
    return "\n".join(x for x in parts if x)


def audit_deck(posts, digests, deck, chunk=70):
    """원문 대조: 브리프 본문과 원문 글을 맞대어 (1) 글마다 반영 여부, (2) 본문 중 원문과 다른 서술을 찾는다.
    반환: ({글 번호: {"status", "missing_point"}}, [오류 목록]). 중요도 1(잡담·공지)은 대조하지 않는다."""
    body = "\n\n".join(f"=== 슬라이드 {i}\n{_slide_text(s)}" for i, s in enumerate(deck["slides"], 1))
    targets = [p for p in posts if _digest(p, digests)["importance"] >= 2]
    status, errors = {}, []
    for k in range(0, len(targets), chunk):
        part = targets[k:k + chunk]
        src = "\n\n".join(
            f"## #{p['no']} [{p['title']}] {p['time']}\n{p['text'] or '(텍스트 없음)'}"
            + (f"\n[이미지 내용 요약] {_digest(p, digests)['line']}" if p["photo"] else "") for p in part)
        prompt = ("[브리프 본문]\n" + body + "\n\n[원문 글]\n" + src + "\n\n"
                  "너는 브리프 검수자다. 원문 글 각각(#번호)에 대해 빠짐없이 판정하라.\n"
                  "- status: full=그 글의 핵심 사실(수치·종목·사건·주장)이 브리프 본문 어딘가에 반영됨(다른 글을 통해 같은 내용이 반영됐어도 full), "
                  "partial=주제는 다뤘지만 그 글만의 중요한 수치·주장이 빠짐, missing=반영되지 않음.\n"
                  "- missing_point: partial이면 빠진 수치·주장을, missing이면 그 글의 핵심을 원문 표현 그대로 한 줄(40~150자). full이면 빈 문자열.\n"
                  "- errors: 브리프 본문 중 원문과 수치·방향(상승/하락)·주체·시점·단위가 다르거나, 원문의 추정·전망·루머를 사실로 단정한 서술만. "
                  "해석·의견·전망의 차이는 오류가 아니다. 여기 있는 원문 글로 확인되는 것만 적을 것. "
                  "slide=슬라이드 번호, claim=본문 표현 그대로, source_no=근거 글 번호, source_says=원문 표현 그대로. 없으면 빈 배열.")
        res = ask_json(AUDIT_MODEL, "투자 브리프를 원문과 대조해 누락·왜곡을 찾는 검수자. 추측하지 않고 원문에 적힌 것만 근거로 판정한다.",
                       [{"type": "text", "text": prompt}], AUDIT_SCHEMA, max_tokens=16000)
        nos = {p["no"] for p in part}
        for it in res["posts"]:
            if it["no"] in nos:
                status[it["no"]] = it
        errors += [e for e in res["errors"] if 1 <= e["slide"] <= len(deck["slides"]) and e["claim"].strip()]
    return status, errors


def apply_corrections(deck, errors, posts):
    """원문과 다르게 쓴 서술을 해당 슬라이드에 '원문 대조 정정' 상자로 붙인다(본문을 몰래 고치지 않고 드러낸다)."""
    by_no = {p["no"]: p for p in posts}
    for e in errors:
        s = deck["slides"][e["slide"] - 1]
        p = by_no.get(e["source_no"])
        where = f" ({p['title']} {p['time']})" if p else ""
        box = next((b for b in s.setdefault("boxes", []) if b["title"].startswith("⚠ 원문 대조")), None)
        if not box:
            box = {"title": "⚠ 원문 대조 정정", "bullets": []}
            s["boxes"].append(box)
        box["bullets"].append(f"본문 '{e['claim']}' → 원문{where}: '{e['source_says']}'")
    return len(errors)


def _src_link(p):
    label = f"{p['title']} {p['time']}".replace("[", "(").replace("]", ")").replace("|", "/")
    return f"[{label}]({p['url']})" if p.get("url") else label


def attach_links(deck, posts):
    """슬라이드마다 근거 글 원문 링크를 붙인다(텔레그램에서 바로 원문 확인)."""
    by_no = {p["no"]: p for p in posts}
    for s in deck["slides"]:
        s["links"] = [_src_link(by_no[n]) for n in dict.fromkeys(s.get("refs") or []) if n in by_no]


def coverage_slides(posts, digests, decks, audit=None):
    """누락 방지 안전망.
    ① '그 밖에 알아둘 소식': 본문에 반영되지 않았거나(근거 번호에 없음 / 원문 대조 결과 missing) 일부만 반영된(partial) 중요도 2 이상 글.
    ② '잡담·공지로 분류된 글': 중요도 1 글도 버리지 않고 접힌 목록으로 남겨 분류가 틀렸는지 직접 확인할 수 있게 한다.
    반환: (슬라이드 목록, 통계 dict)"""
    used = set()
    for d in decks:
        for s in d["slides"]:
            used.update(s.get("refs") or [])
    rest, low, st = [], [], {"missing": 0, "partial": 0, "low": 0, "audited": bool(audit)}
    for p in posts:
        d = _digest(p, digests)
        if d["importance"] == 1:
            low.append([p["title"], d["line"], _src_link(p)])
            continue
        a = (audit or {}).get(p["no"])
        if a and a["status"] == "partial":
            rest.append((d, "일부만 반영 — 빠진 내용: " + (a["missing_point"] or d["line"]), p)); st["partial"] += 1
        elif (a and a["status"] == "missing") or (not a and p["no"] not in used):
            rest.append((d, (a or {}).get("missing_point") or d["line"], p)); st["missing"] += 1
    st["low"] = len(low)
    out = []
    if rest:
        rest.sort(key=lambda x: (CATEGORIES.index(x[0]["category"]), -x[0]["importance"]))
        out.append({
            "tag": "MORE NEWS", "title": "그 밖에 알아둘 소식",
            "key": f"본문에 들어가지 않았거나 일부만 들어간 글 {len(rest)}건을 분야별로 한 줄씩 정리했습니다"
                   + (" (원문 대조 검수 결과 기준)." if audit else "."),
            "kpis": [], "charts": [], "boxes": [], "table_headers": ["분야", "내용", "원문"],
            "table_rows": [[("★ " if d["importance"] == 3 else "") + d["category"], line, _src_link(p)] for d, line, p in rest],
            "deep": [], "calc": [], "so_what": "", "refs": [],
            "sources": "구독 채널 전체" + (f" (잡담·공지로 분류된 {len(low)}건은 아래 접힌 목록)" if low else ""),
        })
    if low:
        out.append({
            "tag": "SKIPPED", "title": "잡담·공지로 분류된 글",
            "key": "AI가 잡담·공지·광고·중복으로 분류해 본문에서 뺀 글입니다. 분류가 틀린 글이 없는지 펼쳐서 확인할 수 있습니다.",
            "kpis": [], "charts": [], "boxes": [], "table_headers": ["채널", "내용", "원문"],
            "table_rows": low, "fold_table": True, "fold_label": f"목록 펼치기 ({len(low)}건)",
            "deep": [], "calc": [], "so_what": "", "refs": [], "sources": "",
        })
    return out, st


# ───────────────────────── 3) 리포트 갤러리 ─────────────────────────

def _group_reports(posts):
    groups = OrderedDict()
    for p in posts:
        g = groups.setdefault(p["group"], {"time": p["time"], "url": p["url"], "text": "", "images": []})
        if p["text"]:
            g["text"] += p["text"] + "\n"
        if p["photo"]:
            g["images"].append(p["photo"])
    return [g for g in groups.values() if g["images"]]


SCREEN_SCHEMA = _obj({"items": {"type": "array", "items": _obj({
    "id": S, "us_related": {"type": "boolean"}, "broker": S, "title": S, "tickers": SL, "topic": S})}})


def screen_reports(groups, batch=10):
    keep = []
    for k in range(0, len(groups), batch):
        chunk = groups[k:k + batch]
        content = []
        for i, g in enumerate(chunk):
            content.append({"type": "text", "text": f"[R{i}] 캡션: {g['text'][:300] or '(없음)'}"})
            content += [image_block(img) for img in g["images"][:1]]  # 표지 1장만(구독 사용량 절약)
        content.append({"type": "text", "text": "각 R번호에 대해 판정하라. us_related=true 조건: 미국 상장 종목·미국 산업·미국 매크로(연준, 미국 경기, 미국 정책)가 리포트의 주된 대상. 한국 종목 리포트라도 미국 빅테크·미국 수요가 핵심 논지면 true. id는 'R0' 형식."})
        out = ask_json(SCREEN_MODEL, "증권사 리서치 리포트 그림을 분류하는 보조자.", content, SCREEN_SCHEMA, max_tokens=4000)
        for it in out["items"]:
            try:
                g = chunk[int(it["id"].lstrip("R"))]
            except (ValueError, IndexError):
                continue
            if it["us_related"]:
                g.update(broker=it["broker"], title=it["title"], tickers=it["tickers"], topic=it["topic"])
                keep.append(g)
    return keep


REPORT_SCHEMA = _obj({"reports": {"type": "array", "items": _obj({
    "rid": S, "broker": S, "title": S, "tickers": SL, "theme": S, "stance": S,
    "thesis": S, "evidence": SL, "chart_reading": S, "risks": S, "so_what": S})}})


def analyze_reports(groups, batch=4):
    results = []
    for k in range(0, len(groups), batch):
        chunk = groups[k:k + batch]
        content = []
        for i, g in enumerate(chunk):
            content.append({"type": "text", "text": f"=== 리포트 R{i} ({g['time']}) 캡션: {g['text'][:500] or '(없음)'}"})
            content += [image_block(img) for img in g["images"][:10]]  # 앨범 최대 10장 전부
        content.append({"type": "text", "text": (
            "각 리포트 그림을 꼼꼼히 읽고 분석하라. rid='R0' 형식. stance=투자의견·목표가(없으면 '명시 없음'). "
            "thesis=핵심 주장 5~8문장(왜 그런 결론인지 논리 전개 포함). evidence=그림·표에서 읽은 구체 수치 근거 4~8개. "
            "chart_reading=핵심 차트가 보여주는 추세·의미 3~5문장. risks=리포트가 말한/함축한 리스크. "
            "so_what=미국 주식 투자자에게 주는 시사점 2~3문장. theme=테마 분류(예: AI 반도체, 빅테크, 금리·매크로, 에너지 등). "
            "그림에 없는 내용은 지어내지 말 것.")})
        out = ask_json(ANALYSIS_MODEL, "미국 주식 전문 리서치 애널리스트. 증권사 리포트 그림을 읽고 투자자 관점으로 해설한다.",
                       content, REPORT_SCHEMA, max_tokens=32000)
        for r in out["reports"]:
            try:
                g = chunk[int(r["rid"].lstrip("R"))]
                r["url"], r["time"] = g["url"], g["time"]
            except (ValueError, IndexError):
                r["url"], r["time"] = "", ""
            results.append(r)
    return results


def synthesize_reports(analyses):
    lines = []
    for i, r in enumerate(analyses, 1):
        lines.append(f"#{i} [{r['broker']}] {r['title']} | 종목 {', '.join(r['tickers'])} | 테마 {r['theme']} | 의견 {r['stance']}\n"
                     f"주장: {r['thesis']}\n근거: {' / '.join(r['evidence'])}\n차트: {r['chart_reading']}\n"
                     f"리스크: {r['risks']}\n시사점: {r['so_what']}")
    prompt = ("아래는 리포트 갤러리에 올라온 '미국 증시 관련' 증권사 리포트 분석이다(#=리포트 번호). 투자자용 슬라이드 덱으로 재구성하라.\n"
              "- 첫 슬라이드: 리포트 전체를 관통하는 결론(공통점·엇갈리는 지점)과 테마별 리포트 수(stack 또는 level 차트).\n"
              "- 이후: 테마(또는 핵심 종목)별 슬라이드. 같은 종목·테마는 여러 증권사 시각을 비교해 하나로 합칠 것. 목표가·전망치 비교는 level 차트 활용.\n"
              "- 마지막: 리포트 목록 표(증권사|제목|종목|의견) 슬라이드. 모든 리포트가 최소 한 슬라이드의 refs에 들어가야 한다.\n\n"
              + STYLE_RULES + "\n\n" + "\n\n".join(lines))
    return ask_json(ANALYSIS_MODEL, "미국 주식 리서치 헤드. 여러 증권사 리포트를 종합해 투자 아이디어 덱을 만든다.",
                    [{"type": "text", "text": prompt}], DECK, max_tokens=64000)
