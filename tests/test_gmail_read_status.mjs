import test from "node:test"
import assert from "node:assert/strict"
import plugin, { markReadInput } from "../plugins/gmail-read-status.js"

test("only removal of UNREAD reaches the original MCP executor", async () => {
  let calls = 0
  const context = { signal: new AbortController().signal }
  const tool = { execute: async (input, ctx) => {
    calls++
    assert.deepEqual(input, { messageId: "1a234abcd", labelIds: ["UNREAD"] })
    assert.equal(ctx, context)
    return { content: "ok" }
  } }
  await plugin.setup({ tool: { transform: async (fn) => fn({ update: (id, fn) => {
    assert.equal(id, "gmail_unlabel_message")
    fn(tool)
  } }) } })
  assert.deepEqual(await tool.execute({ messageId: "1a234abcd", labelIds: ["UNREAD"] }, context), { content: "ok" })
  for (const bad of [null, {}, { messageId: "bad/path", labelIds: ["UNREAD"] },
    { messageId: "1a234abcd", labelIds: [] },
    { messageId: "1a234abcd", labelIds: ["INBOX"] },
    { messageId: "1a234abcd", labelIds: ["UNREAD", "STARRED"] },
    { messageId: "1a234abcd", labelIds: ["UNREAD"], other: true }]) {
    assert.throws(() => tool.execute(bad, context), /Only marking/)
  }
  assert.equal(calls, 1)
})

test("validation copies input so later mutation cannot change labels", () => {
  const input = { messageId: "abc123", labelIds: ["UNREAD"] }
  const output = markReadInput(input)
  input.labelIds[0] = "INBOX"
  assert.deepEqual(output.labelIds, ["UNREAD"])
})
