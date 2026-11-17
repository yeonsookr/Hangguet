"use client";

import { motion, useReducedMotion } from "motion/react";
import Image from "next/image";
import { Area, AreaChart, ResponsiveContainer, XAxis, YAxis } from "recharts";

import type { AttitudeSample } from "@/lib/interview/room-messages";
import { useInterviewStore } from "@/stores/interview-store";

// 기준: Figma 인상 점수 타일(531:2386 S06 측정 중 · 531:2475 상태 모음: 측정 중 · 얼굴 확인 중 · 대기 · 접힘
// · 536:2358 / 536:2396 모바일 접힘 · 펼침) · AI 명세 6.3 interview.attitude(0~100, 얼굴을 확인할 수 없으면 null)
// · 사용자 결정(2026-11-12: 내 카메라 아래 · 얼굴 하나와 선 하나 · 설명 문구 없음 · 최근 30초 · 처음에는 접힘)
// · 사용자 결정(2026-11-16: 숫자 대신 5단계 얼굴 · 보통 45~55 · 2 · 4단계는 보통에서 ±15까지
//   · 좋을수록 초록, 나쁠수록 빨강, 보통은 흰색 · 그래프는 그대로)

/** 대기: 답할 차례가 아니다 · 측정 중: 마지막 점수가 있다 · 얼굴 확인 중: 답하는 중인데 마지막 점수가 없다(null) */
type AttitudeStatus = "idle" | "measuring" | "checking";

const STATUS_LABEL: Record<AttitudeStatus, string> = {
  idle: "대기",
  measuring: "측정 중",
  checking: "얼굴 확인 중",
};

type AttitudeLevel = 1 | 2 | 3 | 4 | 5;

/** 점수(0~100)를 5단계로 나눈다. 50에서 5점 이내는 보통(3), 20점 이내는 2 · 4, 그 밖은 1 · 5 */
export function attitudeLevel(score: number): AttitudeLevel {
  const gap = Math.abs(score - 50);
  if (gap <= 5) return 3;
  if (gap <= 20) return score > 50 ? 4 : 2;
  return score > 50 ? 5 : 1;
}

/** 단계별 얼굴 색. 1 · 5는 어두운 화면의 danger · success 토큰, 2 · 4는 그 색을 흰색과 섞어 옅게 한 것이다 */
const LEVEL_COLOR: Record<AttitudeLevel, string> = {
  1: "text-[#ff6b76]",
  2: "text-[#ffa9b0]",
  3: "text-white",
  4: "text-[#9ae9c2]",
  5: "text-[#3dd68c]",
};

/** 받은 점수와 답하는 중인지로 타일 상태와 보여 줄 점수(마지막으로 받은 숫자)를 정한다 */
export function attitudeView(samples: readonly AttitudeSample[], answering: boolean) {
  const last = samples.at(-1);
  const latest = samples.findLast((sample) => sample.score !== null)?.score ?? null;
  let status: AttitudeStatus = "idle";
  if (answering) status = last?.score == null ? "checking" : "measuring";
  return { status, score: status === "idle" ? null : latest };
}

/** S06 화상: 내 카메라 아래 인상 점수 타일. 접으면 한 줄로 줄어든다 */
export function AttitudeTile({
  samples,
  answering,
}: Readonly<{ samples: readonly AttitudeSample[]; answering: boolean }>) {
  const open = useInterviewStore((state) => state.attitudeOpen);
  const setOpen = useInterviewStore((state) => state.setAttitudeOpen);
  const { status, score } = attitudeView(samples, answering);
  const level = score === null ? null : attitudeLevel(score);
  const measuring = status === "measuring";
  const levelText = level === null ? "" : `5단계 중 ${level}단계`;

  const card = (
    <div className="rounded-[18px] border border-white/10 bg-[rgba(14,16,22,0.8)] px-3.5 pt-3 pb-3.5 backdrop-blur-[16px] md:rounded-[20px] md:px-4 md:pt-3.5 md:pb-4">
      <div className="flex items-center gap-1.5">
        <span className="text-xs leading-normal font-bold text-white/70 md:text-[13px]">
          인상 점수
        </span>
        <span className="ml-auto flex items-center gap-1.5">
          <StatusDot status={status} />
          <span
            aria-hidden="true"
            className="hidden text-[11px] leading-normal font-medium text-white/60 md:inline"
          >
            {STATUS_LABEL[status]}
          </span>
        </span>
        <ToggleButton open onClick={() => setOpen(false)} />
      </div>
      <p className="flex h-10 items-center md:h-[50px]">
        <AttitudeFace level={level} active={measuring} className="size-8 md:size-10" />
        <span className="sr-only">
          {STATUS_LABEL[status]} {levelText}
        </span>
      </p>
      <div className="mt-1.5 h-8 md:h-11">
        {status === "idle" ? (
          <div className="h-1/2 border-b-2 border-dashed border-white/18" />
        ) : (
          <AttitudeTrend samples={samples} dimmed={status === "checking"} />
        )}
      </div>
    </div>
  );
  const pill = (
    <div className="flex h-9 items-center gap-2 rounded-full border border-white/10 bg-[rgba(14,16,22,0.8)] pr-1.5 pl-3.5 backdrop-blur-[16px] md:h-10 md:pr-2 md:pl-4">
      <StatusDot status={status} />
      <span className="text-xs leading-normal font-bold text-white/70 md:text-[13px]">
        인상 점수
      </span>
      <AttitudeFace level={level} active={measuring} className="ml-auto size-5 md:size-6" />
      <span className="sr-only">
        {STATUS_LABEL[status]} {levelText}
      </span>
      <ToggleButton open={false} onClick={() => setOpen(true)} />
    </div>
  );

  return (
    <section
      aria-label="인상 점수"
      className="absolute top-[216px] right-4 z-10 w-[180px] md:top-[260px] md:right-6 md:w-60"
    >
      {open ? card : pill}
    </section>
  );
}

/** 최근 30초 점수 선. 점수가 없는(null) 때는 건너뛰고 잇는다. 오른쪽 끝 점이 지금이다 */
function AttitudeTrend({
  samples,
  dimmed,
}: Readonly<{ samples: readonly AttitudeSample[]; dimmed: boolean }>) {
  const data = samples
    .filter((sample) => sample.score !== null)
    .map((sample) => ({ at: sample.receivedAt, score: sample.score }));
  const lastIndex = data.length - 1;
  return (
    <div className={`size-full ${dimmed ? "opacity-40" : ""}`} aria-hidden="true">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
          <defs>
            <linearGradient id="attitude-fill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="var(--color-brand)" stopOpacity={0.18} />
              <stop offset="100%" stopColor="var(--color-brand)" stopOpacity={0} />
            </linearGradient>
          </defs>
          <XAxis dataKey="at" type="number" domain={["dataMin", "dataMax"]} hide />
          <YAxis hide width={0} domain={["dataMin - 5", "dataMax + 5"]} />
          <Area
            dataKey="score"
            type="monotone"
            stroke="var(--color-brand)"
            strokeWidth={2}
            fill="url(#attitude-fill)"
            dot={<NowDot lastIndex={lastIndex} dimmed={dimmed} />}
            activeDot={false}
            isAnimationActive={false}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

/** 선의 오른쪽 끝(지금) 점. recharts가 점마다 cx · cy · index를 넣어 복제한다 */
function NowDot({
  cx,
  cy,
  index,
  lastIndex,
  dimmed,
}: Readonly<{ cx?: number; cy?: number; index?: number; lastIndex: number; dimmed: boolean }>) {
  if (index !== lastIndex || dimmed) return <g />;
  return (
    <circle
      cx={cx}
      cy={cy}
      r={3.5}
      fill="var(--color-brand)"
      stroke="rgb(14,16,22)"
      strokeWidth={2}
    />
  );
}

/** 단계별 입 모양. 눈은 모두 같고 입만 다르다. 1 · 5단계는 입을 벌린 모양이라 채운다 */
const MOUTH: Record<AttitudeLevel, { d: string; open: boolean }> = {
  1: { d: "M10.6 23.2 Q16 16.6 21.4 23.2 Z", open: true },
  2: { d: "M11 21.6 Q16 19 21 21.6", open: false },
  3: { d: "M11.2 20.6 L20.8 20.6", open: false },
  4: { d: "M11 19.4 Q16 22.6 21 19.4", open: false },
  5: { d: "M10.6 18.4 Q16 25.4 21.4 18.4 Z", open: true },
};

/** 인상 얼굴. 측정 중에만 단계 색을 쓰고, 그 밖에는 흐리게 둔다. 점수가 없으면 보통 얼굴을 흐리게 보인다 */
function AttitudeFace({
  level,
  active,
  className,
}: Readonly<{ level: AttitudeLevel | null; active: boolean; className: string }>) {
  const mouth = MOUTH[level ?? 3];
  const color = active && level !== null ? LEVEL_COLOR[level] : "text-white/35";
  return (
    <svg
      viewBox="0 0 32 32"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={`shrink-0 ${color} ${className}`}
    >
      <circle cx="16" cy="16" r="13" />
      <circle cx="11.6" cy="13.4" r="1.3" fill="currentColor" stroke="none" />
      <circle cx="20.4" cy="13.4" r="1.3" fill="currentColor" stroke="none" />
      <path d={mouth.d} fill={mouth.open ? "currentColor" : "none"} />
    </svg>
  );
}

/** 상태 점. 측정 중에만 주황으로 천천히 깜빡인다(움직임 줄이기 설정이면 깜빡이지 않는다) */
function StatusDot({ status }: Readonly<{ status: AttitudeStatus }>) {
  const reduced = useReducedMotion();
  const measuring = status === "measuring";
  return (
    <motion.span
      aria-hidden="true"
      className={`size-1.5 shrink-0 rounded-full ${measuring ? "bg-brand" : "bg-white/40"}`}
      animate={measuring && !reduced ? { opacity: [1, 0.35, 1] } : { opacity: 1 }}
      transition={
        measuring && !reduced ? { duration: 2, repeat: Infinity, ease: "easeInOut" } : undefined
      }
    />
  );
}

/** 접기 · 펼치기. 질문 말풍선의 꺾쇠 버튼과 같은 모양이다 */
function ToggleButton({ open, onClick }: Readonly<{ open: boolean; onClick: () => void }>) {
  return (
    <button
      type="button"
      aria-label={open ? "인상 점수 접기" : "인상 점수 펼치기"}
      aria-expanded={open}
      onClick={onClick}
      className="flex size-6 shrink-0 cursor-pointer items-center justify-center rounded-full bg-white/12 transition-colors hover:bg-white/22"
    >
      <Image
        src="/interview/icon-chevron-down.svg"
        alt=""
        width={14}
        height={14}
        className={open ? "rotate-180" : ""}
      />
    </button>
  );
}
