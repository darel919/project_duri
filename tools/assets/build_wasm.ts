import { createHash } from 'node:crypto'
import { spawnSync } from 'node:child_process'
import { existsSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { homedir, tmpdir } from 'node:os'
import { delimiter, join } from 'node:path'

type Env = NodeJS.ProcessEnv

const wasmTarget = 'wasm32-unknown-unknown'
const rustupDistribution = 'https://static.rust-lang.org/rustup/dist'
const missingToolchainMessage = `Rust with the ${wasmTarget} target is required to build the simulation WASM. Install it locally with rustup. Rust is provisioned automatically only when VERCEL=1 or CI is set.`

const buildEnv = await ensureWasmToolchain(process.env)
runStep('cargo', ['build', '--manifest-path', 'crates/sim/Cargo.toml', '--target', wasmTarget, '--release'], buildEnv)
runStep(process.execPath, ['tools/assets/finalize_wasm.ts'], buildEnv)

async function ensureWasmToolchain(base: Env): Promise<Env> {
  if (hasWasmToolchain(base)) return base
  if (!isHostedBuild(base)) throw new Error(missingToolchainMessage)
  const toolEnv = withCargoBin(base)
  if (!commandSucceeds('rustup', ['--version'], toolEnv)) await installRustup(toolEnv)
  runStep('rustup', ['target', 'add', wasmTarget], toolEnv)
  if (!hasWasmToolchain(toolEnv)) throw new Error(`cargo still lacks the ${wasmTarget} target after provisioning.`)
  return toolEnv
}

function isHostedBuild(env: Env): boolean {
  return env.VERCEL === '1' || ['1', 'true'].includes(env.CI ?? '')
}

function withCargoBin(env: Env): Env {
  const cargoBin = join(env.CARGO_HOME ?? join(homedir(), '.cargo'), 'bin')
  return { ...env, PATH: [cargoBin, env.PATH].filter(Boolean).join(delimiter) }
}

function hasWasmToolchain(env: Env): boolean {
  if (!commandSucceeds('cargo', ['--version'], env)) return false
  const sysroot = spawnSync('rustc', ['--print', 'sysroot'], { env, encoding: 'utf8' })
  return sysroot.status === 0 && existsSync(join(sysroot.stdout.trim(), 'lib', 'rustlib', wasmTarget))
}

function commandSucceeds(command: string, args: string[], env: Env): boolean {
  return spawnSync(command, args, { env, stdio: 'ignore' }).status === 0
}

async function installRustup(env: Env): Promise<void> {
  const workDirectory = mkdtempSync(join(tmpdir(), 'rustup-'))
  try {
    const installer = join(workDirectory, 'rustup-init')
    await downloadVerified(`${rustupDistribution}/${rustupTriple()}/rustup-init`, installer)
    runStep(installer, ['-y', '--profile', 'minimal', '--default-toolchain', 'stable', '--no-modify-path'], env)
  } finally {
    rmSync(workDirectory, { recursive: true, force: true })
  }
}

function rustupTriple(): string {
  const triples: Record<string, string> = {
    'linux-x64': 'x86_64-unknown-linux-gnu',
    'linux-arm64': 'aarch64-unknown-linux-gnu',
  }
  const triple = triples[`${process.platform}-${process.arch}`]
  if (!triple) throw new Error(`No rustup-init build is configured for ${process.platform}-${process.arch}.`)
  return triple
}

async function downloadVerified(url: string, destination: string): Promise<void> {
  const binary = await fetchBytes(url)
  const [expected] = (await fetchBytes(`${url}.sha256`)).toString('utf8').trim().split(/\s+/)
  const actual = createHash('sha256').update(binary).digest('hex')
  if (actual !== expected) throw new Error(`Checksum mismatch for ${url}: expected ${expected}, got ${actual}.`)
  writeFileSync(destination, binary, { mode: 0o755 })
}

async function fetchBytes(url: string): Promise<Buffer> {
  const response = await fetch(url)
  if (!response.ok) throw new Error(`Download failed with HTTP ${response.status}: ${url}`)
  return Buffer.from(await response.arrayBuffer())
}

function runStep(command: string, args: string[], env: Env): void {
  const result = spawnSync(command, args, { env, stdio: 'inherit' })
  if (result.error) throw result.error
  if (result.status !== 0) throw new Error(`${command} exited with status ${result.status ?? 'unknown'}.`)
}
