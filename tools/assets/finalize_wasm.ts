import { copyFileSync, mkdirSync, readFileSync, statSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { spawnSync } from 'node:child_process'
import { gzipSync } from 'node:zlib'

const input = resolve('crates/sim/target/wasm32-unknown-unknown/release/project_duri_sim.wasm')
const candidate = process.argv.slice(2)
if (candidate.length > 1 || (candidate.length === 1 && candidate[0] !== '--candidate')) {
  throw new Error('Usage: finalize_wasm.ts [--candidate]')
}
const output = resolve(candidate.length === 1
  ? 'public/assets/site-candidate/project_duri_sim.wasm'
  : 'public/wasm/project_duri_sim.wasm')

mkdirSync(dirname(output), { recursive: true })

const optimized = spawnSync('wasm-opt', ['-Oz', '--enable-bulk-memory', '--enable-nontrapping-float-to-int', input, '-o', output], { stdio: 'inherit' })
if (optimized.error && 'code' in optimized.error && optimized.error.code === 'ENOENT') {
  copyFileSync(input, output)
  process.stdout.write('wasm-opt unavailable; using the optimized Rust release artifact.\n')
} else if (optimized.error) {
  throw optimized.error
} else if (optimized.status !== 0) {
  process.exit(optimized.status ?? 1)
}

const bytes = readFileSync(output)
const compressedBytes = gzipSync(bytes, { level: 9 }).length
if (compressedBytes >= 300 * 1024) {
  throw new Error(`WASM gzip budget exceeded: ${compressedBytes} bytes`)
}

process.stdout.write(`WASM: ${statSync(output).size} bytes, ${compressedBytes} bytes gzip.\n`)
