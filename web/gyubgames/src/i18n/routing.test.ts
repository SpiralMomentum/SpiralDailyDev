import { describe, expect, it } from 'vitest';
import { routing } from './routing';

describe('routing', () => {
  it('Host를 반영하는 Link alternate 헤더를 끈다(hreflang은 metadata로 낸다)', () => {
    expect(routing.alternateLinks).toBe(false);
  });
  it('쿠키를 심지 않는다(localeDetection이 꺼져 있어 읽지도 않는다)', () => {
    expect(routing.localeCookie).toBe(false);
  });
});
