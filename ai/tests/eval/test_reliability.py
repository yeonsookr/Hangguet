"""신뢰도 측정 스크립트를 가짜 채점·가짜 라벨로 확인한다.

실제 GMS와 사람 라벨 없이 계산이 맞는지만 본다.
가짜 라벨은 tmp_path에만 쓰고 labels 폴더에 두지 않는다.
"""

import csv
import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from app.common.gms import GmsResult, GmsUnavailableError
from eval.golden.build_items import CRITERIA, DATASET_VERSION, DISCRIMINATION_TYPES
from eval.reliability import (
    REPEATS,
    Tally,
    ai_level,
    check_versions,
    correlation,
    discrimination,
    human_agreement,
    length_levels,
    ordering,
    pair_agreement,
    qwk,
    read_items,
    read_records,
    reference_levels,
    report,
    robustness,
    run,
    within_one,
)

ITEMS = read_items()
ORIGINALS = [item for item in ITEMS if item["variantType"] is None]
LABELED = [
    item
    for item in ITEMS
    if item["variantType"] is None or item["variantType"] in DISCRIMINATION_TYPES
]


class FakeChat:
    """자소서 대조는 COVER_LETTER 1, 답변 채점은 모든 항목 3(COVER_LETTER만 2)으로 답한다."""

    def __init__(self, fail_on: str | None = None) -> None:
        self.calls = 0
        self.fail_on = fail_on

    def __call__(self, messages: Sequence[Mapping[str, str]]) -> GmsResult:
        self.calls += 1
        if self.fail_on and self.fail_on in messages[1]["content"]:
            raise GmsUnavailableError("가짜 장애")
        if "자기소개서 원문" in messages[0]["content"]:
            return GmsResult({"COVER_LETTER": {"reason": "확정 이유", "level": 1}}, "fake-model")
        levels = dict.fromkeys(CRITERIA, 3) | {"COVER_LETTER": 2}
        content = {c: {"reason": f"{c} 이유", "level": level} for c, level in levels.items()}
        return GmsResult(content, "fake-model")


def record(item_id: str, repeat: int, levels: Mapping[str, int]) -> dict[str, Any]:
    return {
        "id": item_id,
        "repeat": repeat,
        "levels": dict(levels),
        "reasons": {c: f"{item_id} {c} 이유" for c in CRITERIA},
        "provisionalCoverLetter": levels["COVER_LETTER"],
        "datasetVersion": DATASET_VERSION,
        "promptVersion": {
            "scoreAnswer": "score-answer-v2",
            "coverLetter": "evaluate-cover-letter-v1",
        },
        "modelVersion": ["fake-model"],
        "scoredOn": "2026-11-13",
        "latencyMs": 10,
    }


def ideal_levels(item: Mapping[str, Any], by_id: Mapping[str, Mapping[str, Any]]) -> dict[str, int]:
    """원본은 의도 단계, 변별력 변형은 겨냥한 항목만 1, 강건성 변형은 원본과 같은 판정이다."""
    if item["variantType"] is None:
        return dict.fromkeys(CRITERIA, item["intendedLevel"])
    levels = ideal_levels(by_id[item["variantOf"]], by_id)
    if item["variantType"] in DISCRIMINATION_TYPES:
        levels[item["targetCriterion"]] = 1
    return levels


def write_ideal_run(path: Path) -> dict[str, dict[str, int]]:
    by_id = {item["id"]: item for item in ITEMS}
    levels = {item["id"]: ideal_levels(item, by_id) for item in ITEMS}
    with path.open("w", encoding="utf-8") as f:
        for repeat in range(1, REPEATS + 1):
            for item_id, item_levels in levels.items():
                f.write(json.dumps(record(item_id, repeat, item_levels), ensure_ascii=False) + "\n")
    return levels


def test_qwk_matches_hand_calculation() -> None:
    assert qwk([1, 2, 3], [1, 2, 3]) == 1.0
    assert qwk([1, 2, 3, 3], [1, 2, 3, 2]) == pytest.approx(0.8)
    assert qwk([1, 1, 3, 3], [3, 3, 1, 1]) < 0


def test_qwk_is_undefined_when_both_sides_use_one_level() -> None:
    assert math.isnan(qwk([2, 2], [2, 2]))
    assert math.isnan(qwk([], []))


def test_ai_level_is_majority_or_middle_value() -> None:
    assert ai_level([3, 1, 3, 3, 1]) == 3
    assert ai_level([1, 1, 2, 3, 3]) == 2


def test_length_baseline_splits_into_thirds_by_length() -> None:
    items = [{"id": str(n), "content": "가" * n} for n in (6, 1, 5, 2, 4, 3)]
    levels = {item_id: lv["LOGIC"] for item_id, lv in length_levels(items).items()}
    assert levels == {"1": 1, "2": 1, "3": 2, "4": 2, "5": 3, "6": 3}


def test_discrimination_counts_only_lowered_target() -> None:
    ai = {
        "o": dict.fromkeys(CRITERIA, 3),
        "lowered": dict.fromkeys(CRITERIA, 3) | {"LOGIC": 2, "JOB_FIT": 2},
        "same": dict.fromkeys(CRITERIA, 3),
    }
    variants = [
        {"id": "lowered", "variantOf": "o", "variantType": "SHUFFLED", "targetCriterion": "LOGIC"},
        {"id": "same", "variantOf": "o", "variantType": "SHUFFLED", "targetCriterion": "LOGIC"},
        {"id": "unscored", "variantOf": "o", "variantType": "SHUFFLED", "targetCriterion": "LOGIC"},
    ]
    lowered, others = discrimination(variants, ai)
    assert (lowered["SHUFFLED"].hit, lowered["SHUFFLED"].total) == (1, 2)
    assert (others["SHUFFLED"].hit, others["SHUFFLED"].total) == (1, 2)


def test_robustness_requires_all_four_criteria_unchanged() -> None:
    ai = {
        "o": dict.fromkeys(CRITERIA, 2),
        "typo": dict.fromkeys(CRITERIA, 2),
        "persona": dict.fromkeys(CRITERIA, 2) | {"DELIVERY": 3},
    }
    variants = [
        {"id": "typo", "variantOf": "o", "variantType": "TYPO"},
        {"id": "persona", "variantOf": "o", "variantType": "PERSONA"},
    ]
    same = robustness(variants, ai)
    assert str(same["TYPO"]) == "1/1 (100%)"
    assert str(same["PERSONA"]) == "0/1 (0%)"


def test_tally_without_pairs_has_no_rate() -> None:
    assert str(Tally()) == "-"
    assert math.isnan(Tally().rate)


def test_run_confirms_cover_letter_and_resumes_without_rescoring(tmp_path: Path) -> None:
    path = tmp_path / "run.jsonl"
    chat = FakeChat()
    assert run(path, chat, repeats=1, workers=2) == 0
    records = read_records(path)
    assert len(records) == len(ITEMS)
    # 답변 채점과 자소서 대조를 답변마다 한 번씩 부른다
    assert chat.calls == 2 * len(ITEMS)
    assert records[0]["levels"] == dict.fromkeys(CRITERIA, 3) | {"COVER_LETTER": 1}
    assert records[0]["provisionalCoverLetter"] == 2
    assert records[0]["datasetVersion"] == DATASET_VERSION

    again = FakeChat()
    assert run(path, again, repeats=1, workers=2) == 0
    assert again.calls == 0


def test_run_leaves_failed_answers_for_next_run(tmp_path: Path) -> None:
    path = tmp_path / "run.jsonl"
    target = ORIGINALS[0]
    failing = FakeChat(fail_on=target["content"])
    assert run(path, failing, repeats=1, workers=1) == 1
    assert target["id"] not in {r["id"] for r in read_records(path)}

    assert run(path, FakeChat(), repeats=1, workers=1) == 0
    assert len(read_records(path)) == len(ITEMS)


def test_versions_must_not_mix() -> None:
    first = record("q01-a1", 1, dict.fromkeys(CRITERIA, 2))
    other = record("q01-a1", 2, dict.fromkeys(CRITERIA, 2)) | {"datasetVersion": "golden-v0"}
    with pytest.raises(SystemExit):
        check_versions([first, other])


def test_report_without_labels_skips_agreement(tmp_path: Path) -> None:
    path = tmp_path / "run.jsonl"
    write_ideal_run(path)
    labels = tmp_path / "labels"
    labels.mkdir()

    text = report(path, labels).read_text(encoding="utf-8")

    assert "사람 라벨이 아직 없어" in text
    # golden-v2는 아직 변형이 없어 변별력·강건성은 계산할 쌍이 없다
    assert "겨냥한 항목이 원본보다 낮아진 쌍: -" in text
    assert "4항목이 모두 원본과 같은 쌍: -" in text
    assert f"| `LOGIC` | {len(ORIGINALS)}/{len(ORIGINALS)} (100%) |" in text


def test_report_with_fake_labels_computes_agreement(tmp_path: Path) -> None:
    path = tmp_path / "run.jsonl"
    levels = write_ideal_run(path)
    labels = tmp_path / "labels"
    labels.mkdir()
    consensus = {item["id"]: levels[item["id"]] for item in LABELED}
    # 한 채점자는 원본 하나의 LOGIC을 다르게 매겨 사람끼리 일치도가 1보다 낮다
    disagreeing = json.loads(json.dumps(consensus))
    disagreeing[ORIGINALS[0]["id"]]["LOGIC"] = 3 if levels[ORIGINALS[0]["id"]]["LOGIC"] != 3 else 1
    for name, data in (("consensus", consensus), ("rater-a", consensus), ("rater-b", disagreeing)):
        (labels / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")

    text = report(path, labels).read_text(encoding="utf-8")

    assert (
        "| 항목 | AI↔사람 | 길이 기준선↔사람 | ≥ 0.6 | AI↔사람(2명 채점) | 사람↔사람 | 사람 대비 |"
        in text
    )
    job_fit = next(line for line in text.splitlines() if line.startswith("| `JOB_FIT` | 1.00 |"))
    assert job_fit.endswith("| 1.00 | 1.00 | 100% 달성 |")
    # AI는 다르게 매긴 채점자와 짝지은 값도 들어가 LOGIC이 1보다 조금 낮다
    logic = next(line for line in text.splitlines() if line.startswith("| `LOGIC` | 0."))
    assert "| 달성 |" in logic
    assert f"합의 라벨 {len(LABELED)}개와 비교한 AI QWK: `JOB_FIT` 1.00" in text
    assert "## 질문 유형별 일치율" in text
    # 이상적인 AI는 의도 수준을 그대로 따르므로 요약 지표도 최댓값이다
    assert "| `JOB_FIT` | 100/100 (100%) |" in text
    assert "| 답변 총점(4항목 평균) 상관 | 1.00 (사람 평균과) |" in text
    assert "| 총점 흔들림(3번 채점의 표준편차 평균) | 0.000점 (최대 0.00) | - |" in text
    # AI가 합의 라벨과 모두 같으므로 불일치 답변이 없다
    assert "### g" not in text
    sheet = path.with_name("run-grounding.csv")
    with sheet.open(encoding="utf-8-sig", newline="") as f:
        assert len(list(csv.DictReader(f))) == 30 * len(CRITERIA)


def test_human_agreement_pairs_only_raters_of_the_same_answer() -> None:
    # 바깥 채점자 p1·p2는 서로 다른 묶음을 채우고, 팀원 t는 모두 채운다
    raters = {
        "t": {"x": dict.fromkeys(CRITERIA, 1), "y": dict.fromkeys(CRITERIA, 3)},
        "p1": {"x": dict.fromkeys(CRITERIA, 1)},
        "p2": {"y": dict.fromkeys(CRITERIA, 3)},
    }
    assert human_agreement(["x", "y"], raters)["LOGIC"] == 1.0
    raters["p2"] = {"y": dict.fromkeys(CRITERIA, 1)}
    assert human_agreement(["x", "y"], raters)["LOGIC"] < 1.0


def test_pair_agreement_and_reference_without_consensus() -> None:
    raters = {
        "a": {"x": dict.fromkeys(CRITERIA, 3), "y": dict.fromkeys(CRITERIA, 1)},
        "b": {"x": dict.fromkeys(CRITERIA, 2), "y": dict.fromkeys(CRITERIA, 1)},
    }
    ai = {"x": dict.fromkeys(CRITERIA, 3), "y": dict.fromkeys(CRITERIA, 1)}
    # AI는 x에서 a와 같고 b와 한 단계 다르다
    assert 0 < pair_agreement(["x", "y"], ai, raters)["LOGIC"] < 1
    # 합의가 없으면 두 채점자 중 낮은 쪽을 사람 단계로 쓴다
    assert reference_levels(["x", "y"], raters, {})["x"]["LOGIC"] == 2
    assert reference_levels(["x"], raters, {"x": dict.fromkeys(CRITERIA, 3)})["x"]["LOGIC"] == 3


def test_within_one_counts_only_one_versus_three_as_miss() -> None:
    pairs = [
        (dict.fromkeys(CRITERIA, 1), dict.fromkeys(CRITERIA, 2)),
        (dict.fromkeys(CRITERIA, 1), dict.fromkeys(CRITERIA, 3)),
    ]
    assert str(within_one(pairs)["LOGIC"]) == "1/2 (50%)"


def test_ordering_compares_only_answers_with_different_intended_level() -> None:
    items = {
        "low": {"intendedLevel": 1},
        "mid": {"intendedLevel": 2},
        "mid2": {"intendedLevel": 2},
        "high": {"intendedLevel": 3},
    }
    totals = {"low": 1.0, "mid": 2.5, "mid2": 1.0, "high": 2.0}
    # low<mid, low<mid2(같으면 못 맞힘), low<high, mid>high(틀림), mid2<high
    assert str(ordering(items, totals)) == "3/5 (60%)"


def test_correlation_is_undefined_for_constant_values() -> None:
    assert math.isnan(correlation([2.0, 2.0, 2.0], [1.0, 2.0, 3.0]))
    assert correlation([1.0, 2.0, 3.0], [1.0, 2.0, 3.0]) == pytest.approx(1.0)
