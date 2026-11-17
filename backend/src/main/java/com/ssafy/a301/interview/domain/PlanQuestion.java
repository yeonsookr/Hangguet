package com.ssafy.a301.interview.domain;

import com.fasterxml.jackson.annotation.JsonCreator;
import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;
import java.util.List;
import java.util.Map;

/**
 * 면접 플랜의 질문 하나(interview_plans.questions 원소). AI 명세 2장 형식이며 AI가 필드를 더해도 읽을 수 있게 모르는 필드는 무시한다.
 *
 * @param seq 질문 순서 1~5
 * @param content 질문 내용
 * @param criteria 이 질문의 채점 기준
 * @param claimIds 질문이 근거로 삼은 자소서 주장 id 목록. 모두 같은 문항의 주장이다(AI 명세 2장)
 * @param companyItem 질문을 연결한 회사 항목. section(카드 칸 이름)과 그 카드 항목의 칸을 이름 그대로 담는다. 연결하지 않은 질문과 이 필드를 더하기
 *     전에 만든 플랜은 null이다(AI 명세 2장)
 * @param poolItemId 보관함에서 배정한 질문이면 그 보관함 질문 id. 출제하면(question.started) 이 값으로 사용 처리한다(BE 설계 5.2).
 *     AI가 보낸 질문(plan.completed)과 그룹 면접 · 보관함 전에 만든 플랜은 null이다
 */
@JsonIgnoreProperties(ignoreUnknown = true)
public record PlanQuestion(
        int seq,
        String content,
        String criteria,
        List<String> claimIds,
        Map<String, Object> companyItem,
        Long poolItemId) {

    /**
     * plan.completed와 저장된 플랜을 읽는다. claimIds가 없으면 주장 id 하나(claimId)를 1개짜리 목록으로 읽는다. claimIds로 변경하기
     * 전의 AI가 전송한 결과와 그 전에 저장한 플랜도 읽기 위함이다(AI 명세 2장 전환 호환).
     */
    @JsonCreator
    public static PlanQuestion of(
            @JsonProperty("seq") int seq,
            @JsonProperty("content") String content,
            @JsonProperty("criteria") String criteria,
            @JsonProperty("claimIds") List<String> claimIds,
            @JsonProperty("claimId") String claimId,
            @JsonProperty("companyItem") Map<String, Object> companyItem,
            @JsonProperty("poolItemId") Long poolItemId) {
        List<String> ids = claimIds == null && claimId != null ? List.of(claimId) : claimIds;
        return new PlanQuestion(seq, content, criteria, ids, companyItem, poolItemId);
    }
}
