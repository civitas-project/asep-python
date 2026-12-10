# Provider validation and interceptor evaluation

Status: **READY_FOR_AUTHORIZED_PROVIDER_SMOKE**. No external model request was
made. AC-14 remains **EXPERIMENTAL**.

## Capability verdict

Selected model: `opencode/subq-savant-1.4-free`.

| Question | Evidence | State |
|---|---|---|
| Model listed by installed harness | `opencode models` (OpenCode 2.5.1) lists `opencode/subq-savant-1.4-free` and `opencode-go/subq-savant-1.4-free` | VERIFIED |
| Provider protocol | The catalog entry for `opencode` uses `@ai-sdk/openai-compatible` with API base `https://opencode.ai/inference/openai/v1`. A local path probe showed this model's native runtime posts to `/v1/responses` (Responses API) | VERIFIED |
| Chat Completions compatibility | With an explicit model-level `package` override to `@opencode/ai/providers/openai-compatible`, the installed harness posts to `/v1/chat/completions`. The full path through the ASEP interceptor to a synthetic upstream completed, including tool reduction and MCP recovery | VERIFIED OFFLINE |
| Custom base URL | Project-scoped `providers.opencode.settings.baseURL` is applied by OpenCode 2.5.1 and reaches the loopback interceptor | VERIFIED OFFLINE |
| Authentication | Catalog env is `OPENCODE_API_KEY`; the provider also uses OpenCode Console sign-in (`OpencodeConsole.SignedOut` observed when signed out). No OpenCode credential is stored on this host (`opencode auth list` shows only Nvidia) | UNVERIFIED FOR LIVE |
| Free-model availability | The model is named "free" and listed; actual entitlement/rate limits are a provider-side fact | UNVERIFIED |
| Usage reporting | Synthetic OpenAI-compatible usage was observed and preserved by the interceptor with explicit provenance. Real provider usage is unverified | UNVERIFIED FOR LIVE |

The model's native protocol is Responses, so the supported Chat Completions
configuration must declare the model-level package override. That is an
explicit OpenCode configuration interface, not an endpoint guess or an auth
bypass.

## Exact supported configuration (no credentials)

Project-scoped `opencode.json` in the evaluated workspace:

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "providers": {
    "opencode": {
      "settings": { "baseURL": "http://127.0.0.1:8765/v1" },
      "models": {
        "subq-savant-1.4-free": {
          "package": "@opencode/ai/providers/openai-compatible"
        }
      }
    }
  },
  "mcp": {
    "servers": {
      "asep": {
        "type": "local",
        "command": ["asep", "mcp", "--workspace", "."],
        "cwd": ".",
        "codemode": false
      }
    }
  }
}
```

Interceptor (observation-only for the provider smoke):

```sh
asep intercept --workspace . \
  --upstream https://opencode.ai/inference/openai/v1/chat/completions \
  --port 8765 --record .asep/intercept.jsonl
```

Model selection: `-m opencode/subq-savant-1.4-free`. The upstream URL is the
catalog API base plus the OpenAI-compatible Chat Completions path; the exact
path and access are confirmed only by the authorized smoke. Credentials come
from `OPENCODE_API_KEY` or OpenCode Console sign-in and are never written into
project configuration.

## Minimal provider validation procedure (requires new authorization)

Prerequisite: explicit operator authorization, an OpenCode credential, and
acceptance that the network is shared. Run once; do not retry after a failure.

1. Start the observation-only interceptor with the command above against the
   real upstream.
2. Put the project-scoped configuration above in a throwaway workspace.
3. Run `opencode run --standalone --auto -m opencode/subq-savant-1.4-free
   "Reply with exactly: asep-smoke-ok"` with a short timeout.
4. Verify: the expected completion; one interceptor record with status 200 and
   `stream_outcome=complete`; a request id; provider usage present or
   explicitly unavailable; no credential, prompt or tool text in the record.
5. Stop. Do not enable optimization in the smoke and do not treat success as
   AC-14 qualification.

If the provider rejects the request, report `BLOCKED_BY_PROVIDER` with the exact
status and message. If usage is missing, the pilot is `BLOCKED_BY_MEASUREMENT`
for complete accounting even if the request succeeded.

## Interceptor-specific matched evaluation

`benchmarks/interceptor-pilot.toml`:

- baseline arm: observation-only interceptor (`interceptor-observe`);
- treatment arm: the same interceptor with optimization and MCP recovery
  (`interceptor-optimize`);
- identical provider, model, harness version, recovery-tool exposure,
  workload, isolation policy and accounting boundary;
- no independent tool plugin;
- 3 tasks x 3 trials = 9 matched pairs / 18 runs;
- configured upstream: `https://opencode.ai/inference/openai/v1/chat/completions`.

Run offline validation with:

```sh
uv run python benchmarks/eval_paired.py --dry-run --pilot benchmarks/interceptor-pilot.toml
uv run python benchmarks/eval_paired.py --readiness-report --pilot benchmarks/interceptor-pilot.toml
```

The readiness report for the interceptor configuration is
`READY_FOR_AUTHORIZED_PILOT` on this host: harness version matches v2.5.1, the
model is listed (request untested), the offline dry run passes, and all runtime
probes pass, including offline interceptor arm separation through the sandbox.
The only remaining readiness blocker is live authorization.

## Measurement provenance

Each run record keeps two separate boundaries:

- harness stream usage (`total_tokens`, coverage, missing events) from
  `step_finish`, normalized with version-specific evidence;
- request-boundary interceptor records (`interceptor_*`): request count,
  optimized/bypassed messages, provider-reported totals per request, missing
  usage, failed/interrupted requests, optimization milliseconds, request ids,
  stream outcomes and the record digest.

The report aggregates these as `interceptor_experiment.measurement` with
`scope=interceptor_observed_request`,
`verified_task_level_consumption=false`, and
`hidden_provider_retries_visible=false`. Interceptor optimization time includes
filtering, retention and the post-transform recovery revalidation; recovery is
not separately timed. Provider totals are never substituted for the harness
metric, and a missing or contradictory total stays missing.

## Measurement limitations

- OpenCode 2.5.1 token semantics were probed offline with a synthetic provider
  (provider prompt=100/cached=40, completion=20/reasoning=5, total=120;
  `step_finish` emitted input=60, output=15, cache.read=40, cache.write=0,
  reasoning=5). This establishes the exclusive-component interpretation for
  this version locally, not live provider behavior.
- Context occupancy versus billed consumption remains UNKNOWN
  (`contextTokens` is not exposed by `step_finish`).
- The interceptor sees only requests routed through it; hidden provider-side
  requests, retries and caching are not visible.
- A successful provider request is not AC-14 qualification; a pilot is not a
  qualification either.
