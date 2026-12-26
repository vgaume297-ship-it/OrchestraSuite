import js from "@eslint/js";
import globals from "globals";

export default [
  js.configs.recommended,
  {
    files: ["web/js/**/*.js"],
    languageOptions: { globals: globals.browser },
  },
  {
    files: ["tests/web/**/*.js", "scripts/**/*.js"],
    languageOptions: { globals: globals.node },
  },
  {
    rules: {
      "no-unused-vars": ["error", { caughtErrors: "none", args: "none" }],
      "no-empty": ["error", { allowEmptyCatch: true }],
      "no-self-compare": "error",
      "no-unreachable-loop": "error",
      "no-useless-return": "error",
    },
  },
];
