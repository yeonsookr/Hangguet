"""바깥 채점자가 채워 돌려준 Word 문서를 라벨 파일로 바꾼다(효용지표 5.2).

채점 문서는 답변마다 「답변 n · b001」 제목 아래 4항목 표가 있고, 둘째 줄에 1·2·3을 적는다.
문서를 저장소에 두지 않도록(작성자 정보가 남는다) 경로를 받아 읽고 labels/<rater>.json만 쓴다.
검사는 collect_labels와 같다.

실행(ai 폴더): uv run python -m eval.golden.collect_docs rater-p01 <받은 문서.docx>
"""

import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from eval.golden.build_items import CRITERIA
from eval.golden.collect_labels import write_labels

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
ANSWER_HEADING = re.compile(r"답변 \d+ · (b\d{3})")
# 채점 표 머리 칸의 앞부분이다. 채점자가 머리 칸 끝(영문 키)을 지워도 알아보도록 둘 다 본다
LABELS = ("직무 적합", "자소서 검증", "논리", "전달")


def text_of(element: ElementTree.Element) -> str:
    paragraphs = element.iter(f"{W}p")
    return " ".join("".join(t.text or "" for t in p.iter(f"{W}t")) for p in paragraphs).strip()


def read_doc(path: Path) -> dict[str, dict[str, str]]:
    """제목 다음에 나오는 첫 채점 표의 둘째 줄을 그 답변의 단계로 읽는다.

    채점 표를 찾지 못한 답변은 빈 값으로 남겨 검사에서 걸리게 한다.
    """
    with zipfile.ZipFile(path) as docx:
        body = ElementTree.fromstring(docx.read("word/document.xml")).find(f"{W}body")
    rows: dict[str, dict[str, str]] = {}
    blind_id = None
    for element in body if body is not None else []:
        if element.tag == f"{W}p":
            if heading := ANSWER_HEADING.search(text_of(element)):
                blind_id = heading.group(1)
                rows[blind_id] = dict.fromkeys(CRITERIA, "")
        elif element.tag == f"{W}tbl" and blind_id:
            table = [
                [text_of(cell) for cell in row.iter(f"{W}tc")] for row in element.iter(f"{W}tr")
            ]
            header = table[0]
            if (
                len(table) == 2
                and len(header) == len(CRITERIA)
                and all(
                    h.startswith(label) or h.endswith(key)
                    for h, label, key in zip(header, LABELS, CRITERIA, strict=True)
                )
            ):
                # "3점"처럼 적어도 숫자만 읽는다. 숫자가 둘 이상이면 검사에서 걸린다
                rows[blind_id] = {
                    c: re.sub(r"\D", "", v) for c, v in zip(CRITERIA, table[1], strict=True)
                }
                blind_id = None
    return rows


if __name__ == "__main__":
    write_labels(sys.argv[1], read_doc(Path(sys.argv[2])))
