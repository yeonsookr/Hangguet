// 기준: 기존 S07 질문별 피드백 · 웹 mock Swagger 6.3 AnswerFeedback.content
// · 사용자 결정(2026-11-17): [내 답변 보기]는 문구를 유지하며 이미 받은 답변 전체를 토글한다.
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { RESULT } from "@/test/result-examples";

import { QuestionFeedback } from "./question-feedback";

// 경계 mock: 연출은 건너뛰고 표시·상태 전이를 검사한다. 실제 모션·키보드·배치는 E2E로 확인한다.
vi.mock("motion/react", async (importOriginal) =>
  (await import("@/test/motion")).reducedMotion(importOriginal),
);

const Q1 = /1분 자기소개/;
const Q3 = /기술적 문제는/;
const Q4 = /지원한 이유는/;

const question = (name: RegExp) => screen.getByRole("button", { name });
const details = (name: RegExp) =>
  within(question(name).closest("li")!).getByRole("button", { name: "내 답변 보기" });
const renderFeedback = () => render(<QuestionFeedback answers={RESULT.answers} />);

describe("QuestionFeedback · 질문별 피드백", () => {
  describe("화면 표시", () => {
    it("처음에는 첫 번째 '보통' · '아쉬워요' 질문만 펼친다", () => {
      renderFeedback();

      const expanded = screen.getAllByRole("button", { expanded: true });
      expect(expanded).toHaveLength(1);
      expect(expanded[0]).toBe(question(Q3));
    });

    it("접힌 질문은 등급을 보이고 펼친 질문은 등급 대신 잘한 점 · 아쉬운 점을 보인다", () => {
      renderFeedback();

      expect(question(Q4).textContent).toContain("아쉬워요");
      expect(question(Q3).textContent).not.toContain("보통");
      expect(screen.getByText("문제 상황을 명확히 설명했어요")).toBeDefined();
      expect(screen.getByText("해결 방법을 고른 이유가 빠졌어요")).toBeDefined();
    });

    it("잘한 점이 없으면(null) 아쉬운 점만 보인다", () => {
      render(<QuestionFeedback answers={[RESULT.answers[3]]} />);

      expect(screen.queryByText("잘한 점")).toBeNull();
      expect(screen.getByText("아쉬운 점")).toBeDefined();
      expect(screen.getByText("자소서 내용과 연결하지 못했어요")).toBeDefined();
    });

    it("내 답변 보기는 처음에 접힌 버튼이며 답변과 연결된다", () => {
      renderFeedback();

      const toggle = details(Q3);
      expect(toggle.getAttribute("type")).toBe("button");
      expect(toggle.getAttribute("aria-expanded")).toBe("false");
      const controlled = document.getElementById(toggle.getAttribute("aria-controls")!);
      expect(controlled).not.toBeNull();
      expect(controlled!.getAttribute("aria-hidden")).toBe("true");
      expect(screen.queryByText(RESULT.answers[2].content)).toBeNull();
    });
  });

  describe("답변 원문 토글", () => {
    it("문구를 유지하며 해당 답변을 펼치고 다시 접어도 피드백은 보존한다", () => {
      renderFeedback();

      const toggle = details(Q3);
      fireEvent.click(toggle);

      expect(toggle.textContent).toBe("내 답변 보기");
      expect(toggle.getAttribute("aria-expanded")).toBe("true");
      expect(screen.getByText(RESULT.answers[2].content)).toBeDefined();
      expect(screen.queryByText(RESULT.answers[3].content)).toBeNull();

      fireEvent.click(toggle);

      expect(toggle.textContent).toBe("내 답변 보기");
      expect(toggle.getAttribute("aria-expanded")).toBe("false");
      expect(screen.queryByText(RESULT.answers[2].content)).toBeNull();
      expect(screen.getByText("문제 상황을 명확히 설명했어요")).toBeDefined();
      expect(screen.getByText("해결 방법을 고른 이유가 빠졌어요")).toBeDefined();
      expect(question(Q3).getAttribute("aria-expanded")).toBe("true");
    });

    it("긴 원문의 공백·줄바꿈·마지막 문장·꺾쇠 문자를 가공하지 않는다", () => {
      const content =
        "첫 문장  공백\n\n" + "답변 원문을 그대로 보여줍니다. ".repeat(300) + "\n<끝> 마지막 문장";
      render(<QuestionFeedback answers={[{ ...RESULT.answers[2], content }]} />);

      const toggle = details(Q3);
      fireEvent.click(toggle);

      const controlled = document.getElementById(toggle.getAttribute("aria-controls")!)!;
      expect(controlled.textContent).toBe(content);
      expect(controlled.querySelector("끝")).toBeNull();
    });

    it("여러 질문의 답변 표시 상태와 제어 대상은 독립적이다", () => {
      renderFeedback();
      fireEvent.click(question(Q4));
      const third = details(Q3);
      const fourth = details(Q4);

      fireEvent.click(third);

      expect(third.getAttribute("aria-controls")).not.toBe(fourth.getAttribute("aria-controls"));
      expect(fourth.getAttribute("aria-expanded")).toBe("false");
      expect(screen.queryByText(RESULT.answers[3].content)).toBeNull();

      fireEvent.click(fourth);
      fireEvent.click(third);

      expect(screen.queryByText(RESULT.answers[2].content)).toBeNull();
      expect(screen.getByText(RESULT.answers[3].content)).toBeDefined();
      expect(fourth.getAttribute("aria-expanded")).toBe("true");
    });

    it("질문을 접었다 다시 펼치면 답변은 닫힌 상태로 시작한다", () => {
      renderFeedback();
      fireEvent.click(details(Q3));

      fireEvent.click(question(Q3));
      expect(screen.queryByText(RESULT.answers[2].content)).toBeNull();
      fireEvent.click(question(Q3));

      expect(details(Q3).getAttribute("aria-expanded")).toBe("false");
      expect(screen.queryByText(RESULT.answers[2].content)).toBeNull();
    });

    it("전체 접기 후 전체 펼치기에서도 답변 표시 상태가 남지 않는다", () => {
      renderFeedback();
      fireEvent.click(details(Q3));
      fireEvent.click(screen.getByRole("button", { name: "전체 펼치기" }));

      fireEvent.click(screen.getByRole("button", { name: "전체 접기" }));
      fireEvent.click(screen.getByRole("button", { name: "전체 펼치기" }));

      expect(screen.queryByText(RESULT.answers[2].content)).toBeNull();
      expect(screen.getAllByRole("button", { name: "내 답변 보기", expanded: false })).toHaveLength(
        5,
      );
    });

    it("빠르게 반복해서 눌러도 최종 표시 상태와 버튼 상태가 일치한다", () => {
      renderFeedback();
      const toggle = details(Q3);

      fireEvent.click(toggle);
      fireEvent.click(toggle);
      fireEvent.click(toggle);

      expect(toggle.getAttribute("aria-expanded")).toBe("true");
      expect(screen.getByText(RESULT.answers[2].content)).toBeDefined();
      fireEvent.click(toggle);
      expect(toggle.getAttribute("aria-expanded")).toBe("false");
      expect(screen.queryByText(RESULT.answers[2].content)).toBeNull();
    });
  });

  describe("기존 질문 조작", () => {
    it("접힌 질문을 누르면 펼치고 다시 누르면 접는다", () => {
      renderFeedback();

      fireEvent.click(question(Q1));
      expect(question(Q1).getAttribute("aria-expanded")).toBe("true");
      fireEvent.click(question(Q1));

      expect(question(Q1).getAttribute("aria-expanded")).toBe("false");
    });

    it("[전체 펼치기]를 누르면 모두 펼치고 버튼을 '전체 접기'로 바꾼다", () => {
      renderFeedback();

      fireEvent.click(screen.getByRole("button", { name: "전체 펼치기" }));

      expect(screen.getAllByRole("button", { expanded: true })).toHaveLength(5);
      expect(screen.getByRole("button", { name: "전체 접기" })).toBeDefined();
    });

    it("모두 펼친 상태에서 [전체 접기]를 누르면 모두 접는다", () => {
      renderFeedback();
      fireEvent.click(screen.getByRole("button", { name: "전체 펼치기" }));

      fireEvent.click(screen.getByRole("button", { name: "전체 접기" }));

      expect(screen.queryAllByRole("button", { expanded: true })).toHaveLength(0);
    });

    it("질문을 하나씩 모두 펼치면 버튼을 '전체 접기'로 바꾼다", () => {
      render(<QuestionFeedback answers={RESULT.answers.slice(2, 4)} />);

      fireEvent.click(question(Q4));

      expect(screen.getByRole("button", { name: "전체 접기" })).toBeDefined();
    });
  });
});
