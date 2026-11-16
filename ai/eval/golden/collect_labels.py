"""채점자가 채운 라벨링 시트를 라벨 파일로 바꾼다(효용지표 4.3).

labels/rater-a.csv(sheet.csv를 복사해 채운 파일)를 읽어
블라인드 번호를 골든셋 id로 되돌리고 labels/rater-a.json에 쓴다.
바깥 채점자는 시트를 나눠 맡으므로 일부 행만 있어도 된다.
있는 행에 비었거나 1~3 밖인 칸이 있으면 쓰지 않고 실패한다.

실행(ai 폴더): uv run python -m eval.golden.collect_labels rater-a
"""

import csv
import json
import sys
from collections.abc import Mapping
from pathlib import Path

from eval.golden.build_items import CRITERIA, LABELS_DIR


def read_csv(path: Path) -> dict[str, dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {row["번호"]: {c: row[c] for c in CRITERIA} for row in csv.DictReader(f)}


def write_labels(rater: str, rows: Mapping[str, Mapping[str, str]]) -> None:
    """블라인드 번호별 단계를 검사해 labels/<rater>.json에 쓴다."""
    blind_map: dict[str, str] = json.loads(
        (LABELS_DIR / "blind_map.json").read_text(encoding="utf-8")
    )
    labels: dict[str, dict[str, int]] = {}
    errors: list[str] = []
    for blind_id, row in rows.items():
        levels: dict[str, int] = {}
        for criterion in CRITERIA:
            value = row[criterion].strip()
            if value not in ("1", "2", "3"):
                errors.append(f"{blind_id} {criterion}: '{value}'")
                continue
            levels[criterion] = int(value)
        labels[blind_map[blind_id]] = levels
    if not labels:
        errors.append("채운 행이 없다")
    if errors:
        sys.exit(f"{rater} 라벨을 확인하세요\n" + "\n".join(errors))
    (LABELS_DIR / f"{rater}.json").write_text(
        json.dumps(dict(sorted(labels.items())), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"{rater}: {len(labels)}/{len(blind_map)}개")


def main(rater: str) -> None:
    write_labels(rater, read_csv(LABELS_DIR / f"{rater}.csv"))


if __name__ == "__main__":
    main(sys.argv[1])
