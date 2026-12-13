import js from "@eslint/js";
import globals from "globals";

export default [
  { ignores: ["node_modules/**", ".cache/**", ".venv/**", "dist/**"] },
  {
    ...js.configs.recommended,
    files: ["**/*.mjs"],
    languageOptions: {
      ecmaVersion: "latest",
      sourceType: "module",
      globals: { ...globals.node, ...globals.browser },
    },
  },
];
