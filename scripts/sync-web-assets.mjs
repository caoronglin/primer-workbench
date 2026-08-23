#!/usr/bin/env node

import { cpSync, existsSync, mkdirSync, readdirSync, rmSync } from "node:fs"
import { dirname, resolve } from "node:path"
import { fileURLToPath } from "node:url"

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..")
const source = resolve(root, "frontend/dist")
const target = resolve(root, "primer3/web_assets")
const indexPath = resolve(source, "index.html")
const assetsPath = resolve(source, "assets")

if (!existsSync(indexPath) || !existsSync(assetsPath)) {
  throw new Error(
    "frontend/dist is incomplete; run npm --prefix frontend run build before syncing web assets",
  )
}

const assetFiles = readdirSync(assetsPath)
if (assetFiles.length === 0) {
  throw new Error("frontend/dist/assets is empty")
}

rmSync(target, { recursive: true, force: true })
mkdirSync(target, { recursive: true })
cpSync(source, target, { recursive: true })

console.log(`Synced frontend/dist -> primer3/web_assets (${assetFiles.length} assets)`)
