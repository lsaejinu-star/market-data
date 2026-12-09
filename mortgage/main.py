"""주담대 금리 월간 리포트: ECOS 수집 → 스트레스 금리·한도 계산 → Claude 리포트 → 메일 → 기록 누적.

환경변수
- ECOS_API_KEY, CLAUDE_CODE_OAUTH_TOKEN, GMAIL_USER, GMAIL_APP_PASSWORD, MAIL_TO
- MG_TEST=1     : 시험 실행(메일 제목에 [시험], 기록 파일에 쓰지 않음)
- MG_FORCE=1    : 매달 1일(한국 시간)이 아니어도 실행
- MG_DRY=1      : Claude·메일 없이 수집·계산 결과만 출력
- MG_INPUT=경로 : ECOS 대신 이 JSON 파일을 수집 결과로 사용(로컬 시험용)
"""

import csv
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

from mortgage import calc, ecos

KST = timezone(timedelta(hours=9))
HISTORY = os.path.join("data", "mortgage_history.csv")
END_MONTH = "2028-02"
MODEL = os.environ.get("MG_MODEL") or "claude-opus-5-5"
OFFICIAL_DOMAINS = ["www.bok.or.kr", "ecos.bok.or.kr", "www.fsc.go.kr", "www.fss.or.kr",
                    "www.hf.go.kr", "nhuf.molit.go.kr", "portal.kfb.or.kr", "www.kofiabond.or.kr"]

FIELDS = ["month", "run_date", "base_rate", "ktb3y", "ktb5y", "bank_bond5y", "cofix_new",
          "hh_loan_rate", "hh_loan_month", "mortgage_rate", "mortgage_month",
          "stress_local", "stress_capital", "limit_local_eok",
          "fc_base_rate", "fc_mortgage_base", "fc_mortgage_up", "fc_mortgage_down", "fc_summary"]

SYSTEM = """너는 한국 주택담보대출 금리를 매달 점검해 주는 분석가다. 독자는 2028년 2월 주담대 심사를 앞둔 일반인이다.

원칙
1. 수치는 입력으로 받은 한국은행 ECOS 공식 통계와 계산 결과만 쓴다. 입력에 없거나 status가 ok가 아닌 지표는 추정하지 말고 "미확인"으로 적는다.
2. 웹은 공식 기관 사이트(한국은행·금융위원회·금융감독원·주택금융공사·주택도시기금·은행연합회·금융투자협회)만 WebFetch로 확인할 수 있다. 언론 기사, 민간 분석, Bigdata.com은 쓰지 않는다. 확인한 공식 자료는 기관명과 날짜를 밝힌다.
3. 전망의 근거는 공식 자료(금통위 통화정책방향 의결문·의사록·금통위원 3개월/6개월 전망·경제전망, 금융위 스트레스 DSR 발표)와 입력 수치의 흐름이다. 전망은 추정임을 밝힌다.
4. 지난 기록(history)이 있으면 전월 대비 변화와, 지난달 전망이 이번 달에 어떻게 바뀌었는지 설명한다.
5. 문체: "~입니다" 설명체. 쉬운 말로 쓰고 전문용어는 처음 나올 때 풀어 쓴다. 넘버링은 1. → 1) → ① → 가. 순서.
6. 금융 전문가의 조언이 아니라 참고용 정리임을 마지막에 한 줄로 밝힌다.

리포트 구성(html)
1. 이번 달 요약 (3줄 이내)
2. 실제 데이터 표: 지표 | 값 | 기준일 | 전월 대비 | 출처
3. 스트레스 금리와 대출 한도 (입력의 calc 결과를 그대로 쓰고 계산 과정을 한 줄로 보여 준다)
4. 2028년 2월 전망: 기본·상승·하락 시나리오별 기준금리, 주담대 금리, 지방 스트레스 금리, 예시 한도
5. 다음 달 주목할 일정 (금통위, COFIX 발표 15일경, 한은 가중평균금리 발표 월말, 스트레스 DSR 발표 등)
6. 대출 준비 관점의 시사점

html은 <body> 안에 들어갈 조각만 쓴다(<html>·<head> 없이). 표는 <table>, 강조는 <b>. 인라인 스타일은 최소로 한다."""

SCHEMA = {
    "type": "object",
    "properties": {
        "subject": {"type": "string", "description": "메일 제목(한 줄 요약 포함)"},
        "html": {"type": "string"},
        "forecast": {
            "type": "object",
            "properties": {
                "base_rate_2802": {"type": "number", "description": "기본 시나리오 2028년 2월 기준금리(%)"},
                "mortgage_base": {"type": "number", "description": "기본 시나리오 2028년 2월 주담대 금리(%)"},
                "mortgage_up": {"type": "number"},
                "mortgage_down": {"type": "number"},
                "summary": {"type": "string", "description": "전망 한 줄 요약(다음 달 비교용)"},
            },
            "required": ["base_rate_2802", "mortgage_base", "mortgage_up", "mortgage_down", "summary"],
        },
    },
    "required": ["subject", "html", "forecast"],
}


def log(msg):
    print(f"[mortgage] {msg}", flush=True)


def read_history():
    if not os.path.exists(HISTORY):
        return []
    with open(HISTORY, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def append_history(row):
    os.makedirs(os.path.dirname(HISTORY), exist_ok=True)
    rows = [r for r in read_history() if r.get("month") != row["month"]]  # 같은 달 재실행은 덮어씀
    rows.append(row)
    with open(HISTORY, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def _v(data, k):
    d = data.get(k, {})
    return d.get("value") if d.get("status") == "ok" else None


def compute(data, policy):
    avg = _v(data, "hh_loan_rate")
    loan = _v(data, "mortgage_rate") or avg
    if avg is None:
        return {"status": "가계대출 평균금리 미확인으로 계산 생략"}
    raw, clipped = calc.base_stress(avg, policy, "지방")
    return {
        "status": "ok",
        "avg_rate_used": avg,
        "loan_rate_used": loan,
        "raw_gap": round(raw, 2),
        "formula": f"{policy['peak_rate']}% − {avg}% = {raw:.2f}% → 하한·상한 적용 {clipped}%",
        "stress_local": calc.applied_stress(avg, policy, "지방", "변동형"),
        "stress_capital": calc.applied_stress(avg, policy, "수도권", "변동형"),
        "example": policy["example"],
        "limits": calc.scenario_table(loan, avg, policy),
    }


def ask_claude(payload):
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    allowed = ["Read"] + [f"WebFetch(domain:{d})" for d in OFFICIAL_DOMAINS]
    cmd = ["claude", "-p", "--model", MODEL, "--output-format", "json",
           "--json-schema", json.dumps(SCHEMA, ensure_ascii=False),
           "--system-prompt", SYSTEM,
           "--tools", "Read,WebFetch", "--allowedTools", ",".join(allowed),
           "--disable-slash-commands", "--strict-mcp-config", "--setting-sources", "",
           "--permission-mode", "dontAsk", "--max-turns", "30"]
    prompt = ("오늘(한국 시간) " + datetime.now(KST).strftime("%Y-%m-%d") + " 기준 월간 리포트를 작성하라.\n"
              "입력 JSON:\n" + json.dumps(payload, ensure_ascii=False, indent=1))
    with tempfile.TemporaryDirectory(prefix="mortgage_") as wd:
        proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=wd, env=env, timeout=1800)
    try:
        out = json.loads(proc.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"claude 응답 파싱 실패 (exit {proc.returncode}): {proc.stderr[-300:]}")
    if out.get("is_error") or "structured_output" not in out:
        raise RuntimeError(f"구조화 결과 없음 (subtype={out.get('subtype')})")
    log(f"Claude 사용량: {out.get('usage', {})}")
    return out["structured_output"]


def wrap_html(body, title):
    return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><title>{title}</title>
<style>body{{font-family:-apple-system,'Apple SD Gothic Neo','Malgun Gothic',sans-serif;line-height:1.6;max-width:760px;margin:auto;padding:16px;color:#222}}
table{{border-collapse:collapse;width:100%;margin:8px 0}}th,td{{border:1px solid #ccc;padding:4px 8px;text-align:left;font-size:14px}}th{{background:#f3f3f3}}</style>
</head><body>{body}</body></html>"""


def main():
    now = datetime.now(KST)
    test, force, dry = (os.environ.get(k) == "1" for k in ("MG_TEST", "MG_FORCE", "MG_DRY"))
    month = now.strftime("%Y-%m")
    if not (test or force or dry):
        if now.day != 1:
            log(f"오늘은 {now:%m-%d}(한국 시간)이라 건너뜀(매달 1일만 실행)")
            return 0
        if month > "2028-03":
            log("모니터링 기간(2028년 2월 심사)이 끝나 건너뜀. 워크플로를 꺼 주세요.")
            return 0

    policy = calc.load_policy()
    if os.environ.get("MG_INPUT"):
        with open(os.environ["MG_INPUT"], encoding="utf-8") as f:
            data = json.load(f)
    else:
        data = ecos.collect()
    for k, d in data.items():
        log(f"{k}: {d.get('status')} {d.get('value', '')} {d.get('date', '')}")
    result = compute(data, policy)
    history = read_history()
    payload = {"month": month, "data": data, "calc": result, "policy": policy,
               "history": history[-15:], "end_month": END_MONTH}
    if dry:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
        return 0

    rep = ask_claude(payload)
    subject = ("[시험] " if test else "") + rep["subject"]
    from tgbrief import mailer
    mailer.send(subject, wrap_html(rep["html"], subject), None)
    log(f"메일 발송: {subject}")

    if not test:
        fc = rep["forecast"]
        lim = {r["case"]: r for r in result.get("limits", [])}
        append_history({
            "month": month, "run_date": now.strftime("%Y-%m-%d"),
            **{k: _v(data, k) for k in ("base_rate", "ktb3y", "ktb5y", "bank_bond5y", "cofix_new", "hh_loan_rate", "mortgage_rate")},
            "hh_loan_month": data.get("hh_loan_rate", {}).get("date"),
            "mortgage_month": data.get("mortgage_rate", {}).get("date"),
            "stress_local": result.get("stress_local"), "stress_capital": result.get("stress_capital"),
            "limit_local_eok": lim.get("지방 (현행 50% 적용)", {}).get("max_loan_eok"),
            "fc_base_rate": fc["base_rate_2802"], "fc_mortgage_base": fc["mortgage_base"],
            "fc_mortgage_up": fc["mortgage_up"], "fc_mortgage_down": fc["mortgage_down"],
            "fc_summary": fc["summary"],
        })
        log(f"기록 추가: {HISTORY}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
