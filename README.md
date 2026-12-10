# Atrium harness integrations

Optional OpenChamber/OpenCode V2 integrations, separate from the [Atrium gateway](https://github.com/ChrisCanyon/Atrium).

- Persistent serial work queues: a script runs one independent native worker per job, without waking the parent model between jobs.
- Optional Gmail mark-read guard: reuses Google's MCP executor and permits removing only UNREAD; OAuth and per-mode permissions remain separate.

No personal agents, email data, venue rules, OAuth credentials, model weights, or machine configuration ship here. The gateway does not require this repository.

## Install (Windows, OpenCode V2)

Use Python with `psutil` installed and Node.js for tests. The existing Atrium Python environment may be reused; no new OpenCode server is created.

```powershell
./scripts/install.ps1 -Python <python-executable> -HomePath <existing-OpenChamber-home>
# Optional, only when you want the Gmail guard:
./scripts/install.ps1 -Python <python-executable> -HomePath <existing-OpenChamber-home> -GmailReadStatus
```

The installer writes small native plugin shims and non-secret configuration under the application's `custom/` directory. `-QueueModes` defaults to `tools-coding`; explicitly select any other parent modes. It refuses to replace unrelated existing plugins unless `-ReplaceLegacy` is specified after review. Keep this clone in place: the shims import its canonical source files. There is no copy of the queue implementation inside the gateway.

Project agents and skills belong in the consuming project's `.opencode/agents` and `.opencode/skills`. A parent must already be allowed to delegate to the requested worker. Model-submitted jobs require a configured subagent-mode agent. Workers cannot recursively delegate or enqueue more work. The CLI is a trusted operator interface, accepts configured agent IDs, and does not grant model tools.

See [serial queues](docs/serial-work-queues.md) and [optional Gmail](docs/gmail.md).

## Verify

```powershell
python -m unittest discover -s tests -p "test_*.py"
node --test tests/*.mjs
```

All tests use synthetic data or temporary configuration. A successful session/tool call does not prove output correctness. Review important results.

## License

Harness code is provided under the [MIT license](LICENSE). OpenChamber, OpenCode, Gmail and any model you connect retain their own terms.
