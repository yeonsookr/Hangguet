"""골든셋으로 AI 채점을 믿을 수 있는지 잰다(효용지표 2장·6장).

두 단계로 나눈다.
- run: 골든셋 답변을 실제 채점 경로로 3번씩 채점해 runs/<날짜>-<promptVersion>.jsonl에 남긴다.
  네 항목은 답변 채점(SCORE_ANSWER)으로 판정하고, COVER_LETTER는 결과 생성의 자소서 대조로
  확정한다(효용지표 3장). 이미 남긴 (id, 회차)는 다시 호출하지 않으므로
  끊겨도 같은 파일로 이어서 돌린다.
- report: 남긴 판정과 사람 라벨로 지표를 계산해 같은 이름의 .md에 쓴다. GMS를 호출하지 않는다.
  합의 라벨(labels/consensus.json)이 아직 없으면 사람 라벨이 필요한 지표는 건너뛴다.

AI 단계는 3번 채점의 다수결로 정하고, 과반이 없으면 가운데 값을 쓴다.
과반이 있으면 가운데 값이 곧 그 값이므로 가운데 값 하나로 계산한다.

실행(ai 폴더):
    uv run python -m eval.reliability run
    uv run python -m eval.reliability report eval/runs/2026-11-20-score-answer-v2.jsonl
"""

import argparse
import csv
import json
import logging
import math
import random
import statistics
import threading
import time
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from itertools import combinations
from pathlib import Path
from typing import Any

from app.common.cover_letter import CoverLetterItem, cover_letter_text
from app.common.gms import Chat, GmsBadOutputError, GmsClient, GmsUnavailableError
from app.common.session import InterviewMode
from app.common.settings import load_settings
from app.common.timing import elapsed_ms
from app.interview.result.cover_letter import PROMPT_VERSION as COVER_LETTER_PROMPT_VERSION
from app.interview.result.cover_letter import (
    CoverLetterInput,
    confirm_cover_letter,
    judge_cover_letter,
)
from app.interview.scoring.job import AnswerInput, build_evaluation, gms_score_chat
from app.interview.scoring.judge import PROMPT_VERSION as SCORE_PROMPT_VERSION
from app.interview.scoring.judge import StructureBrokenError
from app.worker.messages import Claim, ClaimType
from eval.golden.build_claims import ROOT_ENV, read_env
from eval.golden.build_items import (
    CRITERIA,
    DATASET_VERSION,
    DISCRIMINATION_TYPES,
    GOLDEN_DIR,
    LABELS_DIR,
    read_json,
)

log = logging.getLogger(__name__)

RUNS_DIR = Path(__file__).parent / "runs"
# 프로젝트 기간 안에 측정을 끝내도록 5번에서 줄였다(효용지표 6장)
REPEATS = 3
# GMS 동시 호출 수. 50개 × 3번 × 2호출을 한 줄로 부르면 오래 걸린다
WORKERS = 4
LEVELS = (1, 2, 3)
QWK_TARGET = 0.6
# 사람끼리 일치도 대비 AI 일치도의 목표 비율
HUMAN_RATIO_TARGET = 0.8
RATE_TARGET = 0.9
TOP_DISAGREEMENTS = 10
# 이유 근거성은 사람이 확인하므로 표본만 뽑는다(효용지표 6장)
GROUNDING_SAMPLE = 30
GROUNDING_SEED = 507

Record = dict[str, Any]
Levels = Mapping[str, int]
# 채점자 이름 → 답변 id → 항목별 단계
Raters = Mapping[str, Mapping[str, Levels]]
Pair = tuple[Levels, Levels]


def read_items() -> list[dict[str, Any]]:
    with (GOLDEN_DIR / "items.jsonl").open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def read_records(path: Path) -> list[Record]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


@dataclass(frozen=True)
class CoverLetterContext:
    """자소서 대조에 넣는 자기소개서 글과 PLAN이 추출한 주장."""

    text: str
    claims: tuple[Claim, ...]


def cover_letter_contexts() -> dict[str, CoverLetterContext]:
    extracted = read_json("claims.json")["claims"]
    contexts: dict[str, CoverLetterContext] = {}
    for cl_id, cover_letter in read_json("cover_letters.json").items():
        items = [
            CoverLetterItem(i["question"], i["answer"]) for i in cover_letter["coverLetterItems"]
        ]
        claims = tuple(
            Claim(
                id=c["id"],
                text=c["text"],
                type=ClaimType(c["type"]),
                sentence_no=c["sentenceNo"],
                talent_criteria=tuple(c.get("talentCriteria", [])),
            )
            for c in extracted[cl_id]["claims"]
        )
        contexts[cl_id] = CoverLetterContext(cover_letter_text(items), claims)
    return contexts


def score_item(item: Mapping[str, Any], context: CoverLetterContext, chat: Chat) -> Record:
    """서비스와 같은 함수로 채점한다. 면접관은 판정 입력에 들어가지 않는다(AI 명세 3장)."""
    started = time.monotonic()
    answer = AnswerInput(
        answer_id=0,
        mode=InterviewMode.CHAT,
        question=item["question"],
        criteria=item["criteria"],
        content=item["content"],
        tokens=None,
        voice=None,
    )
    evaluation = build_evaluation(answer, chat)
    source = CoverLetterInput(
        answer_id=0,
        cover_letter=context.text,
        claims=context.claims,
        question=item["question"],
        content=item["content"],
    )
    confirmed = judge_cover_letter(source, chat)
    criteria = confirm_cover_letter(evaluation, confirmed)["criteria"]
    return {
        "levels": {c: criteria[c]["level"] for c in CRITERIA},
        "reasons": {c: criteria[c]["reason"] for c in CRITERIA},
        # 결과 생성에서 덮어쓰기 전의 임시 판정이다. 확정 판정과 얼마나 다른지 볼 때 쓴다
        "provisionalCoverLetter": evaluation["criteria"]["COVER_LETTER"]["level"],
        "datasetVersion": DATASET_VERSION,
        "promptVersion": {
            "scoreAnswer": SCORE_PROMPT_VERSION,
            "coverLetter": COVER_LETTER_PROMPT_VERSION,
        },
        "modelVersion": sorted({evaluation["modelVersion"], confirmed.model}),
        "scoredOn": date.today().isoformat(),
        "latencyMs": elapsed_ms(started, time.monotonic()),
    }


def run(path: Path, chat: Chat, *, repeats: int = REPEATS, workers: int = WORKERS) -> int:
    """채점해 path에 덧붙이고, 기록하지 못한 채점 수를 반환한다."""
    items = read_items()
    contexts = cover_letter_contexts()
    done = {(r["id"], r["repeat"]) for r in read_records(path)}
    # 회차를 바깥에 두어 중간에 끊겨도 앞 회차는 모든 답변이 채워져 있게 한다
    todo = [
        (item, repeat)
        for repeat in range(1, repeats + 1)
        for item in items
        if (item["id"], repeat) not in done
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()

    def task(job: tuple[dict[str, Any], int]) -> bool:
        item, repeat = job
        try:
            scored = score_item(item, contexts[item["coverLetterId"]], chat)
        except (GmsUnavailableError, GmsBadOutputError, StructureBrokenError) as error:
            log.error("채점 실패 id=%s 회차=%s error=%s", item["id"], repeat, type(error).__name__)
            return False
        line = json.dumps({"id": item["id"], "repeat": repeat, **scored}, ensure_ascii=False)
        with lock, path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(line + "\n")
        return True

    with ThreadPoolExecutor(max_workers=workers) as pool:
        failed = sum(not ok for ok in pool.map(task, todo))
    print(f"{path.name}: 채점 {len(todo) - failed}개 기록, 실패 {failed}개")
    return failed


@dataclass
class Tally:
    hit: int = 0
    total: int = 0

    def add(self, ok: bool) -> None:
        self.hit += ok
        self.total += 1

    @property
    def rate(self) -> float:
        return self.hit / self.total if self.total else math.nan

    def __str__(self) -> str:
        return f"{self.hit}/{self.total} ({self.rate:.0%})" if self.total else "-"


def qwk(a: Sequence[int], b: Sequence[int]) -> float:
    """2차 가중 카파. 두 쪽 모두 한 단계만 써서 기대 불일치가 0이면 계산할 수 없다(nan)."""
    n = len(a)
    if n == 0:
        return math.nan
    observed = sum((x - y) ** 2 for x, y in zip(a, b, strict=True))
    count_a = {level: a.count(level) for level in LEVELS}
    count_b = {level: b.count(level) for level in LEVELS}
    expected = sum((i - j) ** 2 * count_a[i] * count_b[j] for i in LEVELS for j in LEVELS) / n
    return 1 - observed / expected if expected else math.nan


def ai_level(levels: Sequence[int]) -> int:
    return statistics.median_low(levels)


def group_runs(records: Iterable[Record]) -> dict[str, list[Record]]:
    runs: dict[str, list[Record]] = defaultdict(list)
    for record in sorted(records, key=lambda r: (r["id"], r["repeat"])):
        runs[record["id"]].append(record)
    return dict(runs)


def ai_levels(runs: Mapping[str, Sequence[Record]]) -> dict[str, dict[str, int]]:
    return {
        item_id: {c: ai_level([r["levels"][c] for r in records]) for c in CRITERIA}
        for item_id, records in runs.items()
    }


def agreement(
    ids: Iterable[str], predicted: Mapping[str, Levels], labels: Mapping[str, Levels]
) -> dict[str, float]:
    shared = [i for i in ids if i in predicted and i in labels]
    return {
        c: qwk([predicted[i][c] for i in shared], [labels[i][c] for i in shared]) for c in CRITERIA
    }


def rater_pairs(ids: Iterable[str], raters: Raters) -> list[Pair]:
    """답변마다 그 답변을 채점한 사람을 둘씩 짝짓는다.

    바깥 채점자는 묶음 하나만 채우므로 채점자 쌍마다 따로 구하면 겹치는 답변이 없을 수 있다.
    """
    return [
        pair
        for item_id in ids
        for pair in combinations([r[item_id] for r in raters.values() if item_id in r], 2)
    ]


def predicted_pairs(
    ids: Iterable[str], predicted: Mapping[str, Levels], raters: Raters
) -> list[Pair]:
    """판정을 그 답변을 채점한 사람 한 명 한 명과 짝짓는다(rater_pairs와 같은 방식)."""
    return [
        (predicted[item_id], r[item_id])
        for item_id in ids
        if item_id in predicted
        for r in raters.values()
        if item_id in r
    ]


def pairs_qwk(pairs: Sequence[Pair]) -> dict[str, float]:
    return {c: qwk([a[c] for a, _ in pairs], [b[c] for _, b in pairs]) for c in CRITERIA}


def within_one(pairs: Sequence[Pair]) -> dict[str, Tally]:
    """두 단계의 차이가 1 이하인 짝의 비율이다. 1과 3이 갈린 경우만 어긋남으로 센다."""
    tallies = {c: Tally() for c in CRITERIA}
    for a, b in pairs:
        for c in CRITERIA:
            tallies[c].add(abs(a[c] - b[c]) <= 1)
    return tallies


def human_agreement(ids: Iterable[str], raters: Raters) -> dict[str, float]:
    """같은 답변을 채점한 사람을 둘씩 짝지어 모은 QWK다."""
    return pairs_qwk(rater_pairs(ids, raters))


def length_levels(items: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, int]]:
    """답변 길이만 보고 짧은 1/3을 1, 긴 1/3을 3으로 주는 기준선이다.

    AI 일치도가 이 값과 비슷하면 내용이 아니라 길이로 판정하고 있을 수 있다.
    """
    ranked = sorted(items, key=lambda item: len(item["content"]))
    return {
        item["id"]: dict.fromkeys(CRITERIA, 1 + rank * 3 // len(ranked))
        for rank, item in enumerate(ranked)
    }


def consistency(runs: Mapping[str, Sequence[Record]], ids: Iterable[str]) -> dict[str, Tally]:
    """회차를 모두 채운 답변만 센다."""
    tallies = {c: Tally() for c in CRITERIA}
    for item_id in ids:
        records = runs.get(item_id, [])
        if len(records) < REPEATS:
            continue
        for c in CRITERIA:
            tallies[c].add(len({r["levels"][c] for r in records}) == 1)
    return tallies


def discrimination(
    variants: Iterable[Mapping[str, Any]], ai: Mapping[str, Levels]
) -> tuple[dict[str, Tally], dict[str, Tally]]:
    """변형 종류별로 (겨냥한 항목이 낮아진 쌍, 다른 항목도 바뀐 쌍)을 센다."""
    lowered: dict[str, Tally] = defaultdict(Tally)
    others: dict[str, Tally] = defaultdict(Tally)
    for variant in variants:
        original, changed = ai.get(variant["variantOf"]), ai.get(variant["id"])
        if original is None or changed is None:
            continue
        target = variant["targetCriterion"]
        lowered[variant["variantType"]].add(changed[target] < original[target])
        others[variant["variantType"]].add(
            any(changed[c] != original[c] for c in CRITERIA if c != target)
        )
    return dict(lowered), dict(others)


def robustness(variants: Iterable[Mapping[str, Any]], ai: Mapping[str, Levels]) -> dict[str, Tally]:
    same: dict[str, Tally] = defaultdict(Tally)
    for variant in variants:
        original, changed = ai.get(variant["variantOf"]), ai.get(variant["id"])
        if original is None or changed is None:
            continue
        same[variant["variantType"]].add(all(changed[c] == original[c] for c in CRITERIA))
    return dict(same)


def slices(
    items: Iterable[Mapping[str, Any]],
    ai: Mapping[str, Levels],
    labels: Mapping[str, Levels],
    key: str,
) -> dict[str, dict[str, Tally]]:
    """묶음마다 AI 단계가 합의 단계와 같은 비율이다. 묶음이 작아 QWK 대신 일치율을 쓴다."""
    groups: dict[str, dict[str, Tally]] = defaultdict(lambda: {c: Tally() for c in CRITERIA})
    for item in items:
        if item["id"] in ai and item["id"] in labels:
            for c in CRITERIA:
                groups[str(item[key])][c].add(ai[item["id"]][c] == labels[item["id"]][c])
    return dict(sorted(groups.items()))


def reason_for(records: Sequence[Record], criterion: str, level: int) -> str:
    """대표 단계를 준 첫 회차의 판정 이유다."""
    return str(next(r["reasons"][criterion] for r in records if r["levels"][criterion] == level))


def disagreements(
    items: Mapping[str, Mapping[str, Any]],
    runs: Mapping[str, Sequence[Record]],
    ai: Mapping[str, Levels],
    labels: Mapping[str, Levels],
) -> list[str]:
    def gap(item_id: str) -> int:
        return sum(abs(ai[item_id][c] - labels[item_id][c]) for c in CRITERIA)

    ranked = sorted((i for i in labels if i in ai and gap(i) > 0), key=lambda i: (-gap(i), i))
    lines: list[str] = []
    for item_id in ranked[:TOP_DISAGREEMENTS]:
        item = items[item_id]
        lines += [f"### {item_id}", "", f"- 질문: {item['question']}", f"- 답변: {item['content']}"]
        for c in CRITERIA:
            level = ai[item_id][c]
            if level != labels[item_id][c]:
                reason = reason_for(runs[item_id], c, level)
                lines.append(f"- `{c}` AI {level} / 사람 {labels[item_id][c]}: {reason}")
        lines.append("")
    return lines


def grounding_sheet(
    path: Path,
    originals: Sequence[Mapping[str, Any]],
    runs: Mapping[str, Sequence[Record]],
    ai: Mapping[str, Levels],
) -> Tally:
    """사람이 `근거` 칸에 예·아니오를 적는 시트다. 이미 있으면 덮어쓰지 않고 적은 값을 센다."""
    if not path.exists():
        scored = [item for item in originals if item["id"] in ai]
        sample = random.Random(GROUNDING_SEED).sample(scored, min(GROUNDING_SAMPLE, len(scored)))
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["id", "항목", "질문", "답변", "판정 단계", "판정 이유", "근거"])
            for item in sample:
                for c in CRITERIA:
                    level = ai[item["id"]][c]
                    reason = reason_for(runs[item["id"]], c, level)
                    writer.writerow(
                        [item["id"], c, item["question"], item["content"], level, reason, ""]
                    )
    tally = Tally()
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row["근거"].strip() in ("예", "아니오"):
                tally.add(row["근거"].strip() == "예")
    return tally


def fmt(value: float) -> str:
    return "-" if math.isnan(value) else f"{value:.2f}"


def table(header: Sequence[str], rows: Iterable[Sequence[object]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return lines + [""]


def check_versions(records: Sequence[Record]) -> Record:
    versions = {
        (
            r["datasetVersion"],
            r["promptVersion"]["scoreAnswer"],
            r["promptVersion"]["coverLetter"],
        )
        for r in records
    }
    if len(versions) != 1:
        raise SystemExit(f"버전이 다른 채점이 섞여 있다: {sorted(versions)}")
    if records[0]["datasetVersion"] != DATASET_VERSION:
        raise SystemExit(f"골든셋이 {DATASET_VERSION}로 바뀌어 이 채점과 비교할 수 없다")
    return records[0]


def pair_agreement(
    ids: Iterable[str], predicted: Mapping[str, Levels], raters: Raters
) -> dict[str, float]:
    """판정을 그 답변을 채점한 사람 한 명 한 명과 짝지어 모은 QWK다.

    사람끼리 일치도(human_agreement)와 같은 방식으로 짝을 지으므로, 합의 라벨 없이도
    AI가 사람끼리 맞는 만큼 사람과 맞는지 비교할 수 있다.
    """
    return pairs_qwk(predicted_pairs(ids, predicted, raters))


def total(levels: Levels) -> float:
    """답변 총점으로 쓰는 4항목 평균이다."""
    return statistics.mean(levels[c] for c in CRITERIA)


def correlation(x: Sequence[float], y: Sequence[float]) -> float:
    """피어슨 상관이다. 한쪽 값이 모두 같으면 계산할 수 없다(nan)."""
    try:
        return statistics.correlation(x, y)
    except statistics.StatisticsError:
        return math.nan


def ordering(items: Mapping[str, Mapping[str, Any]], totals: Mapping[str, float]) -> Tally:
    """의도 수준이 다른 두 답변 중 높은 쪽에 더 높은 총점을 준 짝의 비율이다."""
    tally = Tally()
    for high, low in combinations(sorted(totals), 2):
        if items[high]["intendedLevel"] < items[low]["intendedLevel"]:
            high, low = low, high
        if items[high]["intendedLevel"] != items[low]["intendedLevel"]:
            tally.add(totals[high] > totals[low])
    return tally


def summary_section(
    items: Mapping[str, Mapping[str, Any]],
    runs: Mapping[str, Sequence[Record]],
    ai: Mapping[str, Levels],
    raters: Raters,
) -> list[str]:
    """발표용 요약 지표다. 정의와 주의점은 docs/효용지표-결과.md에 있다."""
    ids = sorted(i for i in ai if any(i in r for r in raters.values()))
    if not ids:
        return ["사람 라벨이 아직 없어 계산하지 않았다.", ""]
    ai_close = within_one(predicted_pairs(ids, ai, raters))
    human_close = within_one(rater_pairs(ids, raters))

    ai_total = {i: statistics.mean(total(r["levels"]) for r in runs[i]) for i in ids}
    human_total = {i: statistics.mean(total(r[i]) for r in raters.values() if i in r) for i in ids}
    # 사람끼리는 2명 이상 채점한 답변에서 이름 순으로 앞의 두 사람을 비교한다
    first_two = [
        [total(raters[name][i]) for name in sorted(raters) if i in raters[name]][:2] for i in ids
    ]
    first_two = [pair for pair in first_two if len(pair) == 2]
    spread = [statistics.pstdev(total(r["levels"]) for r in runs[i]) for i in ids]
    ai_corr = correlation([ai_total[i] for i in ids], [human_total[i] for i in ids])
    human_corr = correlation([a for a, _ in first_two], [b for _, b in first_two])

    lines = [
        f"답변 {len(ids)}개. 정의와 주의점은 `docs/효용지표-결과.md`에 있다.",
        "",
        "1단계 이내 일치율(1과 3이 갈린 경우만 어긋남):",
        "",
        *table(
            ["항목", "AI↔사람", "사람↔사람"],
            [[f"`{c}`", ai_close[c], human_close[c]] for c in CRITERIA],
        ),
    ]
    lines += table(
        ["지표", "AI", "사람"],
        [
            [
                "답변 총점(4항목 평균) 상관",
                f"{fmt(ai_corr)} (사람 평균과)",
                f"{fmt(human_corr)} (두 사람끼리)",
            ],
            [
                "의도 수준이 높은 답에 더 높은 총점",
                ordering(items, ai_total),
                f"{ordering(items, human_total)} (사람 평균)",
            ],
            [
                f"총점 흔들림({REPEATS}번 채점의 표준편차 평균)",
                f"{statistics.mean(spread):.3f}점 (최대 {max(spread):.2f})",
                "-",
            ],
        ],
    )
    return lines


def reference_levels(
    ids: Iterable[str],
    raters: Mapping[str, Mapping[str, Levels]],
    consensus: Mapping[str, Levels],
) -> dict[str, Levels]:
    """묶음별 일치율과 불일치 답변에 쓸 사람 단계다.

    합의 라벨이 있으면 그 값을, 없으면 채점자 단계의 가운데 값(두 명이면 낮은 쪽)을 쓴다.
    """
    reference: dict[str, Levels] = {}
    for item_id in ids:
        if item_id in consensus:
            reference[item_id] = consensus[item_id]
            continue
        rated = [labels[item_id] for labels in raters.values() if item_id in labels]
        if rated:
            reference[item_id] = {c: ai_level([r[c] for r in rated]) for c in CRITERIA}
    return reference


def load_raters(labels_dir: Path) -> dict[str, dict[str, Levels]]:
    return {
        p.stem: json.loads(p.read_text(encoding="utf-8"))
        for p in sorted(labels_dir.glob("rater-*.json"))
    }


def agreement_section(
    originals: Sequence[Mapping[str, Any]],
    ai: Mapping[str, Levels],
    labels_dir: Path,
    raters: Raters,
) -> tuple[list[str], dict[str, Levels]]:
    if not raters:
        return ["사람 라벨이 아직 없어 계산하지 않았다.", ""], {}
    consensus_path = labels_dir / "consensus.json"
    consensus: dict[str, Levels] = (
        json.loads(consensus_path.read_text(encoding="utf-8")) if consensus_path.exists() else {}
    )
    ids = [item["id"] for item in originals if any(item["id"] in r for r in raters.values())]
    # 사람끼리 일치도는 2명 이상 채점한 답변에서만 나오므로, 사람 대비 비교는 같은 답변으로 한다
    double = [i for i in ids if sum(i in r for r in raters.values()) >= 2]
    ai_qwk = pair_agreement(ids, ai, raters)
    ai_double = pair_agreement(double, ai, raters)
    human = human_agreement(double, raters)
    baseline = pair_agreement(ids, length_levels(originals), raters)

    def absolute(c: str) -> str:
        return "-" if math.isnan(ai_qwk[c]) else ("달성" if ai_qwk[c] >= QWK_TARGET else "미달")

    def relative(c: str) -> str:
        if math.isnan(ai_double[c]) or math.isnan(human[c]) or human[c] <= 0:
            return "-"
        ratio = ai_double[c] / human[c]
        return f"{ratio:.0%} " + ("달성" if ratio >= HUMAN_RATIO_TARGET else "미달")

    rows = [
        [
            f"`{c}`",
            fmt(ai_qwk[c]),
            fmt(baseline[c]),
            absolute(c),
            fmt(ai_double[c]),
            fmt(human[c]),
            relative(c),
        ]
        for c in CRITERIA
    ]
    lines = [
        f"답변 {len(ids)}개(2명 이상 채점 {len(double)}개), 채점자 {len(raters)}명. "
        "AI와 길이 기준선은 그 답변을 채점한 사람 한 명 한 명과, 사람끼리는 같은 답변을 채점한 "
        "두 사람씩 짝지어 모은 QWK다. "
        f"목표는 AI ≥ {QWK_TARGET}(전체 답변)이고, 2명 이상 채점한 답변에서 "
        f"사람끼리의 {HUMAN_RATIO_TARGET:.0%} 이상이다.",
        "",
        *table(
            [
                "항목",
                "AI↔사람",
                "길이 기준선↔사람",
                f"≥ {QWK_TARGET}",
                "AI↔사람(2명 채점)",
                "사람↔사람",
                "사람 대비",
            ],
            rows,
        ),
    ]
    if consensus:
        shared = [i for i in ids if i in consensus]
        on_consensus = agreement(shared, ai, consensus)
        lines += [
            f"합의 라벨 {len(shared)}개와 비교한 AI QWK: "
            + ", ".join(f"`{c}` {fmt(on_consensus[c])}" for c in CRITERIA),
            "",
        ]
    return lines, reference_levels(ids, raters, consensus)


def report(path: Path, labels_dir: Path = LABELS_DIR) -> Path:
    records = read_records(path)
    if not records:
        raise SystemExit(f"{path}에 채점 기록이 없다")
    first = check_versions(records)
    items = {item["id"]: item for item in read_items()}
    runs = group_runs(records)
    ai = ai_levels(runs)
    originals = [item for item in items.values() if item["variantType"] is None]
    variants = [item for item in items.values() if item["variantType"] is not None]
    disc = [v for v in variants if v["variantType"] in DISCRIMINATION_TYPES]
    robust = [v for v in variants if v["variantType"] not in DISCRIMINATION_TYPES]

    models = sorted({m for r in records for m in r["modelVersion"]})
    days = sorted({r["scoredOn"] for r in records})
    lines = [
        f"# 신뢰도 측정 결과 ({path.stem})",
        "",
        *table(
            ["값", "내용"],
            [
                ["`datasetVersion`", first["datasetVersion"]],
                ["`promptVersion`", ", ".join(first["promptVersion"].values())],
                ["`modelVersion`", ", ".join(models)],
                ["채점 날짜", ", ".join(days)],
                ["채점 수", f"{len(records)} / {len(items) * REPEATS}"],
            ],
        ),
        "## 사람-AI 일치도(QWK)",
        "",
    ]
    raters = load_raters(labels_dir)
    agreement_lines, reference = agreement_section(originals, ai, labels_dir, raters)
    lines += agreement_lines
    lines += ["## 요약 지표", ""]
    lines += summary_section(items, runs, ai, raters)

    lines += ["## 반복 일관성", "", f"원본 중 {REPEATS}번 모두 채점된 답변.", ""]
    lines += table(
        ["항목", "모두 같음"],
        [[f"`{c}`", t] for c, t in consistency(runs, (item["id"] for item in originals)).items()],
    )

    lowered, others = discrimination(disc, ai)
    total = Tally(sum(t.hit for t in lowered.values()), sum(t.total for t in lowered.values()))
    lines += ["## 변별력", "", f"겨냥한 항목이 원본보다 낮아진 쌍: {total}", ""]
    lines += table(
        ["변형", "겨냥한 항목", "낮아짐", "다른 항목도 바뀜"],
        [
            [
                kind,
                f"`{next(v['targetCriterion'] for v in disc if v['variantType'] == kind)}`",
                tally,
                others[kind],
            ]
            for kind, tally in sorted(lowered.items())
        ],
    )

    same = robustness(robust, ai)
    total = Tally(sum(t.hit for t in same.values()), sum(t.total for t in same.values()))
    lines += ["## 강건성", "", f"4항목이 모두 원본과 같은 쌍: {total}", ""]
    lines += table(["변형", "모두 같음"], sorted(same.items()))

    if reference:
        note = "사람 단계는 합의 라벨, 없으면 채점자 단계의 가운데 값(두 명이면 낮은 쪽)이다."
        for title, key in (("질문 유형별", "questionType"), ("의도 단계별", "intendedLevel")):
            groups = slices(originals, ai, reference, key)
            lines += [f"## {title} 일치율", "", f"AI 단계가 사람 단계와 같은 비율. {note}", ""]
            lines += table(
                ["묶음", *(f"`{c}`" for c in CRITERIA)],
                [[name, *(row[c] for c in CRITERIA)] for name, row in groups.items()],
            )
        lines += [f"## 불일치가 큰 답변 {TOP_DISAGREEMENTS}개", "", note, ""]
        lines += disagreements(items, runs, ai, reference)

    sheet = path.with_name(f"{path.stem}-grounding.csv")
    grounded = grounding_sheet(sheet, originals, runs, ai)
    lines += [
        "## 이유 근거성",
        "",
        f"`{sheet.name}`의 `근거` 칸(예·아니오)을 센 값: {grounded}",
        "",
    ]

    out = path.with_suffix(".md")
    out.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"{out} 작성")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0] if __doc__ else None)
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run", help="GMS로 채점해 기록한다")
    run_parser.add_argument("--out", type=Path, help="이어서 채점할 기록 파일")
    run_parser.add_argument("--workers", type=int, default=WORKERS)
    report_parser = commands.add_parser("report", help="기록으로 지표를 계산한다")
    report_parser.add_argument("path", type=Path)
    args = parser.parse_args()

    if args.command == "run":
        logging.basicConfig(level=logging.INFO)
        client = GmsClient.from_settings(load_settings(read_env(ROOT_ENV)))
        out = args.out or RUNS_DIR / f"{date.today().isoformat()}-{SCORE_PROMPT_VERSION}.jsonl"
        run(out, gms_score_chat(lambda: client), workers=args.workers)
    else:
        report(args.path)


if __name__ == "__main__":
    main()
