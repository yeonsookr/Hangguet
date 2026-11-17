package com.ssafy.a301.contract;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyBoolean;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.doReturn;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.when;

import au.com.dius.pact.provider.junit5.HttpTestTarget;
import au.com.dius.pact.provider.junit5.PactVerificationContext;
import au.com.dius.pact.provider.junit5.PactVerificationInvocationContextProvider;
import au.com.dius.pact.provider.junitsupport.Provider;
import au.com.dius.pact.provider.junitsupport.State;
import au.com.dius.pact.provider.junitsupport.loader.PactFolder;
import com.ssafy.a301.admin.domain.Admin;
import com.ssafy.a301.admin.domain.GrantTarget;
import com.ssafy.a301.admin.dto.AdminDtos.NoticeCreateRequest;
import com.ssafy.a301.admin.dto.AdminDtos.StreakFreezeGrantRequest;
import com.ssafy.a301.admin.repository.AdminRepository;
import com.ssafy.a301.admin.service.AdminNoticeService;
import com.ssafy.a301.admin.service.StreakFreezeGrantService;
import com.ssafy.a301.admin.service.StreakFreezeService;
import com.ssafy.a301.alarm.kakao.KakaoApiException;
import com.ssafy.a301.alarm.kakao.KakaoMessageClient;
import com.ssafy.a301.alarm.kakao.KakaoMessageClient.KakaoConsent;
import com.ssafy.a301.alarm.kakao.KakaoMessageClient.KakaoToken;
import com.ssafy.a301.application.dto.ApplicationDtos.ApplicationCreateRequest;
import com.ssafy.a301.application.dto.ApplicationDtos.CoverLetterItemRequest;
import com.ssafy.a301.application.repository.CoverLetterCheckQueue;
import com.ssafy.a301.application.repository.CoverLetterCheckQueue.Verdict;
import com.ssafy.a301.application.service.ApplicationService;
import com.ssafy.a301.auth.dto.AgreementRequest;
import com.ssafy.a301.auth.dto.LoginRequest;
import com.ssafy.a301.auth.dto.SignupRequest;
import com.ssafy.a301.auth.dto.SocialSignupRequest;
import com.ssafy.a301.auth.dto.TokenResponse;
import com.ssafy.a301.auth.oauth.KakaoLoginClient;
import com.ssafy.a301.auth.oauth.SocialProfile;
import com.ssafy.a301.auth.repository.PasswordResetTokenStore;
import com.ssafy.a301.auth.service.AuthService;
import com.ssafy.a301.auth.service.SocialAuthService;
import com.ssafy.a301.common.error.ApiException;
import com.ssafy.a301.common.error.ErrorCode;
import com.ssafy.a301.common.idempotency.IdempotencyStore;
import com.ssafy.a301.common.time.KoreaTime;
import com.ssafy.a301.company.service.CompanyCardManifest;
import com.ssafy.a301.company.service.CompanyCardWriter;
import com.ssafy.a301.group.domain.JobCategory;
import com.ssafy.a301.group.dto.GroupDtos.GroupCreateRequest;
import com.ssafy.a301.group.dto.GroupDtos.GroupJoinRequest;
import com.ssafy.a301.group.service.GroupResultService;
import com.ssafy.a301.group.service.GroupStartService;
import com.ssafy.a301.group.service.InterviewGroupService;
import com.ssafy.a301.inquiry.dto.InquiryDtos.AttachmentFile;
import com.ssafy.a301.inquiry.dto.InquiryDtos.InquiryCreateRequest;
import com.ssafy.a301.inquiry.service.InquiryService;
import com.ssafy.a301.interview.domain.Criterion;
import com.ssafy.a301.interview.domain.InputType;
import com.ssafy.a301.interview.domain.InterviewMode;
import com.ssafy.a301.interview.domain.Persona;
import com.ssafy.a301.interview.domain.Recording;
import com.ssafy.a301.interview.dto.InterviewDtos.AnswerRequest;
import com.ssafy.a301.interview.dto.InterviewDtos.RoomResponse;
import com.ssafy.a301.interview.dto.InterviewDtos.SessionCreateRequest;
import com.ssafy.a301.interview.repository.AiJobQueue;
import com.ssafy.a301.interview.repository.InterviewQuestionRepository;
import com.ssafy.a301.interview.repository.SessionRuntimeStore;
import com.ssafy.a301.interview.room.InterviewRoom;
import com.ssafy.a301.interview.service.AiResultService;
import com.ssafy.a301.interview.service.AnswerService;
import com.ssafy.a301.interview.service.InterviewSessionService;
import com.ssafy.a301.storage.s3.PresignedUrl;
import com.ssafy.a301.storage.s3.S3FileStorage;
import com.ssafy.a301.storage.s3.StoredFile;
import com.ssafy.a301.user.domain.SocialProvider;
import com.ssafy.a301.user.domain.TermsType;
import com.ssafy.a301.user.service.UserService;
import jakarta.mail.Session;
import jakarta.mail.internet.MimeMessage;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.util.HashMap;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.stream.IntStream;
import org.apache.hc.client5.http.impl.classic.HttpClients;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.TestTemplate;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.mail.javamail.JavaMailSender;
import org.springframework.security.oauth2.jose.jws.MacAlgorithm;
import org.springframework.security.oauth2.jwt.JwsHeader;
import org.springframework.security.oauth2.jwt.JwtClaimsSet;
import org.springframework.security.oauth2.jwt.JwtEncoder;
import org.springframework.security.oauth2.jwt.JwtEncoderParameters;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.context.bean.override.mockito.MockitoSpyBean;
import tools.jackson.databind.json.JsonMapper;

/**
 * FE가 만든 Pact 계약(frontend/pacts)을 실제로 띄운 BE로 검증한다. 상호작용마다 테스트가 하나씩 생긴다. 상황(given)은 BE 서비스로 만들고, 만든
 * 값(토큰 · id · 날짜)은 Map으로 돌려줘 요청에 넣는다. BE 밖으로 나가는 연결(LiveKit · S3 · AI 작업 큐 · 자기소개서 판단 · 메일 · 카카오)만
 * 가짜로 바꾼다.
 */
@Tag("contract")
@Provider("a301-backend")
@PactFolder("../frontend/pacts")
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
class FrontendContractTest {
    private static final String PASSWORD = "abcd1234";
    private static final String KAKAO_REDIRECT_URI = "https://hangguet.co.kr/oauth/kakao/callback";
    private static final JsonMapper JSON = JsonMapper.builder().build();

    @LocalServerPort private int port;
    @Autowired private AuthService auth;
    @Autowired private SocialAuthService socialAuth;
    @Autowired private PasswordResetTokenStore resetTokens;
    @Autowired private UserService users;
    @Autowired private ApplicationService applications;
    @Autowired private InterviewSessionService sessions;
    @Autowired private AnswerService answers;
    @Autowired private AiResultService aiResults;
    @Autowired private SessionRuntimeStore runtimes;
    @Autowired private InterviewQuestionRepository questions;
    @Autowired private InquiryService inquiries;
    @Autowired private InterviewGroupService groups;
    @Autowired private GroupStartService groupStart;
    @Autowired private GroupResultService groupResults;
    @Autowired private CompanyCardWriter companyCards;
    @Autowired private AdminRepository admins;
    @Autowired private AdminNoticeService notices;
    @Autowired private StreakFreezeGrantService grants;
    @Autowired private StreakFreezeService freezes;
    @Autowired private IdempotencyStore idempotency;
    @Autowired private JwtEncoder jwt;
    @Autowired private JdbcTemplate jdbc;
    @MockitoBean private CoverLetterCheckQueue coverLetterCheck;
    @MockitoBean private AiJobQueue aiJobs;
    @MockitoBean private InterviewRoom rooms;
    @MockitoBean private S3FileStorage storage;
    @MockitoBean private JavaMailSender mailSender;
    @MockitoBean private KakaoMessageClient kakaoMessages;

    /** 1.6 로그인이 제공자 목록을 만들 때 provider()가 필요해 진짜 객체를 감싸고, 카카오에 인가 코드를 확인하는 fetchProfile만 바꾼다 */
    @MockitoSpyBean private KakaoLoginClient kakaoLogin;

    /** 이번 상호작용의 상황이 만든 값. 다음 상황이 이어서 쓴다(상호작용마다 테스트 인스턴스가 새로 생긴다). */
    private final Map<String, Object> values = new HashMap<>();

    private final ContractData created = new ContractData();

    @BeforeEach
    void target(PactVerificationContext context) {
        // 기본 HTTP 클라이언트는 429 · 503의 Retry-After만큼 기다렸다 다시 보낸다(1.3 LOGIN_LOCKED는 900초).
        // 계약은 첫 응답을 비교해야 하므로 다시 보내지 않는 클라이언트를 쓴다.
        context.setTarget(
                new HttpTestTarget(
                        "localhost",
                        port,
                        "/",
                        () -> provider -> HttpClients.custom().disableAutomaticRetries().build()));
        when(coverLetterCheck.check(any(), any(), any())).thenReturn(Verdict.USABLE);
        when(rooms.issueAccess(anyLong(), anyBoolean()))
                .thenReturn(
                        new RoomResponse(
                                "wss://rtc.test",
                                "room-token",
                                OffsetDateTime.now().plusMinutes(10)));
        when(storage.presignUpload(anyString(), anyString(), anyLong()))
                .thenReturn(
                        new PresignedUrl(
                                "https://s3.test/upload", OffsetDateTime.now().plusMinutes(10)));
        when(storage.exists(anyString())).thenReturn(true);
        when(storage.find(anyString()))
                .thenReturn(Optional.of(new StoredFile("image/png", 204800L)));
        when(storage.presignDownload(anyString())).thenReturn("https://s3.test/download");
        when(mailSender.createMimeMessage()).thenReturn(new MimeMessage((Session) null));
    }

    @TestTemplate
    @ExtendWith(PactVerificationInvocationContextProvider.class)
    void verify(PactVerificationContext context) {
        context.verifyInteraction();
    }

    @AfterEach
    void cleanup() {
        created.delete(jdbc);
    }

    @State("회원")
    Map<String, Object> member() {
        String email = "contract-" + UUID.randomUUID() + "@example.com";
        TokenResponse token = auth.signup(signup(email));
        created.users.add(token.user().id());
        values.put("userId", token.user().id());
        values.put("email", email);
        values.put("accessToken", token.accessToken());
        values.put("refreshToken", token.refreshToken());
        return values;
    }

    /** 1.3 429 LOGIN_LOCKED. 잠길 때까지 틀린 비밀번호로 로그인한다(기준 횟수를 여기 적지 않는다) */
    @State("로그인이 잠긴 회원")
    Map<String, Object> lockedMember() {
        member();
        LoginRequest wrong = new LoginRequest((String) values.get("email"), "wrong-pass1");
        for (int attempt = 0; attempt < 20; attempt++) {
            try {
                auth.login(wrong);
            } catch (ApiException ex) {
                if (ex.errorCode() == ErrorCode.LOGIN_LOCKED) {
                    return values;
                }
            }
        }
        throw new IllegalStateException("로그인이 잠기지 않음");
    }

    /**
     * 1.9. 1.8이 메일로 보내는 링크의 token. 서비스(PasswordResetService.request)는 token을 메일로만 보내고 돌려주지 않아 저장소로
     * 직접 만든다
     */
    @State("비밀번호 재설정 링크")
    Map<String, Object> passwordResetLink() {
        member();
        values.put("resetToken", resetTokens.issue(userId()));
        return values;
    }

    @State("가입하지 않은 이메일")
    Map<String, Object> newEmail() {
        String email = "contract-" + UUID.randomUUID() + "@example.com";
        created.emails.add(email);
        values.put("email", email);
        return values;
    }

    /** 카카오로 가입한 회원(1.6 → 1.7). 카카오는 인가 코드를 이 회원의 카카오 계정으로 확인해 준다(1.6 가입한 회원 · 2.9의 같은 카카오 계정). */
    @State("카카오 회원")
    Map<String, Object> kakaoMember() {
        SocialProfile profile = kakaoAccount(true);
        String signupToken =
                socialAuth.login("kakao", "code", KAKAO_REDIRECT_URI).signup().signupToken();
        TokenResponse token = socialAuth.signup(new SocialSignupRequest(signupToken, agreements()));
        created.users.add(token.user().id());
        values.put("userId", token.user().id());
        values.put("email", profile.email());
        values.put("kakaoUserId", profile.providerUserId());
        values.put("accessToken", token.accessToken());
        values.put("refreshToken", token.refreshToken());
        return values;
    }

    /** 카카오는 인가 코드를 아직 가입 · 연결하지 않은 카카오 계정으로 확인해 준다(1.6 처음 온 사람 · 2.12 연결) */
    @State("가입하지 않은 카카오 계정")
    void newKakaoAccount() {
        kakaoAccount(true);
    }

    /** 1.6 400 SOCIAL_EMAIL_REQUIRED. 이메일 제공에 동의하지 않은 카카오 계정 */
    @State("이메일을 주지 않은 카카오 계정")
    void kakaoAccountWithoutEmail() {
        kakaoAccount(false);
    }

    /** 1.6 401 SOCIAL_LOGIN_FAILED. 카카오가 인가 코드를 받아 주지 않았다 */
    @State("카카오가 거절한 인가 코드")
    void kakaoLoginRejected() {
        doThrow(new ApiException(ErrorCode.SOCIAL_LOGIN_FAILED))
                .when(kakaoLogin)
                .fetchProfile(anyString(), anyString());
    }

    /** 1.7. 1.6이 처음 온 사람에게 준 가입 토큰. 재생된 1.7이 만든 회원은 이메일로 찾아 지운다 */
    @State("카카오 가입 토큰")
    Map<String, Object> kakaoSignupToken() {
        SocialProfile profile = kakaoAccount(true);
        created.emails.add(profile.email());
        values.put(
                "signupToken",
                socialAuth.login("kakao", "code", KAKAO_REDIRECT_URI).signup().signupToken());
        return values;
    }

    /** 2.9. 카카오가 인가 코드를 토큰으로 바꿔 주고, '카카오 회원'의 카카오 계정이 메시지 전송에 동의했다고 알려 준다 */
    @State("카카오 메시지 동의")
    void kakaoMessageConsent() {
        kakaoMessagesConfigured();
        when(kakaoMessages.exchange(anyString(), anyString()))
                .thenReturn(new KakaoToken("kakao-access", 21599L, "kakao-refresh", 5183999L));
        when(kakaoMessages.consent(anyString()))
                .thenReturn(new KakaoConsent((String) values.get("kakaoUserId"), true));
    }

    /** 2.9 400 KAKAO_CONSENT_FAILED. 카카오가 인가 코드를 받아 주지 않았다(invalid_grant) */
    @State("카카오가 거절한 알림 인가 코드")
    void kakaoMessageRejected() {
        kakaoMessagesConfigured();
        when(kakaoMessages.exchange(anyString(), anyString()))
                .thenThrow(new KakaoApiException(KakaoApiException.Kind.REJECTED, "invalid_grant"));
    }

    /** 비즈니스 로직은 언제나 지금부터 유효한 토큰을 발급하므로 만료된 토큰만 직접 서명한다(AuthControllerTest와 같음). */
    @State("만료된 토큰")
    Map<String, Object> expiredToken() {
        member();
        Instant issuedAt = Instant.now().minus(Duration.ofHours(2));
        values.put(
                "accessToken",
                jwt.encode(
                                JwtEncoderParameters.from(
                                        JwsHeader.with(MacAlgorithm.HS256).build(),
                                        JwtClaimsSet.builder()
                                                .issuer("a301")
                                                .subject(String.valueOf(userId()))
                                                .issuedAt(issuedAt)
                                                .expiresAt(issuedAt.plus(Duration.ofHours(1)))
                                                .build()))
                        .getTokenValue());
        return values;
    }

    @State("업로드한 프로필 사진")
    Map<String, Object> uploadedProfileImage() {
        values.put(
                "objectKey",
                users.profileImageUploadUrl(userId(), "image/png", 204800).objectKey());
        return values;
    }

    @State("지원서")
    Map<String, Object> application() {
        long id =
                applications
                        .create(
                                userId(),
                                new ApplicationCreateRequest(
                                        "○○전자",
                                        "백엔드 개발자",
                                        List.of(
                                                new CoverLetterItemRequest(
                                                        "지원 동기",
                                                        "저는 대용량 트래픽을 안정적으로 처리하는 서버를 만들고 싶어 ○○전자 백엔드"
                                                                + " 직무에 지원했습니다."))))
                        .id();
        values.put("applicationId", id);
        return values;
    }

    @State("자기소개서를 쓸 수 없다고 판단한다")
    void coverLetterUnusable() {
        when(coverLetterCheck.check(any(), any(), any())).thenReturn(Verdict.UNUSABLE);
    }

    @State("자기소개서를 판단하지 못한다")
    void coverLetterUnavailable() {
        when(coverLetterCheck.check(any(), any(), any())).thenReturn(Verdict.UNAVAILABLE);
    }

    /**
     * 면접을 단계(stage)까지 진행한다. GENERATING(질문 준비 중) · PLAN_FAILED · PLAN_READY · IN_PROGRESS(1번 질문) ·
     * ANSWERED(1번 답함) · ANALYZING · COMPLETED · ABORTED(답 없이 끝냄). previousDay면 먼저 어제 결과가 나온 면접을 하나
     * 둔다. 화상 면접은 에이전트가 들은 답변(answer.completed)으로 답하고, recording이 READY면 녹화를 합친
     * 결과(recording.merged)까지 받는다.
     */
    @State("면접")
    Map<String, Object> interview(Map<String, Object> params) {
        String stage = (String) params.get("stage");
        InterviewMode mode = InterviewMode.valueOf((String) params.getOrDefault("mode", "CHAT"));
        if (!values.containsKey("applicationId")) {
            application();
        }
        if (Boolean.TRUE.equals(params.get("previousDay"))) {
            completedDaysAgo(mode, 1);
        }
        long sessionId =
                sessions.create(
                                userId(),
                                new SessionCreateRequest(
                                        (Long) values.get("applicationId"), Persona.DEVIL, mode))
                        .id();
        values.put("sessionId", sessionId);
        values.put("practiceDate", KoreaTime.today().toString());
        values.put("month", KoreaTime.today().toString().substring(0, 7));
        if (stage.equals("GENERATING")) {
            return values;
        }
        if (stage.equals("PLAN_FAILED")) {
            aiResult(Map.of("type", "plan.failed", "sessionId", sessionId));
            return values;
        }
        aiResult(planCompleted(sessionId));
        if (stage.equals("PLAN_READY")) {
            return values;
        }
        sessions.start(userId(), sessionId);
        // 합친 영상의 0초. 답변을 듣기 시작한 때보다 앞선다
        OffsetDateTime videoZero = OffsetDateTime.now();
        aiResult(
                Map.of(
                        "type",
                        "question.started",
                        "sessionId",
                        sessionId,
                        "seq",
                        1,
                        "startedAt",
                        OffsetDateTime.now().toString(),
                        "content",
                        "질문1",
                        "criteria",
                        "기준"));
        long questionId =
                questions.findFirstBySessionIdOrderBySeqDesc(sessionId).orElseThrow().getId();
        values.put("questionId", questionId);
        if (stage.equals("IN_PROGRESS")) {
            return values;
        }
        if (stage.equals("ABORTED")) {
            sessions.end(userId(), sessionId, null);
            return values;
        }
        long answerId = answer(mode, sessionId, questionId);
        if (stage.equals("ANSWERED")) {
            return values;
        }
        sessions.end(userId(), sessionId, null);
        if (stage.equals("COMPLETED")) {
            aiResult(evaluationCompleted(sessionId, answerId, 70, mode == InterviewMode.VIDEO));
            if ("READY".equals(params.get("recording"))) {
                aiResult(
                        Map.of(
                                "type",
                                "recording.merged",
                                "sessionId",
                                sessionId,
                                "objectKey",
                                Recording.sessionVideoKey(sessionId),
                                "recordingStartedAt",
                                videoZero.toString()));
            }
        }
        return values;
    }

    /** 1번 질문에 답한다. 채팅은 5.7로, 화상은 에이전트가 들은 답변(answer.completed)으로 */
    private long answer(InterviewMode mode, long sessionId, long questionId) {
        if (mode == InterviewMode.CHAT) {
            return answers.submit(
                            userId(),
                            sessionId,
                            questionId,
                            new AnswerRequest(InputType.TEXT, "캐시 무효화 시점을 직접 설계했습니다."))
                    .id();
        }
        aiResult(
                Map.of(
                        "type",
                        "answer.completed",
                        "sessionId",
                        sessionId,
                        "seq",
                        1,
                        "content",
                        "음… 서버 쪽이…",
                        "answerStartedAt",
                        OffsetDateTime.now().toString()));
        return answerIdOf(sessionId);
    }

    private long answerIdOf(long sessionId) {
        return jdbc.queryForObject(
                "SELECT a.id FROM answers a JOIN interview_questions q ON q.id ="
                        + " a.question_id WHERE q.session_id = ?",
                Long.class,
                sessionId);
    }

    /**
     * 그룹 면접(10장). '회원'이 방장인 정원 2명 그룹을 단계(stage)까지 진행한다. WAITING(방장만 · 질문 준비 중) · READY(손님이 들어와 둘 다
     * 질문 준비를 마치고 준비함) · IN_PROGRESS(10.7로 시작) · ANSWERING(첫 답변자가 질문을 들은 뒤 답하는 중). ANSWERING이면 요청을
     * 보내는 회원 · 면접을 첫 답변자로 바꾸고(답변 순서는 BE가 무작위로 정한다) 그 질문 id를 돌려준다. nearDeadline이면 남은 답변 시간을 20초로
     * 줄인다: 답변 마감은 서비스가 언제나 지금부터 2분으로 정해(그룹 설계 2장) 10.8이 받는 30초 이하를 만들 수 없어 마감만 SQL로 당긴다
     * (InterviewGroupIntegrationTest와 같다). 에이전트 메시지는 그룹 결과 큐로 받은 것처럼 GroupResultService에 넘긴다.
     */
    @State("그룹")
    Map<String, Object> group(Map<String, Object> params) {
        String stage = (String) params.get("stage");
        InterviewMode mode = InterviewMode.valueOf((String) params.getOrDefault("mode", "CHAT"));
        if (!values.containsKey("applicationId")) {
            application();
        }
        Map<Long, String> tokens = new HashMap<>();
        long groupId =
                groups.create(
                                userId(),
                                new GroupCreateRequest(
                                        mode,
                                        Persona.COFFEE_CHAT,
                                        2,
                                        JobCategory.DEVELOPMENT,
                                        (Long) values.get("applicationId")))
                        .groupId();
        long hostSession = sessionIdOf(groupId, userId());
        tokens.put(hostSession, (String) values.get("accessToken"));
        values.put("groupId", groupId);
        values.put("sessionId", hostSession);
        values.put("inviteCode", inviteCodeOf(groupId));
        if (stage.equals("WAITING")) {
            return values;
        }
        Guest guest = joinAsGuest((String) values.get("inviteCode"));
        tokens.put(guest.sessionId(), guest.accessToken());
        for (long sessionId : tokens.keySet()) {
            aiResult(groupPlanCompleted(sessionId));
        }
        groups.changeReady(userId(), groupId, true);
        groups.changeReady(guest.userId(), groupId, true);
        if (stage.equals("READY")) {
            return values;
        }
        groupStart.start(userId(), groupId);
        if (stage.equals("IN_PROGRESS")) {
            return values;
        }
        long answerer =
                jdbc.queryForObject(
                        "SELECT turn_session_id FROM interview_groups WHERE id = ?",
                        Long.class,
                        groupId);
        groupResult(groupQuestion("question.started", answerer, groupId));
        groupResult(groupQuestion("question.spoken", answerer, groupId));
        values.put("sessionId", answerer);
        values.put("accessToken", tokens.get(answerer));
        values.put(
                "questionId",
                questions.findFirstBySessionIdOrderBySeqDesc(answerer).orElseThrow().getId());
        if (Boolean.TRUE.equals(params.get("nearDeadline"))) {
            jdbc.update(
                    "UPDATE interview_groups SET deadline_at = now() + interval '20 seconds' WHERE"
                            + " id = ?",
                    groupId);
        }
        return values;
    }

    /** 10.2 · 10.3. 다른 회원이 방장인 정원 2명 대기 그룹. full이면 손님이 들어와 자리가 찼다 */
    @State("다른 회원의 그룹")
    Map<String, Object> othersGroup(Map<String, Object> params) {
        Guest host = newGuest();
        long groupId =
                groups.create(
                                host.userId(),
                                new GroupCreateRequest(
                                        InterviewMode.CHAT,
                                        Persona.COFFEE_CHAT,
                                        2,
                                        JobCategory.DEVELOPMENT,
                                        host.applicationId()))
                        .groupId();
        values.put("inviteCode", inviteCodeOf(groupId));
        if (Boolean.TRUE.equals(params.get("full"))) {
            joinAsGuest((String) values.get("inviteCode"));
        }
        return values;
    }

    /** 그룹에 들어올 다른 회원(가입 · 지원서). 만든 회원은 끝나고 지운다 */
    private Guest newGuest() {
        TokenResponse token = auth.signup(signup("contract-" + UUID.randomUUID() + "@example.com"));
        long guestId = token.user().id();
        created.users.add(guestId);
        long applicationId =
                applications
                        .create(
                                guestId,
                                new ApplicationCreateRequest(
                                        "가온페이",
                                        "데이터 엔지니어",
                                        List.of(
                                                new CoverLetterItemRequest(
                                                        "지원 동기",
                                                        "결제 데이터를 실시간으로 다루는 파이프라인을 만들고 싶어"
                                                                + " 가온페이 데이터 엔지니어 직무에 지원했습니다."))))
                        .id();
        return new Guest(guestId, token.accessToken(), applicationId, 0);
    }

    private Guest joinAsGuest(String inviteCode) {
        Guest guest = newGuest();
        long groupId =
                groups.join(
                                guest.userId(),
                                new GroupJoinRequest(
                                        inviteCode, guest.applicationId(), JobCategory.DEVELOPMENT))
                        .groupId();
        return new Guest(
                guest.userId(),
                guest.accessToken(),
                guest.applicationId(),
                sessionIdOf(groupId, guest.userId()));
    }

    private record Guest(long userId, String accessToken, long applicationId, long sessionId) {}

    private long sessionIdOf(long groupId, long memberId) {
        return jdbc.queryForObject(
                "SELECT session_id FROM interview_group_participants WHERE group_id = ? AND user_id"
                        + " = ? AND left_at IS NULL",
                Long.class,
                groupId,
                memberId);
    }

    private String inviteCodeOf(long groupId) {
        return jdbc.queryForObject(
                "SELECT invite_code FROM interview_groups WHERE id = ?", String.class, groupId);
    }

    /** 지금 차례의 질문 소식(question.started · question.spoken). 그룹 결과 큐 메시지는 지금 차례 번호를 싣는다 */
    private Map<String, Object> groupQuestion(String type, long sessionId, long groupId) {
        int turnVersion =
                jdbc.queryForObject(
                        "SELECT turn_version FROM interview_groups WHERE id = ?",
                        Integer.class,
                        groupId);
        Map<String, Object> message = new HashMap<>();
        message.put("type", type);
        message.put("sessionId", sessionId);
        message.put("seq", 1);
        message.put("turnVersion", turnVersion);
        if (type.equals("question.started")) {
            message.put("speechMs", 3000);
            message.put("startedAt", OffsetDateTime.now().toString());
            message.put("content", "1분 동안 자기소개를 해 주세요.");
            message.put("criteria", "핵심 경험 · 지원 동기 · 전달력");
        } else {
            message.put("endedAt", OffsetDateTime.now().toString());
            message.put("speech", "ENDED");
        }
        return message;
    }

    private void groupResult(Map<String, Object> message) {
        groupResults.handle(JSON.writeValueAsString(message));
    }

    /** 그룹 면접의 개인 맞춤 질문 2개(그룹 설계 2장) */
    private static Map<String, Object> groupPlanCompleted(long sessionId) {
        return Map.of(
                "type",
                "plan.completed",
                "sessionId",
                sessionId,
                "jobId",
                "j1",
                "claims",
                List.of(Map.of("id", "c1", "text", "주장", "type", "NUMBER", "sentenceNo", 1)),
                "questions",
                IntStream.rangeClosed(1, 2)
                        .mapToObj(
                                seq ->
                                        Map.of(
                                                "seq",
                                                seq,
                                                "content",
                                                "질문" + seq,
                                                "criteria",
                                                "기준" + seq,
                                                "claimIds",
                                                List.of("c1")))
                        .toList(),
                "promptVersion",
                "plan-v1",
                "modelVersion",
                "gms-test");
    }

    /** 3.1 NOT_DONE_TODAY · BROKEN. daysAgo일 전에 결과가 나온 면접 하나만 있는 회원 */
    @State("지난 면접")
    Map<String, Object> pastInterview(Map<String, Object> params) {
        completedDaysAgo(InterviewMode.CHAT, ((Number) params.get("daysAgo")).intValue());
        return values;
    }

    /**
     * days일 전에 결과가 나온 면접(오늘보다 낮은 점수). 서비스는 언제나 지금 시각으로 기록하므로 만든 뒤 날짜만 그만큼 앞으로 옮긴다(만료된 토큰처럼 비즈니스
     * 로직으로 만들 수 없는 예외). 회원의 첫 면접이어야 한다(연습 기록을 모두 옮긴다).
     */
    private void completedDaysAgo(InterviewMode mode, int days) {
        interview(Map.of("stage", "ANALYZING", "mode", mode.name()));
        long sessionId = (Long) values.get("sessionId");
        aiResult(
                evaluationCompleted(
                        sessionId, answerIdOf(sessionId), 60, mode == InterviewMode.VIDEO));
        jdbc.update(
                "UPDATE interview_sessions SET started_at = started_at - make_interval(days => ?),"
                        + " ended_at = ended_at - make_interval(days => ?), created_at = created_at"
                        + " - make_interval(days => ?) WHERE id = ?",
                days,
                days,
                days,
                sessionId);
        jdbc.update(
                "UPDATE practice_logs SET practice_date = practice_date - ?, created_at ="
                        + " created_at - make_interval(days => ?) WHERE user_id = ?",
                days,
                days,
                userId());
    }

    /**
     * 같은 키를 다른 요청이 이미 잡아 두었다(지문이 달라 IDEMPOTENCY_KEY_REUSED). 멱등 처리는 서비스가 아니라 HTTP
     * 인터셉터(IdempotencyInterceptor)에만 있어 저장소에 직접 잡아 둔다.
     */
    @State("다른 요청에 쓴 멱등 키")
    void idempotencyKeyTaken(Map<String, Object> params) {
        idempotency.begin(userId(), UUID.fromString((String) params.get("key")), "other-request");
    }

    @State("스트릭 유지권")
    Map<String, Object> streakFreeze() {
        grants.grant(
                admin(),
                new StreakFreezeGrantRequest(
                        GrantTarget.USERS,
                        List.of(userId()),
                        1,
                        KoreaTime.today(),
                        KoreaTime.today().minusDays(1),
                        null));
        values.put("freezeId", freezes.mine(userId()).freezes().getFirst().id());
        return values;
    }

    @State("공지")
    Map<String, Object> notice() {
        long id =
                notices.create(
                                admin(),
                                new NoticeCreateRequest(
                                        "10월 점검 안내",
                                        "10월 30일 02:00~04:00 서비스 점검이 있어요.",
                                        OffsetDateTime.now().minusHours(1),
                                        null))
                        .id();
        created.notices.add(id);
        values.put("noticeId", id);
        return values;
    }

    @State("업로드한 문의 사진")
    Map<String, Object> uploadedInquiryPhoto() {
        values.put("objectKey", inquiryPhotoKey());
        return values;
    }

    /** 9.1 · 9.4 404 FILE_NOT_FOUND. 업로드 주소(9.11)는 받았지만 S3에 올리지 않은 사진 */
    @State("업로드하지 않은 문의 사진")
    Map<String, Object> notUploadedInquiryPhoto() {
        String key = inquiryPhotoKey();
        when(storage.find(key)).thenReturn(Optional.empty());
        values.put("objectKey", key);
        return values;
    }

    /** photo면 첫 질문에 사진을 하나 붙인다 */
    @State("문의")
    Map<String, Object> inquiry(Map<String, Object> params) {
        long id = inquiries.create(userId(), inquiryRequest(null, null, photos(params))).id();
        if (Boolean.TRUE.equals(params.get("closed"))) {
            inquiries.close(userId(), id, null);
        }
        values.put("inquiryId", id);
        return values;
    }

    @State("비회원 문의")
    Map<String, Object> guestInquiry() {
        long id =
                inquiries.create(null, inquiryRequest(ContractData.GUEST_EMAIL, "1234", null)).id();
        values.put("inquiryId", id);
        return values;
    }

    /** 회사는 파이프라인이 올린 manifest로만 생기므로 적재기(CompanyCardWriter)로 하나 넣는다 */
    @State("적재한 회사")
    Map<String, Object> company() throws NoSuchAlgorithmException {
        byte[] card = "{}".getBytes(StandardCharsets.UTF_8);
        companyCards.apply(
                new CompanyCardManifest.Entry(
                        ContractData.CORP_CODE,
                        "계약검증회사",
                        true,
                        List.of("계약검증회사"),
                        LocalDate.of(2026, 10, 20),
                        "contract/card.json",
                        HexFormat.of()
                                .formatHex(MessageDigest.getInstance("SHA-256").digest(card))),
                key -> card);
        return values;
    }

    private String inquiryPhotoKey() {
        return inquiries
                .attachmentUploadUrls(List.of(new AttachmentFile("image/png", 204800L)))
                .files()
                .get(0)
                .objectKey();
    }

    private List<String> photos(Map<String, Object> params) {
        return Boolean.TRUE.equals(params.get("photo")) ? List.of(inquiryPhotoKey()) : null;
    }

    private long userId() {
        return (Long) values.get("userId");
    }

    /** 카카오가 인가 코드를 확인해 돌려줄 카카오 계정. 이메일은 카카오가 확인한 이메일이다 */
    private SocialProfile kakaoAccount(boolean withEmail) {
        String id = String.valueOf(Math.abs(UUID.randomUUID().getMostSignificantBits()));
        SocialProfile profile =
                new SocialProfile(
                        SocialProvider.KAKAO,
                        id,
                        withEmail ? "contract-" + UUID.randomUUID() + "@example.com" : null,
                        "면접왕");
        doReturn(profile).when(kakaoLogin).fetchProfile(anyString(), anyString());
        return profile;
    }

    private void kakaoMessagesConfigured() {
        when(kakaoMessages.isConfigured()).thenReturn(true);
        when(kakaoMessages.isAllowedRedirectUri(anyString())).thenReturn(true);
    }

    private long admin() {
        long id =
                admins.saveAndFlush(new Admin("contract-" + UUID.randomUUID(), "hash", "계약 검증"))
                        .getId();
        created.admins.add(id);
        return id;
    }

    private void aiResult(Map<String, Object> message) {
        aiResults.handle(JSON.writeValueAsString(message));
    }

    private static SignupRequest signup(String email) {
        return new SignupRequest(email, PASSWORD, "면접왕", agreements());
    }

    private static List<AgreementRequest> agreements() {
        return List.of(
                new AgreementRequest(TermsType.TERMS, "1.0"),
                new AgreementRequest(TermsType.PRIVACY, "1.0"),
                new AgreementRequest(TermsType.RECORDING, "1.0"));
    }

    private static InquiryCreateRequest inquiryRequest(
            String email, String accessPassword, List<String> attachmentKeys) {
        return new InquiryCreateRequest(
                "비밀번호를 잊어버렸어요",
                "가입한 이메일은 a@ssafy.com이에요. 비밀번호를 바꿔 주세요.",
                email,
                accessPassword,
                attachmentKeys);
    }

    private static Map<String, Object> planCompleted(long sessionId) {
        return Map.of(
                "type",
                "plan.completed",
                "sessionId",
                sessionId,
                "claims",
                List.of(),
                "questions",
                IntStream.rangeClosed(1, 5)
                        .mapToObj(
                                seq ->
                                        Map.of(
                                                "seq",
                                                seq,
                                                "content",
                                                "질문" + seq,
                                                "criteria",
                                                "기준",
                                                "claimIds",
                                                List.of("c1")))
                        .toList(),
                "promptVersion",
                "plan-v1",
                "modelVersion",
                "contract");
    }

    /** video면 답변 채점 결과에 다시보기 타임라인(AI 명세 4장, 답변 기준 밀리초)을 넣는다 */
    private Map<String, Object> evaluationCompleted(
            long sessionId, long answerId, int score, boolean video) {
        Map<String, Object> evaluation = new HashMap<>(Map.of("scoreMethod", "FINAL"));
        if (video) {
            Map<String, Object> reason =
                    Map.of(
                            "metric",
                            "FILLER",
                            "count",
                            3,
                            "text",
                            "'음'이 이어졌어요. 생각할 때는 소리 없이 잠깐 멈춰도 괜찮아요.");
            Map<String, Object> checkpoint =
                    Map.of(
                            "atMs",
                            3000,
                            "startMs",
                            2000,
                            "endMs",
                            3000,
                            "value",
                            -2.1,
                            "reasons",
                            List.of(reason));
            evaluation.put(
                    "timeline",
                    Map.of(
                            "points",
                            List.of(Map.of("atMs", 1000, "value", 0.4)),
                            "checkpoints",
                            List.of(checkpoint)));
        }
        return Map.of(
                "type",
                "evaluation.completed",
                "sessionId",
                sessionId,
                "jobId",
                runtimes.findEvaluateJobId(sessionId).orElseThrow().toString(),
                "answers",
                List.of(
                        Map.of(
                                "answerId",
                                answerId,
                                "score",
                                80,
                                "goodPoint",
                                "잘한 점",
                                "improvePoint",
                                "고칠 점",
                                "evaluation",
                                evaluation)),
                "sessionScores",
                List.of(Criterion.values()).stream()
                        .map(
                                c ->
                                        Map.<String, Object>of(
                                                "criterion",
                                                c.name(),
                                                "score",
                                                score,
                                                "comment",
                                                "결론부터 말했어요"))
                        .toList(),
                "headline",
                "근거는 분명하나 결론이 늦어요",
                "summary",
                "꼬리 질문엔 근거부터 짧게");
    }
}
