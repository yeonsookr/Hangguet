"use client";

import Image from "next/image";
import { useEffect, useState, type ReactNode } from "react";

import { ProgressBar } from "@/components/progress-bar";
import { useOnline } from "@/components/use-online";

import { hasDuckCall } from "@/lib/interview/duck-call";
import { PERSONAS } from "@/lib/interview/personas";
import { formatElapsed, TOTAL_QUESTIONS } from "@/lib/interview/questions";
import { useInterviewStore } from "@/stores/interview-store";
import type { CurrentQuestion, SessionResponse } from "@/types/api";

import { DuckSoundCredit } from "./duck-sound-credit";

// 기준: Figma S06 · S06-B 위 막대(18:2502 Persona Pill: 위 20 · 왼 24 · 반투명 rgba(14,16,22,.8) · blur 8 · 테두리 흰색 10%
// · Mark 24(brand-strong · 둥글기 7 · flame 14) · 면접관 15 Bold 흰색 · '○○전자 백엔드' 15 Medium 흰색 60%)
// · 18:2508 Progress Pill(360×44 · '질문 3 / 5' 15 Bold · 트랙 120×4 흰색 20% · 채움 brand · '08:42' 15 SemiBold 흰색 70%)
// · 18:2513 End Button(높이 44 · rgba(255,90,90,.15) · 테두리 rgba(255,90,90,.4) · phone-off 16 · '면접 종료' 15 Bold #ff8a8a)
// · Swagger 5.2(persona · companyName · jobTitle · currentQuestion.seq · answeredCount · elapsedSeconds · status)
// · Figma S06 '질문 3 / 5'(전체 질문 수 5 고정) · 모션 메모 S06(18:2569: [답변 완료] → 상단 진행 바 width 증가)
// · 기획 메모 S06-E(18:3508: [면접 종료] → 종료 확인) · 기획 메모 S06-F(18:3575: 멈춤 상태에서 타이머 정지)

const pill =
  "flex items-center rounded-full border border-white/10 bg-[rgba(14,16,22,0.8)] backdrop-blur-[8px]";

/** 면접관 표시 아이콘. Figma에는 악마 면접관(flame)만 있다. */
const MARK: Partial<Record<SessionResponse["persona"], string>> = {
  DEVIL: "/interview/icon-flame.svg",
};

export function TopBar({
  session,
  question,
  uiHidden = false,
  center,
}: Readonly<{
  session: SessionResponse;
  /** 화면 숨기기(눈 버튼) 중: [면접 종료]만 남긴다(사용자 요청 2026-10-27) */
  uiHidden?: boolean;
  /** 5.5 지금 질문. 다음 질문을 기다리는 중이면 null */
  question: CurrentQuestion | null;
  /** 가운데 진행 알약 안 내용. 그룹 면접방은 '질문 n / 5' · 경과 시간 대신 차례 · 남은 시간을 둔다(사용자 결정 2026-11-12) */
  center?: ReactNode;
}>) {
  const openEnd = useInterviewStore((state) => state.openEnd);
  const online = useOnline();
  const persona = PERSONAS.find((info) => info.persona === session.persona);
  const mark = MARK[session.persona];
  // 질문을 기다리는 동안(currentQuestion 없음)은 마지막으로 답한 질문 번호를 둔다. 답한 직후에는 5.2 answeredCount가
  // 아직 그 답을 세지 않아 하나 적으므로, 직전에 보이던 질문 번호를 기억해 두고 둘 중 큰 값을 쓴다(뒤로 가지 않게).
  const [shownSeq, setShownSeq] = useState(question?.seq ?? session.answeredCount);
  if (question && question.seq !== shownSeq) setShownSeq(question.seq);
  const seq = Math.min(TOTAL_QUESTIONS, question?.seq ?? Math.max(shownSeq, session.answeredCount));

  return (
    // 좁은 화면에서는 진행 표시가 두 번째 줄로 내려간다(Figma는 1440 폭 한 장뿐이다).
    <div className="relative z-10 flex flex-wrap items-start justify-between gap-3 px-4 pt-5 md:px-6">
      <div className={`flex min-w-0 flex-col items-start gap-2 ${uiHidden ? "invisible" : ""}`}>
        <div className={`${pill} min-w-0 gap-2.5 px-4 py-2.5`}>
          {mark && (
            <span className="flex size-6 shrink-0 items-center justify-center rounded-[7px] bg-brand-strong">
              <Image src={mark} alt="" width={14} height={14} />
            </span>
          )}
          <span className="text-[15px] leading-normal font-bold whitespace-nowrap text-white">
            {persona?.name}
          </span>
          <span className="hidden truncate text-[15px] leading-normal font-medium text-white/60 sm:inline">
            {session.companyName} {session.jobTitle}
          </span>
        </div>
        {/* 오리 면접관 효과음(CC BY-SA 4.0) 출처 고지 */}
        {hasDuckCall(session.persona) && <DuckSoundCredit />}
      </div>

      <div
        className={`${pill} order-last h-11 w-full justify-center gap-3.5 px-[18px] md:absolute md:top-5 md:left-1/2 md:order-none md:w-[360px] md:-translate-x-1/2 ${uiHidden ? "invisible" : ""}`}
      >
        {center ?? (
          <>
            <ProgressPill seq={seq} />
            <Elapsed
              seconds={session.elapsedSeconds}
              // 연결이 끊긴 동안은 멈춘다(웹 Swagger elapsedSeconds: 연결이 끊겨 멈춘 시간은 빠진다).
              running={session.status === "IN_PROGRESS" && online}
            />
          </>
        )}
      </div>

      <button
        type="button"
        onClick={openEnd}
        // Figma End Button은 오른쪽 끝에서 37(내 카메라보다 13 안쪽)이다.
        className="flex h-11 shrink-0 cursor-pointer items-center gap-1.5 rounded-full md:mr-[13px] border border-[rgba(255,90,90,0.4)] bg-[rgba(255,90,90,0.15)] px-[18px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#ff8a8a]"
      >
        <Image src="/interview/icon-phone-off.svg" alt="" width={16} height={16} />
        <span className="text-[15px] leading-normal font-bold whitespace-nowrap text-[#ff8a8a]">
          면접 종료
        </span>
      </button>
    </div>
  );
}

/** '질문 3 / 5'와 진행 막대. 질문이 바뀌면 막대가 늘어난다. */
function ProgressPill({ seq }: Readonly<{ seq: number }>) {
  return (
    <>
      <span className="text-[15px] leading-normal font-bold whitespace-nowrap text-white">
        질문 {seq} / {TOTAL_QUESTIONS}
      </span>
      <ProgressBar
        label="질문 진행"
        value={seq}
        max={TOTAL_QUESTIONS}
        duration={0.4}
        className="h-1 w-[120px] shrink-0 bg-white/20"
        fillClassName="bg-brand"
      />
    </>
  );
}

/** 면접 경과 시간. 5.2 elapsedSeconds에서 시작해 면접 중(IN_PROGRESS)이고 연결돼 있을 때만 1초마다 는다. */
function Elapsed({ seconds, running }: Readonly<{ seconds: number; running: boolean }>) {
  // 다시 그려 5.2 값이 바뀌면 그 값에서 다시 센다.
  const [base, setBase] = useState(seconds);
  const [extra, setExtra] = useState(0);
  if (base !== seconds) {
    setBase(seconds);
    setExtra(0);
  }

  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => setExtra((now) => now + 1), 1000);
    return () => clearInterval(timer);
  }, [running]);

  return (
    <time className="text-[15px] leading-normal font-semibold text-white/70">
      {formatElapsed(base + extra)}
    </time>
  );
}
