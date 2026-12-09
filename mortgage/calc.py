"""스트레스 금리와 DSR 대출 한도 계산."""

import json
import os

POLICY_PATH = os.path.join(os.path.dirname(__file__), "policy.json")


def load_policy(path=POLICY_PATH):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def base_stress(avg_rate, p, region="지방"):
    """과거 5년 고점 − 현재 가계대출 평균금리를 하한·상한으로 자른 값(적용비율 곱하기 전)."""
    raw = p["peak_rate"] - avg_rate
    floor = p["capital_floor"] if region == "수도권" else p["floor"]
    return raw, min(max(raw, floor), max(p["cap"], floor))


def applied_stress(avg_rate, p, region="지방", product="변동형", local_ratio=None):
    _, s = base_stress(avg_rate, p, region)
    base_ratio = p["capital_base_ratio"] if region == "수도권" else (p["local_base_ratio"] if local_ratio is None else local_ratio)
    return round(s * base_ratio * p["product_ratio"][product], 4)


def annual_payment(principal, rate_pct, years):
    r, n = rate_pct / 100 / 12, years * 12
    m = principal / n if r == 0 else principal * r / (1 - (1 + r) ** -n)
    return m * 12


def max_loan(income, rate_pct, years, dsr=0.40):
    r, n = rate_pct / 100 / 12, years * 12
    monthly = income * dsr / 12
    return monthly * n if r == 0 else monthly * (1 - (1 + r) ** -n) / r


def scenario_table(loan_rate, avg_rate, p):
    """예시 차주(연소득·만기)의 지역·유예 여부별 DSR 계산 금리와 한도."""
    ex = p["example"]
    rows = []
    cases = [("지방 (현행 50% 적용)", "지방", None), ("지방 (3단계 100% 적용 시)", "지방", 1.0), ("수도권·규제지역", "수도권", None)]
    for label, region, ratio in cases:
        s = applied_stress(avg_rate, p, region, ex["product"], ratio)
        r = loan_rate + s
        rows.append({"case": label, "stress": round(s, 2), "dsr_rate": round(r, 2),
                     "max_loan_eok": round(max_loan(ex["annual_income"], r, ex["years"], p["dsr_limit"]) / 1e8, 2)})
    return rows


if __name__ == "__main__":
    p = load_policy()
    # 대화 기록 8번 표 검증: 대출금리 5.0%, 평균금리 5.02%
    for row in scenario_table(5.0, 5.02, p):
        print(row)
