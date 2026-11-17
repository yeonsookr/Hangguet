"""피드백 반영 실험을 가짜 채점·가짜 고쳐 쓰기로 확인한다."""

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from app.common.gms import GmsResult
from app.interview.scoring.judge import PROMPT_VERSION as SCORE_PROMPT_VERSION
from eval.feedback_uplift import CONTROL_ASK, EXPERIMENT_ASK, report, run
from eval.golden.build_items import CRITERIA
from eval.reliability import read_items, read_records

ITEMS = read_items()


class FakeChat:
    """고쳐 쓰기는 정해진 글을 돌려주고, 채점은 실험 답변에만 3, 나머지는 1을 준다."""

    def __init__(self) -> None:
        self.rewrites: list[str] = []
        self.scored: list[str] = []

    def __call__(self, messages: Sequence[Mapping[str, str]]) -> GmsResult:
        system, user = messages[0]["content"], messages[1]["content"]
        if system.startswith("너는 면접 지원자다"):
            self.rewrites.append(user)
            text = "실험 답변" if EXPERIMENT_ASK in user else "비교 답변"
            return GmsResult({"content": text}, "fake-model")
        self.scored.append(user)
        level = 3 if "[답변]\n실험 답변" in user else 1
        if "자기소개서 원문" in system:
            return GmsResult({"COVER_LETTER": {"reason": "이유", "level": level}}, "fake-model")
        return GmsResult({c: {"reason": "이유", "level": level} for c in CRITERIA}, "fake-model")


def improve(item: Mapping[str, Any], criteria: Mapping[str, Mapping[str, Any]]) -> str:
    assert criteria["LOGIC"]["score"] == 50
    return "결과를 어떻게 확인했는지 덧붙이세요."


def labels(tmp_path: Path, levels: Mapping[str, int]) -> Path:
    directory = tmp_path / "labels"
    directory.mkdir()
    rater = {item_id: dict.fromkeys(CRITERIA, level) for item_id, level in levels.items()}
    (directory / "rater-a.json").write_text(json.dumps(rater), encoding="utf-8")
    return directory


def test_runs_only_low_scored_answers_and_reports_uplift(tmp_path: Path) -> None:
    low, high = ITEMS[0]["id"], ITEMS[1]["id"]
    path = tmp_path / "run.jsonl"
    chat = FakeChat()

    failed = run(
        path, chat, chat, improve, labels_dir=labels(tmp_path, {low: 1, high: 3}), repeats=2
    )

    assert failed == 0
    records = read_records(path)
    assert [r["id"] for r in records] == [low]
    record = records[0]
    # 판정 단계가 모두 같으면 결과 피드백처럼 논리성을 고칠 점으로 본다
    assert record["targets"] == ["LOGIC"]
    assert record["reusedOriginal"] is False
    assert len(record["scores"]["experiment"]) == 2
    # 실험만 고칠 점을 받고, 비교는 고칠 점 없이 고쳐 쓴다
    experiment_prompt, control_prompt = sorted(chat.rewrites, key=lambda u: CONTROL_ASK in u)
    assert "[고칠 점]\n결과를 어떻게 확인했는지 덧붙이세요." in experiment_prompt
    assert "[고칠 점]" not in control_prompt

    text = report(path).read_text(encoding="utf-8")
    assert "**달성**" in text
    assert "| 실험(고칠 점 반영) | 1/1 (100%) | 1/1 (100%) | 1/1 (100%) | +2.00 |" in text
    assert "| 비교(피드백 없음) | 0/1 (0%) | 0/1 (0%) | 0/1 (0%) | +0.00 |" in text


def test_reuses_original_scores_from_reliability_run(tmp_path: Path) -> None:
    low = ITEMS[0]["id"]
    reliability_run = tmp_path / "reliability.jsonl"
    levels = {"JOB_FIT": 1, "COVER_LETTER": 2, "LOGIC": 2, "DELIVERY": 2}
    lines = [
        {
            "id": low,
            "repeat": repeat,
            "levels": levels,
            "reasons": dict.fromkeys(CRITERIA, "이유"),
            "promptVersion": {"scoreAnswer": SCORE_PROMPT_VERSION},
        }
        for repeat in (2, 1)
    ]
    reliability_run.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    path = tmp_path / "run.jsonl"
    chat = FakeChat()

    run(
        path,
        chat,
        chat,
        lambda item, criteria: "고칠 점",
        labels_dir=labels(tmp_path, {low: 1}),
        reliability_run=reliability_run,
        repeats=2,
    )

    (record,) = read_records(path)
    assert record["reusedOriginal"] is True
    assert [r["repeat"] for r in record["scores"]["original"]] == [1, 2]
    assert record["targets"] == ["JOB_FIT"]
    # 원래 답변은 채점하지 않고, 고친 두 답변만 2번씩 채점한다
    assert not any(f"[답변]\n{ITEMS[0]['content']}" in user for user in chat.scored)


def test_resumes_without_rerunning_recorded_answers(tmp_path: Path) -> None:
    low = ITEMS[0]["id"]
    path = tmp_path / "run.jsonl"
    directory = labels(tmp_path, {low: 1})
    run(path, FakeChat(), FakeChat(), improve, labels_dir=directory, repeats=1)

    again = FakeChat()
    run(path, again, again, improve, labels_dir=directory, repeats=1)

    assert again.rewrites == []
    assert len(read_records(path)) == 1
