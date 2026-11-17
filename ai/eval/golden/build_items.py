"""골든셋 답변(items.jsonl)과 블라인드 라벨링 시트를 만든다(효용지표 4.3·5.2).

- 자기소개서는 cover_letters.json, 질문과 답변은 questions.json에 둔다.
  질문은 자기소개서를 바탕으로 쓴 CS·프로젝트·인성 질문이고, 답변은 면접에서 말하듯 쓴 글이다.
- 변별력·강건성 변형(효용지표 4.4)은 시간이 되면 추가한다. 지금 items.jsonl에는 원본만 있다.
- id 순서가 직무와 질문 유형을 드러내므로 라벨링 시트에는 순서를 섞은 블라인드 번호만 쓰고,
  번호와 id의 대응은 blind_map.json에 따로 둔다. 바깥 채점자에게 보내는 Word 채점 문서도
  같은 번호와 순서를 쓴다.

실행(ai 폴더): uv run python -m eval.golden.build_items
"""

import csv
import json
import random
from collections.abc import Mapping
from pathlib import Path
from typing import Any

# 질문·답변을 고치면 올린다(효용지표 4.3). 버전이 다른 측정 결과는 비교하지 않는다
DATASET_VERSION = "golden-v2"
GOLDEN_DIR = Path(__file__).parent
LABELS_DIR = GOLDEN_DIR / "labels"
CRITERIA = ("JOB_FIT", "COVER_LETTER", "LOGIC", "DELIVERY")
DISCRIMINATION_TYPES = {"NO_ACTION", "NO_RESULT", "SHUFFLED", "CONTRADICT_CL", "VERBOSE"}
# 채점 문서(7·7·7·7·7·7·8개)마다 의도 수준 셋과 직무 셋 이상이 섞이도록 고른 시드다.
# 바꾸면 이미 보낸 채점 문서의 번호와 어긋난다
SHUFFLE_SEED = 846


def read_json(name: str) -> Any:
    return json.loads((GOLDEN_DIR / name).read_text(encoding="utf-8"))


def original_items() -> list[dict[str, Any]]:
    return [
        {
            "id": question["id"],
            "coverLetterId": question["coverLetterId"],
            "questionType": question["questionType"],
            "mode": "CHAT",
            "question": question["question"],
            "criteria": question["criteria"],
            "content": question["content"],
            "intendedLevel": question["intendedLevel"],
            "variantOf": None,
            "variantType": None,
            "targetCriterion": None,
        }
        for question in read_json("questions.json")["items"]
    ]


def cover_letter_text(cover_letter: Mapping[str, Any]) -> str:
    items = cover_letter["coverLetterItems"]
    return "\n\n".join(f"[{item['question']}]\n{item['answer']}" for item in items)


def write_label_sheet(items: list[dict[str, Any]]) -> None:
    cover_letters = read_json("cover_letters.json")
    targets = [item for item in items if item["variantType"] is None]
    random.Random(SHUFFLE_SEED).shuffle(targets)
    blind_map = {f"b{i:03d}": item["id"] for i, item in enumerate(targets, start=1)}

    LABELS_DIR.mkdir(exist_ok=True)
    # 엑셀에서 한글이 깨지지 않도록 BOM을 붙인다
    with (LABELS_DIR / "sheet.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["번호", "회사·직무", "자기소개서", "질문", "답변", *CRITERIA])
        for blind_id, item in zip(blind_map, targets, strict=True):
            cover_letter = cover_letters[item["coverLetterId"]]
            writer.writerow(
                [
                    blind_id,
                    f"{cover_letter['companyName']} · {cover_letter['jobTitle']}",
                    cover_letter_text(cover_letter),
                    item["question"],
                    item["content"],
                    *([""] * len(CRITERIA)),
                ]
            )
    (LABELS_DIR / "blind_map.json").write_text(
        json.dumps(blind_map, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def main() -> None:
    items = original_items()
    with (GOLDEN_DIR / "items.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for item in items:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    write_label_sheet(items)
    print(f"답변 {len(items)}개")


if __name__ == "__main__":
    main()
