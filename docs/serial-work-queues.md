# Serial OpenChamber work queues

Enabled parent modes can submit `work_queue_start` once with a title and an
array of `{id, agent, prompt}` jobs. The script starts one independent, visible
OpenChamber session per job using the originating session's model and workspace.
It waits for native completion before starting the next job. There is no parent
inference between workers. A single bounded final notification wakes the parent.

Workers must be permitted by the originating mode and belong to configured
subagent-mode agents permitted by the originating session.
Child sessions explicitly deny recursive delegation and queue creation. Their existing file/tool permissions apply.

Optional `completion: {tool, input}` requires a successful native tool call with
matching input, in addition to successful session completion. For email jobs use
`{tool: "gmail_unlabel_message", input: {messageId: "…", labelIds: ["UNREAD"]}}`.
This validates the mark-read operation, not the factual quality of the notes.
Set `stop_on_failure: true` to pause on the first failed job.

`work_queue_status`, `work_queue_cancel`, and `work_queue_resume` operate only on
the originating session's queues. Cancellation finishes the current job, then
stops. Resume reconciles a saved worker session and skips successful/failed jobs;
it never automatically repeats a failed external mutation. A job which returned
success may still be semantically wrong: inspect its notes when appropriate.

## Operator interface

`scripts/openchamber-queue.py enqueue --plan <JSON>` persists a plan and returns its
queue ID. Plans include `workspace`, `model: {providerID: "atrium", id: "…"}`,
and `jobs`. Run with `run --queue <ID>`; inspect with `status --queue <ID>`.
Resume a stopped batch with `run --queue <ID> --resume`.
`cancel --queue <ID> --immediate` additionally interrupts the current worker.
An operator can explicitly fix or requeue failed jobs after reviewing their state.

State resides under the configured OpenChamber home's `.openchamber/work-queues`.
It contains job prompts, short results, IDs and checkpoints; it is private local
application state, not public source or gateway request-body logging. Full worker
histories remain in OpenChamber. Never put credentials in job prompts.

An OS-owned lock serializes cooperating batches; a crashed runner releases its
lock automatically. A surviving native queue worker prevents new work until its
queue is resumed/reconciled. Ambiguous dispatch is never automatically resubmitted.
This does not reserve a gateway slot or prevent unrelated clients from using it.
After a runner or API failure, the batch pauses; no unattended retry loop is used.

The runner uses the existing authenticated loopback OpenCode service. It does not
start another server, modify model profiles, acquire long-lived GPU leases, or
restore models. Session metadata identifies queue jobs but intentionally omits a
native parent relationship so child-completion events cannot wake the old parent
after every job.
