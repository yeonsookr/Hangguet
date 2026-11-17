# A301 BE 설계

> API 계약은 백엔드(`backend/`)의 Swagger(`/docs`)와 [API 명세](API-명세.md)가 기준이다(1.x~9.x 모두 구현). Swagger는 API별 요청·응답을, 명세 문서는 공통 규약·업무 규칙·보류 목록을 담는다. 이 문서는 그 API를 **어떻게 구현하는지**를 적는다.
> 표기: **[결정]** 팀에서 정한 것 · **[제안]** 이 문서가 제안하는 것(확정 전) · **[미정]** 보류 목록([API 명세 4장](API-명세.md#4-보류--확인-필요-b) B-번호)
> 그룹 면접(AI 면접관 1명 · 지원자 2~3명)은 구현했고(S15P31A301-369), 설계와 구현 상태는 [그룹 면접 설계](그룹면접-설계.md)에 따로 둔다. 이 문서에는 개인 면접과 함께 쓰는 부분(5장 처리 흐름 · 잠금 · 녹화 위치)만 적는다.

## 1. 범위 · 스택

| 항목 | 내용 |
|---|---|
| 런타임 | Java 21, Spring Boot 4.1.x |
| 저장소 | PostgreSQL 18.x(영구 데이터), Redis(진행 중 상태·토큰·멱등 키·AI 작업 큐·결과 큐) |
| 파일 | S3. DB에는 `object_key`만 저장 **[결정]** |
| 면접방 | LiveKit 서버 API(입장 토큰 서명, 에이전트 배정, 방 삭제, Egress 녹화). 서버 SDK는 LiveKit 공식 JVM SDK `io.livekit:livekit-server` **[결정]**(5.6) |
| AI 연동 | BE와 AI는 HTTP로 서로 부르지 않는다. Redis 작업 큐(작업 종류별 3개, AI 명세 1.3)로 일을 넘기고 결과 큐(`ai:results`)로 돌려받는다. **DB는 BE만 다룬다** **[결정]**([AI 명세](AI-명세.md) 1장) |
| 스키마 | Flyway `backend/src/main/resources/db/migration`. JPA는 `ddl-auto: validate`로 엔티티와 DDL이 어긋나면 기동 실패 |
| 시간 | 저장은 `timestamptz`, 응답은 `+09:00`. "날짜"(연습일)는 한국 시간 면접 시작일 기준 **[결정]** |

- DB에서 읽은 일시는 UTC 오프셋으로 나온다(같은 시각). 응답의 `+09:00`은 Jackson 설정 `spring.jackson.time-zone: Asia/Seoul`이 맡는다(목 서버와 같음)

## 2. 폴더 · 패키지 구조

| 폴더 | 역할 |
|---|---|
| `mock/` | API별 요청·응답(Swagger)과 예시 응답. 실제 로직·DB 없음. 백엔드가 모두 구현돼 지금은 예시 확인용(12장에서 정리 예정) |
| `backend/` | 실제 백엔드. DB 스키마·도메인·DTO·Mapper와 API 구현(구현 현황은 아래) |

두 폴더 모두 패키지는 `com.ssafy.a301`이고, 포맷·정적 분석 규칙이 같다. API를 `backend/`에 구현하면 그 API는 `backend/`의 Swagger가 기준이 되고, 모두 구현되면 `mock/`의 Controller·Swagger 설정을 `backend/`로 옮긴 뒤 `mock/`을 지운다 **[결정]**.

`backend/`는 기능(도메인)별 구성을 유지하고, 각 기능 내부는 역할별 하위 패키지로 나눈다. 구현된 계층만 만들며 빈 패키지는 미리 만들지 않는다.

```text
com.ssafy.a301
├─ auth
│  ├─ controller   AuthController
│  ├─ service      AuthService, SocialAuthService(소셜 로그인·가입, 1.6 · 1.7), PasswordResetService(비밀번호 찾기, 1.8 · 1.9)
│  ├─ dto          회원가입·로그인·재발급 등의 요청·응답 record(각각 별도 파일)
│  ├─ jwt          AccessTokens, AuthProperties, JwtSupport(서명 키·만료 판정·401 응답, 회원·관리자 체인 공용)
│  ├─ oauth        SocialLoginClient · KakaoLoginClient · GoogleLoginClient(인가 코드 → 제공자 회원 정보), SocialProfile, OAuthProperties
│  ├─ reset        PasswordResetMailer(재설정 링크 메일, Gmail SMTP), PasswordResetProperties
│  ├─ repository   RefreshTokenStore, RedisRefreshTokenStore, SocialSignupStore, RedisSocialSignupStore, LoginAttemptStore, RedisLoginAttemptStore, PasswordResetTokenStore, RedisPasswordResetTokenStore
│  └─ config       SecurityConfig, OAuthConfig, PasswordResetConfig
├─ user
│  ├─ controller   UserController, SocialAccountController(2.12 · 2.13)
│  ├─ service      UserService, PasswordChangeService(비밀번호 변경 · 기록 · 다른 기기 로그아웃, 2.3 · 9.10), SocialAccountService(이메일 회원의 카카오 연결 · 해제)
│  ├─ dto          UserDtos
│  ├─ mapper       UserMapper
│  ├─ repository   UserRepository, UserAgreementRepository, PasswordChangeRepository, UserSocialAccountRepository
│  └─ domain       User, UserAgreement, TermsType, PasswordChange · PasswordChangedBy, UserSocialAccount · SocialProvider
├─ alarm           카카오톡 연습 알림(2.8 ~ 2.11). 카카오 계정이 연결된 회원만(가입 · 2.12 연결). 토큰은 문의와 같은 방식으로 암호화해 저장한다
│  ├─ controller   PracticeAlarmController
│  ├─ service      PracticeAlarmService(켜기 · 끄기 · 시각 변경), PracticeAlarmSender(보내기 · 토큰 갱신), PracticeAlarmScheduler(매분 보내기, 매일 4시 30분 토큰 갱신)
│  ├─ dto          PracticeAlarmDtos
│  ├─ kakao        KakaoMessageClient(인가 코드 → 토큰, 동의 확인, 토큰 갱신, 나에게 보내기), KakaoApiException
│  ├─ repository   PracticeAlarmRepository
│  └─ domain       PracticeAlarm
├─ home
│  ├─ controller   HomeController(3.1~3.3)
│  ├─ service      HomeService(3.1, 스트릭·면접 집계·성장 리뷰 계산을 조합), PracticeStatsService(3.2 통계·3.3 연습 달력)
│  ├─ dto          HomeDtos
│  └─ mapper       HomeMapper
├─ practice        연습 기록·스트릭. 다른 기능은 이 패키지의 서비스로만 연습 기록을 넣고 스트릭을 구한다
│  ├─ service      PracticeService(연습 기록 쓰기: 5.8 끝내기·8.14 유지권 / 스트릭·최근 7일 계산: 2.1·3.x·7.1·8.x)
│  ├─ repository   PracticeLogRepository
│  └─ domain       PracticeLog, Streak
├─ application
│  ├─ controller   ApplicationController
│  ├─ service      ApplicationService
│  ├─ dto          ApplicationDtos
│  ├─ mapper       ApplicationMapper
│  ├─ repository   ApplicationRepository
│  └─ domain       Application, CoverLetterItem
├─ company         회사 카드(docs/ERD-회사카드.md). 파이프라인이 공용 버킷에 올린 카드를 적재하고, 면접을 만들 때 지원서 회사명으로 찾는다. 회사 목록(4.7)도 준다
│  ├─ service      CompanyCardImporter · CompanyCardImportScheduler(1시간마다 manifest 적재), CompanyCardWriter(회사마다 DB 반영),
│  │               CompanyCardSource(공용 버킷 읽기), CompanyCardFinder(회사명 정규화 → 별칭 → 최신 카드)
│  ├─ repository   CompanyRepository, CompanyAliasRepository, CompanyCardRepository, CompanyCardImportRepository
│  ├─ config       CompanyCardConfig, CompanyCardProperties
│  └─ domain       Company, CompanyAlias, CompanyCard, CompanyCardImport
├─ interview
│  ├─ controller   InterviewSessionController
│  ├─ service      InterviewSessionService(5.1~5.5·5.8·5.9·5.14), AnswerService(5.7 채팅),
│  │               InterviewSessionListService(4.6·5.13·5.15), InterviewStatsService(연습 면접 수·시간 집계, 3.x·5.13·7.1에서 같이 씀),
│  │               AiJobService·AiJobPublisher(Outbox), SessionRuntimeService,
│  │               AiJobMessages(작업 메시지), AiJobEnqueued(커밋 뒤 큐 전송 이벤트),
│  │               AiResultConsumer·AiResultService(결과 큐 처리), InvalidAiResultException(저장할 수 없는 결과 메시지)
│  ├─ dto          InterviewDtos, AiResultMessage
│  ├─ mapper       InterviewMapper
│  ├─ repository   InterviewSessionRepository, InterviewQuestionRepository, InterviewPlanRepository, AnswerRepository,
│  │               SessionScoreRepository, SpeechMetricRepository, RecordingRepository,
│  │               AiJobRepository, AiJobQueue·RedisAiJobQueue, AiResultQueue·RedisAiResultQueue,
│  │               SessionRuntimeStore·RedisSessionRuntimeStore
│  ├─ room         InterviewRoom, LiveKitInterviewRoom(입장 토큰·방 만들기·삭제)
│  ├─ config       AiQueueMetrics
│  └─ domain       면접·플랜·질문·답변·녹화·점수·음성 지표·AI 작업·상태 enum
├─ result
│  ├─ controller   ResultController(6.3·6.4)
│  ├─ service      ResultService
│  ├─ dto          ResultDtos
│  └─ mapper       ResultMapper
├─ growth
│  ├─ controller   GrowthReviewController(7.1·7.2)
│  ├─ service      GrowthReviewService(성장 리뷰 계산, 3.1에서 다시 씀)
│  ├─ dto          GrowthDtos
│  └─ mapper       GrowthMapper
├─ admin           8. 관리자(관리 페이지 + 회원이 쓰는 공지 · 스트릭 유지권). 다른 기능의 코드는 바꾸지 않고 테이블만 읽는다
│  ├─ controller   AdminAuthController(8.1 · 8.2), AdminNoticeController(8.3 ~ 8.7), AdminMetricsController(8.15 · 8.16), AdminStreakFreezeController(8.10 · 8.11),
│  │               AdminUserController(8.12), NoticeController(8.8 · 8.9), StreakFreezeController(8.13 · 8.14)
│  ├─ service      AdminAuthService, AdminAccountInitializer(기동 때 환경 변수로 관리자 생성), AdminNoticeService(삭제는 deleted_at), AdminMetricsService,
│  │               AdminDailyMetricService · AdminDailyMetricScheduler(매일 0시 전날 8.15 집계를 기록, 기동 때 전날 기록이 없을 때만),
│  │               StreakFreezeGrantService · StreakFreezeGrantScheduler(매일 0시 · 기동 때 지급 · 만료), StreakFreezeService, NoticeService
│  ├─ dto          AdminDtos
│  ├─ mapper       AdminMapper
│  ├─ repository   AdminRepository, NoticeRepository, NoticeReadRepository, StreakFreezeGrantRepository,
│  │               StreakFreezeGrantTargetRepository, StreakFreezeRepository, AdminUserRepository(회원 조회만),
│  │               AdminMetricsRepository(JPQL 집계. 재방문 D1·D3·D7만 가입일을 한국 날짜로 바꾸려고 네이티브), AdminDailyMetricRepository, AdminTokenStore · RedisAdminTokenStore(로그아웃한 토큰)
│  ├─ jwt          AdminTokens(발급자 a301-admin, 유효 시간은 auth.access-ttl)
│  ├─ config       AdminSecurityConfig(/api/v1/admin/** 전용 필터 체인), AdminProperties, AdminPasswordEncoder(BCrypt)
│  └─ domain       Admin, Notice, NoticeRead, StreakFreezeGrant, StreakFreezeGrantTarget, StreakFreeze, GrantTarget · GrantStatus · StreakFreezeStatus
├─ inquiry         9. 문의(회원 · 비회원 문의, 관리 페이지 답변 · 비밀번호 변경). 제목 · 본문은 암호화해 저장한다
│  ├─ controller   InquiryController(9.1 ~ 9.5, 9.2 말고는 로그인 없이도), AdminInquiryController(9.6 ~ 9.10)
│  ├─ service      InquiryService(접근 확인 · 상태 전이), AdminInquiryService(9.10은 user의 PasswordChangeService를 부른다)
│  ├─ dto          InquiryDtos
│  ├─ mapper       InquiryMapper
│  ├─ repository   InquiryRepository, InquiryMessageRepository
│  ├─ crypto       InquiryCipher(AES-256-GCM, 키는 INQUIRY_ENCRYPTION_KEY), EncryptedTextConverter(JPA 변환기. 연습 알림의 카카오 토큰도)
│  └─ domain       Inquiry, InquiryMessage, InquiryStatus · AuthorType
├─ storage
│  ├─ s3           S3FileStorage, S3Config, S3Properties, PresignedUrl
│  ├─ repository   UploadKeyStore, RedisUploadKeyStore
│  └─ domain       UploadPurpose
├─ common/error    ErrorCode, ApiException, FieldValidationException, GlobalExceptionHandler,
│                  FilterExceptionFilter·ProblemResponses(보안 필터에서 난 오류도 같은 실패 응답으로)
├─ common/validation  SupportedDate·SupportedMonth(조회 날짜·월 범위 0001~9999년, 5.13·5.15·3.3·7.1)
├─ common/idempotency  Idempotent, IdempotencyInterceptor·Filter·Config, IdempotencyStore, RedisIdempotencyStore,
│                  IdempotencyRecord(저장 값), CachedBodyRequest(지문용 요청 본문)
├─ common/time     KoreaTime(서비스 시간대 Asia/Seoul. now·today·startOfDay·dateOf)
├─ common/web      CurrentUserId·CurrentAdminId(컨트롤러 인자로 로그인 id 받기)
├─ common/crypto   Hashes(SHA-256 hex. 토큰 Redis 키·멱등성 지문)
└─ config          OpenApiConfig, SchedulingConfig
```

- `controller`: HTTP 요청·검증·응답, `service`: 업무 흐름·트랜잭션, `repository`: DB·Redis 접근, `dto`: 요청·응답, `mapper`: 엔티티 → 응답 변환, `domain`: 엔티티·상태 전이·enum을 담당한다.
- 인증 DTO는 개별 record 파일로 분리했다. 다른 기능의 기존 `*Dtos` 중첩 record는 `dto` 패키지로 이동해 유지한다.
- API 명세의 1.x~9.x API는 모두 구현되어 있다. 아직 없는 동작은 해당 장에 **예정**으로 표시한다.
- 의존 방향: `practice`는 다른 기능을 부르지 않는다. 연습 기록·스트릭이 필요한 기능(home·growth·interview·user·admin)이 `PracticeService`를 부르고, 연습 면접 수·시간은 `InterviewStatsService` 하나로 구한다(같은 계산을 기능마다 따로 두지 않음)

- 변환 규칙: **엔티티 → 응답 DTO는 `*Mapper`의 정적 메서드**로만 한다. 계산값(스트릭, 임시 주소 등)은 서비스가 구해서 Mapper 인자로 넘긴다. 엔티티를 응답으로 그대로 내보내지 않는다 **[제안]**
- enum: DB에 저장하는 값과 API 값이 같은 enum은 `domain`에 하나만 두고 DTO도 그것을 쓴다

## 3. 도메인 모델 (엔티티 ↔ ERD)

가입은 필수 약관 3개(`TERMS`·`PRIVACY`·`RECORDING`)와 화면에 표시한 버전을 모두 저장한다. 하나라도 빠지면 400 `AGREEMENT_REQUIRED`.

| 엔티티 | 테이블 | 연관 | 비고 |
|---|---|---|---|
| `User` | `users` | - | 탈퇴는 soft delete: `deleted_at`만 기록하고 행·관련 데이터·파일은 남긴 채 조회에서 제외. 이메일은 **탈퇴하지 않은 회원끼리만** 중복 불가(부분 UNIQUE 인덱스). 저장할 때 소문자로 바꾸고, 가입 전 확인·로그인은 대소문자를 구분하지 않고 찾는다(`lower(email)` 인덱스, V7). 대소문자 무시 중복은 코드가 막는다. 기존 데이터에 대소문자만 다른 이메일이 있어도 배포가 실패하지 않도록 DB 유일 제약은 걸지 않았다 **[결정]**. 소셜 회원은 `password_hash`가 null(V12). `password_changed_at`은 마지막 비밀번호 변경 시각으로, 이보다 먼저 발급된 액세스 토큰을 거절한다(V24, 바꾼 적 없으면 null) |
| `UserAgreement` | `user_agreements` | N:1 User | 가입 시 TERMS·PRIVACY·RECORDING 3개 모두 기록 **[결정]** |
| `Application` | `applications` | N:1 User | 저장해 두고 재사용. 수정 API는 없다. 삭제는 soft delete: `deleted_at`만 기록하고 4.2 · 4.3 · 4.5 · 4.6 · 5.1에서 없는 지원서로 다룬다. 면접에 쓴 지원서도 지울 수 있고, 그 지원서로 본 면접 · 결과 · 다시보기는 그대로 남는다(V13) **[결정]** |
| `CoverLetterItem` | `cover_letter_items` | N:1 Application | 자기소개서 문항. 지원서를 저장할 때 함께 만들고 바꾸지 않는다. `item_order`는 1부터, 지원서당 최대 5개(CHECK `ck_cover_letter_items_item_order`), `(application_id, item_order)` UNIQUE(`uk_cover_letter_items_application_order`). 질문은 DB `VARCHAR(255)`, 답변은 DB `TEXT`라 20,000자 상한은 요청 검증(4.1)에서만 막는다(V13). V13 전에 있던 지원서는 글 전체를 1번 문항(질문 '자기소개서')의 답변으로 옮겼다 |
| `ApplicationClaim` | `application_claims` | N:1 Application | 지원서 자기소개서에서 추출한 주장 하나(AI 명세 2장). 지원서를 저장(4.1)한 뒤 요청한 주장 추출 결과 `claims.extracted`를, 그 지원서에 저장된 주장이 없을 때만 주장마다 한 행으로 저장하고 변경하지 않는다. 주장의 `text`·`type`·`sentenceNo`·`talentCriteria`와 결과의 `promptVersion`·`modelVersion`을 저장한다. 같은 지원서의 개인 면접 질문 생성에 사용한다. 그룹 면접은 저장하지도 사용하지도 않는다 |
| `UserSocialAccount` | `user_social_accounts` | N:1 User | 소셜 계정 연결(V12). 제공자(`provider`)와 제공자 회원 번호(`provider_user_id`)로 회원을 찾는다. 탈퇴하지 않은 연결끼리만 중복 불가(부분 UNIQUE 인덱스, `withdrawn_at IS NULL`). 회원이 탈퇴하면 `withdrawn_at`을 기록해 같은 소셜 계정으로 다시 가입할 수 있다(이메일과 같음). 회원마다 탈퇴하지 않은 연결은 하나다: 소셜 회원은 가입한 계정, 이메일 회원은 직접 연결한 계정(2.12). DB도 부분 UNIQUE 인덱스(`user_id`, V16)로 막는다. 이메일 회원이 연결을 끊으면(2.13) 행을 지운다. 로그인에 쓴 제공자 토큰은 저장하지 않는다 **[결정]** |
| `PracticeAlarm` | `practice_alarms` | 1:1 User(PK `user_id`) | 카카오톡 연습 알림(V14). 알림 시각(`alarm_time`, 분 단위, 기본 21:00)은 끈 뒤에도 남고, 켜져 있을 때만 카카오 토큰(액세스 · 리프레시, 암호화)과 만료 시각이 있다(넷이 함께 있거나 함께 없음, CHECK). `last_sent_on`(한국 날짜)으로 하루 한 번만 보낸다. 회원이 탈퇴하면 행을 지운다 |
| `InterviewSession` | `interview_sessions` | N:1 User, N:1 Application, N:1 CompanyCard(null 가능) | 상태 전이는 엔티티 메서드로만(4장). `company_card_id`(V15)는 면접을 만들 때 지원서 회사명으로 찾은 회사 카드이고 바꾸지 않는다(5.1). 못 찾으면 null. `headline`(30자, V11)은 결과 화면 맨 위 한 줄 총평, `summary`는 성장 리뷰의 다음에 해볼 것(그날 이 면접까지의 누적 요약). V11 전에 끝난 면접은 `headline`이 없다(화면은 그 줄을 그리지 않는다) |
| `InterviewQuestion` | `interview_questions` | N:1 Session | **질문을 낸 시점에 행 생성** **[결정]**. 낸 시점 = AI 에이전트가 그 질문을 말하기 시작한 때(결과 메시지 `question.started`의 `startedAt`을 `created_at`으로, 엔티티가 직접 정함) **[결정]**. `(session_id, seq)` UNIQUE. `content`·`criteria`·`prompt_version`·`model_version`은 `question.started`로 받은 실제 출제 질문의 값이다. 채점 기준 · 버전 컬럼은 V18에서 더했고, V18 전 행의 `criteria`는 그 면접 플랜의 같은 seq 기준으로 채웠다. 2·4·5번은 꼬리질문이라 플랜과 다를 수 있으므로 채점·결과·다시보기는 플랜이 아니라 이 행의 글과 채점 기준을 사용한다(AI 명세 2.2). 버전은 꼬리질문만 있고 그 밖에는 null |
| `AiJob` | `ai_job_outbox` | - | AI 작업 Outbox(5.0). id = 메시지의 `jobId`(UUID). 면접 작업은 `session_id`, 주장 추출(EXTRACT_CLAIMS)은 지원서 단위라 `application_id`만 값이 있다(V31, CHECK). 보낸 기록 로그라 면접·답변·지원서에 외래키 없음. 큐에 보내면 `published_at` |
| `InterviewPlan` | `interview_plans` | 1:1 Session(PK 공유) | 질문 5개·질문별 채점 기준·질문별 연결 회사 항목·주장(JSONB)·버전. 면접당 한 번 저장하고 변경하지 않는다(`claims`는 `PlanClaim`, 질문은 `PlanQuestion`). 개인 면접은 질문 보관함에서 배정한 질문 5개와 지원서 주장으로, 그룹 면접은 결과 메시지 `plan.completed`의 질문과 주장으로 저장한다(AI 명세 2장). V13 전에 만든 플랜의 `claims` `sentenceNo`는 문항으로 옮기기 전 자기소개서 글 하나로 센 번호라, 옮기며 붙은 질문 줄('자기소개서')만큼 지금 문항 글의 번호와 어긋난다 |
| `QuestionPoolItem` | `question_pool_items` | N:1 Application | 질문 보관함의 질문 하나(AI 명세 2장). 보관함은 지원서·면접관(`persona`)마다 하나다. `plan.completed`로 수신한 개인 면접 질문의 `content`·`criteria`·`claimIds`·`companyItem`과 그 결과의 `promptVersion`·`modelVersion`을 질문마다 한 행으로 저장하고, 같은 결과를 두 번 수신해도 한 번만 저장한다. 그룹 면접의 질문은 저장하지 않는다. 배정 순서를 정하기 위해 저장 순서를 남기고, `question.started`로 실제로 출제한 질문은 사용 처리해 다시 배정하지 않는다. 폐기 기준(연결한 최근 이슈의 기사 날짜 30일 경과, 연결 항목이 최신 카드에 없음, 다른 프롬프트 버전)에 맞는 질문은 폐기한다 |
| `Answer` | `answers` | 1:1 Question | `question_id` UNIQUE. 점수·피드백은 결과 생성 때 채움. `tokens`(JSONB, 화상 확정 토큰)·`speech`(JSONB, 말끝 흐림·억양 폭, 다시보기 타임라인용 `trailingOffAtMs`·`impressions`)·`started_at`(듣기 시작한 시각, `answerStartedAt`)은 `answer.completed`로 받아 저장(V4 마이그레이션). `evaluation`(JSONB, 채점 판정)은 `answer.scored`(비어 있을 때만)·`evaluation.completed`(확정본)로 받아 저장한다. 덮어쓰기 규칙은 [AI 명세](AI-명세.md) 1.4 |
| `Recording` | `recordings` | N:1 Session, N:1 Answer(null 가능) | 화상만. Egress 원본 트랙(BE가 녹화를 시작할 때 위치를 정함)과 합친 mp4(`SESSION_VIDEO`). 합친 mp4 행은 5.8에서 `status` `MERGING`으로 만들고 `recording.merged`로 `READY`, `recording.mergeFailed`로 `FAILED`가 된다(V10). 위치는 원본 `recordings/raw/{sessionId}/{startedAtMs}/`(시작 시도별, 5.6), 합친 mp4 `recordings/{sessionId}.mp4`(`Recording.rawPrefix`·`sessionVideoKey`, AI 명세 7장). 원본 트랙을 행으로 남길지 **[제안]**, 답변별 음성 **[미정]**(API 명세 B-19). `object_key` UNIQUE. 합친 mp4 행에 `recording.merged`의 `recordingStartedAt`(합친 영상의 0초에 해당하는 시각, AI 명세 7장)을 저장한다(V19, `recording_started_at`). V19 전에 합친 녹화는 null이다. 다시 합치기(API 명세 6.5)는 행을 `MERGING`으로 되돌리고 다시 합친 횟수(`merge_retry_count`, 최대 3) · 요청 시각(`merge_requested_at`) · 기다리는 작업 id(`merge_job_id`)를 남긴다(V29) |
| `SessionScore` | `session_scores` | N:1 Session | `(session_id, criterion)` UNIQUE. 기준 4개 |
| `Company` · `CompanyAlias` · `CompanyCard` · `CompanyCardImport` | `companies` · `company_aliases` · `company_cards` · `company_card_imports` | Alias · Card N:1 Company | 회사 카드(V15). 카드 JSON은 JSONB로 저장하고 질문 보관함 폐기(AI 명세 2장)에 필요한 칸만 읽으며, 회사당 최신 카드(`is_current`)는 하나다. 적재 · 보관 규칙은 [회사 카드 ERD](ERD-회사카드.md) |
| `SpeechMetric` | `speech_metrics` | 1:1 Session(PK 공유) | 화상만. `gaze_ratio`는 면접 끝내기(API 명세 5.8)로 받고, 나머지는 답변 음성에서 |
| `PracticeLog` | `practice_logs` | N:1 User | **연습한 날** 기록(스트릭·달력용). `(user_id, practice_date)` UNIQUE라 날짜당 한 건. 면접은 하루에 여러 번 볼 수 있고 그 기록은 `interview_sessions`에 면접마다 남는다 |
| `Admin` | `admins` | - | 관리 페이지 계정. 회원과 따로 둔다. 아이디는 삭제하지 않은 관리자끼리만 중복 불가(V5) |
| `Notice` | `notices` | N:1 Admin | 게시 기간(`starts_at` ~ `ends_at`, 없으면 계속) 동안 모든 회원에게 보인다. 삭제(8.7)는 soft delete: `deleted_at`만 기록하고 관리 목록 · 8.8 · 8.9 · 8.15에서 뺀다. 8.6에서 `endsAt`을 null로 보내면 지운다(안 보내면 그대로) |
| `NoticeRead` | `notice_reads` | N:1 Notice, N:1 User | 공지 확인(8.9). `(notice_id, user_id)` UNIQUE, `ON CONFLICT`로 넣는다 |
| `StreakFreezeGrant` | `streak_freeze_grants` | N:1 Admin | 유지권 배포. 지급 날짜 0시(한국 시간)에 대상 회원마다 개수만큼 유지권을 만들고 GRANTED. 전체 회원 배포는 지급할 때 공지를 만든다. 취소 없음 |
| `StreakFreezeGrantTarget` | `streak_freeze_grant_targets` | N:1 Grant, N:1 User | 지정 회원(USERS) 배포의 받을 회원 |
| `StreakFreeze` | `streak_freezes` | N:1 User, N:1 Grant | 유지권 1개. 메울 수 있는 날짜 하나를 연습 기록(`practice_logs`)으로 메운다. 유효기간은 지급 날짜부터 2주 |
| `AdminDailyMetric` | `admin_daily_metrics` | - | 관리자 일별 메트릭(8.16). PK `metric_date`. 매일 0시(한국 시간)에 전날 8.15 집계를 한 행으로 남기고, 같은 날을 다시 남기면 덮어쓴다. 날짜로 정해지는 값(가입 · 연습 · 재방문)은 그날 기준, 상태가 바뀌는 값(회원 · 면접 · 문의 · 유지권 수)은 `recorded_at` 기준. 비율 대신 분자 · 분모를 둔다 |
| `Inquiry` | `inquiries` | N:1 User(null 가능) | 문의. id가 문의번호. 회원 문의는 `user_id`(이메일은 그 회원 것을 남김), 비회원 문의는 `access_password_hash`(조회 비밀번호를 회원 비밀번호와 같은 방식으로 해시). 제목은 암호화(V6). 상태 전이는 엔티티 메서드로만: 만들면 WAITING, 문의한 사람이 쓰면 WAITING, 관리자가 쓰면 ANSWERED, 누구든 종료하면 CLOSED(이후 쓰기는 409 `INQUIRY_CLOSED`, 다시 종료는 그대로 성공). `updated_at`은 마지막 질문 · 답변 · 종료 일시 |
| `InquiryMessage` | `inquiry_messages` | N:1 Inquiry, N:1 Admin(null 가능) | 질문(USER) 또는 답변(ADMIN) 하나. 본문은 암호화 |
| `InquiryAttachment` | `inquiry_attachments` | N:1 InquiryMessage | 질문에 붙인 사진 한 장(V17). S3 키(UNIQUE)와 S3에 올라간 형식 · 크기 |
| `PasswordChange` | `password_changes` | user_id · admin_id · inquiry_id(id만) | 비밀번호 변경 기록. 비밀번호 값은 남기지 않는다. 회원 직접 변경(2.3, USER)과 관리자 변경(9.10, ADMIN)을 남긴다 |

- 회원 정보 변경(2.2·2.3·2.5·2.6)과 탈퇴(2.7)는 회원 행을 잠그고(`SELECT … FOR UPDATE`) 트랜잭션 안에서 바꾼다. 같은 회원의 요청이 겹쳐도 서로 덮어쓰지 않고, 탈퇴 뒤에 처리되는 변경은 401이 된다. S3 파일 삭제·토큰 폐기는 커밋 뒤에 한다
- 지원서 삭제(4.5)는 지원서 행을 잠그고(`SELECT … FOR UPDATE`) `deleted_at`을 채운다. 면접 만들기(5.1)도 같은 행을 잠그고 지운 지원서는 404 `APPLICATION_NOT_FOUND`로 막아, 지우는 중인 지원서로 면접이 만들어지지 않는다
- 공지 수정 · 삭제(8.6 · 8.7)는 공지 행을 잠그고(`SELECT … FOR UPDATE`) 한다. 이미 삭제한 공지는 404 `NOTICE_NOT_FOUND`
- 문의 쓰기 · 종료(9.4 · 9.5 · 9.8 · 9.9)는 문의 행을 잠그고 한다. 회원 문의는 그 회원만, 비회원 문의는 조회 비밀번호(`X-Inquiry-Password`)가 맞을 때만 볼 수 있고, 없는 문의 · 남의 문의 · 틀린 조회 비밀번호는 모두 404 `INQUIRY_NOT_FOUND`로 같게 답한다
- 문의 제목 · 본문은 AES-256-GCM으로 암호화해 저장한다(`EncryptedTextConverter`). 키는 환경 변수 `INQUIRY_ENCRYPTION_KEY`(Base64, 32바이트)로만 받고 없으면 기동하지 않는다. 키를 잃거나 바꾸면 저장한 문의를 풀 수 없다
- 지원서 목록(4.3)은 최근 작성 순(같은 시각이면 id 역순)이고 문항은 넣지 않는다. 지원서의 연습 면접 목록(4.6)은 5.13과 같은 기준 · 항목(`InterviewSessionListService`)을 지원서로 거른다
- 회사 목록(4.7)은 회사 전체와 별칭을 한 번씩 읽어 `Collator`(한국어)로 정렬한다. 영문이 한글보다 먼저 오고, 이름이 같으면 id 순이다
- 모든 연관은 `LAZY`. 응답에 회사명·직무가 필요한 조회(5.2, 6.3, 6.4, 7.2)는 `application`을 fetch join한다 **[제안]**
- 다른 회원의 리소스는 404로 응답한다 **[결정]**. 조회 조건에 항상 `user_id`를 넣어 "없음"과 "남의 것"을 같은 결과로 만든다 **[제안]**
- ERD에 없고 DDL에만 추가한 것 **[제안]**: `ix_applications_user_created`(지원서 목록), `ix_interview_sessions_user_ended`(회원별 종료 면접), `ix_interview_sessions_user_started`(V9. 홈·통계·달력·목록·성장 리뷰의 한국 시간 시작일 범위 조회), `ix_interview_sessions_application`(4.6 지원서의 연습 면접 목록), `uk_interview_questions_session_seq`(질문 순서 중복 방지), `ck_cover_letter_items_item_order`(V13. 문항 순서 1~5)

## 4. 면접 상태 전이

| 현재 | 요청 | 다음 | 엔티티 메서드 | 조건 |
|---|---|---|---|---|
| `READY` | 5.4 시작 | `IN_PROGRESS` | `start(now)` | 플랜 `READY`(Redis) 아니면 409 `PLAN_NOT_READY` |
| `IN_PROGRESS` | 결과 메시지 `assignment.rejected` | `START_FAILED` | `failStart()` | 질문 행이 없고, 거절 시각(`occurredAt`)이 시작 시각 이후일 때만. 면접방을 닫는다(5.5) |
| `IN_PROGRESS` | 결과 메시지 `room.closed` | `ANALYZING`(답변 ≥ 1) · `ABORTED`(답변 0) | `end(now, answeredCount, null)` | 개인 면접이고, 방이 닫힌 시각(`occurredAt`)이 시작 시각 이후일 때만. 끝내기(5.8)와 같이 `SessionEnder`로 끝내고 시선 비율은 비운다. 방은 이미 닫혔다 |
| `IN_PROGRESS` | 배정 요청을 마친 뒤 15초(임시 값) 동안 면접방에 면접관(`interviewer`) 없음(AI 명세 6.5) | `START_FAILED` | `failStart()` | 질문 행이 없을 때만. 기준 시각은 5.4에서 배정 요청(`CreateDispatch`)이 성공한 시각이다. 면접관 여부는 LiveKit `ListParticipants`로 확인한다. 면접방을 닫는다(5.5) |
| `IN_PROGRESS` | 지원자(`candidate`) 입장 30초(임시 값) 뒤 질문 행 없음(AI 명세 6.5) | `START_FAILED` | `failStart()` | 입장 시각은 LiveKit `ListParticipants`의 `joinedAt`. 지원자가 입장하지 않았으면 판단하지 않는다. 면접방을 닫는다(5.5) |
| `START_FAILED` | 5.4 시작 | `IN_PROGRESS` | `start(now)` | `READY`와 같은 조건. 같은 플랜으로 다시 배정하고 시작 시각을 새로 남긴다 |
| `IN_PROGRESS` | 5.8 끝내기(답변 ≥1) | `ANALYZING` | `end(now, answeredCount)` → true | 연습 기록 남김(6.1) |
| `IN_PROGRESS` | 5.8 끝내기(답변 0) | `ABORTED` | `end(now, 0)` → false | 결과·연습 인정 없음 |
| `ANALYZING` | 결과 생성 완료 | `COMPLETED` | `complete(headline, summary)` | |
| `ANALYZING` | 결과 생성 실패 | `FAILED` | `failAnalysis()` | |
| `FAILED` | 5.9 재생성 | `ANALYZING` | `retryAnalysis()` | |

허용되지 않는 전이는 엔티티가 409 `INVALID_SESSION_STATE`를 던진다. 결과 생성 완료·실패 전이는 API가 아니라 결과 큐 처리(5.5)가 부르며, 이때 허용되지 않는 전이(이미 `COMPLETED` 등)는 오류 대신 그 메시지를 버린다.

## 5. 처리 흐름

### 5.0 AI 작업 전송 (Outbox) **[결정]**
1. 업무 트랜잭션 안에서 `AiJobService.enqueue(AiJob.plan/extractClaims/scoreAnswer/evaluate(...))`로 `ai_job_outbox`에 넣는다. 트랜잭션 밖에서 부르면 예외(업무가 롤백되면 작업도 남지 않음)
2. 커밋 직후 `AiJobPublisher`가 작업 종류에 맞는 Redis 큐(PLAN·EXTRACT_CLAIMS `ai:jobs:plan`, MERGE_RECORDING `ai:jobs:recording`, 그 밖 `ai:jobs`, AI 명세 1.3)에 `LPUSH`하고 `published_at`을 남긴다. 실패해도 업무 응답은 성공이다
3. 보내지 못한 작업은 5초(`ai-job.republish-interval`)마다 다시 보낸다. 행을 `FOR UPDATE SKIP LOCKED`로 잡아 같은 작업을 동시에 두 번 보내지 않는다
4. 큐에 넣은 뒤 기록에 실패하면 같은 작업이 한 번 더 갈 수 있다. AI는 같은 작업을 두 번 처리해도 되고, 중복 결과는 BE가 결과 큐 처리에서 거른다([AI 명세](AI-명세.md) 1.4)
5. 작업자는 큐마다 1대이고, `BLMOVE {큐} {큐}:processing`으로 꺼내고 끝나면 처리 중 리스트에서 지운다(AI 쪽 구현)
6. **메시지에 작업 내용을 담는다**. AI가 DB를 읽지 않으므로 작업 메시지에 자소서·질문·답변 등 필요한 내용을 담는다(형식은 AI 명세 1.3·2~4·7장). Outbox 행은 id만 남기고, `AiJobPublisher`가 보낼 때 `AiJobMessages`로 DB에서 읽어 메시지를 만든다. `requestedAt`은 Outbox 행을 만든 시각(한국 시간)이며 AI도 최대 대기 시간을 여기부터 센다. 화상 답변은 `tokens`·`speech`를 함께 보낸다. 면접·플랜·답변이 없어 만들 수 없는 작업은 다른 작업을 막지 않도록 보낸 것으로 두고 오류 로그를 남긴다. 답변 음성 위치는 B-19가 정해지면 더한다. 녹화 합치기(`MERGE_RECORDING`)는 `rawPrefix`·`objectKey`를 담는다(화상만). PLAN·EVALUATE는 면접에 남긴 회사 카드를 `companyCard`로 그대로 담고, 카드가 없으면 넣지 않는다. 5.9 재생성도 같은 카드를 담는다(AI 명세 8장). SCORE_ANSWER에는 담지 않는다

### 5.1 면접 만들기 → 플랜 생성 (5.1, 5.3)
1. 지원서 소유 확인(지원서 행 잠금, 3장) → 지원서 회사명으로 회사 카드 찾기 → `InterviewSession`(READY, 찾은 카드) 저장 → 개인 면접은 질문 보관함에서 회사 정보 기준 폐기 대상(AI 명세 2장)을 폐기한 뒤 미사용 질문이 5개 이상이면 질문 5개를 배정해 `interview_plans`를 저장하고 Redis `planStatus=READY`를 기록하며 AI 작업을 요청하지 않는다(AI 명세 2장) → 그 밖에는 Redis `startPlan`(planStatus GENERATING, planProgress 0) → 개인 면접은 지원서 주장이 있으면 PLAN 작업, 없으면 주장 추출 작업(EXTRACT_CLAIMS) enqueue(5.0, PLAN은 `claims.extracted`를 수신한 뒤 등록). Redis `startPlan`은 커밋 전(트랜잭션 안)에 한다. 커밋 뒤에 쓰면 결과(`plan.completed`)가 먼저 처리될 때 GENERATING이 아니라며 폐기할 수 있다. 보관함 질문으로 바로 준비한 READY는 기다릴 결과가 없으므로 커밋 뒤에 기록한다. 5.3도 같다. 트랜잭션이 롤백되면 작업은 나가지 않으므로 Redis를 FAILED로 원복한다(5.3으로 다시 만들 수 있게). 결과 생성 시작(5.8·5.9)도 롤백되면 시작 시각·작업 id를 지운다(`SessionRuntimeService`)
2. 플랜 생성은 **비동기**(AI 분석 작업자). BE가 결과 메시지 `plan.progress`를 받아 Redis `planProgress`를 갱신한다. 화면은 5.2를 2초마다(임시 값, B-11) 불러 확인한다
   - 최대 대기 3분(`ai-job.plan-timeout`, B-11 임시 값): 시작 시각(`planStartedAt`)부터 3분이 지나도 GENERATING이면 5.2 조회 때 FAILED로 변경한다(AI 명세 5장). 주장 추출을 기다린 면접은 PLAN 작업을 등록할 때 `planStartedAt`을 다시 기록해, AI가 PLAN 작업의 `requestedAt`부터 계산하는 시각과 맞춘다. 아직 GENERATING일 때만 변경하고(Lua), 그 사이 플랜 행이 저장됐으면 READY로 간주한다
3. `plan.completed` → 개인 면접은 같은 보관함에서 `promptVersion`이 다른 미사용 질문을 폐기하고 수신한 질문을 질문 보관함에 추가하고 미사용 질문 5개를 배정해 배정한 질문과 지원서 주장으로, 그룹 면접은 수신한 질문과 주장으로 `interview_plans` 저장, Redis `planStatus=READY` / `plan.failed` → `FAILED`(5.5). GENERATING인데 플랜 행이 이미 있으면(저장 뒤 READY를 남기지 못하고 다시 처리) 새로 저장하지 않고 READY만 남긴다
4. 회사 카드는 면접을 만들 때 한 번 찾아 `interview_sessions.company_card_id`에 남긴다. 회사명에서 `(주)`·`㈜`·`주식회사`·`Co., Ltd`·`Corp`·`Inc`·공백·`.` `,` `·` `-`를 지우고 소문자로 바꾼 값(파이프라인 별칭과 같은 규칙, `CompanyCardFinder`)과 같은 별칭의 회사에서 최신 카드를 고른다. 못 찾으면 null이고 질문은 카드 없이 만든다. 5.3 다시 만들기도 면접에 남긴 같은 카드를 쓰고, 그 사이 카드가 갱신돼도 바꾸지 않는다([회사 카드 ERD](ERD-회사카드.md))
5. 플랜(질문 5개·질문별 채점 기준·질문별 연결 회사 항목)은 `interview_plans`에 저장한다(V2 마이그레이션, 형식은 AI 명세 2장). `interview_questions`에는 실제로 출제한 질문(꼬리질문 포함)을 출제할 때 저장한다(5.2)

### 5.2 면접 시작 · 질문 출제 (5.4, 5.5, 5.14)
1. 5.4 한 트랜잭션(면접 행 잠금): (화상) 동시 진행 상한 확인 → `start(now)` → 면접방 열기(5.6) → 입장 토큰을 응답 `room`에 담는다
   - 동시 진행 상한(화상만, `InterviewCapacity`) **[결정]**: 에이전트는 화상 면접의 답변마다 Soniox 실시간 인식 연결을 하나 연다. 연결 한도는 계정당 10개이고 개발 · 운영이 같은 키를 쓰므로 운영 8 · 개발 2로 나눈다(`interview.capacity.max-video`, 환경 변수 `INTERVIEW_MAX_VIDEO`, 기본 8). 진행 중인 화상 면접이 상한 이상이면 503 `INTERVIEW_CAPACITY_FULL`이고 상태는 그대로다. 채팅은 STT를 쓰지 않아 세지 않는다
   - 세는 기준: `IN_PROGRESS`이고 최근 90분(`interview.capacity.count-window`) 안에 시작한 화상 면접. 그룹 참가자의 면접은 그룹마다 하나로 센다(에이전트가 답변자 한 명만 인식, AI 명세 6.7). 지원자가 면접 도중 나가면 에이전트는 STT 연결을 바로 닫지만 면접은 `IN_PROGRESS`로 남으므로, 오래전에 시작한 면접은 세지 않는다. 90분은 가장 긴 화상 면접(그룹 3명 약 60분, 그룹 면접 설계)보다 길게 둔 값이다. 실제 사용 수보다 많게 셀 수는 있어도 적게 세지는 않는다
   - 동시에 들어온 시작이 같은 빈자리로 함께 통과하지 않게, 상한 확인부터 커밋까지 트랜잭션 잠금(`pg_advisory_xact_lock`)을 건다. 그래서 화상 면접 시작(5.4 · 10.7)은 한 번에 하나씩 처리된다(잠금은 방 열기까지 포함해 최대 15초). 이 잠금은 면접 · 그룹 행 잠금 다음에 마지막으로 잡는다(교착 방지)
   - 방을 만들고(화상이면 트랙 자동 녹화를 켬) AI 에이전트를 배정한다. 만들기 전에 같은 이름의 방을 지운다(없으면 그대로, 지우지 못하면 503 `ROOM_UNAVAILABLE`). 다시 시작할 때 이전 시도의 방이 남아 있으면 방 만들기가 그 방(이전 녹화 위치 · 에이전트)을 그대로 사용하기 때문이다. 배정 정보에 `interview_plans`의 질문 5개·채점 기준·연결 회사 항목과 `currentSeq` 1을 담는다(AI 명세 6.1)
   - 질문 행은 만들지 않는다. 응답 `currentQuestion`은 null **[결정]**(API 명세 B-16)
   - 방 만들기·배정이 실패하면 만든 방을 지우고 503 `ROOM_UNAVAILABLE`, 트랜잭션은 롤백해 이전 상태(`READY`·`START_FAILED`)로 둔다 **[결정]**. 방을 연 뒤 커밋이 실패해도 방을 지운다(`TransactionSynchronization`)
   - 외부 호출을 행 잠금 안에서 하는 이유: 같은 면접을 두 번 시작해 방이 둘 생기지 않게 한다. 호출 시간 제한은 호출마다 5초(연결·읽기·전체)라 방 만들기·배정·실패 시 방 지우기까지 최대 15초 잠근다. 멱등 대기(20초)는 이보다 길게 둔다
2. 질문 행은 에이전트가 질문을 말하기 시작할 때 만든다: 결과 메시지 `question.started`(`seq`, `startedAt`, `content`, `criteria`, `promptVersion`, `modelVersion`) → `InterviewQuestion(seq, content, criteria, prompt_version, model_version, created_at = startedAt)` 저장. 같은 `(session_id, seq)`가 이미 있거나, `startedAt`이 면접 시작 시각보다 이르면(다시 시작하기 전 시도의 질문이 늦게 도착) 폐기한다. 이 `created_at`이 다시보기 마커 기준이다. 저장한 질문이 질문 보관함 질문이면 사용 처리한다(AI 명세 2장). 보관함에서 배정할 때 면접 계획의 질문마다 그 보관함 질문을 가리키는 값을 남기고, 사용 처리는 `seq`로 면접 계획의 질문을 찾아 그 값으로 한다
3. 5.5는 답이 없는 마지막 질문 행을 준다. 아직 질문 행이 없으면(시작 직후 포함) 202 `QUESTION_GENERATING`("아직 내지 않음", B-16), 5개에 모두 답했으면 409 `INVALID_SESSION_STATE`
4. 5.14는 `IN_PROGRESS`일 때 입장 토큰만 새로 만든다(재접속용)

### 5.3 답변 저장 (화상 `answer.completed`, 채팅 5.7)
1. **화상**: 결과 메시지 `answer.completed`(`seq`, `answerStartedAt`, `content`, `tokens`, `speech`, `sttGaps`, `endReason`)를 받아 한 트랜잭션에서 질문 행 확인 → `Answer` 저장(`content`·`tokens`·`speech`·`stt_gaps`·`started_at`) → SCORE_ANSWER enqueue. `content` 1~10,000자, `tokens` 10,000개 이하·`0 ≤ startMs ≤ endMs`, `answerStartedAt` 필수이며 어기면 실패 목록으로 옮긴다(5.5-6). `speech`의 타임라인용 값(`trailingOffAtMs` 10,000개 이하·0 이상, `impressions` 3,600개 이하·`atMs` 0 이상·`face` 0~1·점수 0~100·버전 1~100자)이 범위를 벗어나면 그 값만 null로 바꾸고 답변은 저장한다. 저장만 하고 채점·결과에 쓰지 않는 값이기 때문이다. SCORE_ANSWER·EVALUATE 작업 메시지의 `speech`에는 `trailingOffRatio`·`pitchRangeSt`만 담는다(AI 명세 3장). `sttGaps`(STT가 끊겨 인식하지 못한 구간)는 `0 ≤ startMs ≤ endMs`·시각 순이 아니면 구간만 버리고 경고 로그를 남긴 뒤 답변은 저장한다. 에이전트가 이미 한 STT 재연결을 다시 할 수 없고, AI 작업자도 끊긴 구간 없이 채점할 수 있기 때문이다. 저장한 `sttGaps`는 SCORE_ANSWER·EVALUATE 작업 메시지에 그대로 담고, 없으면 넣지 않는다(AI 명세 3·4장). `endReason`(`STT_FAILED` 포함)은 따로 처리하지 않는다. 같은 질문에 답변이 이미 있으면(`answers.question_id` UNIQUE) 버린다. 면접이 `IN_PROGRESS`가 아니면 버린다. 화면이 저장을 확인한 뒤 5.8을 호출한다(API 명세 5.8)
2. **채팅**: 5.7 한 트랜잭션에서 질문 소유·현재 질문 확인 → `Answer` 저장 → SCORE_ANSWER enqueue. 다음 질문으로 넘어가는 신호는 화면이 에이전트에 보낸다(API 명세 면접방 메시지) **[제안]**
3. 답변 음성 파일을 따로 받지 않는다. 채점용 답변별 음성은 **[미정]**(API 명세 B-19)

### 5.3-1 면접관 리액션
- AI 에이전트가 면접방 메시지로 처리하며 BE는 관여하지 않는다 **[결정]**. 처리 내용은 [AI 명세](AI-명세.md) 6장

### 5.4 끝내기 · 결과 생성 (5.8, 5.9)
1. 5.8 한 트랜잭션: `end()` → true면 `PracticeLog`를 해당 시작일(한국 시간, `started_at` 기준) 처음일 때만 저장
   - 응답의 `leveledUp`: 이번에 `PracticeLog`가 새로 저장됐고, 저장 후 `currentStreak`의 뱃지 구간이 저장 전과 다르면 true(6.1). 저장되지 않았으면(같은 날 두 번째 면접, 답변 0개) false
   - 동시 요청 대비: `INSERT … ON CONFLICT (user_id, practice_date) DO NOTHING`으로 넣는다(`PracticeLogRepository.insertIfAbsent`). 제약 위반 예외를 잡고 계속 진행하면 PostgreSQL에서는 트랜잭션 전체가 실패한다
   - 답변 ≥1이면 EVALUATE enqueue(면접의 `company_card_id` 카드를 `companyCard`로 담고, 없으면 생략. AI 명세 4장) → Redis `startAnalysis`(analysisStep ORGANIZING_ANSWERS, 시작 시각, 이번 EVALUATE `jobId`). 5.9도 같다. 화상이면 MERGE_RECORDING도 enqueue하고 합친 녹화 행을 `MERGING`으로 저장한다(5.9에서는 다시 하지 않음)
   - 커밋 뒤 면접방을 삭제(에이전트 퇴장)하고, 화상이면 Egress 녹화를 멈춘다(5.6)
   - 그룹 세션은 `GroupEndService`가 그룹 행 → 참가자 면접 행 순서로 잠그고 같은 종료 처리(`SessionEnder`)를 한다. 녹화 합치기와 면접방 정리는 그룹 단위로 한다(그룹 면접 설계 6.10)
2. 결과 생성은 **비동기**: BE가 결과 메시지 `evaluation.progress`를 받아 `analysisStep`을 `ORGANIZING_ANSWERS → SCORING → WRITING_FEEDBACK`으로 Redis에 갱신한다. 화면은 5.2를 2초마다(임시 값, B-11) 불러 확인한다
   - 최대 대기 10분(`ai-job.analysis-timeout`, B-11 임시 값) **[제안]**: 시작 시각(`analysisStartedAt`)부터 10분이 지나도 ANALYZING이면 5.2 조회 때 면접 행을 잠그고 FAILED로 바꾼다(AI 명세 5장). 그 사이 결과가 저장돼 COMPLETED가 됐으면 그대로 둔다. 잠근 뒤 시간 초과를 다시 확인해, 그 사이 5.9로 다시 시작한 시도는 실패시키지 않는다. 시작 시각(Redis)이 TTL 만료·재시작으로 없으면 면접 종료 시각(`ended_at`, DB)으로 판단해 ANALYZING에 계속 남지 않게 한다
   - 채점·피드백 계산은 AI 분석 작업자가 하고, 저장은 BE가 `evaluation.completed`를 받아 한다([AI 명세](AI-명세.md) 3·4장) **[결정]**
     - 채점 대상: 기준 4개(직무 적합성 · 자소서 검증 · 논리성 · 전달력)
     - 판단 근거: 인재상 부합 · 사업·직무 연결 · 질문 의도 · 구체성을 종합
     - 전달력: 화상은 답변 + 말하기 지표(비어 있으면 빼고), 채팅은 답변 글로 판단
     - 3단계는 BE가 점수로 계산(경계 API 명세 6.3)
   - 자소서 검증도 다른 기준과 같이 3단계로 판정하고, 자소서 대조로 확정한다 **[결정]**
3. 시선 응시 비율은 화면이 브라우저에서 잰 값을 5.8 본문(`gazeRatio`)으로 받는다. 결과가 나오는 화상 면접이면 5.8에서 시선 비율만 채운 `SpeechMetric` 행을 먼저 만들고, `evaluation.completed`를 저장할 때 행을 다시 쓰면서 이 값을 이어 쓴다(AI는 보내지 않는다)

### 5.5 결과 큐 처리 (`ai:results`)
1. `AiResultConsumer`가 `BLMOVE ai:results ai:results:processing RIGHT LEFT`로 메시지를 꺼낸다
2. 메시지 하나를 한 트랜잭션으로 저장하고, 커밋 뒤 처리 중 리스트에서 지운다(`LREM`). 저장 중 BE가 멈춰도 메시지가 처리 중 리스트에 남아 다시 처리할 수 있다
3. `type`별 처리와 버림 조건은 [AI 명세](AI-명세.md) 1.4 표를 따른다. 버리는 메시지도 처리 중 리스트에서 지운다
4. 같은 메시지가 두 번 와도 결과가 같아야 한다: 유일 제약(`answers.question_id`, `uk_interview_questions_session_seq`, `interview_plans` PK)과 상태 조건(`planStatus`·`status`)으로 거른다
5. 5.9 재생성 뒤 이전 EVALUATE 결과가 늦게 오면 거른다: 세션별로 마지막으로 보낸 EVALUATE `jobId`를 Redis 진행 상태(`evaluateJobId`)에 두고 다른 `jobId`의 `evaluation.*`는 버린다. 기록이 없으면(만료) `ANALYZING` 조건만으로 거른다
6. 실패 처리 **[결정]**: DB·Redis 연결 장애, 시간 초과, 잠금 대기처럼 잠시 뒤 될 수 있는 실패만 처리 중 리스트에 두고 5초(`ai-result.retry-delay`)마다 같은 메시지를 다시 처리한다(순서 유지, 장애 동안 메시지를 잃지 않도록 횟수 제한 없음). 그 밖의 실패(JSON이 아님, 모르는 `type`, 필수 필드 없음, 질문 수 틀림, 질문 글·채점 기준 빈 값, DB 제약 위반, 예상하지 못한 오류)는 다시 해도 같으므로 `ai:results:failed`로 옮기고 경고 로그를 남긴다. 처리기가 하나라 한 메시지가 뒤의 모든 결과를 막지 않게 하기 위해서다
7. 처리기는 BE 하나에 스레드 하나로 순서대로 처리한다. 기동하면 처리 중 리스트에 남은 메시지(지난번에 처리 도중 멈춘 것)부터 처리한다
8. 받는 결과: `plan.*`·`question.started`·`answer.completed`·`answer.scored`·`evaluation.*`·`recording.*`·`assignment.rejected`·`room.closed`
9. 그룹 면접 에이전트 결과(`question.*` · `answer.completed` · `followup.decided`)는 `ai:results:group`으로 와서 `GroupResultConsumer`가 같은 규칙(처리 중 리스트 `ai:results:group:processing`, 실패 목록 `ai:results:failed`)으로 따로 처리한다. 그룹 행부터 잠그고 지금 차례인지 확인해야 하므로 `ai:results`로 온 그룹 면접의 `question.started` · `answer.completed`는 버린다(그룹 면접 설계 6.5)
9. `evaluation.completed`(AI 명세 4장): 면접 행을 잠그고 `ANALYZING`·마지막 `jobId`일 때만 한 트랜잭션에서 답변 점수·피드백·`evaluation`(확정본으로 덮어씀)을 쓰고, `session_scores`·`speech_metrics`를 지우고 다시 쓴 뒤 `COMPLETED`·`headline`·`summary`로 바꾼다. `headline`은 30자를 넘으면 자르고, 없으면(이전 AI) 비워 둔다. 커밋 뒤 `analysisStep`을 지운다
   - 실패 목록으로 옮기는 경우: 이 면접의 답변마다 결과가 하나씩이 아님, 기준 4개가 하나씩이 아님, 점수 0~100 밖, 총평·코멘트 255자 초과, 말하기 지표 ±999.99 밖(소수 둘째 자리로 반올림해 저장)
   - 채팅이거나 `speechMetrics`가 null이면 `speech_metrics` 행을 만들지 않는다
10. `evaluation.failed`: 같은 조건에서 `FAILED`, `analysisStep` 지움. `evaluation.progress`: 같은 조건에서 `analysisStep`만 갱신
11. `recording.merged`: `objectKey`가 그 면접의 `recordings/{sessionId}.mp4`가 아니면 실패 목록. 화상 면접이면 합친 녹화 행을 `READY`로 변경하고 `recordingStartedAt`(null 가능)을 저장한다(면접 상태와 무관). 이미 `READY`이면 버리고, 행이 없으면(V10 이전에 끝난 면접) `READY`로 만든다. 앞서 `FAILED`였어도 파일이 올라왔으므로 `READY`로 변경한다. `recording.mergeFailed`는 화상 면접의 `MERGING` 행을 `FAILED`로 변경한다(API 명세 6.4 `videoStatus: FAILED`). 이미 `READY`이거나 행이 없으면 버리고, 다시 합치기(6.5) 뒤 `jobId`가 기다리는 작업(`merge_job_id`)과 다르면 이전 시도의 늦은 실패라 버린다. 두 결과 모두 녹화 행을 잠그고 바꾼다
12. `assignment.rejected`(AI 명세 1.4): 면접 행을 잠그고 `IN_PROGRESS`이며 질문 행이 없을 때만 `START_FAILED`로 바꾸고 면접방을 지운다. `occurredAt`이 면접 시작 시각보다 이르면(다시 시작하기 전 시도의 거절이 늦게 옴) 버린다. 방은 잠근 채 지운다. 커밋 뒤에 지우면 그 사이 다시 시작(5.4)해 연 방을 지울 수 있기 때문이다. `reason`이 `INVALID_ASSIGNMENT`가 아니거나 `occurredAt`이 없으면 실패 목록
13. `room.closed`(AI 명세 1.4 · 6.5): 면접 행을 잠그고 `IN_PROGRESS`인 개인 면접만 끝내기(5.8)와 같이 끝낸다(`SessionEnder`, 시선 비율 없음, 녹화 합치기 작업 등록). 그룹 면접이거나 `occurredAt`이 면접 시작 시각보다 이르면 버린다. `occurredAt`이 없으면 실패 목록

### 5.6 면접방 (LiveKit)
- 구현: `InterviewRoom`(`LiveKitInterviewRoom`), 서버 SDK `io.livekit:livekit-server` 0.16.0(운영 서버 v1.13.10보다 먼저 나온 버전). 설정은 `livekit.*`, 주소·키·시크릿은 환경 변수 `LIVEKIT_URL`(서버 API용)·`LIVEKIT_PUBLIC_URL`(브라우저에 알려 줄 주소, 없으면 `LIVEKIT_URL`)·`LIVEKIT_API_KEY`·`LIVEKIT_API_SECRET`(배포 계획 7장과 같은 이름). 값이 없으면 5.4·5.14가 503 `ROOM_UNAVAILABLE`. 브라우저용 주소의 설정 이름은 `livekit.public-url`이다. `livekit.url`로 두면 Spring이 환경 변수 `LIVEKIT_URL`을 그 이름으로 읽어 공개 주소를 내부 주소로 덮어쓴다(운영에서 두 주소가 다르다)
- 입장 토큰(5.4·5.14): 방 `interview-{sessionId}` 하나, 참가자 이름 `candidate`. 화상은 마이크·카메라 송출·수신·메시지, 채팅은 수신·메시지만. 유효 시간 10분(`livekit.token-ttl`) **[결정]**(API 명세 B-20). LiveKit API 키·시크릿으로 서명(외부 호출 없음)
- 방 만들기: `RoomService.CreateRoom`. 빈 방은 10분 뒤 닫힌다(`empty_timeout`·`departure_timeout`)
- 에이전트 배정: `AgentDispatchService.CreateDispatch`(에이전트 이름 `a301-interviewer`·방 이름·배정 정보, AI 명세 6.1)
- 면접 종료(5.8 커밋 뒤): `RoomService.DeleteRoom`. 에이전트가 나가고 녹화도 끝난다. 실패해도 5.8은 성공으로 두고 로그만 남긴다
- 녹화(화상만): 방을 만들 때 트랙 자동 녹화(`RoomEgress.tracks`)를 켠다 **[결정]**. 방을 만들 때는 아직 트랙이 없어 트랙마다 녹화를 시작할 수 없기 때문이다. 파일 경로 설정은 `recordings/raw/{sessionId}/{startedAtMs}/{publisher_identity}-{track_type}`이고, `startedAtMs`는 면접 시작 시각(`started_at`)의 유닉스 밀리초다. 시작 시각은 밀리초로 잘라 기록해, 방을 만들 때와 합치기 작업을 만들 때 같은 값을 사용한다. 시작 실패 뒤 다시 시작(5.4)하면 시작 시각이 새로 기록되므로 이전 시도의 트랙과 다른 위치에 녹화되고, 합치기 작업에는 마지막 시도의 위치를 전달한다. 이 경로를 적용하기 전에 녹화한 원본(`recordings/raw/{sessionId}/` 바로 아래)은 `recordings/raw/{sessionId}/{startedAtMs}/`로 복사한다. 그 면접의 `started_at`은 원본을 녹화한 마지막 시도의 시각이기 때문이다. 새 경로를 쓰는 BE를 배포하기 전에 한 번 복사하고, 배포 전에 시작해 배포 뒤에 끝난 면접의 원본도 옮기도록 그 면접이 모두 끝난 뒤 한 번 더 복사한다. 그 사이 합치기에 실패한 면접은 다시 합치기(API 명세 6.5)로 복구한다. 기존 위치의 원본은 복사와 합치기가 정상인지 확인한 뒤 삭제한다. LiveKit 서버(v1.13.10 `getFilePath`)가 경로에 `{track_id}`가 없으면 `-{track_id}`를 붙이고, Egress가 코덱에 맞춰 확장자를 붙인다. 그래서 실제 파일은 `candidate-video-TR_…mp4`·`candidate-audio-TR_…ogg`·`interviewer-audio-TR_…ogg`이고, 재접속으로 트랙을 다시 올리면 같은 종류 파일이 하나 더 생긴다(덮어쓰지 않음). 합치기 작업은 `rawPrefix` 아래 파일을 이름 앞부분으로 찾는다 **[결정]**(AI 명세 7장). 에이전트는 참가자 이름 `interviewer`로 들어온다(AI 명세 6.1)
  - `{track_type}`은 `video`·`audio`(소문자, Egress `track_worker.go`)
  - S3 키는 `LIVEKIT_EGRESS_S3_ACCESS_KEY`·`LIVEKIT_EGRESS_S3_SECRET`(버킷·리전은 `S3_BUCKET`·`AWS_REGION`)로 요청에 담는다. LiveKit Cloud(개발)는 저장소가 없으면 방 만들기를 400 `egress request missing output`으로 거절한다(확인함). 키가 없으면 Egress 서버 설정의 저장소를 쓴다(셀프 호스팅, 운영 배포 계획 6.2)
  - 녹화 확인: 개인·그룹 화상 면접의 첫 `question.started` 저장을 커밋한 뒤 10초(임시 값)에 `ListParticipants`·`ListEgress`로 참가자의 영상·음성과 면접관 음성 트랙의 녹화 상태를 확인한다. 송출 중이며 녹화가 시작 중(`EGRESS_STARTING`)이거나 진행 중(`EGRESS_ACTIVE`)인 작업이 없는 트랙만 경고를 기록하고 `StartTrackEgress`로 재요청한다. 자동 녹화와 같은 원본 경로에 `{participant}-{track_type}-{track_id}-retry` 이름으로 저장해 자동 녹화 파일의 덮어쓰기를 방지한다. 재요청 실패 시에도 면접은 계속 진행한다.
- LiveKit 웹훅은 쓰지 않는다 **[제안]**(팀원 안 「Egress 종료 웹훅으로 녹화 등록」과 다름). 원본 위치는 BE가 녹화를 시작할 때 정하므로 종료 알림 없이도 합치기 작업에 넣을 수 있다

## 6. 계산 규칙 (저장하지 않음)

### 6.1 연습 면접 · 스트릭 **[결정]**
- 연습 면접 = 답변 1개 이상으로 끝난 면접(`ANALYZING`·`COMPLETED`·`FAILED`). 면접 수·연습 시간은 모두 이 기준. 상태 목록은 `SessionStatus.PRACTICE` 한 곳에 두고, 날짜별 건수·시간은 `InterviewStatsService.daily`(3.1·5.13·7.1)로 계산한다
- 연습한 날 = `practice_logs`에 있는 한국 시간 면접 시작 날짜. 답변 1개 이상으로 종료한 뒤 기록하며, 자정·월 경계를 넘어도 시작일에만 기록한다.
- `currentStreak`: 오늘 기록이 있으면 오늘부터, 없으면 어제부터 거꾸로 빠짐없이 이어진 날 수. 어제도 없으면 0
- `bestStreak`: 전체 기록에서 가장 긴 연속 구간
- `homeState`: 기록 없음 → `FIRST_VISIT` / 오늘 기록 있음 → `DONE_TODAY` / 어제 기록 있음 → `NOT_DONE_TODAY` / 그 외 → `BROKEN`
- 스트릭은 연습 면접을 끝낸 순간(5.8에서 `PracticeLog` 저장) 오른다. 연습 기록은 `PracticeService`로만 넣고(5.8 끝내기, 8.14 유지권), 스트릭도 `PracticeService`에서만 계산한다
- 뱃지 구간: 0 / 1–2 / 3–5 / 6–7 / 8–13 / 14+일 **[결정: Figma]**
- `leveledUp`(5.8 응답): 이번 끝내기로 시작일 기록이 추가되어 현재 스트릭의 뱃지 구간이 바뀌었으면 true. 비교 기준일은 종료 요청 시점의 한국 날짜(오늘)다. 즉 그날 첫 연습 기록이 저장되고 `currentStreak`가 1·3·6·8·14일이 된 경우(5.4). 면접 끝내기는 한 번만 호출되므로 레벨업도 한 번만 전달된다. 화면은 이 값을 기억해 뒀다가 S08에서 레벨업을 띄운다
- 홈·통계의 오늘/주/월 구분도 한국 시간 시작일 기준이다. 자정을 넘긴 세션은 전체 시간을 시작 날짜에 포함한다.
- 연습 시간(분) = Σ(`ended_at − started_at`) / 60. 연결이 끊겨 멈춘 시간은 포함된다(멈춘 시간은 Redis에만 있어 종료 후 사라짐) **[제안: 필요하면 종료 시 저장 방법 협의]**

### 6.2 성장 리뷰 (7.1, 7.2, 3.1) **[결정]**
- 성장 리뷰는 별도 테이블 없이 `session_scores`·`answers`로 계산한다
- 그날 = 한국 시간 `started_at` 날짜. 그날 점수 = 그날 시작한 `COMPLETED` 면접들의 `session_scores.score` 기준별 평균(반올림 정수 **[제안]**)
- 비교 대상 = 그날 이전 가장 최근 연습일 중 결과(`COMPLETED`)가 있는 날. 분석 중·실패만 있는 날은 점수가 없어 건너뛴다 **[제안]**. `delta` = 그날 − 비교 대상(비교 대상이 없으면 null, `isFirst` true)
- 리뷰가 있는 날 = 그날 시작한 `COMPLETED` 면접이 있는 날. 기준 점수가 4개가 아닌 면접은 경고 로그를 남기고 계산에서 뺀다(과거 면접 하나로 이후 리뷰가 모두 실패하지 않게) **[제안]**. 없으면 7.1은 404 `GROWTH_REVIEW_NOT_FOUND`, 7.2 목록에서 빠진다. `interviewCount`·`practiceMinutes`는 5.13과 같은 연습 면접(분석 중·실패 포함) 기준
- 다음에 해볼 것 = 그날 마지막으로 시작한 면접의 `interview_sessions.summary` 한 문장. 결과 생성 때 EVALUATE 작업에 그날 앞선 면접들의 `summary`(`earlierSummaries`)를 담아 그날 누적 요약으로 만든다(AI 명세 4장). 비었으면 그 앞 면접 것, 모두 비었으면 빈 배열
- `criteria[].comment` = 그날 마지막 면접의 `comment`
- 7.2 / 3.1 `recentReviews`의 `criterion·delta` = 그날 가장 많이 오른 기준(`delta` > 0). 동점이면 기준 순서(JOB_FIT·COVER_LETTER·LOGIC·DELIVERY)로 앞선 것. 오른 기준이 없으면 `DELIVERY`·`0`, 첫 연습일이면 둘 다 null **[결정]**
- 3.1 `todayImprovements` = 오늘 `delta > 0`인 기준, 큰 순(동점이면 기준 순서). 오늘 결과가 아직 없으면(분석 중) 빈 배열
- 3.1 `nextActions`·`nextActionsDate` = 오늘까지 가장 최근 리뷰의 다음에 해볼 것과 그 날짜(오늘 결과가 있으면 오늘). 리뷰가 없거나 그 리뷰에 다음에 해볼 것이 없으면 빈 배열·null
- 3.1은 7.1·7.2와 같은 계산을 쓰며, 리뷰 계산은 한 번만 한다(`GrowthReviewService.homeReviews`)

### 6.3 기타
- `latestJobTitle` = 가장 최근 면접에 쓴 지원서의 직무
- `grade` = `Grade.of(score)`. 경계는 API 명세 6.3 **[결정]**
- 결과가 완전한지 = 기준 4개가 하나씩 있는지(`Criterion.coversAllOnce`). 결과 저장 검사·5.13·6.3·7.x가 같은 확인을 쓴다
- 6.3·6.4는 `COMPLETED`만 준다. 없거나 남의 면접 404 `SESSION_NOT_FOUND`, `ABORTED` 409 `NO_RESULT`, 그 밖(`ANALYZING`·`FAILED`, 아직 끝나지 않은 면접) 409 `RESULT_NOT_READY`. 기준 점수가 4개가 아니면 500 `INTERNAL_ERROR`(5.13과 같음)
- 6.4 `videoStatus`(화상만): 합친 녹화 행(`SESSION_VIDEO`, `recordings/{sessionId}.mp4`)이 `READY`이면 `READY`이고 `videoUrl`은 Presigned GET이다. 행이 `FAILED`이거나, `MERGING`이거나 행이 없는데 면접 종료(`ended_at`, 그룹 면접은 그룹 종료, 다시 합쳤으면 그 요청 시각) 후 15분(`ResultService.MERGE_WAIT`, 임시 값)이 지났으면 `FAILED`, 그 밖에는 `MERGING`이다. 15분 판정은 저장하지 않고 조회할 때 계산하므로 늦게 온 `recording.merged`로 `READY`가 된다. `READY`가 아니면 `videoUrl`은 null이고 질문 목록은 그대로 준다
- 6.4 `recordingStartedAt`(화상만): 합친 녹화 행에 저장한 `recording.merged`의 `recordingStartedAt`이다. AI가 녹화 시작 시각 없이 이어 붙여 합쳤거나(값 null) 채팅이면 null이다
- `elapsedSeconds` = (`ended_at` 또는 지금) − `started_at` − 멈춘 시간(Redis). `SessionRuntime.elapsedSeconds()`

### 6.4 연습 면접 목록 (5.13)

- 로그인한 회원의 세션 중 답변이 1개 이상이고 `ANALYZING`·`COMPLETED`·`FAILED`인 세션을 조회한다. 날짜는 한국 시간 `started_at` 기준이며 날짜 시작 이상·다음 날 시작 미만 범위를 사용한다. 스트릭도 같은 시작일 기준이며, 연습 기록 달력의 날짜별 횟수는 5.15로 조회한다
- 세션을 `started_at DESC, id DESC`로 먼저 페이징하고, 해당 페이지의 답변 수·기준별 등급을 일괄 조회한다. 기본 크기는 5(허용 1~20)다. 점수 4개를 join한 행에 직접 페이징하면 세션 중복과 잘못된 전체 건수가 생기므로 피한다
- 회사·직무는 해당 세션이 참조한 지원서, 한 줄 총평은 `interview_sessions.headline`, 등급은 `session_scores`에서 읽는다. 새 평가를 생성하지 않는다. 분석 중·실패는 총평 null·등급 빈 배열이다
- 날짜별 전체 건수·시간 집계는 페이지 제한 없이 계산한다. 보관함 전체 건수는 날짜 필터를 적용하지 않는다. 소유자·탈퇴 여부·연습 면접 조건은 목록과 집계에 동일하게 적용한다
- 시간은 선택 날짜 전체 세션의 `ended_at − started_at` 초 합 / 60 내림으로 계산한다. `elapsedSeconds`와 혼용하지 않는다

### 6.5 월별 연습 면접 횟수 (5.15)

- `GET /interview-sessions/calendar?month=YYYY-MM`. 5.13과 같은 회원·탈퇴 여부·상태·답변 존재 조건을 사용한다. 한국 시간 시작일 기준으로 조회하며 월 시작 이상·다음 월 시작 미만 범위를 적용한다.
- DB에서 월 전체를 날짜별 `COUNT(*)`로 한 번 집계한다. 답변 존재 여부는 `EXISTS`로 검사해 답변 수만큼 면접이 중복 집계되지 않게 한다. 세션·답변 본문이나 평가를 가져오지 않는다.
- 서비스에서 월 1일~말일을 채우고 집계에 없는 날짜를 0회로 만든다. 응답은 `month`, `content[{ practiceDate, interviewCount }]`이며 페이지를 나누지 않는다. 기존 일별 목록과 스트릭 집계 계약은 유지한다.

## 7. Redis 키 **[제안]**

| 키 | 값 | TTL | 쓰는 곳 |
|---|---|---|---|
| `refresh:{SHA-256(token)}` | `userId:로그인 시각(epoch 밀리초)`. 재발급해도 로그인 시각은 이어진다(예전 형식 `userId`는 아주 오래전 로그인으로 본다) | 리프레시 유효 기간(BE 결정) | 1.2~1.7. 재발급 시 삭제 후 새로 저장(회전) |
| `refresh-user:{userId}` | 그 회원의 `refresh:` 키 정렬 집합(점수: 만료 시각 epoch 초) | 마지막 발급 후 리프레시 유효 기간 | 발급 때 넣으며 만료 시각이 지난 키를 정리하고, 재발급·로그아웃 때 뺀다. 2.7 탈퇴 · 2.3 · 9.10 비밀번호 변경 때 집합의 키를 모두 지운다 |
| `session:{sessionId}:runtime` | Hash. 필드 `planStatus`·`planProgress`·`analysisStep`·`pausedSeconds`·`planStartedAt`·`analysisStartedAt`(epoch 밀리초). 값이 없으면 필드 없음. **BE만 쓴다** **[결정]**: `planProgress`·`analysisStep`은 결과 메시지(`plan.progress`·`evaluation.progress`)를 받아 쓴다. `evaluateJobId`는 마지막으로 보낸 EVALUATE `jobId`(5.5) | BE가 쓸 때마다 1일(결과 생성 시작 = 면접 종료 + 1일) | 5.x. `planStatus`가 없을 때 플랜 행이 있으면 READY(AI 명세 1.2), 없으면 FAILED **[제안]**(기록을 잃은 면접을 5.3으로 다시 만들 수 있게. `SessionRuntimeService`) |
| `ai:jobs:plan` | List. PLAN·EXTRACT_CLAIMS 작업 메시지 JSON(AI 명세 1.3). BE `LPUSH`, 작업자 `BLMOVE`로 `ai:jobs:plan:processing`에 옮겨 처리 | 없음 | 4.1·5.1·5.3 (5.0) |
| `ai:jobs:recording` | List. MERGE_RECORDING 작업 메시지 JSON. BE `LPUSH`, 작업자 `BLMOVE`로 `ai:jobs:recording:processing`에 옮겨 처리 | 없음 | 5.8(화상) (5.0) |
| `ai:jobs` | List. SCORE_ANSWER·EVALUATE 작업 메시지 JSON. BE `LPUSH`, 작업자 `BLMOVE`로 `ai:jobs:processing`에 옮겨 처리 **[결정]** | 없음 | 답변 저장·5.8·5.9 (5.0) |
| `ai:jobs:processing` · `ai:jobs:plan:processing` · `ai:jobs:recording:processing` | List. 큐별로 작업자가 처리 중인 작업 메시지. 끝나면 작업자가 지운다(AI 쪽) | 없음 | BE는 큐별 길이만 지표로 본다(`AiQueueMetrics`, 대기 · 처리 중 지표에 `queue` 태그로 큐 이름) |
| `ai:results` | List. AI 결과 메시지 JSON(AI 명세 1.4). AI `LPUSH`, BE `BLMOVE`로 `ai:results:processing`에 옮겨 처리 | 없음 | 5.5 |
| `ai:results:failed` | List. 다시 처리해도 저장할 수 없는 결과 메시지 원문 **[결정]** | 없음(확인 후 수동 정리) | 5.5 |
| `login-fail:{SHA-256(정규화한 이메일)}` | 성공하지 못한 로그인 시도 횟수 | 시도할 때마다 15분으로 다시 맞춤 | 1.3. 비밀번호를 확인하기 전에 Lua 스크립트로 잠김 확인과 세기를 한 번에 한다(동시에 보낸 요청이 5번을 넘지 못하게). 5 이상이면 세지 않고 남은 시간으로 429 `LOGIN_LOCKED`. 로그인에 성공하면 지운다 (`RedisLoginAttemptStore`) |
| `social-signup:{SHA-256(token)}` | `SocialProfile` JSON(제공자 · 제공자 회원 번호 · 이메일 · 닉네임) | `oauth.signup-token-ttl`(10분) | 1.6에서 처음 온 사람에게 가입 토큰을 줄 때 넣고, 1.7에서 읽은 뒤 가입에 성공하면 지운다(실패하면 남겨 다시 보낼 수 있게) |
| `password-reset:{SHA-256(token)}` | `userId:발급 시각(epoch 밀리초)` | `password-reset.token-ttl`(30분) | 1.8에서 이메일 회원마다 넣고, 1.9에서 GETDEL로 한 번만 쓴다. 발급 시각 뒤에 비밀번호가 바뀌었으면 쓸 수 없다 |
| `password-reset-wait:{SHA-256(정규화한 이메일)}` | `1` | `password-reset.resend-interval`(30초) | 1.8. SET NX로 같은 이메일의 재요청을 막는다(가입하지 않은 이메일도 같게) |
| `admin-logout:{SHA-256(token)}` | `1`. 로그아웃한 관리자 액세스 토큰 | 그 토큰의 남은 유효 시간 | 8.2에서 넣고, 관리자 API 인증 때 있으면 거절 |
| `upload:{objectKey}` | userId · 용도(문의 사진은 용도만) | Presigned 만료와 같게(문의 사진은 1시간) | 2.5에서 "본인에게 발급된 키"인지, 9.1 · 9.4에서 "발급했고 아직 안 쓴 키"인지 확인 |
| `idem:{userId}:{Idempotency-Key}` | `IdempotencyRecord` JSON: 요청 지문(메서드·경로·본문 SHA-256) + 첫 성공 응답(상태·Content-Type·본문) | 처리 중 1분, 끝난 응답 24시간 **[결정]** | 5.1·5.4·5.7·5.8 (8장) |

ERD 메모의 "비밀번호 재설정 토큰"은 DB 테이블이 아니라 Redis `password-reset:` 키로 둔다.

## 8. 멱등성 **[결정]**

컨트롤러 메서드에 `@Idempotent`를 붙이면 `IdempotencyInterceptor`가 처리하고, Swagger에 필수 `Idempotency-Key` 헤더가 표시된다. `IdempotencyFilter`는 이 헤더가 있는 요청만 본문을 미리 읽고 응답을 모아 둔다.

1. 헤더가 없거나 UUID가 아니면 400 `VALIDATION_FAILED`(`errors[].field`: `Idempotency-Key`)
2. 요청 지문 = SHA-256(메서드 + 경로 + 본문). 같은 키를 다른 API에 쓰면 다른 요청으로 본다
3. 처리 전에 `idem:` 키를 `SET NX`로 잡는다(처리 중 표시, 1분). 서버가 처리 도중 멈춰도 1분 뒤 같은 키로 다시 시도할 수 있다
4. 이미 있고 지문이 같으며 처리가 끝났으면 저장한 첫 응답(상태·본문)을 그대로 돌려준다. 컨트롤러는 실행하지 않는다
5. 지문이 다르면 바로 409 `IDEMPOTENCY_KEY_REUSED`. 같은 요청이 아직 처리 중이면 끝날 때까지 최대 20초(`idempotency.wait-timeout`, 5.4가 면접방을 여는 최대 15초보다 길게) 기다린다: 성공했으면 그 응답을 돌려주고, 실패해 처리 중 표시가 지워졌으면 이번 요청이 처리한다. 그래도 끝나지 않으면 409 `IDEMPOTENCY_KEY_REUSED`. 화면은 이 409를 받으면 새 키를 쓰므로, 바로 409를 주면 같은 면접이 두 번 만들어질 수 있다
6. 2xx로 끝나면 응답을 24시간 저장한다. 이 요청의 처리 중 표시가 그대로이거나 만료돼 없을 때만 저장하고, 그 사이 다른 요청(다른 본문)이 잡은 표시는 덮어쓰지 않는다. 4xx·5xx로 끝나면 처리 중 표시를 지워 같은 키로 다시 시도할 수 있게 한다(끝난 기록은 지우지 않음)

## 9. 인증

### 로그인·토큰 정책 **[결정]**

- 액세스 토큰: JWT(짧게), 리프레시 토큰: 불투명 값 + Redis(길게, 자동 로그인 유지)
- 재발급마다 리프레시 토큰을 새로 발급하고 이전 값은 폐기(회전). 폐기된 값으로 요청하면 401 `REFRESH_TOKEN_INVALID`
- 여러 기기 동시 로그인을 허용한다. 로그인마다 별도 리프레시 토큰을 발급하며 다른 기기의 토큰은 유지한다.
- 로그아웃은 인증한 회원이 요청에 제출한 리프레시 토큰만 폐기한다. 다른 기기의 토큰과 액세스 토큰은 유지한다. 이미 폐기된 토큰도 204로 응답한다.
- 재발급은 제출한 토큰만 소비·회전하며 다른 기기의 토큰에는 영향을 주지 않는다. Redis GETDEL로 같은 토큰의 동시 재사용을 막는다.
- 탈퇴(2.7)는 비밀번호를 확인하고(소셜 회원은 확인하지 않고 소셜 연결도 탈퇴 처리), 그룹 대기실 · 시작 실패 그룹에서 나간 뒤(10.6과 같음, 회원 → 그룹 행 잠금) 진행 중인 면접이 있으면 409 `INTERVIEW_IN_PROGRESS`로 막는다. 끝내기 없이 떠나 `IN_PROGRESS`로 남은 면접이 탈퇴를 계속 막지 않도록 시작한 지 `interview.withdraw-block-window`(2시간, 그룹 안전장치보다 김) 안의 면접만 본다. 탈퇴 회원은 그룹 참가자에서 빠지므로 진행 중인 그룹 면접의 차례가 멈추지 않게 하기 위함이다. 막히지 않으면 `deleted_at`을 기록한 뒤 `refresh-user:{userId}`로 모든 기기의 리프레시 토큰을 폐기한다. 이후 로그인·재발급·JWT 검증은 탈퇴 회원을 조회하지 않아 막힌다(액세스 토큰도 만료 전에 401).
- 토큰 폐기가 실패해도 탈퇴는 성공으로 둔다. 남은 토큰은 재발급에서 탈퇴 회원으로 거절된다. 이 집합이 생기기 전에 발급된 토큰도 같은 이유로 쓸 수 없다.
- 비밀번호 변경(2.3 회원 · 9.10 관리자)은 회원 행을 잠그고 비밀번호를 바꾼 뒤 변경 기록을 남기고, 커밋 뒤 `refresh-user:{userId}`로 모든 기기의 리프레시 토큰을 폐기한다(`PasswordChangeService`). 2.3은 폐기한 뒤 바꾼 기기에 새 액세스·리프레시 토큰을 준다. 새 리프레시 토큰의 로그인 시각은 변경 기록 시각(밀리초로 맞춤)과 같아 재발급에서 막히지 않는다. 변경 시각은 회원 행의 `password_changed_at`(V24)에도 남기고, 회원 토큰 검증이 이미 읽는 회원 행에서 액세스 토큰 발급 시각(`iat`)이 이보다 이르면 401 `UNAUTHORIZED`로 거절한다(요청마다 쿼리를 늘리지 않음). `iat`는 초 단위라 변경 시각도 초 단위로 내려 비교한다. 그래서 2.3 응답의 새 토큰은 막히지 않고, 같은 초 안에 바꾸기 직전 발급된 토큰만 남을 수 있다 **[결정]**. 폐기가 실패해도 변경은 성공으로 둔다. 재발급(1.4)은 리프레시 토큰의 로그인 시각이 마지막 비밀번호 변경 기록보다 이르면 401 `REFRESH_TOKEN_INVALID`로 거절하므로, 폐기가 실패하거나 재발급과 겹쳐도 변경 전 기기는 다음 재발급에서 막힌다
- 로그인(1.3)은 같은 이메일로 5번 연속 틀리면 15분 동안 막는다(429 `LOGIN_LOCKED`, `Retry-After` · `retryAfterSeconds`). 이메일별로 세므로 IP를 바꿔도 막히고, 가입하지 않은 이메일도 같게 세어 잠김으로 가입 여부가 드러나지 않는다. 남이 일부러 틀려 잠글 수 있어 영구 잠금 대신 15분으로 둔다 **[결정]**
- 로그인(1.3)이 옛 비밀번호를 확인한 직후 비밀번호가 바뀌면, 그 로그인 토큰은 변경 쪽 폐기보다 늦게 생겨 남을 수 있다. 그래서 로그인은 토큰을 만든 뒤 회원을 다시 읽어, 비밀번호가 바뀌었거나 탈퇴했으면 그 토큰을 지우고 401 `LOGIN_FAILED`로 응답한다. 다시 읽을 때 아직 그대로였다면 토큰이 먼저 생긴 것이라 변경 쪽 폐기가 지운다
- 문의(9.1 · 9.3 ~ 9.5)는 로그인 없이도 부를 수 있다(`SecurityConfig` permitAll). 토큰을 보내면 검증을 거쳐 회원으로 처리하고, 무효한 토큰이면 다른 API처럼 401이다
- 액세스 토큰의 `nickname` 클레임은 발급 시점 값이다. 닉네임 변경(2.2)은 새 액세스 토큰을 함께 주고 리프레시 토큰은 유지한다. 다른 기기의 토큰은 다음 재발급 때 바뀐 값이 된다.
- Redis 키에는 토큰 원문 대신 SHA-256 해시를 사용하고, 값에 회원 ID를 저장하고 키에 TTL을 설정한다.

### 비밀번호 찾기 (1.8 · 1.9) **[결정]**

- 메일은 Gmail SMTP(`spring.mail.*`)로 보낸다. 계정 · 앱 비밀번호는 환경 변수 `MAIL_USERNAME` · `MAIL_PASSWORD`로만 받고, 링크가 여는 FE 화면 주소는 `PASSWORD_RESET_URL`이다. `MAIL_USERNAME`이 없으면 메일을 보내지 않고 경고만 남긴다(로컬 개발). 메일 서버 연결은 상태 확인(`/actuator/health`)에 넣지 않는다(`management.health.mail.enabled: false`)
- 1.8은 가입 여부를 드러내지 않는다. 결과와 관계없이 204이고, 메일은 가상 스레드로 따로 보내 메일 서버를 기다리는 시간이 응답에 드러나지 않게 한다. 재요청 간격(30초)은 가입하지 않은 이메일에도 똑같이 건다
- 1.9는 `PasswordChangeService.changeByReset`이 회원 행을 잠그고, 링크 발급 시각 뒤에 비밀번호가 바뀌지 않은 이메일 회원일 때만 바꾼다. 변경 기록은 `RESET`, 2.3 · 9.10처럼 `password_changed_at`을 남기고 모든 리프레시 토큰을 폐기해 바꾸기 전 액세스 토큰도 401이 된다. 로그인 잠금 키(`login-fail:`)도 지운다
- 링크 토큰은 GETDEL로 꺼내므로 같은 링크를 동시에 보내도 한 번만 바뀐다. 꺼낸 뒤 검사에서 실패해도 그 링크는 다시 쓸 수 없다

### 소셜 로그인 (1.6 · 1.7) **[결정]**

- 화면이 제공자 인가 코드를 받아 BE에 넘기고, BE가 제공자 서버에서 토큰을 받아 회원 정보를 읽는다(`KakaoLoginClient` · `GoogleLoginClient`, `RestClient`). 구글은 OpenID Connect 사용자 정보(userinfo)를 읽고, 회원 번호는 `sub`다. 제공자 토큰은 회원 정보를 읽는 데만 쓰고 저장하지 않는다. 로그인에 성공하면 1.3과 같은 우리 토큰을 주므로 재발급·로그아웃·JWT 검증은 그대로다
- `redirectUri`는 설정에 등록한 주소만 받는다(다른 주소로 받은 코드를 끼워 넣지 못하게). `state`(CSRF)는 화면이 만들고 확인한다
- 처음 온 사람은 회원을 바로 만들지 않고 가입 토큰(`social-signup:`)으로 제공자 회원 정보를 맡아 둔다. 약관 동의(1.7) 뒤 회원 · 약관 동의 · 소셜 연결을 한 트랜잭션으로 만들고, 커밋한 뒤 가입 토큰을 지우고 우리 토큰을 만든다. 이미 연결된 소셜 계정이면 새로 만들지 않고 그 회원으로 로그인한다(같은 가입 토큰을 겹쳐 보내도 회원은 하나). 가입이 겹쳐 유일 제약(이메일 · 소셜 계정)에 걸리면, 연결이 생겼으면 그 회원으로 로그인하고 같은 이메일 회원이 생겼으면 409로 답한다
- 이메일은 제공자가 확인한 것만 쓴다(카카오 `is_email_valid` · `is_email_verified`, 구글 `email_verified`). 회원 문의 · 관리자 검색 등이 이메일을 쓰므로 없으면 가입하지 않는다(400 `SOCIAL_EMAIL_REQUIRED`). 카카오 앱 동의 항목에서 이메일을 필수로 둔다
- 같은 이메일의 회원이 있어도 계정을 합치지 않는다(409 `SOCIAL_EMAIL_DUPLICATED`). 확인하지 않은 연결로 남의 계정에 들어가지 않게 하기 위해서다. 계정 연결은 로그인한 회원이 직접 한다(2.12)
- 소셜 회원은 비밀번호가 없다. 1.3은 비밀번호 없는 회원을 고르지 않고, 2.3 · 9.10은 409 `PASSWORD_NOT_SET`, 2.7은 비밀번호를 묻지 않는다. 비밀번호 변경 기록이 없으므로 재발급(1.4)의 비밀번호 변경 확인에도 걸리지 않는다
- 설정은 `oauth.*`. 키는 환경 변수 `KAKAO_CLIENT_ID`(REST API 키) · `KAKAO_CLIENT_SECRET`(켰을 때만) · `KAKAO_REDIRECT_URIS`(쉼표로 구분), `GOOGLE_CLIENT_ID` · `GOOGLE_CLIENT_SECRET`(둘 다 필수) · `GOOGLE_REDIRECT_URIS`로만 받는다. 키가 없으면 1.6이 503 `SOCIAL_LOGIN_UNAVAILABLE`. 제공자 호출은 연결 · 응답 각 5초(`oauth.timeout`)

### 소셜 계정 연결 (2.12 · 2.13) **[결정]**

- 이메일 회원이 로그인한 뒤 카카오 계정을 연결한다. 연결하면 1.6이 그 카카오 회원 번호로 이 회원을 찾아 로그인하고, 연습 알림을 켤 수 있다. 이메일이 달라도 연결한다(로그인한 본인이 카카오 로그인까지 했으므로). 이번에는 카카오만 받는다(구글 연결 · 구글 회원의 카카오 연결은 범위 밖)
- 회원마다 연결은 하나다(`user_social_accounts`를 그대로 쓰고, V16에서 회원마다 하나만 남게 부분 UNIQUE 인덱스 `uk_user_social_accounts_user_active`를 더했다). 소셜 회원 · 이미 연결한 회원은 409 `SOCIAL_ALREADY_LINKED`. 인가 코드는 한 번만 쓸 수 있어 카카오를 부르기 전에 먼저 확인한다
- 카카오 호출(`KakaoLoginClient`, 1.6과 같음)은 트랜잭션 밖에서 하고, 저장은 회원 행을 잠그고 다시 확인한 뒤 한다. 그 카카오 계정이 다른 회원에게 연결돼 있으면 409 `SOCIAL_ACCOUNT_IN_USE`. 겹친 가입 · 연결은 유일 인덱스가 막는다: 같은 카카오 계정(`uk_user_social_accounts_active`)은 409 `SOCIAL_ACCOUNT_IN_USE`, 같은 회원(`uk_user_social_accounts_user_active`)은 409 `SOCIAL_ALREADY_LINKED`
- 쓸 수 없는 인가 코드는 1.6의 401 대신 400 `SOCIAL_LINK_FAILED`로 답한다. 로그인한 회원의 요청이라 401이면 화면이 로그인 만료로 오해한다
- 2.1은 소셜 회원의 `socialProvider`와 이메일 회원의 `linkedProvider`를 나눠 준다. `socialProvider`는 "비밀번호가 없다"는 뜻으로 화면이 쓰고 있어 연결한 이메일 회원에게는 넣지 않는다
- 해제(2.13)는 연결 행을 지우고, 같은 트랜잭션에서 연습 알림 토큰을 지운다(시각은 남김). 소셜 회원은 끊으면 로그인할 방법이 없어 409 `PASSWORD_NOT_SET`. 카카오 쪽 앱 연결 끊기(unlink)는 하지 않는다. 연습 알림 켜기(2.9)가 카카오를 부르는 사이 해제했으면, 저장 전에 회원 행을 잠그고 연결을 다시 확인해 켜지 않는다

### 카카오톡 연습 알림 (2.8 ~ 2.11) **[결정]**

- 설정 화면의 "연습 알림 메일"을 카카오톡 "나에게 보내기"로 대신한다. 카카오 계정이 연결된 회원(카카오로 가입했거나 2.12로 연결한 이메일 회원)만 받을 수 있다(그 밖은 409 `PRACTICE_ALARM_UNAVAILABLE`)
- 동의는 알림을 켤 때 받는다. 로그인(1.6)은 바꾸지 않고, 알림을 원하는 회원의 토큰만 저장하기 위해서다. 화면이 카카오 인가 요청에 `scope=talk_message`를 붙이고 로그인과 같은 콜백 주소로 받은 인가 코드를 2.9로 보낸다
- 2.9: 인가 코드를 토큰으로 바꾸고 동의 항목 API(`/v2/user/scopes`)로 카카오 회원 번호와 `talk_message` 동의를 확인한다. 연결된 카카오 계정(`user_social_accounts.provider_user_id`)과 다르면 400 `KAKAO_ACCOUNT_MISMATCH`, 동의하지 않았으면 400 `KAKAO_MESSAGE_CONSENT_REQUIRED`. 카카오 호출은 트랜잭션 밖에서 하고, 저장은 회원 행 → 알림 행 순서로 잠그고 한다(탈퇴 · 토큰 갱신과 겹쳐도 덮어쓰지 않게)
- 보내기(`PracticeAlarmSender`): 매분(한국 시간) 그 시각을 고른 회원 중 켜져 있고 · 탈퇴하지 않았고 · 오늘 연습 기록(`practice_logs`)이 없고 · 오늘 보내지 않은 회원을 찾는다. 지난 10분 안의 시각도 함께 찾아, 앞 작업이 길어졌거나 서버가 잠깐 멈춰 건너뛴 분을 늦게라도 보낸다(그보다 오래된 알림은 보내지 않고, 자정 전으로 거슬러 가지 않는다). 회원마다 오늘 보낼 차례를 먼저 가져가고(`last_sent_on`) 보낸다. 실패해도 그날은 다시 보내지 않는다(최대 하루 한 번). 배포 중 서버 두 대가 겹쳐도 한 번만 보낸다
- 주기 작업 스레드는 4개다(`spring.task.scheduling.pool.size`, 기본 1개). 카카오 호출(최대 5초)이 길어져도 AI 작업 재발행(5초마다) 같은 다른 주기 작업이 밀리지 않는다
- 문구는 스트릭으로 정한다. 어제까지 이어졌으면 "오늘 연습하면 N일 연속이에요!", 아니면 연습을 권한다. 버튼 링크는 `KAKAO_REDIRECT_URIS` 첫 주소의 도메인(개발 · 운영 주소가 각자 첫 번째)이며, 카카오 앱 플랫폼(Web) 사이트 도메인에 등록해야 열린다
- 토큰: 액세스 토큰이 1분 안에 만료되면 리프레시 토큰으로 새로 받아 저장하고 보낸다. 만료 전인데 401이면 한 번만 새로 받아 다시 보낸다. 카카오는 리프레시 토큰이 1개월 미만으로 남았을 때 갱신해야 새로 주므로, 매일 4시 30분에 28일 안에 만료될 토큰을 갱신한다(매일 연습해 알림을 받지 않는 회원도 끊기지 않게)
- 리프레시 토큰이 거절되거나(`invalid_grant`) 회원이 동의를 철회했거나(-402) 앱 연결을 끊었으면(-101) 알림을 끈다. 그 사이 회원이 다시 켜 토큰이 바뀌었으면 끄지 않는다. 그 밖의 카카오 오류(앱 키 · 앱 권한 -3 · 링크 도메인 등 우리 설정 문제, 서버 오류 · 시간 초과)는 회원 알림을 끄지 않고 기록만 한다(설정 문제는 ERROR). 콘솔 설정 실수로 모든 회원의 알림이 꺼지지 않게 하기 위해서다. 한 회원이 실패해도 다른 회원에게는 계속 보낸다
- 끄기(2.11)는 토큰만 지우고 시각은 남긴다. 카카오 쪽 동의 철회는 하지 않는다. 탈퇴(2.7)는 알림 행을 지우고, 카카오 연결 해제(2.13)는 끄기와 같이 토큰만 지운다
- 앱 키 · 콜백 주소는 카카오 로그인과 같은 `oauth.kakao`를 쓴다(새 환경 변수 없음). 토큰 암호화 키는 문의와 같은 `INQUIRY_ENCRYPTION_KEY`다. 키가 없으면 2.9가 503 `KAKAO_UNAVAILABLE`
- 카카오 앱 설정: 동의 항목 "카카오톡 메시지 전송"(선택 동의), 플랫폼 Web 사이트 도메인(개발 · 운영 · localhost)

## 10. 파일 (S3) **[제안]**

`storage.s3`(버킷·리전·주소 유효 시간)로 설정한다. 자격 증명은 AWS 기본 공급자(환경 변수 등)에서 읽어, 없으면 파일 주소가 필요한 요청만 실패한다. 업로드 주소 10분, 조회 주소 1시간.

| 용도 | 키 규칙 | 업로드 | 조회 |
|---|---|---|---|
| 프로필 사진 | `profile/{userId}/{uuid}.{ext}` | 2.4 Presigned PUT(JPG·PNG, 5MB) | 응답마다 Presigned GET |
| 문의 사진 | `inquiry/{uuid}.{ext}` | 9.11 Presigned PUT(JPG·PNG, 5MB, 한 번에 5장) | 9.3 · 9.7 응답마다 Presigned GET |
| 면접 녹화 원본 | `recordings/raw/{sessionId}/{startedAtMs}/…`(시작 시도별·트랙별 파일) | LiveKit Egress가 서버에서 바로 올림(화상만) | AI 분석 작업자가 합치기에 사용 |
| 그룹 면접 녹화 원본 | `recordings/raw/group-{groupId}/{startedAtMs}/…`(그룹 시작 시도별, 참가자 · 트랙별 파일) | 위와 같음 | 그룹이 끝난 뒤 참가자마다 본인 답변 구간만 합친다(그룹면접-설계 6.12) |
| 면접 녹화 | `recordings/{sessionId}.mp4` | AI 분석 작업자가 합쳐 올림(`recording.merged`) | 6.4 Presigned GET |
| 답변 음성 | **[미정]**(트랙에서 잘라 쓸지 따로 저장할지, API 명세 B-19) | - | 분석에서만 사용 |

- 키 규칙은 [운영 배포 계획](../이해준/deploy_plan/README.md) 6.1을 따른다. Egress와 AI는 BE와 다른 IAM 키를 쓴다(같은 문서 6.2)
- 업로드 주소(2.4)는 형식(Content-Type)과 크기를 서명에 넣는다. 발급 때와 다른 파일은 S3가 거절한다
- 업로드 주소를 발급하면 `upload:{objectKey}`(7장)에 회원 id와 용도를 남긴다. 등록 API(2.5)는 본인에게 같은 용도로 발급된 키가 아니면 400 `VALIDATION_FAILED`(`objectKey`)
- 문의 사진(9.11)은 첫 문의에 문의번호가 없고 비회원은 회원 id도 없어 받는 사람을 남기지 않는다. `upload:{objectKey}`에 용도만 남기고, 9.1 · 9.4는 모든 키가 발급됐고 S3에 있는지 확인한 뒤 읽고 지우기(GETDEL)로 한 번만 쓴다. 하나라도 틀리면 어떤 키도 쓰지 않아 다시 시도할 수 있다. 형식 · 크기는 S3에 올라간 값(HEAD)을 저장한다
- 붙이지 않은 문의 사진은 S3에 남는다. 지우는 규칙(수명 주기 등)은 아직 없다 **[미정]**
- 등록 API(2.5)는 S3에 실제 파일이 있는지 확인한다. 없으면 404 `FILE_NOT_FOUND`. 버킷 목록 권한(`s3:ListBucket`)이 없으면 S3가 없는 파일에도 403을 주므로 BE 권한에 포함한다
- 프로필 사진을 바꾸거나(2.5) 지우면(2.6) 회원 정보를 저장한 뒤 이전 파일을 지운다. 파일 삭제가 실패해도 요청은 성공으로 두고 경고 로그만 남긴다
- 탈퇴는 soft delete **[결정]**: 회원 행의 개인정보(이메일·닉네임·비밀번호 해시)와 프로필 사진·녹화·답변 음성 파일을 지우지 않는다
- 지원서 삭제(4.5)도 soft delete **[결정]**: 지원서 행과 자기소개서 문항(`cover_letter_items`) 원문을 지우지 않는다. 지운 지원서 원문의 파기 시점은 **[미정] B-6**
- 녹화 보관 기간, 탈퇴 회원 보관 데이터의 최종 파기 시점·방법 **[미정] B-6**

## 11. 오류 처리 **[결정]**
- 응답 형식: ProblemDetail + `code`(+ 400은 `errors`). `GlobalExceptionHandler`가 Spring 자체 오류에도 `code`를 붙인다
- 보안 필터 안의 오류(토큰 검증 중 DB·Redis 장애 등)는 `FilterExceptionFilter`가 500 `INTERNAL_ERROR` ProblemDetail로 응답한다. 회원·관리자 체인 모두 적용
- 업무 오류: `throw new ApiException(ErrorCode.X)`. 필드 사이 검증 실패: `FieldValidationException(field, reason)`
- 조회 날짜·월 파라미터는 `@SupportedDate`·`@SupportedMonth`로 0001~9999년만 받는다. ISO 날짜는 0000년·다섯 자리 연도도 읽어서, 막지 않으면 시각 계산·DB에서 500이 된다. 범위 밖은 400 `VALIDATION_FAILED`
- 상태 오류는 엔티티가 던진다(4장)

## 12. 남은 일
1. 면접방: 에이전트가 끊겼을 때 다시 배정(AI 명세 6.5). 5.8 없이 떠난 개인 면접은 방이 닫히면 `room.closed`로 끝낸다(5.5 13번)
2. 탈퇴 회원 보관 데이터의 최종 파기(B-6 결정 후)
3. 답변별 음성(B-19)
4. `mock/` 정리: 모두 구현됐으므로 Swagger 예시를 `backend/`로 옮기고 `mock/`과 배포(`mock-deploy`)를 지운다(2장 [결정]). FE가 mock을 더 쓰지 않는지 확인한 뒤 한다
