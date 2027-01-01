import { mkdtempSync, mkdirSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import { checkPortability } from './check-portability.mjs';

const dirs: string[] = [];
function fixture(files: Record<string, string>) {
  const root = mkdtempSync(path.join(tmpdir(), 'portability-'));
  dirs.push(root);
  const all = { 'package.json': JSON.stringify({ dependencies: { next: '1' } }), 'src/ok.ts': 'export const a = 1;\n', ...files };
  for (const [f, c] of Object.entries(all)) {
    mkdirSync(path.dirname(path.join(root, f)), { recursive: true });
    writeFileSync(path.join(root, f), c);
  }
  return root;
}
afterEach(() => {
  for (const d of dirs.splice(0)) rmSync(d, { recursive: true, force: true });
});

describe('checkPortability', () => {
  it('깨끗한 트리는 통과', () => {
    expect(checkPortability(fixture({}))).toEqual([]);
  });
  it('package.json dependencies의 @vercel/*', () => {
    const r = checkPortability(fixture({ 'package.json': JSON.stringify({ dependencies: { '@vercel/analytics': '1' } }) }));
    expect(r).toHaveLength(1);
    expect(r[0]).toContain('@vercel/analytics');
  });
  it('devDependencies의 @vercel/*', () => {
    const r = checkPortability(fixture({ 'package.json': JSON.stringify({ devDependencies: { '@vercel/og': '1' } }) }));
    expect(r.join()).toContain('@vercel/og');
  });
  it('src의 @vercel import(정적, 동적, require)', () => {
    for (const code of [
      "import { x } from '@vercel/kv';",
      "const m = await import('@vercel/edge');",
      "const m = require('@vercel/blob');",
    ]) {
      const r = checkPortability(fixture({ 'src/a/b.tsx': code }));
      expect(r.join(), code).toContain('@vercel/');
      expect(r.join(), code).toContain('src/a/b.tsx');
    }
  });
  it('vercel.json', () => {
    expect(checkPortability(fixture({ 'vercel.json': '{}' })).join()).toContain('vercel.json');
  });
  it('src의 process.env.VERCEL, VERCEL_ENV', () => {
    for (const code of ['const a = process.env.VERCEL;', 'const a = process.env.VERCEL_ENV;', "const a = process.env['VERCEL_URL'];"]) {
      expect(checkPortability(fixture({ 'src/x.ts': code })).join(), code).toContain('process.env.VERCEL');
    }
  });
  it('여러 위반을 모두 보고한다', () => {
    const r = checkPortability(fixture({ 'vercel.json': '{}', 'src/x.ts': 'process.env.VERCEL_ENV' }));
    expect(r.length).toBe(2);
  });
  it('vercel.ts 등 다른 확장자도 금지', () => {
    for (const f of ['vercel.ts', 'vercel.mjs']) expect(checkPortability(fixture({ [f]: '' })).join(), f).toContain(f);
  });
  it('VERCEL 토큰을 구조분해, 옵셔널 체이닝, 변수 대입으로도 잡는다', () => {
    for (const code of [
      'const { VERCEL_ENV } = process.env;',
      'const e = process.env?.VERCEL_URL;',
      'const { VERCEL } = process.env;',
      "const k = 'VERCEL_GIT_COMMIT_SHA'; const v = process.env[k];",
      'const e = process.env.VERCEL_ENV ?? "";',
    ]) {
      expect(checkPortability(fixture({ 'src/x.ts': code })).join(), code).toContain('VERCEL');
    }
  });
  it('템플릿 리터럴 동적 import와 여러 줄 import도 잡는다', () => {
    for (const code of [
      'const m = await import(`@vercel/${name}`);',
      "import {\n  a,\n  b,\n} from\n  '@vercel/analytics';",
      "import type { X } from '@vercel/edge-config';",
      "export * from '@vercel/kv';",
    ]) {
      expect(checkPortability(fixture({ 'src/m.ts': code.replace(/\\n/g, '\n') })).join(), code).toContain('@vercel/');
    }
  });
  it('루트 설정 파일, e2e, e2e-prod, scripts도 검사한다', () => {
    for (const f of ['next.config.ts', 'eslint.config.mjs', 'playwright.config.ts', 'e2e/a.spec.ts', 'e2e-prod/b.spec.ts', 'scripts/c.mjs']) {
      const r = checkPortability(fixture({ [f]: 'const a = process.env.VERCEL_ENV;' }));
      expect(r.join(), f).toContain(f);
    }
    const r2 = checkPortability(fixture({ 'e2e/a.ts': "import x from '@vercel/og';" }));
    expect(r2.join()).toContain('e2e/a.ts');
  });
  it('주석 안의 VERCEL, @vercel/은 오탐하지 않는다', () => {
    const code = [
      '// VERCEL_ENV는 쓰지 않는다',
      '/* process.env.VERCEL',
      "   import x from '@vercel/kv' */",
      "const url = 'https://example.com/a'; // VERCEL_URL",
      'export const ok = 1;',
    ].join('\n');
    expect(checkPortability(fixture({ 'src/c.ts': code }))).toEqual([]);
  });
  it('문자열의 // 뒤에 있는 VERCEL은 주석으로 착각하지 않는다', () => {
    const code = "const u = 'https://a.b'; const e = process.env.VERCEL_ENV;";
    expect(checkPortability(fixture({ 'src/c.ts': code })).join()).toContain('VERCEL');
  });
  it('node_modules와 .next는 보지 않는다', () => {
    const r = checkPortability(fixture({ 'src/node_modules/p/i.js': 'process.env.VERCEL', '.next/x.js': 'process.env.VERCEL' }));
    expect(r).toEqual([]);
  });
  it('위반 줄 번호를 알려준다', () => {
    expect(checkPortability(fixture({ 'src/l.ts': 'a\nb\nprocess.env.VERCEL_ENV' })).join()).toContain('src/l.ts:3');
  });
  it('실제 프로젝트 트리는 통과', () => {
    expect(checkPortability(path.resolve(__dirname, '..'))).toEqual([]);
  });
});
