import { describe, expect, it } from 'vitest';
import { createRng } from '@/game/rng';
import { traceShape } from './traceShape';

/** 닫힌 다각형을 따라 총 count개 점을 고르게 찍는다 (소수 셋째 자리 반올림). */
function densify(path: [number, number][], count: number): [number, number][] {
  const segs = path.map((p, i) => ({ a: p, b: path[(i + 1) % path.length] }));
  const lens = segs.map(({ a, b }) => Math.hypot(b[0] - a[0], b[1] - a[1]));
  const total = lens.reduce((s, l) => s + l, 0);
  const out: [number, number][] = [];
  for (let k = 0; k < count; k++) {
    let d = (k / count) * total;
    let i = 0;
    while (i < segs.length - 1 && d > lens[i]) {
      d -= lens[i];
      i++;
    }
    const t = lens[i] === 0 ? 0 : d / lens[i];
    const { a, b } = segs[i];
    out.push([
      Math.round((a[0] + (b[0] - a[0]) * t) * 1000) / 1000,
      Math.round((a[1] + (b[1] - a[1]) * t) * 1000) / 1000,
    ]);
  }
  return out;
}

describe('traceShape', () => {
  it('같은 seed·레벨이면 같은 문제', () => {
    expect(traceShape.generate(createRng(1), 3)).toEqual(traceShape.generate(createRng(1), 3));
  });

  it('레벨표 값을 따른다', () => {
    const q1 = traceShape.generate(createRng(1), 1);
    expect([q1.path.length, q1.tolerance]).toEqual([3, 0.12]);
    const t = (l: 1 | 2 | 3 | 4 | 5) => {
      const q = traceShape.generate(createRng(1), l);
      return [q.path.length, q.tolerance];
    };
    expect([t(2), t(3), t(4)]).toEqual([[4, 0.08], [6, 0.06], [7, 0.05]]);
    const q5 = traceShape.generate(createRng(1), 5);
    expect([q5.path.length, q5.tolerance]).toEqual([8, 0.045]);
  });

  it('꼭짓점이 0~1 안에 있다', () => {
    for (let level = 1; level <= 5; level++) {
      for (let seed = 0; seed < 100; seed++) {
        const q = traceShape.generate(createRng(seed), level as 1 | 2 | 3 | 4 | 5);
        for (const [x, y] of q.path) {
          expect(x).toBeGreaterThanOrEqual(0);
          expect(x).toBeLessThanOrEqual(1);
          expect(y).toBeGreaterThanOrEqual(0);
          expect(y).toBeLessThanOrEqual(1);
        }
      }
    }
  });

  it('경로를 촘촘히 따라간 궤적은 정답 (모든 레벨)', () => {
    for (let level = 1; level <= 5; level++) {
      const q = traceShape.generate(createRng(9), level as 1 | 2 | 3 | 4 | 5);
      expect(traceShape.check(q, densify(q.path, 60))).toBe(true);
    }
  });

  it('닫는 변까지 포함해서 판정한다', () => {
    const q = traceShape.generate(createRng(9), 3);
    const dense = densify(q.path, 200);
    // 마지막 변(끝 꼭짓점 -> 첫 꼭짓점) 구간의 점을 모두 뺀다
    const last = q.path[q.path.length - 1];
    const first = q.path[0];
    const cut = dense.filter(
      ([x, y]) => Math.hypot(x - last[0], y - last[1]) + Math.hypot(x - first[0], y - first[1]) > Math.hypot(first[0] - last[0], first[1] - last[1]) + 0.01,
    );
    expect(traceShape.check(q, cut)).toBe(false);
  });

  it('경로 절반만 따라가면 오답', () => {
    const q = traceShape.generate(createRng(9), 3);
    const half = densify(q.path, 120).slice(0, 60);
    expect(traceShape.check(q, half)).toBe(false);
  });

  it('경로에서 tolerance의 2배 떨어진 궤적은 오답', () => {
    for (let level = 1; level <= 5; level++) {
      const q = traceShape.generate(createRng(9), level as 1 | 2 | 3 | 4 | 5);
      const [cx, cy] = [0.5, 0.5];
      // 중심에서 바깥쪽으로 2*tolerance 만큼 확대한 궤적
      const far = densify(q.path, 90).map(([x, y]): [number, number] => {
        const d = Math.hypot(x - cx, y - cy);
        const k = (d + 2 * q.tolerance) / d;
        return [cx + (x - cx) * k, cy + (y - cy) * k];
      });
      expect(traceShape.check(q, far)).toBe(false);
    }
  });

  it('점 29개 이하는 오답, 30개는 정답', () => {
    const q = traceShape.generate(createRng(9), 3);
    expect(traceShape.check(q, densify(q.path, 29))).toBe(false);
    expect(traceShape.check(q, densify(q.path, 30))).toBe(true);
  });
});
