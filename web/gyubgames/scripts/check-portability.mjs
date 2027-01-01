// 호스팅 이식성 검사: Vercel 전용 의존을 막는다. 규칙은 docs/operations/hosting-portability.md.
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const SRC_EXT = /\.(?:[cm]?[jt]sx?)$/;
const VERCEL_IMPORT = /(?:from\s*|import\s*\(\s*|require\s*\(\s*|import\s+)['"]@vercel\//;
const VERCEL_ENV = /process\.env(?:\.VERCEL|\[\s*['"]VERCEL)/;

function* walk(dir) {
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) yield* walk(p);
    else if (SRC_EXT.test(e.name)) yield p;
  }
}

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
  if (existsSync(path.join(root, 'vercel.json'))) problems.push('vercel.json 금지');
  const src = path.join(root, 'src');
  if (existsSync(src)) {
    for (const file of walk(src)) {
      const rel = path.relative(root, file).split(path.sep).join('/');
      const lines = readFileSync(file, 'utf8').split('\n');
      lines.forEach((line, i) => {
        if (VERCEL_IMPORT.test(line)) problems.push(`${rel}:${i + 1} @vercel/* import 금지`);
        if (VERCEL_ENV.test(line)) problems.push(`${rel}:${i + 1} process.env.VERCEL* 금지(SITE_ENV를 쓴다)`);
      });
    }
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
