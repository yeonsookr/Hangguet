"""개인 면접 꼬리질문 생성(AI 명세 2.2)의 GMS 응답 시간을 측정한다.

결과는 report/followup-latency-2026-11-16.md에 정리했다.

답변 길이 4구간마다 골든셋 답변(ai/eval/golden/items.jsonl) 10개를 선택하고,
같은 답변을 생성 개수(1·2개)와 회사 항목 유무 4가지 조건으로 에이전트와 같은 프롬프트로 요청한다.
같은 답변을 네 조건에 사용하는 것은 조건 사이 차이가 답변 내용의 차이와 섞이지 않게 하기 위함이다.
에이전트는 대기 상한(FOLLOWUP_TIMEOUT)에서 대기를 중단하지만,
분포 전체를 확인하기 위해 여기서는 30초까지 대기한다.

    LLM_API_KEY=... LLM_CHAT_URL=... LLM_MODEL=gpt-5.6-terra \\
      ai/.venv/Scripts/python.exe loadtest/group-ai/solo_followup_latency.py 10 \\
      > loadtest/results/group-ai/solo-followup-default.csv

인자는 구간마다 선택할 답변 수(기본 10)와 추론 정도(reasoning_effort)다.
추론 정도를 생략하면 요청에 포함하지 않으므로 에이전트와 같은 조건이다.
결과는 CSV(표준 출력)와 조건별 요약(표준 오류)이다.
CSV에는 토큰 사용량과 생성한 질문 글이 있고,
품질 비교(solo_followup_judge.py)와 집계(solo_followup_analyze.py)가 이 파일을 읽는다.
"""

import csv
import json
import os
import statistics
import sys
import time
from itertools import product
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ai"))

from app.common.gms import (  # noqa: E402
    GmsBadOutputError,
    GmsClient,
    GmsUnavailableError,
    HttpResponse,
    urllib_transport,
)
from app.common.session import Persona  # noqa: E402
from app.common.settings import load_settings  # noqa: E402
from app.interview.realtime.followup import (  # noqa: E402
    FOLLOWUP_TIMEOUT,
    FollowupOutputError,
    followup_messages,
    parse_followups,
)

ITEMS = ROOT / "ai" / "eval" / "golden" / "items.jsonl"
# 분포 전체를 확인하기 위한 대기 상한(초). 에이전트 값(FOLLOWUP_TIMEOUT)보다 길게 설정한다
WAIT_SECONDS = 30.0
# 답변 길이 구간(글자 수 이상, 미만).
# 골든셋 답변은 최대 513자이므로 긴 두 구간은 같은 질문의 답변을 이어 만든다(joined).
# 화상 답변은 3분까지 이어질 수 있으므로(AI 명세 6.2) 골든셋보다 긴 구간을 포함한다
BINS = {"short": (120, 200), "mid": (250, 350), "long": (400, 600), "xlong": (800, 1100)}
# 회사 항목 있음 조건에 사용하는 연결 회사 항목(배정 정보의 companyItem 형식)
COMPANY_ITEM = {
    "section": "direction",
    "summary": "결제 인프라를 해외 가맹점까지 확대하고 정산 자동화를 강화한다",
    "quote": "해외 가맹점 결제와 정산 자동화를 올해 핵심 과제로 추진할 계획이다",
}


def load_items() -> list[dict[str, Any]]:
    return [json.loads(line) for line in ITEMS.read_text(encoding="utf-8").splitlines() if line]


def joined(items: list[dict[str, Any]], low: int, high: int) -> list[dict[str, Any]]:
    """질문마다 그 질문의 답변을 이어 low자 이상 high자 미만인 답변 하나를 만든다.

    골든셋에는 400자 이상 답변이 6개뿐이므로 긴 구간은 같은 질문의 답변을 이어 만든다.
    low자에 처음 도달했을 때 high자 이상이면 그 질문은 건너뛴다.
    """
    by_question: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        by_question.setdefault(item["question"], []).append(item)
    made = []
    for group in by_question.values():
        # 긴 답변부터 이어 적은 수의 답변으로 길이를 채우기 위함이다
        ordered = sorted(group, key=lambda i: -len(i["content"]))
        parts: list[dict[str, Any]] = []
        for item in ordered:
            parts.append(item)
            text = " ".join(i["content"] for i in parts)
            if len(text) >= low:
                if len(text) < high:
                    ids = "+".join(i["id"] for i in parts)
                    made.append({**parts[0], "id": ids, "content": text})
                break
    return made


def pick(items: list[dict[str, Any]], per_bin: int) -> list[tuple[str, dict[str, Any], str]]:
    """구간마다 답변 per_bin개를 길이 순서에서 같은 간격으로 선택한다."""
    picked = []
    for name, (low, high) in BINS.items():
        pool = joined(items, low, high) if name in ("long", "xlong") else items
        fits = sorted(
            (i for i in pool if low <= len(i["content"]) < high), key=lambda i: len(i["content"])
        )
        step = len(fits) / per_bin
        chosen = [fits[int(k * step)] for k in range(per_bin)]
        picked += [(name, item, item["content"]) for item in chosen]
    return picked


class UsageTransport:
    """응답 본문의 토큰 사용량을 직전 호출 값으로 보관하는 전송 함수다.

    생성 시간이 출력 길이에 비례하는지 확인하기 위함이다.
    GmsClient는 사용량을 로그로만 남기므로 전송 단계에서 응답 본문을 읽는다.
    """

    def __init__(self, url: str, api_key: str | None, reasoning_effort: str | None) -> None:
        self._send = urllib_transport(url, api_key, WAIT_SECONDS)
        self._reasoning_effort = reasoning_effort
        self.usage: dict[str, int | None] = {}

    def __call__(self, payload: dict[str, Any]) -> HttpResponse:
        self.usage = {}
        # 추론 정도(none·low 등)를 낮추면 생성 시간이 줄어드는지 비교하기 위함이다
        if self._reasoning_effort is not None:
            payload = {**payload, "reasoning_effort": self._reasoning_effort}
        response = self._send(payload)
        try:
            usage = json.loads(response.body).get("usage") or {}
        except ValueError:
            return response
        details = usage.get("completion_tokens_details") or {}
        self.usage = {
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "reasoning_tokens": details.get("reasoning_tokens"),
        }
        return response


def run_one(
    client: GmsClient,
    transport: UsageTransport,
    item: dict[str, Any],
    answer: str,
    count: int,
    company: bool,
) -> dict[str, Any]:
    messages = followup_messages(
        Persona(item["persona"]),
        item["question"],
        item["criteria"],
        answer,
        count,
        COMPANY_ITEM if company else None,
    )
    started = time.perf_counter()
    outcome = "ok"
    output_chars = None
    questions = None
    try:
        followups = parse_followups(client.chat_json(messages).content, count)
        output_chars = sum(len(f.content) + len(f.criteria) for f in followups)
        questions = json.dumps([f.content for f in followups], ensure_ascii=False)
    except GmsUnavailableError:
        outcome = "unavailable"
    except (GmsBadOutputError, FollowupOutputError):
        outcome = "bad_output"
    ms = round((time.perf_counter() - started) * 1000)
    return {
        "ms": ms,
        "outcome": outcome,
        "output_chars": output_chars,
        "questions": questions,
        **transport.usage,
    }


def percentile(values: list[int], q: float) -> int:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))]


def summarize(rows: list[dict[str, Any]], key: str) -> None:
    limit_ms = FOLLOWUP_TIMEOUT * 1000
    for value in sorted({r[key] for r in rows}, key=str):
        part = [r for r in rows if r[key] == value]
        ok = [r["ms"] for r in part if r["outcome"] == "ok"]
        summary = {
            key: value,
            "n": len(part),
            "p50": percentile(ok, 0.5) if ok else None,
            "p90": percentile(ok, 0.9) if ok else None,
            "max": max(ok) if ok else None,
            "mean": round(statistics.mean(ok)) if ok else None,
            f"over_{limit_ms:.0f}ms": sum(1 for v in ok if v > limit_ms),
            "bad_output": sum(1 for r in part if r["outcome"] == "bad_output"),
            "unavailable": sum(1 for r in part if r["outcome"] == "unavailable"),
        }
        print(json.dumps(summary, ensure_ascii=False), file=sys.stderr)


def main() -> None:
    per_bin = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    reasoning_effort = sys.argv[2] if len(sys.argv) > 2 else None
    llm = load_settings(os.environ).llm()
    transport = UsageTransport(llm.chat_url, llm.api_key, reasoning_effort)
    client = GmsClient(model=llm.model, transport=transport, retry_delays=())
    fields = [
        "bin",
        "id",
        "persona",
        "chars",
        "count",
        "company",
        "ms",
        "outcome",
        "output_chars",
        "prompt_tokens",
        "completion_tokens",
        "reasoning_tokens",
        "questions",
    ]
    out = csv.DictWriter(sys.stdout, fieldnames=fields)
    out.writeheader()
    rows = []
    # 시간대에 따른 GMS 편차가 한 조건에 몰리지 않도록 답변마다 네 조건을 이어서 요청한다
    for (name, item, answer), (count, company) in product(
        pick(load_items(), per_bin), product((1, 2), (False, True))
    ):
        row = {
            "bin": name,
            "id": item["id"],
            "persona": item["persona"],
            "chars": len(answer),
            "count": count,
            "company": company,
            **run_one(client, transport, item, answer, count, company),
        }
        out.writerow(row)
        sys.stdout.flush()
        rows.append(row)
    for key in ("bin", "count", "company", "persona"):
        summarize(rows, key)
    summarize([{**r, "all": "all"} for r in rows], "all")


if __name__ == "__main__":
    main()
