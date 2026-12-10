import test from "node:test"
import assert from "node:assert/strict"
import { workerAllowed } from "../plugins/work-queue.js"

test("queue cannot give a mode workers it cannot already delegate to", () => {
  const rules = [
    { action: "*", resource: "*", effect: "deny" },
    { action: "subagent", resource: "tools-worker", effect: "allow" },
  ]
  assert.equal(workerAllowed(rules, "tools-worker"), true)
  assert.equal(workerAllowed(rules, "mail-reviewer"), false)
  assert.equal(workerAllowed(rules, "build"), false)
  assert.equal(workerAllowed([...rules, { action: "subagent", resource: "tools-worker", effect: "deny" }], "tools-worker"), false)
  assert.equal(workerAllowed([{ action: "subagent", resource: "tools-*", effect: "ask" }], "tools-worker"), false)
})
