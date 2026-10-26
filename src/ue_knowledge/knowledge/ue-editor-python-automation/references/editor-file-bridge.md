# Editor file bridge: external process drives a live editor

A lightweight pattern for letting an external harness (PowerShell, a test
runner, an agent) execute code inside a running editor without a
remote-execution port or an engine plugin. Observed working on UE 5.7.4 in a
single-user prototype.

## Shape

- The external process writes a request JSON into a bridge directory:
  unique request id, timestamp, the code to execute, and an expected output
  path.
- An in-editor script polls that directory from a Slate post-tick callback,
  executes the code, and writes `response.json` with the same request id.
- The external process polls for the matching response id with a timeout and
  treats a timeout as a hard failure (never as "probably worked").

```json request
{
  "request_id": "run-20261026-001",
  "code": "...python source...",
  "created_at": "2026-10-26T09:00:00"
}
```

## Non-negotiable details

- **Unique ids, id-echoed responses.** Without the id echo, two overlapping
  requests read each other's results and the evidence is silently wrong.
- **One consumer.** If more than one editor can be open, put an identity
  file (process id, project path, start time) in the bridge directory and
  have the external side pick the intended instance. Two editors polling the
  same inbox execute the same code twice, in different worlds.
- **Execute in a controlled namespace.** `gc.collect()` before execution,
  then `exec(code, namespace)` and read the exported `result` name. Do not
  rely on globals surviving between requests.
- **Atomic writes on both sides.** `.tmp` + replace; a partially written
  request or response is indistinguishable from an empty one.
- **Log every transaction.** The editor log is the only record that the
  bridge ran the request; echo the request id into it.

## Trust boundary

This pattern is appropriate for a single-user prototype on a trusted machine.
It is not an authorization mechanism: anything that can write into the bridge
directory can execute arbitrary Python with the editor's privileges. For
shared or production machines, use an authenticated remote-execution channel
instead, and keep the bridge for local iteration only.

## When the editor restarts

The bridge script itself lives in the project (or beside it) and must be
re-armed after every editor start; a script armed for `-ExecutePythonScript`
at launch is the reliable form. The external harness should wait for a
"bridge ready" response before sending the first request, and abort with a
clear error when the editor never comes up — do not retry into the void.
