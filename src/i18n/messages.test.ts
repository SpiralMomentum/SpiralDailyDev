import { describe, expect, it } from 'vitest';
import ko from '../../messages/ko.json';
import en from '../../messages/en.json';
import zh from '../../messages/zh.json';

function keys(value: unknown, prefix = ''): string[] {
  if (typeof value !== 'object' || value === null) return [prefix];
  return Object.entries(value).flatMap(([k, v]) => keys(v, prefix ? `${prefix}.${k}` : k));
}

describe('메시지 파일', () => {
  it('ko, en, zh의 키 집합이 같다', () => {
    const base = keys(ko).sort();
    expect(keys(en).sort()).toEqual(base);
    expect(keys(zh).sort()).toEqual(base);
  });
  it('난이도 이름 1~5가 있다', () => {
    for (const m of [ko, en, zh]) expect(Object.keys(m.Game.levelName)).toEqual(['1', '2', '3', '4', '5']);
  });
});

describe('zh 존칭', () => {
  it('"你"를 쓰지 않고 존칭 "您"으로 통일한다', () => {
    // '迷你'(mini)는 대명사가 아니므로 제외한다.
    const all = JSON.stringify(zh).replaceAll('迷你', '');
    expect(all).not.toMatch(/你/);
  });
});
