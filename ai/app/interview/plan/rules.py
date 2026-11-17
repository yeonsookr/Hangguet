"""질문 생성 작업의 규칙 값.

문장 순번과 질문 수 규칙은 AI 명세 2장을 따르고,
주장 수처럼 AI 내부에서만 쓰는 값도 이 파일에만 둔다.
"""

import re
from collections.abc import Mapping

from app.common.session import GROUP_PERSONAL_QUESTION_COUNT, QUESTION_COUNT

# AI 명세 2장: 자소서 문장 순번(sentenceNo).
# 비어 있지 않은 줄마다 나누고,
# 줄 안에서는 한글·영문·닫는 괄호·%·따옴표 뒤의 마침표·물음표·느낌표 다음 공백에서 나눈다.
# 마침표·물음표·느낌표 뒤에 닫는 따옴표·괄호가 이어져도 같다.
# 숫자 뒤 마침표는 「1. 지원 동기」 같은 번호이므로 나누지 않는다.
# 문항 질문도 같은 규칙으로 나눠 답변 앞에 포함하고 순번은 1부터 시작한다.
# 다른 파트가 같은 규칙으로 문장을 찾을 수 있도록 판단이 필요 없는 형식 규칙만 사용한다.
SENTENCE_BREAK = re.compile(
    r"(?:(?<=[가-힣A-Za-z)%\"'”’][.?!])|(?<=[가-힣A-Za-z][.?!][\"'”’)]))\s+"
)

# 주장 추출에서 사용하는 주장 수.
# 질문 5개를 생성할 때 선택할 후보가 충분하고
# 프롬프트가 지나치게 길어지지 않는 범위로 정한 AI 내부 값이다.
# 상한을 넘으면 실패로 처리하지 않고 앞의 MAX_CLAIMS개만 사용한다(claims.parse_claims)
MIN_CLAIMS = 1
MAX_CLAIMS = 10

# AI 명세 2장 STEP 01: 주장마다 드러난 인재상 기준 이름을 0~2개 담는다(talentCriteria)
MAX_TALENT_CRITERIA_PER_CLAIM = 2

# AI 명세 2장: 주장 수가 질문 수와 다르면 질문 수(PlanJob.question_count)를 우선한다.
# 면접관 기준이 드러난 주장이 적으면 같은 주장을 다른 기준으로 나누어 다시 질문하고,
# 주장이 많으면 검증 가치가 큰 주장을 선택하게 한다(questions.question_system).

# AI 명세 2장 회사 카드 사용: 회사 정보와 연결하는 질문은 모든 면접관
# 질문 5개(개인 면접) 중 0~2개, 질문 2개(그룹 면접) 중 0~1개다.
# 나머지 질문은 자소서 주장 검증에 집중하도록 질문 수별로 상한을 정한다.
# 하한 없이도 연결 후보가 있으면 연결하므로 하한은 두지 않는다(2026-11-10 GMS 실측)
COMPANY_LINKED_MAX: Mapping[int, int] = {QUESTION_COUNT: 2, GROUP_PERSONAL_QUESTION_COUNT: 1}

# AI 명세 2장: 질문의 근거 주장(claimIds)이 비어 있거나, 없는 주장을 가리키거나,
# 서로 다른 문항의 주장을 함께 담으면 그 질문만 1회 다시 생성한다
CLAIM_ID_REGENERATIONS = 1

# AI 명세 2장: STEP 01(주장 추출)이 끝나면 plan.progress(50)를 전송한다
PROGRESS_AFTER_CLAIMS = 50
