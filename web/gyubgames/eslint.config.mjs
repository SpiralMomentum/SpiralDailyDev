import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";
import { builtinModules } from "node:module";

const nodeModuleNames = builtinModules.filter((m) => !m.startsWith("_"));

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  // 이식성: 앱 소스는 Node 전용 모듈을 쓰지 않는다(웹 표준 API만). 비Node 런타임(Cloudflare Workers) 대비.
  {
    files: ["src/**/*.{ts,tsx}"],
    ignores: ["src/**/*.test.{ts,tsx}"],
    rules: {
      // 동적 import('node:fs')와 require()는 no-restricted-imports가 못 잡으므로 구문으로 막는다.
      "no-restricted-syntax": [
        "error",
        ...[...nodeModuleNames, ...nodeModuleNames.map((m) => `node:${m}`)].map((name) => ({
          selector: `ImportExpression[source.value="${name}"]`,
          message: "Node 전용 모듈 금지: 웹 표준 API를 쓴다.",
        })),
        {
          selector: 'CallExpression[callee.name="require"]',
          message: "require 금지: ESM import를 쓴다(Node 모듈 로딩 우회 방지).",
        },
      ],
      "no-restricted-imports": [
        "error",
        {
          paths: nodeModuleNames.map((name) => ({
              name,
              message: "Node 전용 모듈 금지: 웹 표준 API를 쓴다(docs/operations/hosting-portability.md).",
            })),
          patterns: [{ group: ["node:*"], message: "Node 전용 모듈 금지: 웹 표준 API를 쓴다." }],
        },
      ],
    },
  },
  // Override default ignores of eslint-config-next.
  globalIgnores([
    // Default ignores of eslint-config-next:
    ".next/**",
    "out/**",
    "build/**",
    "next-env.d.ts",
  ]),
]);

export default eslintConfig;
