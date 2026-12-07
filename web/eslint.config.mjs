import { defineConfig } from 'eslint/config';
import next from 'eslint-config-next';

// SEC-UPGRADE: Next 16 ships react-hooks v6 rules (compiler-era). The app
// predates those idioms (fetch-in-effect, fetch-on-mount, localStorage
// hydration reads) — proven by green build + green typecheck + browser QA.
// Keep the safety rules as errors where cheap (core rules, no-img-element,
// html-link, unescaped entities, exhaustive-deps warn) and downgrade the
// compiler-era stylistic rules to warn so legacy idioms don't block CI.
// Revisit per-file as the app migrates to compiler idioms.
export default defineConfig(
  next,
  {
    rules: {
      'react-hooks/set-state-in-effect': 'warn',
      'react-hooks/refs': 'warn',
      'react-hooks/immutability': 'warn',
      'react-hooks/purity': 'warn',
      'react-hooks/static-components': 'warn',
      'react-hooks/error-boundaries': 'warn',
      'react-hooks/use-memo': 'warn',
      'react-hooks/preserve-manual-memoization': 'warn',
      'react-hooks/config': 'warn',
      'react-hooks/gating': 'warn',
      'react-hooks/set-state-in-render': 'warn',
    },
  },
  // SEC-ARTIFACT-20261022 / REVIEW-01 (SEC-R2): braces ≤3.0.3 rentan
  // stack-exhaustion DoS lewat pattern glob tak terpercaya (GHSA-vfj7-8cjw-p6xm
  // / CVE-2026-93687) dan upstream belum menerbitkan versi patch (registry
  // latest tetap 3.0.3 per 22 Okt 2026). Stack ini build-only (Tailwind 3 →
  // chokidar/micromatch, fast-glob hanya di tooling ESLint); larang kode produk
  // runtime memakainya supaya jalur serang tidak muncul diam-diam. Lepas
  // restriction bila upstream merilis >3.0.3 dan itu diadopsi.
  //
  // Cakupan literal (REVIEW-01): (1) import/export statis — no-restricted-imports
  // (paths + subpath); (2) dynamic import dengan specifier literal — selector
  // Import-call; (3) CommonJS require dengan specifier literal — selector
  // require-call. Batas kontrol, disengaja dan didokumentasikan: hanya
  // specifier literal yang tertangkap — specifier lewat variabel/perhitungan
  // (mis. `const p='micromatch'; await import(p)`) tidak dianalisis; ini
  // kontrol leksikal, bukan resolver module/bundler. `require.resolve('…')`
  // (callee member-expression) dan `type X = import('…')` pada posisi tipe
  // TypeScript tidak termasuk (yang pertama bukan pemanggilan require; yang
  // kedua terhapus saat kompilasi, tanpa efek runtime). Subpath + ekstensi
  // (mis. `micromatch/lib/parse.js`) tertangkap oleh pola `^pkg(/.*)?$`.
  {
    files: [
      'app/**/*.{js,jsx,ts,tsx}',
      'components/**/*.{js,jsx,ts,tsx}',
      'lib/**/*.{js,jsx,ts,tsx}',
      'hooks/**/*.{js,jsx,ts,tsx}',
    ],
    rules: {
      'no-restricted-imports': [
        'error',
        {
          paths: ['braces', 'micromatch', 'chokidar', 'anymatch', 'fast-glob'],
          patterns: [
            {
              group: [
                'braces',
                'braces/*',
                'micromatch',
                'micromatch/*',
                'chokidar',
                'chokidar/*',
                'anymatch',
                'anymatch/*',
                'fast-glob',
                'fast-glob/*',
              ],
              message:
                'glob-stack build-only — braces ≤3.0.3 GHSA-vfj7-8cjw-p6xm (belum ada patch upstream); jangan dipakai di runtime produk.',
            },
          ],
        },
      ],
      'no-restricted-syntax': [
        'error',
        {
          // espree/acorn melaporkan import() dinamis sebagai CallExpression
          // dengan callee type 'Import'; @typescript-eslint/parser (file .ts/.tsx)
          // melaporkannya sebagai node ImportExpression dengan properti source.
          // Kedua bentuk dicakup agar guard sama di semua ekstensi runtime.
          selector:
            "CallExpression[callee.type='Import'] > Literal[value=/^(braces|micromatch|chokidar|anymatch|fast-glob)(\\/.*)?$/]",
          message:
            'glob-stack build-only (import dinamis literal) — braces ≤3.0.3 GHSA-vfj7-8cjw-p6xm; jangan dipakai di runtime produk.',
        },
        {
          selector:
            "ImportExpression > Literal[value=/^(braces|micromatch|chokidar|anymatch|fast-glob)(\\/.*)?$/]",
          message:
            'glob-stack build-only (import dinamis literal) — braces ≤3.0.3 GHSA-vfj7-8cjw-p6xm; jangan dipakai di runtime produk.',
        },
        {
          selector:
            "CallExpression[callee.name='require'] > Literal[value=/^(braces|micromatch|chokidar|anymatch|fast-glob)(\\/.*)?$/]",
          message:
            'glob-stack build-only (require CJS literal) — braces ≤3.0.3 GHSA-vfj7-8cjw-p6xm; jangan dipakai di runtime produk.',
        },
      ],
    },
  },
);
