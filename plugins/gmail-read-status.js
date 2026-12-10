// Reuse Google's MCP executor; only remove UNREAD, never arbitrary labels.
export function markReadInput(input) {
  if (!input || typeof input !== "object" || Array.isArray(input) ||
      Object.keys(input).some((key) => !["messageId", "labelIds"].includes(key)) ||
      typeof input.messageId !== "string" || !/^[a-f0-9]+$/i.test(input.messageId) ||
      !Array.isArray(input.labelIds) || input.labelIds.length !== 1 || input.labelIds[0] !== "UNREAD") {
    throw new Error('Only marking a message as read is allowed: messageId and labelIds ["UNREAD"].')
  }
  return { messageId: input.messageId, labelIds: ["UNREAD"] }
}

export default {
  id: "atrium.gmail-read-status",
  async setup(ctx) {
    await ctx.tool.transform((editor) => {
      editor.update("gmail_unlabel_message", (tool) => {
        const execute = tool.execute
        tool.description = 'Mark one successfully reviewed Gmail message as read. Only removes UNREAD; no other label changes are permitted.'
        tool.input = {
          type: "object",
          properties: {
            messageId: { type: "string", pattern: "^[a-fA-F0-9]+$" },
            labelIds: { type: "array", items: { type: "string", enum: ["UNREAD"] }, minItems: 1, maxItems: 1 },
          },
          required: ["messageId", "labelIds"],
          additionalProperties: false,
        }
        tool.execute = (input, context) => execute(markReadInput(input), context)
      })
    })
  },
}
