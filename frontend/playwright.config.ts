import { defineConfig } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));

// End-to-end tests run against the real FastAPI process serving the production build, on loopback,
// with a disposable SQLite database created for this run. No external provider is contacted.
const PORT = Number(process.env.EXILENS_E2E_PORT ?? 8010);
const backend = resolve(here, '../backend');
const python = resolve(backend, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python');
const database = resolve(backend, 'var', `e2e-${Date.now()}.db`).replace(/\\/g, '/');

export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [['list'], ['json', { outputFile: '../evidence/playwright-results.json' }]],
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    channel: process.env.EXILENS_E2E_CHANNEL ?? 'msedge',
    viewport: { width: 1920, height: 1080 },
    colorScheme: 'dark',
    trace: 'off',
  },
  webServer: {
    command: `"${python}" tools/run_local.py --port ${PORT}`,
    cwd: backend,
    url: `http://127.0.0.1:${PORT}/api/v1/health`,
    reuseExistingServer: false,
    timeout: 60_000,
    env: {
      DATABASE_URL: `sqlite:///${database}`,
      EXILENS_SECURE_COOKIES: '0',
      EXILENS_FRONTEND_DIST: resolve(here, 'dist'),
      EXILENS_ALLOWED_ORIGINS: '',
      PYTHON_DOTENV_DISABLED: '1',
      EXILENS_PWNED_PASSWORDS: '0',
      EXILENS_PLATFORM_ADMINS: 'admin@platform.example',
      // A throwaway Fernet key for this run only (two-factor secrets, webhook URLs).
      EXILENS_PLATFORM_ENCRYPTION_KEY: randomBytes(32).toString('base64url') + '=',
    },
  },
});
