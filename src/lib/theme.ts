export type ThemeId = 'pastel' | 'large';

export const THEME_KEY = 'mgp.theme';
export const DEFAULT_THEME: ThemeId = 'pastel';

/** 저장된 값이 없거나 이상하거나 저장소가 막혀 있으면 기본 테마. */
export function readTheme(storage: Storage | null): ThemeId {
  try {
    return storage?.getItem(THEME_KEY) === 'large' ? 'large' : DEFAULT_THEME;
  } catch {
    return DEFAULT_THEME;
  }
}

export function writeTheme(storage: Storage | null, theme: ThemeId): void {
  try {
    storage?.setItem(THEME_KEY, theme);
  } catch {
    // 저장소가 막혀 있어도 화면 전환은 계속된다.
  }
}

export function applyTheme(theme: ThemeId): void {
  document.documentElement.dataset.theme = theme;
}

/** <head>에서 첫 페인트 전에 실행한다. readTheme과 같은 키와 기본값을 쓴다. */
export const THEME_INIT_SCRIPT = `try{document.documentElement.dataset.theme=localStorage.getItem(${JSON.stringify(THEME_KEY)})==='large'?'large':${JSON.stringify(DEFAULT_THEME)}}catch(e){}`;
