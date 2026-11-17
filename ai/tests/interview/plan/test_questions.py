from dataclasses import replace
from typing import Any

import pytest

from app.common.session import QUESTION_COUNT, Persona
from app.interview.plan.llm import PlanOutputError
from app.interview.plan.questions import (
    Question,
    build_question_messages,
    build_regenerate_messages,
    company_candidates,
    parse_questions,
    request_questions,
)
from app.worker.messages import AskedQuestion, Claim, ClaimType
from tests.interview.plan.fakes import JOB, FakeChat, question

# 다시 생성할 질문의 근거 주장이 틀린 이유(questions.claim_ids_problem)
REASON = "근거 주장(claimIds)이 주장 목록에 없는 id를 가리켰다"

CLAIMS = (
    Claim("c1", "주문 조회 응답 시간을 40% 줄였다", ClaimType.NUMBER, 4),
    Claim("c2", "캐시 계층을 설계했다", ClaimType.EXPERIENCE, 5),
)


def test_question_count_matches_spec() -> None:
    """AI 명세 2장: 질문은 seq 1~5로 정확히 5개다."""
    assert QUESTION_COUNT == 5


@pytest.mark.parametrize("persona", list(Persona))
def test_group_prompt_differs_only_in_question_count_and_company_links(persona: Persona) -> None:
    """그룹 면접(questionCount 2)은 질문 수와 회사 정보 연결 상한만 다르다(AI 명세 2장).

    개인 면접(plan-v9)과 그룹 면접(plan-group-v2)의 나머지 지침은 같다.
    """
    job = replace(JOB, persona=persona)
    personal = build_question_messages(job, CLAIMS)
    group = build_question_messages(replace(job, question_count=2), CLAIMS)

    assert group[1] == personal[1]
    assert group[0]["content"] == (
        personal[0]["content"]
        .replace("정확히 5개, seq는 1부터 5까지 하나씩", "정확히 2개, seq는 1부터 2까지 하나씩")
        .replace("주장이 5개보다 적으면", "주장이 2개보다 적으면")
        .replace("회사 정보가 주어지면 0~2개", "회사 정보가 주어지면 0~1개")
    )
    assert group[0]["content"] != personal[0]["content"]


def test_claims_show_item_of_sentence_or_nothing_when_unknown() -> None:
    """같은 문항의 주장만 함께 근거로 삼도록 주장마다 문항 번호를 전송한다(AI 명세 2장 STEP 02).

    문장 번호가 자기소개서 문장 수를 넘으면 문항을 알 수 없어 표시하지 않는다.
    """
    claims = (
        Claim("c1", "대용량 트래픽 서비스를 만들고 싶다", ClaimType.EXPERIENCE, 2),
        Claim("c2", "캐시 계층을 설계했다", ClaimType.EXPERIENCE, 5),
        Claim("c3", "장애 대응 기준을 세웠다", ClaimType.EXPERIENCE, 99),
    )

    user = build_question_messages(JOB, claims)[1]["content"]

    assert user.endswith(
        "[주장]\n"
        "c1 (EXPERIENCE, 문항 1, 문장 2) 대용량 트래픽 서비스를 만들고 싶다\n"
        "c2 (EXPERIENCE, 문항 2, 문장 5) 캐시 계층을 설계했다\n"
        "c3 (EXPERIENCE, 문장 99) 장애 대응 기준을 세웠다"
    )


def test_messages_list_claims_with_ids() -> None:
    messages = build_question_messages(JOB, CLAIMS)

    assert [m["role"] for m in messages] == ["system", "user"]
    assert "정확히 5개, seq는 1부터 5까지 하나씩" in messages[0]["content"]
    assert messages[1]["content"] == (
        "회사: ○○전자\n직무: 백엔드 개발자\n\n[주장]\n"
        "c1 (NUMBER, 문항 2, 문장 4) 주문 조회 응답 시간을 40% 줄였다\n"
        "c2 (EXPERIENCE, 문항 2, 문장 5) 캐시 계층을 설계했다"
    )


# 기준: AI 명세 2장 면접관별 인재상 기준(개발자 면접관 = 실무면접, 악마 면접관 = 임원면접)
ONLY_REVEALED = (
    "다음 기준 중 자기소개서에 드러난 것에 대해서만 묻고, 드러나지 않은 기준은 묻지 않는다"
)
PRACTICAL_CRITERIA = (
    "전문성·성장",
    "도전·혁신",
    "실행·성과",
    "고객·사용자 중심",
    "유연·적응·개방",
    "성실·정확·품질",
)
EXECUTIVE_CRITERIA = (
    "정직·윤리·공정",
    "책임·주도성",
    "협력·소통",
    "존중·배려",
    "글로벌·다양성 이해",
    "사회적 책임·공공성",
)
PRACTICAL_EXCLUDED = "라이브러리 내부 구현·수치나 명령어 암기·코드 작성은 요구하지 않는다"
PRESSURE_TONE = "질문 문장은 자기소개서 주장의 약점을 짚는 압박 어조로 작성"
NO_BELITTLING = "지원자를 비하하거나 단정하는 표현은 쓰지 않는다"
EXCLUDE_EXECUTIVE = f"- 임원면접 기준({', '.join(EXECUTIVE_CRITERIA)})은 묻지 않는다"
EXCLUDE_PRACTICAL = f"- 실무면접 기준({', '.join(PRACTICAL_CRITERIA)})은 묻지 않는다"
CLAIM_FROM_LIST = (
    "- claimIds: 질문이 근거로 삼은 주장의 id를 주장 목록에서 모두 그대로 작성한다(1개 이상). "
    "여러 주장을 함께 근거로 삼을 때는 같은 문항의 주장만 작성한다. "
    "문항이 다른 경험을 한 질문에 함께 전제하면 두 경험이 같은 일이라는, "
    "자기소개서에 없는 사실이 생기기 때문이다. "
)
REGENERATE_CLAIMS = (
    "- claimIds: 질문이 근거로 삼은 주장의 id를 주장 목록에서 그대로 작성한다(1개 이상). "
    "여러 주장을 함께 근거로 삼을 때는 같은 문항의 주장만 작성한다\n"
)
SPLIT_BY_CRITERIA = (
    "주장이 5개보다 적으면 같은 주장을 위 기준 중 다른 기준으로 나누어 다시 질문하고"
)


@pytest.mark.parametrize("persona", list(Persona))
def test_questions_use_only_given_claims(persona: Persona) -> None:
    """면접관 기준이 드러난 주장은 코드가 먼저 고르므로(AI 명세 2장 면접관별 주장 선택)
    질문 생성 모델에는 주어진 주장으로만 질문하게 하고 주장을 다시 고르게 하지 않는다.
    """
    system = build_question_messages(replace(JOB, persona=persona), CLAIMS)[0]["content"]

    assert CLAIM_FROM_LIST in system
    assert SPLIT_BY_CRITERIA in system
    assert '"claimIds": [str]' in system
    assert "targetClaims" not in system


@pytest.mark.parametrize("persona", list(Persona))
def test_regenerated_question_also_uses_claims_of_one_item(persona: Persona) -> None:
    """질문 하나를 다시 생성할 때도
    같은 문항의 주장만 함께 근거로 삼게 한다(AI 명세 2장 STEP 02).
    """
    system = build_regenerate_messages(replace(JOB, persona=persona), CLAIMS, 3, reason=REASON)[0][
        "content"
    ]

    assert REGENERATE_CLAIMS in system
    assert '"claimIds": [str]' in system


def system_prompts(persona: Persona) -> tuple[str, str]:
    """처음 생성과 질문 하나를 다시 생성할 때의 시스템 프롬프트를 반환한다."""
    job = replace(JOB, persona=persona)
    return (
        build_question_messages(job, CLAIMS)[0]["content"],
        build_regenerate_messages(job, CLAIMS, 3, reason=REASON)[0]["content"],
    )


@pytest.mark.parametrize("system", system_prompts(Persona.COFFEE_CHAT))
def test_coffee_chat_questions_use_practical_criteria(system: str) -> None:
    assert "이 면접은 실무면접이다" in system
    assert ONLY_REVEALED in system
    assert all(f"- {name}:" in system for name in PRACTICAL_CRITERIA)
    assert not any(f"- {name}:" in system for name in EXECUTIVE_CRITERIA)
    assert EXCLUDE_EXECUTIVE in system
    assert PRACTICAL_EXCLUDED in system


@pytest.mark.parametrize("system", system_prompts(Persona.DEVIL))
def test_devil_questions_use_executive_criteria(system: str) -> None:
    assert "이 면접은 임원면접이다" in system
    assert ONLY_REVEALED in system
    assert all(f"- {name}:" in system for name in EXECUTIVE_CRITERIA)
    assert not any(f"- {name}:" in system for name in PRACTICAL_CRITERIA)
    assert EXCLUDE_PRACTICAL in system
    assert PRESSURE_TONE in system
    assert NO_BELITTLING in system


DUCK_MIXED = "- 기술 경험과 태도·가치관 경험이 모두 드러나면 두 종류를 섞어 묻는다"
DUCK_TONE = (
    "질문 문장은 자기소개서에 작성한 경험을 편하게 설명할 수 있는 말투로 작성하고, "
    "약점을 짚는 압박 표현은 쓰지 않는다"
)


@pytest.mark.parametrize("system", system_prompts(Persona.DUCK))
def test_duck_questions_use_all_criteria_without_pressure(system: str) -> None:
    """오리 면접관은 자신감 연습이 목적이므로 12개 기준을 모두 쓰고 압박하지 않는다(AI 명세 2장)."""
    assert "이 면접은 자신감 연습 면접이다" in system
    assert ONLY_REVEALED in system
    assert all(f"- {name}:" in system for name in (*PRACTICAL_CRITERIA, *EXECUTIVE_CRITERIA))
    assert DUCK_MIXED in system
    assert DUCK_TONE in system
    assert PRACTICAL_EXCLUDED in system
    assert PRESSURE_TONE not in system
    assert "기준(" not in system


def test_parses_questions() -> None:
    content = {"questions": [question(1), {**question(2, "c2"), "content": " 캐시를 왜? "}]}

    assert parse_questions(content) == (
        Question(1, "1번 질문의 근거는 무엇인가?", "원인 분석 · 수치 근거", ("c1",)),
        Question(2, "캐시를 왜?", "원인 분석 · 수치 근거", ("c2",)),
    )


@pytest.mark.parametrize(
    ("claim_ids", "expected"),
    [
        ([" c2 ", "c1"], ("c2", "c1")),
        (["c1", "c2", "c1"], ("c1", "c2")),
        # 빈 목록은 출력 구조 오류가 아니라 결과 검증 단계가 다시 생성할 근거 주장 오류다
        ([], ()),
    ],
)
def test_parses_claim_ids_in_order_without_duplicates(
    claim_ids: list[str], expected: tuple[str, ...]
) -> None:
    content = {"questions": [{**question(1), "claimIds": claim_ids}]}

    assert parse_questions(content)[0].claim_ids == expected


def test_parse_keeps_count_and_seq_as_received() -> None:
    """질문 수와 seq는 결과 검증 단계가 검사하므로 형식 검사에서는 그대로 유지한다."""
    content = {"questions": [question(seq) for seq in (9, 9, 0)]}

    assert [q.seq for q in parse_questions(content)] == [9, 9, 0]


@pytest.mark.parametrize(
    "content",
    [
        {},
        {"questions": {"seq": 1}},
        {"questions": ["질문"]},
        {"questions": [question("1")]},
        {"questions": [question(True)]},
        {"questions": [question(1.0)]},
        {"questions": [{**question(1), "content": " "}]},
        {"questions": [{**question(1), "criteria": None}]},
        {"questions": [{key: v for key, v in question(1).items() if key != "claimIds"}]},
        {"questions": [{**question(1), "claimIds": "c1"}]},
        {"questions": [{**question(1), "claimIds": [1]}]},
        {"questions": [{**question(1), "claimIds": [" "]}]},
        {"questions": [question(1), "질문"]},
    ],
)
def test_broken_question_is_output_error(content: dict[str, Any]) -> None:
    with pytest.raises(PlanOutputError):
        parse_questions(content)


# 기준: AI 명세 2장 askedQuestions(같은 지원서·같은 면접관의 면접에서 출제한 보관함 질문)
ASKED_JOB = replace(
    JOB,
    asked_questions=(
        AskedQuestion("응답 시간을 40% 줄인 과정은?", ("c1",)),
        AskedQuestion("캐시 계층의 구조는?", ("c1", "c2")),
    ),
)
ASKED_SECTION = (
    "[이미 출제한 질문]\n"
    "- (c1) 응답 시간을 40% 줄인 과정은?\n"
    "- (c1, c2) 캐시 계층의 구조는?\n"
    "위 질문과 같은 질문은 만들지 않는다. "
    "같은 주장이라도 위 질문과 다른 기준이나 다른 측면을 묻는 질문은 만든다"
)


def test_question_messages_list_asked_questions_not_to_repeat() -> None:
    """출제한 질문과 같은 질문은 만들지 않고, 같은 주장을 다른 측면으로 묻는 질문은 만든다."""
    user = build_question_messages(ASKED_JOB, CLAIMS)[1]["content"]

    assert user.endswith(ASKED_SECTION)


def test_regenerate_messages_also_list_asked_questions() -> None:
    """질문 하나를 다시 생성할 때도 출제한 질문과 같은 질문을 만들지 않게 한다."""
    user = build_regenerate_messages(ASKED_JOB, CLAIMS, 3, reason=REASON)[1]["content"]

    assert ASKED_SECTION in user


def test_question_messages_without_asked_questions_have_no_section() -> None:
    user = build_question_messages(JOB, CLAIMS)[1]["content"]

    assert "[이미 출제한 질문]" not in user


def test_request_questions_calls_gms_once_and_keeps_model() -> None:
    chat = FakeChat([{"questions": [question(s) for s in range(1, 6)]}])

    result = request_questions(chat, JOB, CLAIMS)

    assert chat.calls == [build_question_messages(JOB, CLAIMS)]
    assert [q.seq for q in result.questions] == [1, 2, 3, 4, 5]
    assert result.model == "gms-served"


# 기준: AI 명세 2장 회사 카드 사용
# (악마 면접관은 인재상, 개발자 면접관은 사업 방향·시장, 오리 면접관은 둘 다)
CARD: dict[str, Any] = {
    "talent": [
        {
            "title": "해결",
            "details": ["스스로 문제를 정의하고 해결한다"],
            "criterion": "실행·성과",
        }
    ],
    "direction": [{"summary": "해외 결제 확대", "ncs_subcategories": ["응용SW엔지니어링"]}],
    "market": [],
}
# 회사 인재상 항목은 분류값과 인재상 기준이 같은 주장(c1)과만 연결할 수 있고,
# 항목 줄에 그 주장을 함께 작성한다
CLASSIFIED_CLAIMS = (
    Claim("c1", "주문 조회 응답 시간을 40% 줄였다", ClaimType.NUMBER, 4, ("실행·성과",)),
    Claim("c2", "캐시 계층을 설계했다", ClaimType.EXPERIENCE, 5, ("전문성·성장",)),
)
COMPANY_RULES = {
    Persona.DEVIL: "- [회사 인재상]이 주어지면 자소서 주장을 회사 인재상과 연결해 묻는다",
    Persona.COFFEE_CHAT: (
        "- [회사 사업 방향·시장]이 주어지면 경험과 이어지는 경우에만 "
        "경험을 회사 사업 방향·시장과 연결해 묻는다"
    ),
    Persona.DUCK: (
        "- [회사 인재상]이나 [회사 사업 방향·시장]이 주어지면 "
        "자소서 경험과 이어지는 경우에만 회사 정보와 연결해 묻는다"
    ),
}
RECENT_RULES = {
    Persona.DEVIL: (
        "- [회사 최근 이슈]가 주어지면 자소서 주장과 이어지는 경우 "
        "그 이슈에 대한 지원자의 판단을 묻는다"
    ),
    Persona.COFFEE_CHAT: (
        "- [회사 최근 이슈]가 주어지면 경험과 이어지는 경우에만 사업 관련 이슈와 연결해 묻는다"
    ),
    Persona.DUCK: "- [회사 최근 이슈]가 주어지면 경험과 이어지는 경우에만 이슈와 연결해 묻는다",
}
NO_INVENTED_COMPANY = "주어지지 않은 회사 정보를 전제로 묻지 않는다"
COMPANY_SECTIONS = {
    Persona.DEVIL: (
        "[회사 인재상]\nco1 해결: 스스로 문제를 정의하고 해결한다 (연결 가능한 주장: c1)\n\n"
        "[주장]\n"
    ),
    Persona.COFFEE_CHAT: "[회사 사업 방향·시장]\nco1 사업 방향: 해외 결제 확대\n\n[주장]\n",
    # 오리 면접관은 두 구역을 모두 사용하고 번호를 이어서 매긴다
    Persona.DUCK: (
        "[회사 인재상]\nco1 해결: 스스로 문제를 정의하고 해결한다 (연결 가능한 주장: c1)\n\n"
        "[회사 사업 방향·시장]\nco2 사업 방향: 해외 결제 확대\n\n[주장]\n"
    ),
}
# 백엔드 개발자의 NCS 세분류(응용SW엔지니어링·SW아키텍처·DB엔지니어링) 능력단위
BACKEND_UNITS = "\n\n[직무 능력단위]\n요구사항 확인, 데이터 입출력 구현, 통합 구현, "


@pytest.mark.parametrize("persona", list(Persona))
def test_company_card_is_sent_for_interviewer(persona: Persona) -> None:
    """처음 생성과 질문 하나를 다시 생성할 때 모두 면접관의 회사 정보 지침을 전송하고,
    처음 생성에는 면접관이 사용할 회사 항목을 전송한다.
    """
    job = replace(JOB, persona=persona, company_card=CARD)

    for messages in (
        build_question_messages(job, CLASSIFIED_CLAIMS),
        build_regenerate_messages(job, CLASSIFIED_CLAIMS, 3, reason=REASON),
    ):
        assert COMPANY_RULES[persona] in messages[0]["content"]
        assert RECENT_RULES[persona] in messages[0]["content"]
        assert NO_INVENTED_COMPANY in messages[0]["content"]
    assert (
        COMPANY_SECTIONS[persona] in build_question_messages(job, CLASSIFIED_CLAIMS)[1]["content"]
    )


def test_regenerating_unlinked_question_sends_no_company_items() -> None:
    """회사 정보와 연결하지 않은 질문을 다시 생성할 때는 회사 항목을 전송하지 않는다."""
    job = replace(JOB, persona=Persona.DUCK, company_card=CARD)

    user = build_regenerate_messages(job, CLASSIFIED_CLAIMS, 3, reason=REASON)[1]["content"]

    assert "[회사" not in user
    assert user.endswith(
        "3번 질문. 이전 질문의 근거 주장(claimIds)이 주장 목록에 없는 id를 가리켰다. "
        "회사 정보와 연결하지 않는다."
    )


def test_regenerating_linked_question_sends_only_that_company_item() -> None:
    """회사 항목과 연결한 질문을 다시 생성할 때는 그 항목만 전송하고 그 항목과 연결하게 한다."""
    job = replace(JOB, persona=Persona.DUCK, company_card=CARD)
    item = company_candidates(job, CLASSIFIED_CLAIMS)[1]

    user = build_regenerate_messages(job, CLASSIFIED_CLAIMS, 3, item, reason=REASON)[1]["content"]

    assert user.startswith(
        f"회사: {JOB.company_name}\n직무: {JOB.job_title}\n\n"
        "[회사 사업 방향·시장]\nco2 사업 방향: 해외 결제 확대\n\n[주장]\n"
    )
    assert user.endswith(
        "3번 질문. 이전 질문의 근거 주장(claimIds)이 주장 목록에 없는 id를 가리켰다. "
        "회사 항목 co2와 연결해 질문한다."
    )


@pytest.mark.parametrize("persona", list(Persona))
def test_every_interviewer_receives_recent_issues_with_article_date(persona: Persona) -> None:
    """세 면접관 모두 최근 이슈를 사용하고, 언제의 이슈인지 기사 날짜를 함께 전송한다."""
    recent = {"summary": "결제 지연 장애 재발 방지책 발표", "published": "2026-11-03"}
    card = {"recent": [{**recent, "ncs_subcategories": ["응용SW엔지니어링"]}]}
    job = replace(JOB, persona=persona, company_card=card)

    user = build_question_messages(job, CLASSIFIED_CLAIMS)[1]["content"]

    assert "[회사 최근 이슈]\nco1 2026-11-03: 결제 지연 장애 재발 방지책 발표\n\n[주장]\n" in user


@pytest.mark.parametrize("persona", list(Persona))
def test_question_messages_end_with_job_competency_units(persona: Persona) -> None:
    """회사 항목이 지원 직무가 담당할 상황인지 판단하도록 직무 능력단위를 함께 전송한다."""
    job = replace(JOB, persona=persona, company_card=CARD)

    user = build_question_messages(job, CLASSIFIED_CLAIMS)[1]["content"]

    assert BACKEND_UNITS in user
    assert user.endswith("SQL활용, SQL응용, SQL작성")


def test_regenerate_messages_do_not_send_job_competency_units() -> None:
    """질문 하나를 다시 생성할 때는 회사 항목을 연결하지 않으므로 능력단위를 전송하지 않는다."""
    job = replace(JOB, company_card=CARD)

    user = build_regenerate_messages(job, CLASSIFIED_CLAIMS, 3, reason=REASON)[1]["content"]

    assert "[직무 능력단위]" not in user


@pytest.mark.parametrize(
    ("card", "job_title"),
    [
        # 분류값을 추가하기 전에 만든 카드
        pytest.param(
            {"direction": [{"summary": "해외 결제 확대"}]}, "백엔드 개발자", id="unclassified"
        ),
        # 직무 묶음에 해당하지 않는 직무명
        pytest.param(CARD, "마케팅", id="job-without-subcategory"),
    ],
)
def test_no_company_section_or_units_without_candidates(card: Any, job_title: str) -> None:
    job = replace(JOB, company_card=card, job_title=job_title)

    user = build_question_messages(job, CLASSIFIED_CLAIMS)[1]["content"]

    assert user == (
        f"회사: ○○전자\n직무: {job_title}\n\n[주장]\n"
        "c1 (NUMBER, 문항 2, 문장 4) 주문 조회 응답 시간을 40% 줄였다\n"
        "c2 (EXPERIENCE, 문항 2, 문장 5) 캐시 계층을 설계했다"
    )


@pytest.mark.parametrize("persona", list(Persona))
def test_no_company_section_without_card(persona: Persona) -> None:
    job = replace(JOB, persona=persona)

    user = build_question_messages(job, CLAIMS)[1]["content"]

    assert user == (
        "회사: ○○전자\n직무: 백엔드 개발자\n\n[주장]\n"
        "c1 (NUMBER, 문항 2, 문장 4) 주문 조회 응답 시간을 40% 줄였다\n"
        "c2 (EXPERIENCE, 문항 2, 문장 5) 캐시 계층을 설계했다"
    )


# 모든 면접관은 경험과 이어지지 않으면 회사 정보와 연결하지 않아도 된다(AI 명세 2장, 0~2개)
COMPANY_ITEM_RULE = (
    "질문만 회사 정보와 연결하고, 연결한 질문에는 연결한 회사 항목 번호를 그대로 작성한다. "
    "인재상 항목은 괄호에 적힌 주장과만 연결하고, "
    "회사 항목이 경험과 이어지지 않으면 연결하지 않는다. "
    "질문 내용이 회사 정보를 다루지 않으면 연결하지 않는다"
)


@pytest.mark.parametrize("persona", list(Persona))
def test_questions_name_linked_company_item(persona: Persona) -> None:
    system = build_question_messages(replace(JOB, persona=persona), CLAIMS)[0]["content"]
    rule = f"- companyItem: 회사 정보가 주어지면 0~2개 {COMPANY_ITEM_RULE}"

    assert rule in system
    assert '"companyItem": str' in system


@pytest.mark.parametrize(
    ("value", "expected"), [(..., None), (None, None), ("", None), (" ", None), (" co1 ", "co1")]
)
def test_company_item_is_optional(value: Any, expected: str | None) -> None:
    item = question(1) if value is ... else {**question(1), "companyItem": value}

    assert parse_questions({"questions": [item]})[0].company_item == expected


def test_company_item_that_is_not_text_is_output_error() -> None:
    content = {"questions": [{**question(1), "companyItem": 1}]}
    with pytest.raises(PlanOutputError):
        parse_questions(content)


# 기준: AI 명세 2장 회사 카드 사용(연결 항목별 질문 형식)
FORMAT_RULES = (
    "- 질문 형식: [회사 인재상] 항목과 연결한 질문과 회사 정보와 연결하지 않은 질문은 "
    "과거 경험 질문이다. 자소서 경험에서 본인이 한 행동과 그 결과를 묻는다. "
    "[회사 사업 방향·시장]·[회사 최근 이슈] 항목과 연결한 질문은 가정 상황 질문이다. "
    "회사 항목의 원문을 인용해 상황을 제시하고, "
    "자소서 경험의 방법을 그 상황에 어떻게 적용할지 묻는다\n"
    "- 회사 항목과 연결한 질문의 문장에는 그 항목의 내용이 들어가야 한다\n"
    "- 회사의 사건을 기준으로 지원자 경험이 충분한지 평가하는 질문과 "
    "회사 내부 사정을 알아야 답할 수 있는 질문은 하지 않는다\n"
)


@pytest.mark.parametrize("persona", list(Persona))
def test_question_format_depends_on_linked_company_item(persona: Persona) -> None:
    """처음 생성과 질문 하나를 다시 생성할 때 모두 연결 항목별 질문 형식을 지시한다."""
    job = replace(JOB, persona=persona)

    for messages in (
        build_question_messages(job, CLAIMS),
        build_regenerate_messages(job, CLAIMS, 3, reason=REASON),
    ):
        assert FORMAT_RULES in messages[0]["content"]


# 기준: AI 명세 2장 회사 카드 사용(회사 연결 질문의 채점 기준)
CRITERIA_RULES = (
    "- 회사 항목과 연결한 질문의 criteria에는 그 항목의 내용을 좋은 답변이 갖춰야 할 내용으로 "
    "포함한다. 지원자가 회사 이름이나 회사 항목을 직접 말하도록 요구하지 않는다. "
    "회사 이름·제품명이나 '회사 사업 방향' 같은 표현 없이, 항목의 내용을 답변이 다룰 상황으로 "
    "작성한다(예: 배송·결제 속도가 경쟁 요소인 상황의 문제 정의 · 적용 방법과 이유 · 확인 방법)\n"
)


@pytest.mark.parametrize("persona", list(Persona))
def test_linked_question_criteria_include_company_item(persona: Persona) -> None:
    """처음 생성과 질문 하나를 다시 생성할 때 모두 회사 연결 질문의 채점 기준을 지시한다."""
    job = replace(JOB, persona=persona)

    for messages in (
        build_question_messages(job, CLAIMS),
        build_regenerate_messages(job, CLAIMS, 3, reason=REASON),
    ):
        assert CRITERIA_RULES in messages[0]["content"]
