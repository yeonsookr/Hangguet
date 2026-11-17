// 기준: Figma S07(18:2620) · 기획 메모 S07(18:762) · Swagger 6.3 면접 결과(200 · 404 · 409 예시)
//   · 웹 Swagger 6.3 · RESULT_NOT_READY면 S06-1로, 첫 번째 WEAK · NORMAL 질문만 펼친다
//   · 사용자 결정(2026-10-22): 404 · NO_RESULT면 S03으로
//   · 사용자 결정(2026-11-17): 문구 고정 토글로 이미 받은 answers[].content 전체를 표시
// 결과 내용 · 펼침 경계는 컴포넌트 테스트(result-view.test.tsx)가, 여기서는 page의 주소 · 응답 분기를 본다.
import type { Page } from "@playwright/test";

import { routeInterviewerModel } from "./mocks/interviewer-model";
import { PROBLEM, RESULT, SESSION_INTERVIEW } from "./mocks/data";
import { api, expect, http, HttpResponse, hydrated, problemResponse, test } from "./test";

const S07 = `/interview/${RESULT.id}/result`;

const analyzingTitle = (page: Page) =>
  page.getByRole("heading", { name: "면접관이 답변을 검토하고 있어요" });

test.beforeEach(async ({ signIn }) => {
  await signIn();
});

test.describe("S07 · 피드백 결과", () => {
  test.describe("입력 검증", () => {
    test("주소의 면접 번호가 양의 정수가 아니면 지원서 선택으로 보낸다", async ({ page }) => {
      await page.goto("/interview/abc/result");

      await expect(page).toHaveURL("/practice");
    });
  });

  test.describe("오류 처리", () => {
    test("아직 분석 중이면(409 RESULT_NOT_READY) 결과 분석 중 화면으로 보낸다", async ({
      page,
      msw,
    }) => {
      await routeInterviewerModel(page, "missing");
      msw.use(
        http.get(api("/interview-sessions/:sessionId/result"), () =>
          problemResponse(PROBLEM.RESULT_NOT_READY),
        ),
        http.get(api("/interview-sessions/:sessionId"), () =>
          HttpResponse.json(SESSION_INTERVIEW.ANALYZING),
        ),
      );
      await page.goto(S07);

      await expect(page).toHaveURL(`/interview/${RESULT.id}`);
      await expect(analyzingTitle(page)).toBeVisible();
    });

    test("면접이 없으면(404 SESSION_NOT_FOUND) 지원서 선택으로 보낸다", async ({ page, msw }) => {
      msw.use(
        http.get(api("/interview-sessions/:sessionId/result"), () =>
          problemResponse(PROBLEM.SESSION_NOT_FOUND),
        ),
      );
      await page.goto(S07);

      await expect(page).toHaveURL("/practice");
    });
  });
  // 실제 서버 컴포넌트 → 결과 응답 → 브라우저 토글 경로. 원문은 합성 데이터이며 실제 사용자 기록이 아니다.
  for (const presentation of [
    {
      name: "데스크톱 라이트",
      viewport: { width: 1280, height: 900 },
      colorScheme: "light",
      reducedMotion: "no-preference",
    },
    {
      name: "데스크톱 다크",
      viewport: { width: 1280, height: 900 },
      colorScheme: "dark",
      reducedMotion: "no-preference",
    },
    {
      name: "모바일 모션 축소",
      viewport: { width: 320, height: 780 },
      colorScheme: "light",
      reducedMotion: "reduce",
    },
  ] as const) {
    test.describe(`답변 원문 토글 · ${presentation.name}`, () => {
      test.use({
        viewport: presentation.viewport,
        colorScheme: presentation.colorScheme,
        reducedMotion: presentation.reducedMotion,
      });

      for (const mode of ["VIDEO", "CHAT"] as const) {
        test(`${mode}: 받아둔 원문 전체를 추가 조회·이동 없이 버튼과 키보드로 토글한다`, async ({
          page,
          msw,
        }, testInfo) => {
          const content =
            "첫 문장  공백\n\n" +
            "답변 원문을 그대로 보여줍니다. ".repeat(300) +
            "\n" +
            "long_token_".repeat(50) +
            "\n마지막 문장입니다.";
          let resultRequests = 0;
          msw.use(
            http.get(api("/interview-sessions/:sessionId/result"), () => {
              resultRequests++;
              return HttpResponse.json({
                ...RESULT,
                mode,
                speechMetrics: mode === "CHAT" ? null : RESULT.speechMetrics,
                answers: RESULT.answers.map((answer, index) =>
                  index === 2 ? { ...answer, content } : answer,
                ),
              });
            }),
          );
          await page.goto(S07);
          const toggle = page.getByRole("button", { name: "내 답변 보기", exact: true });
          await hydrated(toggle);
          await expect(toggle).toHaveAttribute("aria-expanded", "false");
          const readsBeforeToggle = resultRequests;
          expect(readsBeforeToggle).toBeGreaterThan(0);

          await toggle.click();

          await expect(toggle).toHaveAttribute("aria-expanded", "true");
          await expect(toggle).toHaveText("내 답변 보기");
          const contentId = await toggle.getAttribute("aria-controls");
          const panel = page.locator(`[id="${contentId}"]`);
          await expect(panel).toBeVisible();
          expect(await panel.textContent()).toBe(content);
          await expect(panel.locator("p")).toHaveCSS("white-space", "pre-wrap");
          await page.evaluate(() => document.fonts.ready.then(() => undefined));
          // Motion의 펼침이 끝나 원문 전체가 잘리지 않을 때까지 기다린다(정수 px 반올림 오차 1px).
          await expect
            .poll(() =>
              panel.locator("p").evaluate((paragraph) => {
                const clip = paragraph.parentElement!;
                return clip.scrollHeight <= clip.clientHeight + 1;
              }),
            )
            .toBe(true);
          await expect
            .poll(() =>
              page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
            )
            .toBe(true);
          await expect(
            page.getByRole("link", { name: "면접 다시보기", exact: true }),
          ).toHaveAttribute("href", `/interview/${RESULT.id}/replay`);
          await testInfo.attach("답변 펼침", {
            body: await page.screenshot({ fullPage: true }),
            contentType: "image/png",
          });

          await toggle.click();
          await expect(toggle).toHaveAttribute("aria-expanded", "false");
          await expect(panel).toBeHidden();

          await toggle.focus();
          await toggle.press("Enter");
          await expect(toggle).toHaveAttribute("aria-expanded", "true");
          await expect(panel).toBeVisible();
          await toggle.press("Space");
          await expect(toggle).toHaveAttribute("aria-expanded", "false");
          await expect(panel).toBeHidden();
          await expect(toggle).toBeFocused();
          await expect(page).toHaveURL(S07);
          await expect(page.getByText(RESULT.answers[2].goodPoint!)).toBeVisible();
          await expect(page.getByText(RESULT.answers[2].improvePoint)).toBeVisible();
          expect(resultRequests).toBe(readsBeforeToggle);
        });
      }
    });
  }
});
