package com.ssafy.a301.interview.service;

import com.ssafy.a301.application.domain.Application;
import com.ssafy.a301.application.domain.ApplicationClaim;
import com.ssafy.a301.application.repository.ApplicationClaimRepository;
import com.ssafy.a301.application.repository.ApplicationRepository;
import com.ssafy.a301.common.time.KoreaTime;
import com.ssafy.a301.interview.domain.AiJob;
import com.ssafy.a301.interview.domain.AiJobType;
import com.ssafy.a301.interview.domain.Answer;
import com.ssafy.a301.interview.domain.AnswerSpeech;
import com.ssafy.a301.interview.domain.InterviewPlan;
import com.ssafy.a301.interview.domain.InterviewQuestion;
import com.ssafy.a301.interview.domain.InterviewSession;
import com.ssafy.a301.interview.domain.PlanClaim;
import com.ssafy.a301.interview.domain.Recording;
import com.ssafy.a301.interview.domain.RecordingSegment;
import com.ssafy.a301.interview.domain.SessionStatus;
import com.ssafy.a301.interview.repository.AnswerRepository;
import com.ssafy.a301.interview.repository.InterviewPlanRepository;
import com.ssafy.a301.interview.repository.InterviewQuestionRepository;
import com.ssafy.a301.interview.repository.InterviewSessionRepository;
import com.ssafy.a301.interview.repository.QuestionPoolItemRepository;
import com.ssafy.a301.interview.room.InterviewRoom;
import java.time.OffsetDateTime;
import java.time.format.DateTimeFormatter;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;
import org.springframework.stereotype.Component;

/**
 * Outbox 작업을 AI 작업 메시지로 만든다(AI 명세 1.3·2~4장). AI는 DB를 읽지 않으므로 작업에 필요한 내용을 모두 담는다. 트랜잭션 안에서 부른다(지연
 * 로딩). 답변 음성 위치는 API 명세 B-19가 정해지면 더한다.
 */
@Component
public class AiJobMessages {
    private static final String PERSONA = "persona";
    private static final String COVER_LETTER_ITEMS = "coverLetterItems";
    private static final DateTimeFormatter MILLIS =
            DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss.SSSXXX");

    private final InterviewSessionRepository sessions;
    private final InterviewPlanRepository plans;
    private final AnswerRepository answers;
    private final InterviewQuestionRepository questions;
    private final ApplicationRepository applications;
    private final ApplicationClaimRepository applicationClaims;
    private final QuestionPoolItemRepository poolItems;

    public AiJobMessages(
            InterviewSessionRepository sessions,
            InterviewPlanRepository plans,
            AnswerRepository answers,
            InterviewQuestionRepository questions,
            ApplicationRepository applications,
            ApplicationClaimRepository applicationClaims,
            QuestionPoolItemRepository poolItems) {
        this.sessions = sessions;
        this.plans = plans;
        this.answers = answers;
        this.questions = questions;
        this.applications = applications;
        this.applicationClaims = applicationClaims;
        this.poolItems = poolItems;
    }

    /** 작업에 쓸 지원서·면접·플랜·답변이 없으면 IllegalStateException(보낼 수 없는 작업) */
    public Map<String, Object> of(AiJob job) {
        if (job.getJobType() == AiJobType.EXTRACT_CLAIMS) {
            return extractClaims(job);
        }
        InterviewSession session =
                sessions.findById(job.getSessionId()).orElseThrow(() -> missing(job, "면접"));
        Map<String, Object> message = header(job, "sessionId", job.getSessionId());
        switch (job.getJobType()) {
            case PLAN -> putPlan(message, session);
            case SCORE_ANSWER -> putScoreAnswer(message, job, session);
            case EVALUATE -> putEvaluate(message, job, session);
            case MERGE_RECORDING -> putMergeRecording(message, session);
            default -> throw new IllegalStateException("메시지를 만들 수 없는 작업 종류: " + job.getJobType());
        }
        return message;
    }

    // 공통 필드(AI 명세 1.3). 주장 추출은 면접이 아니라 지원서 단위라 sessionId 대신 applicationId를 담는다
    private static Map<String, Object> header(AiJob job, String targetKey, Long targetId) {
        Map<String, Object> message = new LinkedHashMap<>();
        message.put("jobType", job.getJobType().name());
        message.put("jobId", job.getId().toString());
        message.put(targetKey, targetId);
        // Outbox에 넣은 시각. AI도 최대 대기 시간을 여기부터 센다(AI 명세 1.3·5장)
        message.put(
                "requestedAt",
                job.getCreatedAt()
                        .atZoneSameInstant(KoreaTime.ZONE)
                        .format(DateTimeFormatter.ISO_OFFSET_DATE_TIME));
        return message;
    }

    // AI 명세 2장 STEP 01. 주장 추출은 회사명 · 직무 · 자기소개서만 쓴다
    private Map<String, Object> extractClaims(AiJob job) {
        Application application =
                applications
                        .findById(job.getApplicationId())
                        .orElseThrow(
                                () ->
                                        new IllegalStateException(
                                                "지원서가 없어 AI 작업을 보낼 수 없다: " + job.getId()));
        Map<String, Object> message = header(job, "applicationId", job.getApplicationId());
        message.put("companyName", application.getCompanyName());
        message.put("jobTitle", application.getJobTitle());
        message.put(COVER_LETTER_ITEMS, coverLetterItems(application));
        return message;
    }

    // AI 명세 2장
    private void putPlan(Map<String, Object> message, InterviewSession session) {
        Application application = session.getApplication();
        message.put("companyName", application.getCompanyName());
        message.put("jobTitle", application.getJobTitle());
        message.put(COVER_LETTER_ITEMS, coverLetterItems(application));
        message.put(PERSONA, session.getPersona().name());
        putCompanyCard(message, session);
        // 그룹 면접만 보낸다. 없으면 AI가 5개를 만든다(개인 면접은 지금과 같다)
        if (session.isGroup()) {
            message.put("questionCount", InterviewPlan.GROUP_QUESTION_COUNT);
            return;
        }
        // 개인 면접은 저장된 지원서 주장을 담고 AI는 주장을 추출하지 않는다. 주장이 없으면 넣지 않고 AI가 PLAN 안에서 추출한다(AI 명세 2장)
        List<PlanClaim> claims =
                applicationClaims.findByApplicationIdOrderById(application.getId()).stream()
                        .map(ApplicationClaim::toPlanClaim)
                        .toList();
        if (!claims.isEmpty()) {
            message.put("claims", claims);
        }
        // 같은 보관함에서 이미 출제한 질문과 같은 질문은 만들지 않게 한다. AI가 근거 주장 id를 필수로 읽으므로 주장을 가리키지 않는 질문은 제외한다.
        // claimIds로 변경하기 전의 AI도 읽도록 첫 id를 claimId에도 담는다(AI 명세 2장 전환 호환)
        List<Map<String, Object>> asked =
                poolItems
                        .findByApplicationIdAndPersonaAndUsedAtIsNotNullOrderById(
                                application.getId(), session.getPersona())
                        .stream()
                        .filter(item -> item.getClaimIds() != null && !item.getClaimIds().isEmpty())
                        .map(
                                item -> {
                                    Map<String, Object> entry = new LinkedHashMap<>();
                                    entry.put("content", item.getContent());
                                    entry.put("claimIds", item.getClaimIds());
                                    entry.put("claimId", item.getClaimIds().getFirst());
                                    return entry;
                                })
                        .toList();
        if (!asked.isEmpty()) {
            message.put("askedQuestions", asked);
        }
    }

    // 자기소개서 문항을 순서대로(AI 명세 2장 · 4장)
    private static List<Map<String, Object>> coverLetterItems(Application application) {
        return application.getCoverLetterItems().stream()
                .map(
                        item -> {
                            Map<String, Object> entry = new LinkedHashMap<>();
                            entry.put("question", item.getQuestion());
                            entry.put("answer", item.getAnswer());
                            return entry;
                        })
                .toList();
    }

    // AI 명세 3장
    private void putScoreAnswer(Map<String, Object> message, AiJob job, InterviewSession session) {
        Answer answer = answers.findById(job.getAnswerId()).orElseThrow(() -> missing(job, "답변"));
        message.put("answerId", answer.getId());
        message.put("mode", session.getMode().name());
        message.put(PERSONA, session.getPersona().name());
        message.putAll(answerContent(answer));
    }

    // AI 명세 4장. 답이 없는 질문은 넣지 않는다
    private void putEvaluate(Map<String, Object> message, AiJob job, InterviewSession session) {
        InterviewPlan plan = plan(job);
        message.put("mode", session.getMode().name());
        message.put(PERSONA, session.getPersona().name());
        message.put(COVER_LETTER_ITEMS, coverLetterItems(session.getApplication()));
        message.put("claims", plan.getClaims());
        List<Map<String, Object>> answered =
                answers.findWithQuestionBySessionId(session.getId()).stream()
                        .map(
                                answer -> {
                                    Map<String, Object> item = new LinkedHashMap<>();
                                    item.put("answerId", answer.getId());
                                    item.putAll(answerContent(answer));
                                    putTimelineInput(item, answer);
                                    item.put("evaluation", answer.getEvaluation());
                                    return item;
                                })
                        .toList();
        message.put("answers", answered);
        message.put("earlierSummaries", earlierSummaries(session));
        putCompanyCard(message, session);
    }

    // 면접을 만들 때 정한 카드라 PLAN과 EVALUATE에 같은 카드가 간다. 회사를 찾지 못했거나 카드가 없으면 넣지 않는다(AI 명세 8장)
    private static void putCompanyCard(Map<String, Object> message, InterviewSession session) {
        if (session.getCompanyCard() != null) {
            message.put("companyCard", session.getCompanyCard().getCard());
        }
    }

    // 다시보기 타임라인 입력(AI 명세 4장). 에이전트가 answers.speech에 남긴 말끝 흐림 시각 · 인상 판단. 둘 다 없으면 넣지 않는다
    private static void putTimelineInput(Map<String, Object> item, Answer answer) {
        AnswerSpeech speech = answer.getSpeech();
        if (speech == null || (speech.trailingOffAtMs() == null && speech.impressions() == null)) {
            return;
        }
        Map<String, Object> timeline = new LinkedHashMap<>();
        timeline.put("trailingOffAtMs", speech.trailingOffAtMs());
        timeline.put("impressions", speech.impressions());
        item.put("timeline", timeline);
    }

    // 그날(한국 시간) 이 면접보다 먼저 시작해 결과가 나온 면접들의 summary. summary를 그날 누적 "다음에 해볼 것"으로 만든다(AI 명세 4장)
    private List<String> earlierSummaries(InterviewSession session) {
        if (session.getStartedAt() == null) {
            return List.of();
        }
        return sessions.findSummariesStartedBetween(
                session.getUser().getId(),
                session.getId(),
                SessionStatus.COMPLETED,
                KoreaTime.startOfDay(KoreaTime.dateOf(session.getStartedAt())),
                session.getStartedAt());
    }

    // AI 명세 7장. 위치는 면접마다 정해져 있다. 그룹 면접은 그룹 면접방의 녹화에서 내 트랙의 본인 답변 구간만 쓴다(docs/그룹면접-설계.md 6.12)
    private void putMergeRecording(Map<String, Object> message, InterviewSession session) {
        if (!session.isVideo()) {
            throw new IllegalStateException("화상 면접이 아니라 녹화가 없다: " + session.getId());
        }
        if (session.isGroup()) {
            message.put(
                    "rawPrefix",
                    Recording.groupRawPrefix(session.getGroupId(), session.getStartedAt()));
            message.put("roomName", "group-" + session.getGroupId());
            message.put("candidateIdentity", InterviewRoom.groupCandidate(session.getId()));
            message.put(
                    "segments",
                    recordingSegments(session).stream()
                            .map(s -> Map.of("start", millis(s.start()), "end", millis(s.end())))
                            .toList());
        } else {
            message.put("rawPrefix", Recording.rawPrefix(session.getId(), session.getStartedAt()));
        }
        message.put("objectKey", Recording.sessionVideoKey(session.getId()));
    }

    private List<RecordingSegment> recordingSegments(InterviewSession session) {
        Map<Long, Answer> answerByQuestion =
                answers.findWithQuestionBySessionId(session.getId()).stream()
                        .collect(
                                Collectors.toMap(
                                        a -> a.getQuestion().getId(), Function.identity()));
        return RecordingSegment.of(
                questions.findBySessionIdOrderBySeq(session.getId()),
                answerByQuestion,
                session.getEndedAt());
    }

    // ISO 8601 밀리초(AI 명세 7장 segments)
    private static String millis(OffsetDateTime time) {
        return time.atZoneSameInstant(KoreaTime.ZONE).format(MILLIS);
    }

    // seq·question·criteria·content와 화상이면 tokens·speech·sttGaps(AI 명세 3 · 4장).
    // speech는 채점에 쓰는 지표 2개만 보낸다. sttGaps는 끊긴 적이 있을 때만 담는다.
    // 질문 글·채점 기준은 실제로 출제한 질문 행의 값이다(꼬리질문은 플랜과 다르다, AI 명세 2.2)
    private static Map<String, Object> answerContent(Answer answer) {
        InterviewQuestion question = answer.getQuestion();
        Map<String, Object> content = new LinkedHashMap<>();
        content.put("seq", question.getSeq());
        content.put("question", question.getContent());
        content.put("criteria", question.getCriteria());
        content.put("content", answer.getContent());
        if (answer.getTokens() != null) {
            content.put("tokens", answer.getTokens());
        }
        if (answer.getSpeech() != null) {
            content.put("speech", answer.getSpeech().metrics());
        }
        if (answer.getSttGaps() != null) {
            content.put("sttGaps", answer.getSttGaps());
        }
        return content;
    }

    private InterviewPlan plan(AiJob job) {
        return plans.findById(job.getSessionId()).orElseThrow(() -> missing(job, "플랜"));
    }

    private static IllegalStateException missing(AiJob job, String what) {
        return new IllegalStateException(what + "이 없어 AI 작업을 보낼 수 없다: " + job.getId());
    }
}
