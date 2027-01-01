import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { STORE_KEY, getBrowserStorage, loadLocal, recordBest, recordLast, saveLocal, scoresOf } from '@/lib/localStore';

describe('localStore', () => {
  beforeEach(() => localStorage.clear());

  it('저장 후 불러오면 같다', () => {
    const d = recordBest(loadLocal(localStorage), 3, 7);
    saveLocal(localStorage, d);
    expect(loadLocal(localStorage)).toEqual(d);
  });

  it('저장된 것이 없으면 기본값이고 쓰지 않는다', () => {
    const d = loadLocal(localStorage);
    expect(d.anonId.length).toBeGreaterThan(0);
    expect(d.nickname).toBeNull();
    expect(localStorage.getItem(STORE_KEY)).toBeNull();
  });

  it('깨진 JSON이면 기본값', () => {
    localStorage.setItem(STORE_KEY, '{oops');
    expect(loadLocal(localStorage).bestByLevel).toEqual({});
  });

  it('구조가 틀린 값은 잘못된 부분만 버린다', () => {
    localStorage.setItem(
      STORE_KEY,
      '{"version":2,"anonId":"a","bestByLevel":{"9":5,"2":"x","3":7},"nickname":5}',
    );
    const d = loadLocal(localStorage);
    expect(d.bestByLevel).toEqual({ 3: 7 });
    expect(d.nickname).toBeNull();
    expect(d.anonId).toBe('a');
  });

  it('음수 점수는 버리고 anonId가 없으면 새로 만든다', () => {
    localStorage.setItem(STORE_KEY, '{"version":2,"bestByLevel":{"1":-1,"2":4}}');
    const d = loadLocal(localStorage);
    expect(d.bestByLevel).toEqual({ 2: 4 });
    expect(d.anonId.length).toBeGreaterThan(0);
  });

  it('버전이 다르거나 객체가 아니면 새로 시작', () => {
    localStorage.setItem(STORE_KEY, '{"version":1,"anonId":"a","bestByLevel":{"1":5}}');
    expect(loadLocal(localStorage).bestByLevel).toEqual({});
    localStorage.setItem(STORE_KEY, '[1]');
    expect(loadLocal(localStorage).version).toBe(2);
    localStorage.setItem(STORE_KEY, 'null');
    expect(loadLocal(localStorage).version).toBe(2);
  });

  it('mgp.v1에 값이 있어도 읽지 않고 빈 기록을 준다', () => {
    expect(STORE_KEY).toBe('mgp.v2');
    localStorage.setItem('mgp.v1', '{"version":1,"anonId":"old","bestByLevel":{"1":5},"nickname":"x"}');
    const d = loadLocal(localStorage);
    expect(d.bestByLevel).toEqual({});
    expect(d.lastByLevel).toEqual({});
    expect(d.anonId).not.toBe('old');
    expect(localStorage.getItem('mgp.v1')).not.toBeNull();
  });

  it('lastByLevel은 저장 후 그대로 불러오고 잘못된 항목은 버린다', () => {
    saveLocal(localStorage, recordLast(loadLocal(null), 4, 6));
    expect(loadLocal(localStorage).lastByLevel).toEqual({ 4: 6 });
    localStorage.setItem(
      STORE_KEY,
      '{"version":2,"anonId":"a","bestByLevel":{},"lastByLevel":{"9":1,"2":"x","3":-1,"04":2,"5":0,"1":3}}',
    );
    expect(loadLocal(localStorage).lastByLevel).toEqual({ 5: 0, 1: 3 });
  });

  it('recordLast는 항상 덮어쓰고 원본을 바꾸지 않는다', () => {
    const d = { ...loadLocal(null), lastByLevel: { 2: 10 } };
    expect(recordLast(d, 2, 3).lastByLevel[2]).toBe(3);
    expect(recordLast(d, 2, 12).lastByLevel[2]).toBe(12);
    expect(recordLast(d, 4, 1).lastByLevel).toEqual({ 2: 10, 4: 1 });
    expect(d.lastByLevel[2]).toBe(10);
  });

  it('문자열 닉네임은 유지', () => {
    saveLocal(localStorage, { ...loadLocal(null), nickname: '철수' });
    expect(loadLocal(localStorage).nickname).toBe('철수');
  });

  it('storage가 null이면 기본값, save는 예외 없음', () => {
    expect(loadLocal(null).version).toBe(2);
    expect(() => saveLocal(null, loadLocal(null))).not.toThrow();
  });

  it('getItem이 예외를 던져도 기본값', () => {
    const broken = {
      getItem: () => {
        throw new Error('denied');
      },
    } as unknown as Storage;
    expect(loadLocal(broken).version).toBe(2);
  });

  it('setItem이 예외를 던져도 삼킨다', () => {
    const broken = {
      setItem: () => {
        throw new Error('quota');
      },
    } as unknown as Storage;
    expect(() => saveLocal(broken, loadLocal(null))).not.toThrow();
  });

  it('recordBest는 더 높을 때만 갱신하고 원본을 바꾸지 않는다', () => {
    const d = { ...loadLocal(null), bestByLevel: { 2: 10 } };
    expect(recordBest(d, 2, 8).bestByLevel[2]).toBe(10);
    expect(recordBest(d, 2, 12).bestByLevel[2]).toBe(12);
    expect(recordBest(d, 4, 1).bestByLevel).toEqual({ 2: 10, 4: 1 });
    expect(d.bestByLevel[2]).toBe(10);
  });

  it('getBrowserStorage는 localStorage를 주고, 접근 예외면 null', () => {
    expect(getBrowserStorage()).toBe(localStorage);
    const orig = Object.getOwnPropertyDescriptor(window, 'localStorage')!;
    Object.defineProperty(window, 'localStorage', {
      configurable: true,
      get() {
        throw new Error('denied');
      },
    });
    try {
      expect(getBrowserStorage()).toBeNull();
    } finally {
      Object.defineProperty(window, 'localStorage', orig);
    }
  });

  it('비정규 키("03")는 버린다', () => {
    localStorage.setItem(STORE_KEY, '{"version":2,"anonId":"a","bestByLevel":{"03":9,"3":7}}');
    expect(loadLocal(localStorage).bestByLevel).toEqual({ 3: 7 });
  });

  it('게임별 기록은 서로 섞이지 않고, 기존 두뇌 퍼즐 기록을 지킨다', () => {
    localStorage.setItem(STORE_KEY, '{"version":2,"anonId":"a","bestByLevel":{"1":5},"lastByLevel":{"1":4}}');
    const d = recordLast(recordBest(loadLocal(localStorage), 1, 2, 'one-stroke'), 1, 2, 'one-stroke');
    saveLocal(localStorage, d);
    const saved = loadLocal(localStorage);
    expect(scoresOf(saved)).toMatchObject({ bestByLevel: { 1: 5 }, lastByLevel: { 1: 4 } });
    expect(scoresOf(saved, 'one-stroke')).toEqual({ bestByLevel: { 1: 2 }, lastByLevel: { 1: 2 } });
    expect(scoresOf(saved, 'ice-cream-stack')).toEqual({ bestByLevel: {}, lastByLevel: {} });
  });

  it('otherGames의 모르는 게임과 잘못된 값은 버린다', () => {
    localStorage.setItem(
      STORE_KEY,
      '{"version":2,"anonId":"a","otherGames":{"x":{},"one-stroke":5,"ice-cream-stack":{"bestByLevel":{"1":-1,"2":3}}}}',
    );
    expect(loadLocal(localStorage).otherGames).toEqual({ 'ice-cream-stack': { bestByLevel: { 2: 3 }, lastByLevel: {} } });
  });

  describe('crypto.randomUUID가 없을 때', () => {
    const v4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
    afterEach(() => vi.unstubAllGlobals());

    it('getRandomValues로 v4 id를 만든다', () => {
      vi.stubGlobal('crypto', { getRandomValues: crypto.getRandomValues.bind(crypto) });
      expect(loadLocal(null).anonId).toMatch(v4);
    });

    it('randomUUID가 undefined여도 던지지 않는다', () => {
      vi.stubGlobal('crypto', { ...{}, randomUUID: undefined, getRandomValues: undefined });
      expect(loadLocal(null).anonId).toMatch(v4);
    });
  });
});
