// 기준: Figma 인상 점수 타일(531:2475 상태 모음 · 536:2358 / 536:2396 모바일 접힘 · 펼침) · AI 명세 6.3 interview.attitude
// · 사용자 결정(2026-11-12: 최근 30초 · 처음에는 접힘 · 2026-11-16: 숫자 대신 5단계 얼굴, 보통 45~55, 2 · 4단계는 ±15까지)
// 상태별 문구 · 색 · 얼굴 모양 · 그래프 모양은 다시 적지 않고, 상태 계산 · 단계 경계 · 단계 대체 · 접기 · 펼치기 분기만 본다.
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";

import { useInterviewStore } from "@/stores/interview-store";

import { AttitudeTile, attitudeLevel, attitudeView } from "./attitude-tile";

const sample = (score: number | null, receivedAt = 0) => ({ score, receivedAt });

beforeEach(() => useInterviewStore.getState().reset());

describe("attitudeView · 인상 점수 타일 상태 계산", () => {
  describe("정상 처리", () => {
    it.each([
      {
        label: "답할 차례가 아니면 점수가 있어도",
        samples: [sample(72)],
        answering: false,
        expected: { status: "idle", score: null },
      },
      {
        label: "답하는 중이고 마지막 점수가 있으면",
        samples: [sample(null), sample(72)],
        answering: true,
        expected: { status: "measuring", score: 72 },
      },
      {
        label: "답하는 중인데 마지막 점수가 null이면",
        samples: [sample(72), sample(null)],
        answering: true,
        expected: { status: "checking", score: 72 },
      },
    ])("$label 상태와 마지막으로 받은 숫자를 정한다", ({ samples, answering, expected }) => {
      expect(attitudeView(samples, answering)).toEqual(expected);
    });
  });

  describe("경계값", () => {
    it("답하는 중인데 아직 점수를 받지 못했으면 얼굴 확인 중이고 숫자가 없다", () => {
      expect(attitudeView([], true)).toEqual({ status: "checking", score: null });
    });
  });
});

describe("attitudeLevel · 인상 단계", () => {
  describe("경계값", () => {
    it.each([
      { score: 0, level: 1 },
      { score: 29, level: 1 },
      { score: 30, level: 2 },
      { score: 44, level: 2 },
      { score: 45, level: 3 },
      { score: 55, level: 3 },
      { score: 56, level: 4 },
      { score: 70, level: 4 },
      { score: 71, level: 5 },
      { score: 100, level: 5 },
    ])("$score점은 $level단계다", ({ score, level }) => {
      expect(attitudeLevel(score)).toBe(level);
    });
  });
});

describe("AttitudeTile · 인상 점수 타일", () => {
  const tile = () => screen.getByRole("region", { name: "인상 점수" });

  describe("화면 표시", () => {
    it("측정 중이면 숫자 대신 받은 점수의 단계를 알린다", () => {
      useInterviewStore.getState().setAttitudeOpen(true);
      render(<AttitudeTile samples={[sample(62)]} answering />);

      expect(tile().textContent).toContain("5단계 중 4단계");
      expect(tile().textContent).not.toContain("62");
    });

    it("보여 줄 점수가 없으면(대기) 받은 점수의 단계를 알리지 않는다", () => {
      useInterviewStore.getState().setAttitudeOpen(true);
      render(<AttitudeTile samples={[sample(72)]} answering={false} />);

      expect(tile().textContent).not.toContain("단계 중");
      expect(tile().textContent).not.toContain("72");
    });

    it("처음에는 접힌 한 줄로 시작한다", () => {
      render(<AttitudeTile samples={[sample(72)]} answering />);

      expect(screen.getByRole("button", { name: "인상 점수 펼치기" })).toBeTruthy();
      expect(screen.queryByRole("button", { name: "인상 점수 접기" })).toBeNull();
    });
  });

  describe("사용자 조작", () => {
    it("[접기]를 누르면 접힌 것을 기억하고 단계가 남은 한 줄만 보인다", () => {
      useInterviewStore.getState().setAttitudeOpen(true);
      render(<AttitudeTile samples={[sample(72)]} answering />);

      fireEvent.click(screen.getByRole("button", { name: "인상 점수 접기" }));

      expect(useInterviewStore.getState().attitudeOpen).toBe(false);
      expect(screen.queryByRole("button", { name: "인상 점수 접기" })).toBeNull();
      expect(tile().textContent).toContain("5단계 중 5단계");
    });

    it("접힌 한 줄에서 [펼치기]를 누르면 펼친 것을 기억하고 카드로 바꾼다", () => {
      useInterviewStore.getState().setAttitudeOpen(false);
      render(<AttitudeTile samples={[sample(72)]} answering />);

      fireEvent.click(screen.getByRole("button", { name: "인상 점수 펼치기" }));

      expect(useInterviewStore.getState().attitudeOpen).toBe(true);
      expect(screen.queryByRole("button", { name: "인상 점수 펼치기" })).toBeNull();
    });
  });
});
