// 호스팅 이식성 검사: Vercel 전용 의존을 막는다. 규칙은 docs/operations/hosting-portability.md.
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const CODE_EXT = /\.(?:ts|mts|cts|tsx|js|mjs|cjs|jsx)$/;
const SCAN_DIRS = ['src', 'e2e', 'e2e-prod', 'scripts'];
const SKIP_DIRS = new Set(['node_modules', '.next']);
// 검사기 자신과 그 테스트는 금지어를 문자열로 담고 있어 제외한다.
const SELF = new Set(['scripts/check-portability.mjs', 'scripts/check-portability.test.ts']);
const VERCEL_CONFIG = /^vercel\.(?:json|ts|mts|cts|js|mjs|cjs)$/;
// 문자열 리터럴이 @vercel/ 로 시작: import/require/동적 import(템플릿 포함), 여러 줄 import 모두 해당.
const VERCEL_IMPORT = /['"`]@vercel\//;
const VERCEL_TOKEN = /\bVERCEL(?:_[A-Z0-9_]+)?\b/;

/** 주석을 공백으로 바꾼다(줄바꿈은 유지). 문자열과 템플릿 안의 //는 주석으로 보지 않는다. */
export function stripComments(code) {
  let out = '';
  let i = 0;
  while (i < code.length) {
    const c = code[i];
    const n = code[i + 1];
    if (c === '/' && n === '/') {
      while (i < code.length && code[i] !== '\n') i++;
    } else if (c === '/' && n === '*') {
      const end = code.indexOf('*/', i + 2);
      const stop = end === -1 ? code.length : end + 2;
      out += code.slice(i, stop).replace(/[^\n]/g, ' ');
      i = stop;
    } else if (c === '"' || c === "'" || c === '`') {
      let j = i + 1;
      while (j < code.length && code[j] !== c && !(c !== '`' && code[j] === '\n')) j += code[j] === '\\' ? 2 : 1;
      out += code.slice(i, j + 1);
      i = j + 1;
    } else {
      out += c;
      i++;
    }
  }
  return out;
}

function* walk(dir) {
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) {
      if (!SKIP_DIRS.has(e.name)) yield* walk(p);
    } else if (CODE_EXT.test(e.name)) yield p;
  }
}

function* filesToScan(root) {
  for (const e of readdirSync(root, { withFileTypes: true })) {
    if (e.isFile() && CODE_EXT.test(e.name)) yield path.join(root, e.name);
  }
  for (const d of SCAN_DIRS) {
    const dir = path.join(root, d);
    if (existsSync(dir)) yield* walk(dir);
  }
}

const lineOf = (text, index) => text.slice(0, index).split('\n').length;

/** 위반 목록(문자열 배열)을 돌려준다. 비어 있으면 통과. */
export function checkPortability(root) {
  const problems = [];
  const pkgPath = path.join(root, 'package.json');
  if (existsSync(pkgPath)) {
    const pkg = JSON.parse(readFileSync(pkgPath, 'utf8'));
    for (const field of ['dependencies', 'devDependencies', 'optionalDependencies', 'peerDependencies']) {
      for (const name of Object.keys(pkg[field] ?? {})) {
        if (name.startsWith('@vercel/')) problems.push(`package.json ${field}: ${name} (@vercel/* 금지)`);
      }
    }
  }
  for (const e of readdirSync(root, { withFileTypes: true })) {
    if (e.isFile() && VERCEL_CONFIG.test(e.name)) problems.push(`${e.name} 금지(Vercel 전용 설정)`);
  }
  for (const file of filesToScan(root)) {
    const rel = path.relative(root, file).split(path.sep).join('/');
    if (SELF.has(rel)) continue;
    const text = stripComments(readFileSync(file, 'utf8'));
    const imp = VERCEL_IMPORT.exec(text);
    if (imp) problems.push(`${rel}:${lineOf(text, imp.index)} @vercel/* import 금지`);
    const tok = VERCEL_TOKEN.exec(text);
    if (tok) problems.push(`${rel}:${lineOf(text, tok.index)} VERCEL 환경 변수 금지 (process.env.VERCEL*, SITE_ENV를 쓴다): ${tok[0]}`);
  }
  return problems;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
  const problems = checkPortability(root);
  if (problems.length) {
    console.error('이식성 검사 실패:\n' + problems.map((p) => `  - ${p}`).join('\n'));
    process.exit(1);
  }
  console.log('이식성 검사 통과');
}
