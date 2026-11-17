import Image from "next/image";
import Link from "next/link";

// 기준: 사용자 결정(2026-11-16: 한끗 워드마크 로고 적용 — '한'이 검은 라이트 모드용 · 흰 다크 모드용 두 장, 배경 투명).
// 헤더가 어두운 첫 화면 위에 떠 있을 때(data-overlay)도 흰 글자 로고를 쓴다(그때 헤더 메뉴 글자가 흰색인 것과 같다).
// 두 장을 함께 두고 CSS로 하나만 보인다(테마는 <html data-theme>라 서버가 그릴 때 정할 수 없다).
// 파일은 표시 크기의 3배(231 × 96)로 잘라 두고 최적화 없이 그대로 쓴다(이미지 최적화의 품질 75 · 크기 고르기로 글자 가장자리가 흐려진다).

/** 원본 비율(1425 × 592)을 높이 32px에 맞춘 너비 */
const WIDTH = 77;
const HEIGHT = 32;

export function Logo() {
  return (
    <Link
      href="/"
      className="flex shrink-0 items-center rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
    >
      <Image
        src="/logo/hankkeut-light.png"
        alt="한끗"
        width={WIDTH}
        height={HEIGHT}
        unoptimized
        loading="eager"
        className="dark:hidden group-data-[overlay=true]/header:hidden"
      />
      <Image
        src="/logo/hankkeut-dark.png"
        alt="한끗"
        width={WIDTH}
        height={HEIGHT}
        unoptimized
        loading="eager"
        className="hidden dark:block group-data-[overlay=true]/header:block"
      />
    </Link>
  );
}
