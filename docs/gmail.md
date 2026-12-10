# Optional Gmail integration

Use Google's official MCP service: https://gmailmcp.googleapis.com/mcp/v1 .
Install the optional guard with `scripts/install.ps1 -GmailReadStatus` before allowing its tool.

`scripts/configure-gmail.ps1 -OAuthClientPath <private-client-JSON> -LabPath <application-home>` configures native OAuth using read/compose scopes. `-AllowMarkRead` opts into Gmail modify scope, which requires fresh Google consent. The helper keeps global Gmail tools and generic resource fallbacks denied; explicitly allow the required actions in your own project's agent mode. Sending is not disabled by compose scope itself; deny send/reply/forward/delete/archive actions in mode permissions.

For mark-read, allow only `gmail_unlabel_message` alongside your chosen read tools. The guard narrows its schema AND executor to exactly `messageId` plus `labelIds: ["UNREAD"]`. Other labels and extra inputs fail before Google's executor. Do not substitute a generic label-modification tool. The guard adds no permissions on its own.

Register the helper's loopback callback URL with your Google OAuth web client. Keep client JSON and tokens in application-local private state, never source control. The account owner completes Google consent in OpenChamber; do not weaken scopes or bypass authorization errors. No mailbox is accessed by installation or tests.

Task-specific mail instructions, project notes, and rejection/decision rules belong to the consuming project, not this package or the gateway.
