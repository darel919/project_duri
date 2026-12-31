import { readdir, readFile, stat, writeFile } from 'node:fs/promises'
import { extname, resolve } from 'node:path'
import { brotliCompressSync, constants, gzipSync } from 'node:zlib'

const root = resolve(process.argv[2] ?? '.output/public')
const supportedExtensions: ReadonlySet<string> = new Set(['.wasm', '.js', '.css', '.glb'])
const candidateLedgerPath = resolve(root, 'assets', 'site-candidate', 'ledger.json')

async function collectFiles(directory: string): Promise<string[]> {
  const entries = await readdir(directory, { withFileTypes: true })
  const files: string[] = []

  for (const entry of entries) {
    const path = resolve(directory, entry.name)
    if (entry.isDirectory()) {
      files.push(...await collectFiles(path))
    } else if (entry.isFile()) {
      files.push(path)
    }
  }

  return files
}

const rootInfo = await stat(root).catch(() => null)
if (!rootInfo?.isDirectory()) {
  throw new Error(`Static output directory does not exist: ${root}`)
}

const files = (await collectFiles(root)).filter((path) => {
  const extension = extname(path).toLowerCase()
  return supportedExtensions.has(extension) || path === candidateLedgerPath
})

if (files.length === 0) {
  throw new Error(`No supported static files found under ${root}`)
}

let sourceBytes = 0
let brotliBytes = 0
let gzipBytes = 0

for (const path of files) {
  const source = await readFile(path)
  const brotli = brotliCompressSync(source, {
    params: { [constants.BROTLI_PARAM_QUALITY]: 9 },
  })
  const gzip = gzipSync(source, { level: 9 })

  await writeFile(`${path}.br`, brotli)
  await writeFile(`${path}.gz`, gzip)

  sourceBytes += source.byteLength
  brotliBytes += brotli.byteLength
  gzipBytes += gzip.byteLength
}

process.stdout.write(`Precompressed ${files.length} static files: ${sourceBytes} bytes raw, ${brotliBytes} bytes Brotli, ${gzipBytes} bytes gzip.\n`)
