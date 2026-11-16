import { parseApplicationId } from "@/lib/application/queries";
import { parseMode } from "@/lib/interview/modes";
import { parsePersona } from "@/lib/interview/personas";
import type { ApplicationWriteFrom } from "@/lib/routes";

// 지원서 쓰기를 연 곳(applicationNewPath의 from)을 읽는다. 기준: 사용자 결정(2026-10-29: 저장 뒤 · [← 뒤로]는 들어온 곳으로)
// · 사용자 결정(2026-11-15: G02 · G03 [+ 추가하기]로 작성한 지원서는 저장 뒤 · [← 뒤로] 모두 그 그룹 화면으로)

type Query = Record<string, string | string[] | undefined>;

/** 지원서 쓰기 주소의 쿼리에서 연 곳을 읽는다. 값이 맞지 않으면 지원 관리(applications)로 본다 */
export function parseApplicationWriteFrom(query: Query): ApplicationWriteFrom {
  if (query.from === "practice") return "practice";
  if (query.from === "invite") {
    return typeof query.inviteCode === "string" && query.inviteCode !== ""
      ? { inviteCode: query.inviteCode }
      : "applications";
  }
  if (query.from === "group") {
    const applicationId = parseApplicationId(query.applicationId);
    const persona = parsePersona(query.persona);
    const mode = parseMode(query.mode);
    return applicationId !== null && persona !== null && mode !== null
      ? { applicationId, persona, mode }
      : "applications";
  }
  return "applications";
}

/** 서버 액션 인자는 브라우저가 전송하므로, 주소와 같은 규칙으로 다시 읽는다 */
export function verifyApplicationWriteFrom(from: unknown): ApplicationWriteFrom {
  if (from === "practice") return "practice";
  if (typeof from !== "object" || from === null) return "applications";
  const value = from as Record<string, unknown>;
  if ("inviteCode" in value) {
    return parseApplicationWriteFrom({ from: "invite", inviteCode: text(value.inviteCode) });
  }
  return parseApplicationWriteFrom({
    from: "group",
    // 주소에서 읽은 지원서 id는 숫자로 전달되므로 주소와 같은 문자열로 변환해 검사한다
    applicationId:
      typeof value.applicationId === "number" ? String(value.applicationId) : undefined,
    persona: text(value.persona),
    mode: text(value.mode),
  });
}

function text(value: unknown): string | undefined {
  return typeof value === "string" ? value : undefined;
}
