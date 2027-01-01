import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";
import { builtinModules } from "node:module";

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  // 이식성: 앱 소스는 Node 전용 모듈을 쓰지 않는다(웹 표준 API만). 비Node 런타임(Cloudflare Workers) 대비.
  {
    files: ["src/**/*.{ts,tsx}"],
    ignores: ["src/**/*.test.{ts,tsx}"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          paths: builtinModules
            .filter((m) => !m.startsWith("_"))
            .map((name) => ({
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
