#!/usr/bin/env node
import { spawn } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __filename = fileURLToPath(import.meta.url)
const __dirname = path.dirname(__filename)
const repoRoot = path.resolve(__dirname, '../..')

const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'sonderance-pw-fullstack-'))
const dbPath = path.join(tmpDir, 'e2e_fullstack.sqlite')
const casDir = path.join(tmpDir, 'cas')
fs.mkdirSync(casDir, { recursive: true })

const apiHost = process.env.SONDERANCE_E2E_API_HOST || '127.0.0.1'
const apiPort = process.env.SONDERANCE_E2E_API_PORT || '8123'
const webOrigin = process.env.SONDERANCE_E2E_WEB_ORIGIN || 'http://127.0.0.1:4173'

const childEnv = {
  ...process.env,
  SONDERANCE_ENV: 'testing',
  SONDERANCE_DATABASE_URL: `sqlite:///${dbPath}`,
  SONDERANCE_CAS_DIR: casDir,
  SONDERANCE_CORS_ORIGINS: JSON.stringify([webOrigin]),
  SONDERANCE_LLM_PROVIDER: 'none',
}

const apiProc = spawn(
  'uv',
  [
    'run',
    'sonderance-api',
    '--seed-curated',
    '--host',
    apiHost,
    '--port',
    String(apiPort),
  ],
  {
    cwd: repoRoot,
    env: childEnv,
    stdio: 'inherit',
  },
)

let cleanedUp = false
function cleanupAndExit(exitCode = 0) {
  if (cleanedUp) return
  cleanedUp = true
  if (apiProc.exitCode === null && !apiProc.killed) {
    apiProc.kill('SIGTERM')
  }
  try {
    fs.rmSync(tmpDir, { recursive: true, force: true })
  } catch {
    // Best-effort temp directory cleanup on shutdown
  }
  process.exit(exitCode)
}

process.on('SIGINT', () => cleanupAndExit(0))
process.on('SIGTERM', () => cleanupAndExit(0))

apiProc.on('exit', (code) => {
  cleanupAndExit(code ?? 0)
})
