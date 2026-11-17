import zipfile
from pathlib import Path

from eval.golden.build_items import CRITERIA
from eval.golden.collect_docs import read_doc

NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def paragraph(text: str) -> str:
    return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"


def table(*rows: list[str]) -> str:
    cells = ["".join(f"<w:tc>{paragraph(text)}</w:tc>" for text in row) for row in rows]
    return "<w:tbl>" + "".join(f"<w:tr>{row}</w:tr>" for row in cells) + "</w:tbl>"


def write_docx(path: Path, body: str) -> Path:
    with zipfile.ZipFile(path, "w") as docx:
        docx.writestr("word/document.xml", f"<w:document {NS}><w:body>{body}</w:body></w:document>")
    return path


def test_reads_score_table_under_each_answer_heading(tmp_path: Path) -> None:
    header = [f"직무 {c}" for c in CRITERIA]
    body = (
        paragraph("단계 기준")
        + table(["항목", "3 좋아요", "2 보통", "1 아쉬워요"], ["직무 적합", "a", "b", "c"])
        + paragraph("답변 1 · b001")
        + table(["자기소개서 글"])
        + table(header, ["3", "2점", " 1 ", "2"])
        + paragraph("답변 2 · b002")
        + table(header, ["", "", "", ""])
    )
    rows = read_doc(write_docx(tmp_path / "filled.docx", body))
    assert rows == {
        "b001": {"JOB_FIT": "3", "COVER_LETTER": "2", "LOGIC": "1", "DELIVERY": "2"},
        "b002": dict.fromkeys(CRITERIA, ""),
    }


def test_finds_table_with_edited_header_and_flags_missing_table(tmp_path: Path) -> None:
    # 채점자가 머리 칸의 영문 키를 일부 지워도 한글 항목 이름으로 표를 찾는다
    header = ["직무 적합 JOB_FIT", "자소서 검증 COVER_LETTER", "논리 LOGIC", "전달 DELIVER"]
    body = (
        paragraph("답변 1 · b001")
        + table(header, ["2", "3", "2", "2"])
        + paragraph("답변 2 · b002")
        + table(["자기소개서 글"])
    )
    rows = read_doc(write_docx(tmp_path / "edited.docx", body))
    assert rows["b001"] == {"JOB_FIT": "2", "COVER_LETTER": "3", "LOGIC": "2", "DELIVERY": "2"}
    assert rows["b002"] == dict.fromkeys(CRITERIA, "")
