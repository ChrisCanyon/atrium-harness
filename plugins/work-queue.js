// Submit bounded native workers once; Python owns sequencing without LLM turns.
import { execFile, spawn } from "node:child_process"
import { mkdir, readFile, writeFile, rm } from "node:fs/promises"
import { resolve } from "node:path"
import { promisify } from "node:util"
import { randomUUID } from "node:crypto"

const run = promisify(execFile)
import { home, root, settings, python } from "./runtime.js"
const queueRoot = resolve(home, ".openchamber/work-queues")

export function workerAllowed(rules, worker) {
  let allowed = false
  for (const rule of rules || []) {
    if (!["*", "subagent"].includes(rule.action)) continue
    const pattern = "^" + rule.resource.replace(/[.+?^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*") + "$"
    if (new RegExp(pattern).test(worker)) allowed = rule.effect === "allow"
  }
  return allowed
}

async function cli(args) {
  if (!root) throw new Error("Harness installation is unavailable")
  const result = await run(python, [resolve(root, "scripts/openchamber-queue.py"), ...args, "--home", home], { windowsHide: true, timeout: 15000, maxBuffer: 4 * 1024 * 1024 })
  return JSON.parse(result.stdout)
}

function launch(queue, resume = false) {
  const child = spawn(python, [resolve(root, "scripts/openchamber-queue.py"), "run", "--queue", queue, "--home", home, ...(resume ? ["--resume"] : [])], { detached: true, windowsHide: true, stdio: "ignore", cwd: root })
  child.unref()
}

export default {
  id: "atrium.work-queue",
  async setup(ctx) {
    await ctx.agent.transform((editor) => {
      for (const name of settings.queueModes || ["tools-coding"]) {
        if (!editor.get(name)) continue
        editor.update(name, (agent) => {
          agent.permissions = [...agent.permissions, ...["start", "status", "cancel", "resume"].map((action) => ({ action: "work_queue_" + action, resource: "*", effect: "allow" }))]
        })
      }
    })
    await ctx.tool.transform((editor) => {
      editor.namespace({ name: "work_queue", description: "Run non-overlapping jobs one at a time, without a parent-model turn between jobs" })
      editor.add({
        name: "start", options: { namespace: "work_queue", codemode: false },
        description: "Submit all independent worker jobs ONCE. Script runs one visible worker at a time on your current model, persists progress, and wakes you only once at the end. Do not dispatch subagents or poll while this runs. Jobs share this workspace, so results should be independent and safe to process sequentially.",
        input: { type: "object", properties: {
          title: { type: "string", maxLength: 100 },
          stop_on_failure: { type: "boolean", description: "Pause the batch on the first failed job; useful for mail access problems." },
          jobs: { type: "array", minItems: 1, maxItems: 500, items: { type: "object", properties: {
            id: { type: "string", pattern: "^[A-Za-z0-9_-]{1,100}$" },
            agent: { type: "string", pattern: "^[A-Za-z][A-Za-z0-9_-]{0,99}$", description: "A configured subagent-mode worker this session may delegate to." },
            prompt: { type: "string", minLength: 1, maxLength: 50000 },
            completion: { type: "object", properties: { tool: { type: "string" }, input: { type: "object", additionalProperties: true } }, required: ["tool", "input"], additionalProperties: false },
          }, required: ["id", "agent", "prompt"], additionalProperties: false } },
        }, required: ["title", "jobs"], additionalProperties: false },
        execute: async (input, context) => {
          const session = await ctx.session.get({ sessionID: context.sessionID })
          const agent = await ctx.agent.get({ agentID: session.agent, location: session.location })
          const permissions = [...agent.permissions, ...(session.permissions || [])]
          for (const job of input.jobs) if (!workerAllowed(permissions, job.agent)) throw new Error("This session cannot delegate to " + job.agent)
          for (const job of input.jobs) {
            const worker = await ctx.agent.get({ agentID: job.agent, location: session.location })
            if (worker.mode !== "subagent") throw new Error("Queue jobs require a subagent-mode worker")
          }
          await mkdir(queueRoot, { recursive: true })
          const temporary = resolve(queueRoot, "plan-" + randomUUID() + ".json")
          const plan = { ...input, workspace: session.location.directory, model: session.model, parent_session: context.sessionID, notify_parent: true }
          await writeFile(temporary, JSON.stringify(plan))
          let result
          try { result = await cli(["enqueue", "--plan", temporary]) } finally { await rm(temporary, { force: true }) }
          launch(result.queue)
          return { content: JSON.stringify({ ...result, status: "queued", instruction: "The script owns this batch. End your turn; do not launch workers or poll. One final result will arrive when the batch finishes." }) }
        },
      })
      for (const action of ["status", "cancel", "resume"]) editor.add({
        name: action, options: { namespace: "work_queue", codemode: false },
        description: action === "cancel" ? "Cancel this session's batch after its current worker finishes." : action === "resume" ? "Resume a paused/cancelled batch; completed or failed jobs are not automatically rerun." : "Inspect saved queue progress without running inference. Use when the user asks, not for automatic polling.",
        input: { type: "object", properties: { queue: { type: "string", pattern: "^[A-Za-z0-9_-]+$" } }, required: ["queue"], additionalProperties: false },
        execute: async ({ queue }, context) => {
          if (!/^[A-Za-z0-9_-]+$/.test(queue)) throw new Error("Invalid queue ID")
          const state = JSON.parse(await readFile(resolve(queueRoot, queue, "state.json"), "utf8"))
          if (state.parent_session !== context.sessionID) throw new Error("This queue belongs to another session")
          if (action === "resume") { launch(queue, true); return { content: "Resume requested; end your turn and wait for the final result." } }
          return { content: JSON.stringify(await cli([action, "--queue", queue])) }
        },
      })
    })
  },
}
