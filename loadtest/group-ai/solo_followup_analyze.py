"""꼬리질문 응답 시간 측정 결과(solo_followup_latency.py)를 집계한다.

결과는 report/followup-latency-2026-11-16.md에 정리했다.
CSV를 여러 개 입력받아 파일·생성 개수별 분포를 출력하고,
입력한 파일 전체를 합쳐 1개 생성의 상한별 초과 비율, 토큰·시간 관계,
같은 조건의 추론 토큰 변동, 답변 종류(원래·이어 만든 답변)별 상관, 조건별 분포를 출력한다.
상한별 초과 비율은 에이전트와 같은 조건(추론 정도 생략)으로 측정한 파일만 입력해야 한다.

    ai/.venv/Scripts/python.exe loadtest/group-ai/solo_followup_analyze.py \\
      loadtest/results/group-ai/solo-followup-run1.csv \\
      loadtest/results/group-ai/solo-followup-run2.csv

백분위수는 정렬한 값에서 round(q × (n − 1))번째 값이다(solo_followup_latency.py와 같다).
초과 비율의 구간은 95% Wilson 신뢰구간이다.
"""

import csv
import math
import statistics
import sys
from pathlib import Path

# 상한별 초과 비율을 출력할 상한(초)
LIMITS = (3.0, 3.5, 4.0, 4.5, 5.0, 5.5, 6.0, 7.0, 8.0)
# 95% 신뢰구간의 정규분포 값
Z95 = 1.96


def percentile(values: list[int], q: float) -> int:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))]


def wilson(k: int, n: int) -> tuple[float, float]:
    """n회 중 k회일 때 비율의 95% Wilson 신뢰구간이다.

    초과가 적은 비율(0~10%)에서 정규 근사 구간보다 범위가 정확하다.
    """
    p = k / n
    d = 1 + Z95**2 / n
    center = (p + Z95**2 / (2 * n)) / d
    half = Z95 * math.sqrt(p * (1 - p) / n + Z95**2 / (4 * n * n)) / d
    return max(0.0, center - half), min(1.0, center + half)


def read(path: str) -> list[dict[str, str]]:
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def ms_of(rows: list[dict[str, str]]) -> list[int]:
    return [int(r["ms"]) for r in rows if r["outcome"] == "ok"]


def over(values: list[int], seconds: float) -> int:
    return sum(1 for v in values if v > seconds * 1000)


def print_distribution(name: str, rows: list[dict[str, str]]) -> None:
    for count in ("1", "2"):
        part = [r for r in rows if r["count"] == count]
        ms = ms_of(part)
        failed = len(part) - len(ms)
        print(
            f"{name} count={count} n={len(part)} 실패={failed} "
            f"p50={percentile(ms, 0.5)} p90={percentile(ms, 0.9)} p95={percentile(ms, 0.95)} "
            f"max={max(ms)} 4초초과={over(ms, 4)} 5초초과={over(ms, 5)} 6초초과={over(ms, 6)}"
        )


def print_limits(rows: list[dict[str, str]]) -> None:
    ms = ms_of([r for r in rows if r["count"] == "1"])
    n = len(ms)
    print(
        f"[1개 생성 합계] n={n} p50={percentile(ms, 0.5)} p90={percentile(ms, 0.9)} "
        f"p95={percentile(ms, 0.95)} p99={percentile(ms, 0.99)} max={max(ms)}"
    )
    for limit in LIMITS:
        k = over(ms, limit)
        low, high = wilson(k, n)
        print(f"  {limit}초 초과 {k}/{n} = {k / n:.1%} (95% {low:.1%}~{high:.1%})")


def print_tokens(rows: list[dict[str, str]]) -> None:
    rows = [r for r in rows if r["outcome"] == "ok" and r.get("completion_tokens")]
    if not rows:
        return
    ms = [int(r["ms"]) for r in rows]
    print(f"[토큰·시간] n={len(rows)}")
    for key in ("completion_tokens", "reasoning_tokens", "prompt_tokens", "chars"):
        values = [int(r[key] or 0) for r in rows]
        # 추론 정도 none은 추론 토큰이 모두 0이라 상관을 계산할 수 없다
        if len(set(values)) == 1:
            print(f"  {key} 모두 {values[0]}")
            continue
        corr = statistics.correlation(values, ms)
        print(f"  {key} 상관={corr:.2f} 범위={min(values)}~{max(values)}")
    tokens = [int(r["completion_tokens"]) for r in rows]
    slope, intercept = statistics.linear_regression(tokens, ms)
    print(f"  ms = {slope:.1f} × completion_tokens + {intercept:.0f}")
    for count in ("1", "2"):
        part = [r for r in rows if r["count"] == count]
        residual = statistics.mean(
            int(r["ms"]) - (slope * int(r["completion_tokens"]) + intercept) for r in part
        )
        print(f"  count={count} 회귀선 대비 평균 차이={residual:.0f}ms")
    # 같은 답변 · 생성 개수 · 회사 항목을 여러 회 요청했을 때 추론 토큰이 얼마나 변동하는지 확인한다
    same: dict[tuple[str, str, str], list[dict[str, str]]] = {}
    for r in rows:
        same.setdefault((r["id"], r["count"], r["company"]), []).append(r)
    spreads = sorted(
        (
            max(int(r["reasoning_tokens"] or 0) for r in group)
            - min(int(r["reasoning_tokens"] or 0) for r in group),
            key,
        )
        for key, group in same.items()
    )
    widest = same[spreads[-1][1]]
    detail = ", ".join(f"{r['reasoning_tokens']}개 {r['ms']}ms" for r in widest)
    print(
        f"  같은 조건 {len(same)}개 추론 토큰 차이 p50={percentile([s for s, _ in spreads], 0.5)} "
        f"최대={spreads[-1][0]} {spreads[-1][1]}: {detail}"
    )
    for name, part in (
        ("4초 초과", [r for r in rows if int(r["ms"]) > 4000]),
        ("4초 이하", [r for r in rows if int(r["ms"]) <= 4000]),
    ):
        reasoning = statistics.mean(int(r["reasoning_tokens"] or 0) for r in part)
        completion = statistics.mean(int(r["completion_tokens"]) for r in part)
        print(f"  {name} n={len(part)} 추론 평균={reasoning:.0f} 출력 평균={completion:.0f}")


def print_length(rows: list[dict[str, str]]) -> None:
    """골든셋 원래 답변과 이어 만든 답변을 나눠 답변 길이·출력 토큰과 시간의 상관을 출력한다.

    이어 만든 답변은 같은 질문의 답변을 붙인 글이라 원래 답변과 길이의 영향이 다를 수 있다.
    이어 만든 답변의 id에는 원래 답변 id가 +로 이어져 있다.
    """
    rows = [r for r in rows if r["outcome"] == "ok"]
    for name, joined in (("원래 답변", False), ("이어 만든 답변", True)):
        part = [r for r in rows if ("+" in r["id"]) == joined]
        chars = [int(r["chars"]) for r in part]
        ms = [int(r["ms"]) for r in part]
        corr = statistics.correlation(chars, ms)
        line = f"[{name}] n={len(part)} 글자={min(chars)}~{max(chars)} 글자·시간 상관={corr:.2f}"
        tokens = [r for r in part if r.get("completion_tokens")]
        if tokens:
            corr = statistics.correlation(
                [int(r["completion_tokens"]) for r in tokens], [int(r["ms"]) for r in tokens]
            )
            line += f" 출력 토큰·시간 상관={corr:.2f}(n={len(tokens)})"
        print(line)


def print_conditions(rows: list[dict[str, str]]) -> None:
    for key in ("bin", "company", "persona"):
        for value in sorted({r[key] for r in rows}):
            part = [r for r in rows if r[key] == value]
            ms = ms_of(part)
            # 토큰을 기록하지 않은 측정이 있으므로 기록한 행만 평균한다
            reasoning = [
                int(r["reasoning_tokens"] or 0) for r in part if r.get("completion_tokens")
            ]
            mean = f" 추론 평균={statistics.mean(reasoning):.0f}" if reasoning else ""
            print(
                f"[{key}={value}] n={len(ms)} p50={percentile(ms, 0.5)} 4초초과={over(ms, 4)}{mean}"
            )


def main() -> None:
    every: list[dict[str, str]] = []
    for path in sys.argv[1:]:
        rows = read(path)
        print_distribution(Path(path).stem, rows)
        every += rows
    print_limits(every)
    print_tokens(every)
    print_length(every)
    print_conditions(every)


if __name__ == "__main__":
    main()
