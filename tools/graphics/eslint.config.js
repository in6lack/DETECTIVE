import js from '@eslint/js';
import globals from 'globals';

export default [
  js.configs.recommended,
  { files: ['src/**', 'test/**', '*.js'], languageOptions: { globals: globals.node } },
  { files: ['src/render.js', 'src/guard.js'], languageOptions: { globals: globals.browser } }, // функции для страницы
  { files: ['page/**'], languageOptions: { globals: globals.browser } },
  { rules: { eqeqeq: 'error', 'no-var': 'error', 'prefer-const': 'error' } },
];
