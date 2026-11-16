// @vitest-environment node
// 기준: 사용자 결정(2026-10-29: 지원서 쓰기 저장 뒤 · [← 뒤로]는 들어온 곳으로)
// · 사용자 결정(2026-11-15: G02 · G03 [+ 추가하기]로 작성한 지원서는 저장 뒤 · [← 뒤로] 모두 그 그룹 화면으로)
import { describe, expect, it } from "vitest";

import { parseApplicationWriteFrom, verifyApplicationWriteFrom } from "./write-from";

describe("parseApplicationWriteFrom · 지원서 쓰기를 연 곳 읽기", () => {
  describe("정상 처리", () => {
    it.each([
      { query: {}, expected: "applications" },
      { query: { from: "practice" }, expected: "practice" },
      {
        query: { from: "group", applicationId: "12", persona: "DEVIL", mode: "VIDEO" },
        expected: { applicationId: 12, persona: "DEVIL", mode: "VIDEO" },
      },
      { query: { from: "invite", inviteCode: "K7Q2ZP" }, expected: { inviteCode: "K7Q2ZP" } },
    ])("주소 쿼리 $query는 $expected로 읽는다", ({ query, expected }) => {
      expect(parseApplicationWriteFrom(query)).toEqual(expected);
    });
  });

  describe("경계값", () => {
    it.each([
      { query: { from: "group", applicationId: "12", persona: "BOSS", mode: "VIDEO" } },
      { query: { from: "group", applicationId: "0", persona: "DEVIL", mode: "VIDEO" } },
      { query: { from: "group", applicationId: "12", persona: "DEVIL" } },
      { query: { from: "invite", inviteCode: "" } },
      { query: { from: "invite", inviteCode: ["A", "B"] } },
      { query: { from: "admin" } },
    ])("값이 맞지 않는 쿼리 $query는 지원 관리로 본다", ({ query }) => {
      expect(parseApplicationWriteFrom(query)).toBe("applications");
    });
  });
});

describe("verifyApplicationWriteFrom · 서버 액션이 받은 연 곳 검사", () => {
  describe("정상 처리", () => {
    it.each([
      { from: "practice", expected: "practice" },
      {
        from: { applicationId: 12, persona: "DEVIL", mode: "CHAT" },
        expected: { applicationId: 12, persona: "DEVIL", mode: "CHAT" },
      },
      { from: { inviteCode: "K7Q2ZP" }, expected: { inviteCode: "K7Q2ZP" } },
    ])("$from은 그대로 사용한다", ({ from, expected }) => {
      expect(verifyApplicationWriteFrom(from)).toEqual(expected);
    });
  });

  describe("경계값", () => {
    it.each([
      { from: "/admin" },
      { from: null },
      { from: { inviteCode: 7 } },
      { from: { applicationId: "12", persona: "DEVIL", mode: "PHONE" } },
    ])("브라우저가 변경해 전송한 $from은 지원 관리로 본다", ({ from }) => {
      expect(verifyApplicationWriteFrom(from)).toBe("applications");
    });
  });
});
