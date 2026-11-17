import type {
  AnswerFeedback,
  Criterion,
  Grade,
  OffsetDateTime,
  ReplayItem,
  ReplayResponse,
} from "@/types/api";

// S07 · S07-1 화면 표시 규칙.
// 기준: 기준 이름 JOB_FIT → 직무 적합성 · COVER_LETTER → 자소서 검증 · LOGIC → 논리성 · DELIVERY → 전달력,
// grade 문구는 화면이 바꾼다, 질문별 피드백은 첫 번째 WEAK · NORMAL 질문만 펼친다 · 기획 메모 S07(18:762: 좋아요 · 보통 · 아쉬워요)
// · ResultResponse.startedAt('18분'은 endedAt과의 차이) · ReplayItem.questionCreatedAt(startedAt과의 차이(초)가 영상 속 질문 위치)
// · ReplayResponse.startedAt(상단 날짜) · ReplayResponse.segments(그룹 화상 면접의 질문 위치는 그 질문 구간의 videoStart) · 자막은 재생 위치가 속한 질문(questionCreatedAt ≤ 위치 < 다음 질문)의 answer

export const CRITERION_LABEL: Record<Criterion, string> = {
  JOB_FIT: "직무 적합성",
  COVER_LETTER: "자소서 검증",
  LOGIC: "논리성",
  DELIVERY: "전달력",
};

/** 답하지 않은 질문의 답변 자리 안내. S07-1 펼친 답변 칸 · 자막(사용자 결정 2026-10-28) */
export const NO_ANSWER = "답변하지 않은 질문이에요";

export const GRADE_LABEL: Record<Grade, string> = {
  GOOD: "좋아요",
  NORMAL: "보통",
  WEAK: "아쉬워요",
};

/** 면접 시간(분). '18분' */
export function durationMinutes(startedAt: OffsetDateTime, endedAt: OffsetDateTime): number {
  return Math.max(0, Math.floor((Date.parse(endedAt) - Date.parse(startedAt)) / 60_000));
}

const KST_MONTH_DAY = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul",
  month: "long",
  day: "numeric",
});

/** 한국 시간 '10월 15일' */
export function monthDayKst(at: OffsetDateTime): string {
  return KST_MONTH_DAY.format(new Date(at));
}

/** 처음에 펼쳐 둘 질문: 첫 번째 '보통' · '아쉬워요' 질문. 없으면 null */
export function firstOpenQuestion(answers: AnswerFeedback[]): number | null {
  return answers.find((answer) => answer.grade !== "GOOD")?.questionId ?? null;
}

/** 영상 속 질문 위치(초). 녹화 시작(startedAt)과 질문을 낸 시각의 차이 */
export function questionOffset(startedAt: OffsetDateTime, item: ReplayItem): number {
  return Math.max(0, (Date.parse(item.questionCreatedAt) - Date.parse(startedAt)) / 1000);
}

/**
 * 질문마다 영상 속 위치(초, items 순서).
 * 그룹 화상 면접은 본인 답변 구간만 이어 붙인 영상이므로 그 질문 구간의 videoStart이고,
 * 개인 면접 · 채팅은 녹화 시작(recordingStartedAt, 없으면 startedAt)과 질문 시각의 차이다.
 */
export function questionOffsets(replay: ReplayResponse): number[] {
  // 그룹 채팅 면접에도 구간이 올 수 있으나 영상이 없으므로 화상일 때만 사용한다
  const segments = replay.mode === "VIDEO" ? replay.segments : null;
  if (segments === null) {
    const start = replay.recordingStartedAt ?? replay.startedAt;
    return replay.items.map((item) => questionOffset(start, item));
  }
  const starts = new Map(segments.map((segment) => [segment.seq, segment.videoStart]));
  // 구간이 없는 질문(길이가 0이라 영상에 없음)은 다음 구간의 시작 위치로 정한다.
  // 위치가 같으면 뒤 질문을 고르므로(itemIndexAt) 앞 질문의 강조를 가리지 않는다
  let next = segments.at(-1)?.videoEnd ?? 0;
  const offsets: number[] = [];
  for (let i = replay.items.length - 1; i >= 0; i--) {
    next = starts.get(replay.items[i].seq) ?? next;
    offsets[i] = next;
  }
  return offsets;
}

/** 재생 위치(초)가 속한 질문의 순번(0부터). 첫 질문 전이면 -1 */
export function itemIndexAt(offsets: number[], time: number): number {
  let index = -1;
  offsets.forEach((offset, i) => {
    if (offset <= time) index = i;
  });
  return index;
}
