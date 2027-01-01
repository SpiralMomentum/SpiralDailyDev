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
  it('실제 프로젝트 트리는 통과', () => {
    expect(checkPortability(path.resolve(__dirname, '..'))).toEqual([]);
  });
});
