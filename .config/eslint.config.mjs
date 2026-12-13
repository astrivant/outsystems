import js from "@eslint/js";

export default [
  {
    ...js.configs.recommended,
    files: ["tests/e2e/iis/**/*.mjs", "tests/unit/iis-configuration.test.mjs", "pkg/frontend/vite.config.mjs"],
    languageOptions: {
      ecmaVersion: "latest",
      sourceType: "module",
      globals: { URL: "readonly", console: "readonly" },
    },
  },
];
