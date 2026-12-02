# Job command reference

## Job discovery and detail

| Command | Current inputs |
|---|---|
| `bohr job list` | `--job-group-id/-j`, `--number/-n` default `10`, phase filters, `--quiet` |
| `bohr job describe` | repeatable `--id/-i` Bohr IDs or `--job-group-id/-j` |

Phase filters: `--fail`, `--pending`, `--running`, `--finish`, `--scheduling`,
`--stopping`, and `--stopped`. Keep the original numeric status fields for
diagnostics, but automate from the normalized `phase`/`terminal` contract.

## Submission

```text
bohr job submit [--config-file <json>] [flags]
```

Current flags: `--input-directory`, `--job-group-id`, `--project-id`,
`--job-name`, `--image-address`, `--machine-type`, `--command`, `--result-path`,
`--log-file`, `--max-reschedule-times`, `--max-run-time`, and `--nnode`
(default `1`). `--result-path` must start with `/personal` or `/share`.

Submission creates a billable resource from balance:

```bash
bohr billing pricing --resource job -o json
bohr machine list --scene job --choose-type all -o json
```

Use exact platform spec strings from `bohr machine list --scene job --choose-type all`.
High-spec 96-core types use a `_H` suffix and only exist under specific
projects. After attempting a different spec, read it back with `bohr job describe`;
do not infer success from submission acceptance alone.

Add `--yes` only after the exact configuration and spending are authorized.
Input upload and scheduling can fail independently; preserve request IDs and do
not report a Job as running from submission acceptance alone.

## Lifecycle and local retrieval

| Command | Identifier/effect |
|---|---|
| `bohr job terminate <bohr_id>...` | Running-job stop; default terminal confirmation |
| `bohr job kill <bohr_id>...` | Queued/running cancellation; destructive |
| `bohr job delete <bohr_id>...` | Destructive record/result deletion |
| `bohr job download <bohr_id>... --out <dir>` | Write result files locally |
| `bohr job log <bohr_id>... --out <dir>` | Write the current log files locally once; does not wait for the job |

When `data.lbgFallback.submitted` is true, `lbgCoreJobId` identifies the LBG-side
Job that owns logs and result files. `job log` and `job download` follow only that
single hop and report it on stderr; missing fields mean the old single-query behavior.

All accept positional Bohr IDs; lifecycle and download commands also accept
repeatable `--id/-i`. Stop commands support `--confirm-timeout` default `1m`.
Global `--no-wait` skips terminal confirmation. For queued jobs, kill may return
after acceptance unless global `--wait` is explicitly supplied.

## Job groups

| Command | Inputs/effect |
|---|---|
| `bohr job-group create` | `--name/-n`, `--project-id` |
| `bohr job-group list` | `--number`, `--project-id`, `--job-group`, date range, sort, quiet |
| `bohr job-group terminate <id>...` | Destructive group finish |
| `bohr job-group delete <id>...` | Destructive group deletion |
| `bohr job-group download` | `--job-group-id/-j`, `--number`, `--out` |

Group list date filters require both `--start` and `--end` in `yyyy-mm-dd`.
Use `jobGroupId` for immediate terminate/delete after submit. Use
`bohrJobGroupId` as `job submit --job-group-id`; group lifecycle can resolve it
after indexing. Preserve both fields instead of renaming either to “group ID.”

Use the canonical `job submit` and `job kill` rather than the `+submit` and
`+cancel` shortcuts. `job log` downloads the current logs once and returns. To
wait for a job to end, poll `bohr job describe <bohr_id> -o json` until
`terminal` is true.

```bash
bohr guide read bohr-job
bohr guide read bohr-job/references/commands.md
```
