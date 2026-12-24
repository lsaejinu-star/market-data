"""작은 시험(합격 기준 3번): 짧은 글 1건 + 숫자가 적힌 이미지 1장으로 ask_json()을 검증한다.

사용:
    TG_LLM_BACKEND=agy python -m tgbrief.smoke_test

- 실제 텔레그램이나 비밀값을 쓰지 않고, 메모리에 숫자 표 이미지를 직접 그려 판독 정확도를 확인한다.
- 모든 수치가 일치하면 종료 코드 0, 하나라도 틀리면 종료 코드 1을 반환한다.
"""

import io
import os
import sys
import time

from PIL import Image, ImageDraw, ImageFont

from . import llm

SCHEMA = {
    "type": "object",
    "properties": {
        "ticker": {"type": "string"},
        "revenue_usd_b": {"type": "number"},
        "yoy_growth_pct": {"type": "number"},
        "op_margin_pct": {"type": "number"},
        "target_price_usd": {"type": "integer"},
        "backlog_usd_b": {"type": "integer"},
        "is_estimate": {"type": "boolean"},
    },
    "required": [
        "ticker",
        "revenue_usd_b",
        "yoy_growth_pct",
        "op_margin_pct",
        "target_price_usd",
        "backlog_usd_b",
        "is_estimate",
    ],
    "additionalProperties": False,
}


def make_test_image() -> bytes:
    """숫자 4개와 종목명이 선명하게 적힌 시험용 표 이미지를 JPEG 바이트로 만든다."""
    img = Image.new("RGB", (720, 340), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    try:
        title_font = ImageFont.load_default(size=26)
        row_font = ImageFont.load_default(size=24)
    except TypeError:
        title_font = ImageFont.load_default()
        row_font = ImageFont.load_default()

    draw.rectangle([(16, 16), (704, 324)], outline=(30, 41, 59), width=3)
    draw.rectangle([(16, 16), (704, 72)], fill=(30, 41, 59))
    draw.text((32, 30), "EARNINGS TABLE (SMOKE TEST)", fill=(255, 255, 255), font=title_font)

    rows = [
        ("TICKER", "NVDA"),
        ("REVENUE (USD Billion)", "39.3"),
        ("YoY GROWTH (%)", "+78.4%"),
        ("OPERATING MARGIN (%)", "62.5%"),
        ("TARGET PRICE (USD)", "185"),
    ]
    y = 90
    for label, val in rows:
        draw.text((36, y), label, fill=(51, 65, 85), font=row_font)
        draw.text((470, y), val, fill=(15, 23, 42), font=row_font)
        draw.line([(32, y + 36), (688, y + 36)], fill=(226, 232, 240), width=1)
        y += 44

    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92)
    return buf.getvalue()


def main() -> int:
    os.environ.setdefault("TG_LLM_BACKEND", "agy")
    bk = llm.backend()
    model = llm.default_model("digest")
    jpeg = make_test_image()

    content = [
        {
            "type": "text",
            "text": (
                "## #1 [반도체 시험 채널] 06:00\n"
                "차세대 데이터센터 수주 잔고는 1,240억 달러(추정)로 파악된다.\n"
                "[#1 첨부 이미지]"
            ),
        },
        llm.image_block(jpeg),
        {
            "type": "text",
            "text": (
                "위 짧은 글과 첨부 표 이미지를 읽고 정확히 추출하라.\n"
                "- ticker: 표의 TICKER 문자열\n"
                "- revenue_usd_b: REVENUE 숫자(십억 달러 단위 소수)\n"
                "- yoy_growth_pct: YoY GROWTH 퍼센트 숫자(부호·% 기호 제외 숫자)\n"
                "- op_margin_pct: OPERATING MARGIN 퍼센트 숫자\n"
                "- target_price_usd: TARGET PRICE 정수(달러)\n"
                "- backlog_usd_b: 본문 글의 수주 잔고(억 달러 단위 정수, 예: 1,240억 달러 → 1240)\n"
                "- is_estimate: 본문 수주 잔고가 추정치이면 true, 확정치이면 false"
            ),
        },
    ]

    print(f"[작은 시험] 엔진={bk} · 요약 모델={model} · 글 1건 + 숫자 이미지 1장({len(jpeg):,} bytes) 판독 시작", flush=True)
    t0 = time.monotonic()
    res = llm.ask_json(
        model,
        "투자 글과 표 이미지 속 수치를 한 글자도 바꾸지 않고 정확히 추출하는 검수 보조자.",
        content,
        SCHEMA,
    )
    elapsed = time.monotonic() - t0

    checks = [
        ("종목(이미지)", res.get("ticker"), "NVDA", res.get("ticker") == "NVDA"),
        ("매출 십억달러(이미지)", res.get("revenue_usd_b"), 39.3, abs(float(res.get("revenue_usd_b", -1)) - 39.3) < 1e-6),
        ("전년비 성장률(이미지)", res.get("yoy_growth_pct"), 78.4, abs(float(res.get("yoy_growth_pct", -1)) - 78.4) < 1e-6),
        ("영업이익률(이미지)", res.get("op_margin_pct"), 62.5, abs(float(res.get("op_margin_pct", -1)) - 62.5) < 1e-6),
        ("목표주가(이미지)", res.get("target_price_usd"), 185, res.get("target_price_usd") == 185),
        ("수주잔고 억달러(본문)", res.get("backlog_usd_b"), 1240, res.get("backlog_usd_b") == 1240),
        ("추정 여부(본문)", res.get("is_estimate"), True, res.get("is_estimate") is True),
    ]

    all_ok = True
    for label, got, want, ok in checks:
        mark = "정확함" if ok else "불일치"
        print(f"  - {label}: 기대={want!r} / 판독={got!r} → {mark}", flush=True)
        all_ok = all_ok and ok

    paid_mode = bool(os.environ.get("GEMINI_API_KEY")) if bk == "agy" else False
    fee_note = f"예상 API 요금 ${llm.USAGE['cost_usd']:.4f}" if paid_mode else f"구독 로그인 추가 요금 $0.00 (API 환산 참고치 ${llm.USAGE['cost_usd']:.4f})"
    print(
        f"[작은 시험 결과] {'합격' if all_ok else '불일치 발생'} · {elapsed:.1f}초 · "
        f"호출 {llm.USAGE['calls']}회 · 입력 {llm.USAGE['input']:,} / 출력 {llm.USAGE['output']:,} 토큰 · {fee_note}",
        flush=True,
    )
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
