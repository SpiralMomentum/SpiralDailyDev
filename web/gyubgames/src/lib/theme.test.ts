import { afterEach, describe, expect, it } from 'vitest';
import { THEME_INIT_SCRIPT, THEME_KEY, applyTheme, readTheme, writeTheme } from './theme';

const fakeStorage = (initial: Record<string, string> = {}) => {
  const data = { ...initial };
  return {
    getItem: (k: string) => data[k] ?? null,
    setItem: (k: string, v: string) => {
      data[k] = v;
    },
    data,
  } as unknown as Storage & { data: Record<string, string> };
};

const throwing = {
  getItem: () => {
    throw new Error('blocked');
  },
  setItem: () => {
    throw new Error('blocked');
  },
} as unknown as Storage;

afterEach(() => document.documentElement.removeAttribute('data-theme'));

describe('theme', () => {
  it('키는 mgp.theme', () => expect(THEME_KEY).toBe('mgp.theme'));

  it('저장값이 없거나 이상하면 pastel', () => {
    expect(readTheme(null)).toBe('pastel');
    expect(readTheme(fakeStorage())).toBe('pastel');
    expect(readTheme(fakeStorage({ [THEME_KEY]: 'dark' }))).toBe('pastel');
  });

  it('저장된 large를 읽는다', () => {
    expect(readTheme(fakeStorage({ [THEME_KEY]: 'large' }))).toBe('large');
    expect(readTheme(fakeStorage({ [THEME_KEY]: 'pastel' }))).toBe('pastel');
  });

  it('저장소가 예외를 던져도 pastel을 돌려준다', () => {
    expect(readTheme(throwing)).toBe('pastel');
  });

  it('writeTheme은 저장하고, 예외는 삼킨다', () => {
    const s = fakeStorage();
    writeTheme(s, 'large');
    expect(s.data[THEME_KEY]).toBe('large');
    expect(() => writeTheme(throwing, 'large')).not.toThrow();
    expect(() => writeTheme(null, 'large')).not.toThrow();
  });

  it('applyTheme은 html의 data-theme을 바꾼다', () => {
    applyTheme('large');
    expect(document.documentElement.dataset.theme).toBe('large');
  });

  it('인라인 스크립트는 저장값을 적용하고, 실패하면 건드리지 않는다', () => {
    localStorage.setItem(THEME_KEY, 'large');
    new Function(THEME_INIT_SCRIPT)();
    expect(document.documentElement.dataset.theme).toBe('large');
    localStorage.setItem(THEME_KEY, 'zzz');
    new Function(THEME_INIT_SCRIPT)();
    expect(document.documentElement.dataset.theme).toBe('pastel');
    localStorage.clear();
  });
});
