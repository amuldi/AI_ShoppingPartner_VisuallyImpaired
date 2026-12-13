// 두 가지 테마.
// - 기본: 검정 바탕 + 흰 글씨 + 초록 포인트. 음성 첫 화면과 같은 분위기.
// - 고대비: 검정 + 노랑(#FFD400).
// 두 테마 모두 본문 대비 4.5:1 이상(WCAG AA)을 지킨다.
import { useStore } from './store';

export type Palette = {
  bg: string;
  surface: string;
  surfaceAlt: string;
  text: string;
  sub: string;
  primary: string;
  onPrimary: string;
  hero: string;
  onHero: string;
  heroSub: string;
  accent: string;
  border: string;
  danger: string;
  good: string;
  focus: string;
  shadow: string;
  toggle: string;
  tint: { blue: string; green: string; orange: string; indigo: string };
  onTint: string;
  line: string;
  mark: string;
  nav: { bg: string; fg: string; activeBg: string; activeFg: string; border: string };
  chip: Record<'tag' | 'ai' | 'calc' | 'search', { bg: string; fg: string }>;
};

const highContrast: Palette = {
  bg: '#000000',
  surface: '#1A1A1A',
  surfaceAlt: '#111111',
  text: '#FFFFFF',
  sub: '#D6D6D6',
  primary: '#FFD400', // 검정 바탕 대비 약 15:1
  onPrimary: '#000000',
  hero: '#FFD400',
  onHero: '#000000',
  heroSub: '#000000',
  accent: '#FFD400',
  border: '#FFD400',
  danger: '#FF8A80',
  good: '#7CFC9A',
  focus: '#00E5FF',
  shadow: '#000000',
  toggle: '#FFD400',
  tint: { blue: '#FFD400', green: '#FFD400', orange: '#FFD400', indigo: '#FFD400' },
  onTint: '#000000',
  line: '#FFD400',
  mark: '#FFD400',
  nav: { bg: '#1A1A1A', fg: '#FFFFFF', activeBg: 'transparent', activeFg: '#FFD400', border: '#FFD400' },
  chip: {
    tag: { bg: '#FFD400', fg: '#000000' },
    ai: { bg: '#9EC9FF', fg: '#000000' },
    calc: { bg: '#D6D6D6', fg: '#000000' },
    search: { bg: '#B9E4C9', fg: '#000000' },
  },
};

// 음성 첫 화면(검정)과 이어지는 기본 어두운 테마
const dark: Palette = {
  ...highContrast,
  surface: '#1C1C1E', surfaceAlt: '#111113', sub: '#C7C7CC', primary: '#16D873', hero: '#1C1C1E', onHero: '#FFFFFF', heroSub: '#C7C7CC',
  accent: '#16D873', border: '#7C7C80', toggle: '#16D873', line: '#3A3A3C', mark: '#16D873',
  nav: { bg: '#111113', fg: '#C7C7CC', activeBg: 'transparent', activeFg: '#16D873', border: '#3A3A3C' },
};

export const font = {
  small: 20,
  body: 24,
  button: 26,
  title: 30,
  hero: 36,
  score: 88,
};

export const radius = { card: 16, pill: 999, tile: 14, icon: 10 };
export const stroke = 1.5;

export function palette(highContrastMode: boolean): Palette {
  return highContrastMode ? highContrast : dark;
}

export function useTheme(): Palette {
  const { ui } = useStore();
  return palette(ui.highContrast);
}
