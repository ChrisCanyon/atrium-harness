import { readFileSync } from "node:fs"
import { homedir } from "node:os"
import { resolve, dirname } from "node:path"
import { fileURLToPath } from "node:url"

export const root = resolve(dirname(fileURLToPath(import.meta.url)), "..")
export const home = resolve(process.env.ATRIUM_OPENCHAMBER_HOME || resolve(homedir(), "AppData/Local/Atrium/OpenChamber"))
export let settings = {}
try { settings = JSON.parse(readFileSync(resolve(home, "custom/harness.json"), "utf8")) }
catch (error) { if (error.code !== "ENOENT") throw error }
export const python = settings.python || "python"
