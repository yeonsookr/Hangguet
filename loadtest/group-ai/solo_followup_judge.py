"""두 측정 결과(solo_followup_latency.py)의 꼬리질문을 GMS로 블라인드 비교한다.

결과는 report/followup-latency-2026-11-16.md에 정리했다.

추론 정도(reasoning_effort)를 낮춘 결과의 질문 품질이 기본값과 같은지 확인하기 위함이다.
두 CSV는 같은 답변 선택(인자 10)으로 측정해야 하며, 행마다 같은 답변·생성 개수·회사 항목이다.
두 질문 묶음의 A·B 위치는 고정 시드로 무작위 배정하고 모든 비교에 같은 배정을 사용한다.
심사가 한쪽 위치를 더 자주 골라도 그 편향이 기본값끼리 비교한 기준선에 같게 반영되므로,
다른 비교가 그 기준선과 차이가 있는지로 판단한다.

    LLM_API_KEY=... LLM_CHAT_URL=... LLM_MODEL=gpt-5.6-terra \\
      ai/.venv/Scripts/python.exe loadtest/group-ai/solo_followup_judge.py \\
      loadtest/results/group-ai/solo-followup-default.csv \\
      loadtest/results/group-ai/solo-followup-none.csv \\
      > loadtest/results/group-ai/judge-none.csv

결과는 쌍별 판정 CSV(표준 출력)와 집계(표준 오류)이다.
pick은 base(첫 번째 CSV)·other(두 번째 CSV)·tie 중 하나다.
"""

import csv
import json
import math
import os
import random
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ai"))

from solo_followup_latency import COMPANY_ITEM, load_items, pick  # noqa: E402

from app.common.gms import GmsClient, HttpResponse, Transport, urllib_transport  # noqa: E402
from app.common.settings import load_settings  # noqa: E402
from app.interview.realtime.followup import followup_user  # noqa: E402

# A·B 위치 배정 시드. 같은 시드면 같은 쌍이 같은 위치에 배정된다
SEED = 537
# 심사 요청 타임아웃(초). 심사는 면접 중 호출이 아니므로 응답을 끝까지 기다린다
TIMEOUT_SECONDS = 120.0
# 심사의 추론 정도. 기본값이 바뀌어도 심사 조건이 같도록 명시한다
JUDGE_REASONING_EFFORT = "medium"
# 기준은 AI 명세 2.2 생성 지침과 꼬리질문 생성 프롬프트(followup_system)의 지시다.
# CSV에는 질문 글만 있으므로 채점 기준(criteria)은 비교하지 않는다
SYSTEM = (
    "너는 면접 꼬리질문의 품질을 심사한다. "
    "같은 답변에 대해 생성한 두 묶음 A·B 중 더 좋은 쪽을 고른다.\n"
    "기준(중요한 순서):\n"
    "1. 답변·직전 질문·연결 회사 정보에 없는 사실을 전제로 묻지 않는다\n"
    "2. 답변 내용을 구체적으로 파고든다(답변에서 모호하거나 근거가 빠진 지점을 짚는다)\n"
    "3. 한 질문에서 한 가지만 묻는다\n"
    "4. 질문이 둘이면 서로 다른 측면을 묻는다\n"
    "차이가 거의 없으면 tie로 답한다.\n"
    'JSON으로만 답한다: {"winner": "A"|"B"|"tie", "reason": str}'
)


def read_rows(path: str) -> list[dict[str, str]]:
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def with_effort(url: str, api_key: str | None) -> Transport:
    send = urllib_transport(url, api_key, TIMEOUT_SECONDS)

    def call(payload: dict[str, Any]) -> HttpResponse:
        return send({**payload, "reasoning_effort": JUDGE_REASONING_EFFORT})

    return call


def judge_message(context: str, a: list[str], b: list[str]) -> str:
    """직전 질문·채점 기준·답변·회사 정보와 두 질문 묶음을 담은 사용자 메시지다."""
    first = "\n".join(f"- {q}" for q in a)
    second = "\n".join(f"- {q}" for q in b)
    return f"{context}\n\n[A]\n{first}\n\n[B]\n{second}"


def side(winner: object, base_is: str) -> str:
    """심사가 고른 위치(A·B·tie)를 어느 CSV의 질문인지(base·other·tie)로 변환한다."""
    if winner == "tie":
        return "tie"
    return "base" if winner == base_is else "other"


def sign_test(wins: int, losses: int) -> float:
    """같음을 제외한 승패가 반반이라는 가정에서 이 정도로 치우칠 양측 확률이다(이항 검정)."""
    n = wins + losses
    k = max(wins, losses)
    tail: float = sum(math.comb(n, i) for i in range(k, n + 1)) / 2**n
    return min(1.0, 2 * tail)


def main() -> None:
    base, other = read_rows(sys.argv[1]), read_rows(sys.argv[2])
    llm = load_settings(os.environ).llm()
    client = GmsClient(model=llm.model, transport=with_effort(llm.chat_url, llm.api_key))
    answers = {item["id"]: (item, answer) for _, item, answer in pick(load_items(), 10)}
    rng = random.Random(SEED)
    out = csv.writer(sys.stdout)
    out.writerow(["id", "count", "company", "base_is", "winner", "pick", "reason"])
    tally = {"base": 0, "other": 0, "tie": 0}
    for b, o in zip(base, other, strict=True):
        key = (b["id"], b["count"], b["company"])
        if key != (o["id"], o["count"], o["company"]):
            raise ValueError(f"두 CSV의 행이 다르다: {key}")
        item, answer = answers[b["id"]]
        company = COMPANY_ITEM if b["company"] == "True" else None
        context = followup_user(item["question"], item["criteria"], answer, company)
        base_questions, other_questions = json.loads(b["questions"]), json.loads(o["questions"])
        base_is = rng.choice("AB")
        pair = (base_questions, other_questions)
        first, second = pair if base_is == "A" else pair[::-1]
        result = client.chat_json(
            [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": judge_message(context, first, second)},
            ]
        )
        winner = result.content.get("winner")
        chosen = side(winner, base_is)
        tally[chosen] += 1
        reason = result.content.get("reason", "")
        out.writerow([*key, base_is, winner, chosen, reason])
        sys.stdout.flush()
    summary = {**tally, "sign_test_p": round(sign_test(tally["base"], tally["other"]), 4)}
    print(json.dumps(summary, ensure_ascii=False), file=sys.stderr)


if __name__ == "__main__":
    main()
