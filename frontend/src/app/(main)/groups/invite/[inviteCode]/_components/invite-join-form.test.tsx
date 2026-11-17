// 기준: Figma [초안] G03 초대 확인 · 참가(484:2552) · BE Swagger 10.2 초대 확인 · 10.3 그룹 참가(Idempotency-Key)
import { fireEvent, render, screen } from "@testing-library/react";
import { Activity } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { joinGroup } from "@/lib/group/actions";
import type { ApplicationListItem, InviteResponse } from "@/types/api";

import { InviteJoinForm } from "./invite-join-form";
import { flushPromises } from "@/test/flush";

// 경계 mock: 서버 액션(10.3) · 연출 · 멱등 키 난수
vi.mock("@/lib/group/actions", () => ({ joinGroup: vi.fn(async () => ({})) }));
vi.mock("motion/react", async (importOriginal) =>
  (await import("@/test/motion")).reducedMotion(importOriginal),
);

beforeEach(() => {
  vi.spyOn(crypto, "randomUUID").mockReturnValue("key-1" as ReturnType<typeof crypto.randomUUID>);
});

// 예시 데이터: BE Swagger 10.2 초대 확인 예시 · 4.3 지원서 목록
const INVITE: InviteResponse = {
  groupId: 7,
  hostNickname: "면접왕",
  mode: "VIDEO",
  persona: "COFFEE_CHAT",
  jobCategory: "DEVELOPMENT",
  capacity: 3,
  participantCount: 2,
};
const APPLICATIONS = [
  {
    id: 15,
    companyName: "가온페이",
    jobTitle: "데이터 엔지니어",
    createdAt: "2026-10-02T10:00:00+09:00",
  },
] satisfies ApplicationListItem[];

function renderForm(applications: ApplicationListItem[] = APPLICATIONS) {
  return render(<InviteJoinForm inviteCode="K7Q2ZP" invite={INVITE} applications={applications} />);
}
const MISMATCH = /그룹 직군\(개발\)과 달라요/;

describe("InviteJoinForm · G03 초대 확인 · 참가", () => {
  describe("그룹 참가", () => {
    describe("화면 표시", () => {
      it("처음에는 그룹 직군을 골라 둬 직군이 다르다는 안내가 없다", () => {
        renderForm();

        expect(screen.queryByText(MISMATCH)).toBeNull();
      });

      it("지원서가 없으면 [참가하기]를 누를 수 없다", () => {
        renderForm([]);

        expect(screen.getByRole("button", { name: "참가하기" }).hasAttribute("disabled")).toBe(
          true,
        );
      });
    });

    describe("상태 변화", () => {
      it("그룹과 다른 직군을 고르면 달라도 참가할 수 있다는 안내를 보인다", () => {
        renderForm();

        fireEvent.click(screen.getByRole("radio", { name: "데이터·AI" }));

        expect(screen.getByText(MISMATCH)).toBeDefined();
      });

      it("지원서 쓰기에서 저장하고 복귀해 첫 지원서가 변경되면 지원서만 변경하고 직군은 유지한다", async () => {
        const { rerender } = renderForm();
        fireEvent.click(screen.getByRole("radio", { name: "데이터·AI" }));
        const added = { ...APPLICATIONS[0], id: 21, companyName: "하늘물류" };

        rerender(
          <InviteJoinForm
            inviteCode="K7Q2ZP"
            invite={INVITE}
            applications={[added, ...APPLICATIONS]}
          />,
        );
        fireEvent.click(screen.getByRole("button", { name: "참가하기" }));
        await flushPromises();

        expect(joinGroup).toHaveBeenCalledWith(
          { inviteCode: "K7Q2ZP", applicationId: 21, jobCategory: "DATA_AI" },
          "key-1",
        );
      });

      it("[← 뒤로]로 복귀해 화면을 다시 보여 줘도 첫 지원서가 같으면 고른 지원서를 유지한다", async () => {
        const older = { ...APPLICATIONS[0], id: 9, companyName: "○○전자" };
        const view = (mode: "visible" | "hidden") => (
          <Activity mode={mode}>
            <InviteJoinForm
              inviteCode="K7Q2ZP"
              invite={INVITE}
              applications={[...APPLICATIONS, older]}
            />
          </Activity>
        );
        const { rerender } = render(view("visible"));
        fireEvent.click(screen.getByRole("button", { name: /^내 지원서/ }));
        fireEvent.click(screen.getByRole("radio", { name: /○○전자/ }));
        fireEvent.click(screen.getByRole("button", { name: "선택" }));

        rerender(view("hidden"));
        rerender(view("visible"));
        fireEvent.click(screen.getByRole("button", { name: "참가하기" }));
        await flushPromises();

        expect(joinGroup).toHaveBeenCalledWith(
          { inviteCode: "K7Q2ZP", applicationId: 9, jobCategory: "DEVELOPMENT" },
          "key-1",
        );
      });
    });

    describe("사용자 조작", () => {
      it("[참가하기]를 누르면 초대 코드 · 고른 지원서 · 직군으로 참가를 요청한다", async () => {
        renderForm();
        fireEvent.click(screen.getByRole("radio", { name: "데이터·AI" }));

        fireEvent.click(screen.getByRole("button", { name: "참가하기" }));

        await flushPromises();

        expect(joinGroup).toHaveBeenCalledWith(
          { inviteCode: "K7Q2ZP", applicationId: 15, jobCategory: "DATA_AI" },
          "key-1",
        );
      });
    });

    describe("오류 처리", () => {
      it("참가하지 못하면 그 문구를 보여 준다", async () => {
        vi.mocked(joinGroup).mockResolvedValueOnce({ formError: "자리가 다 찼어요." });
        renderForm();

        fireEvent.click(screen.getByRole("button", { name: "참가하기" }));

        await flushPromises();

        expect(screen.getByRole("alert").textContent).toBe("자리가 다 찼어요.");
      });
    });
  });
});
