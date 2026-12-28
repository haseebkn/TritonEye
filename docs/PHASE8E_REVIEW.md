# Phase 8E offline review

**Not used. Phase 8E was [closed](PHASE8E_CLOSURE.md) on 28 December 2026 before any
review. This procedure is kept as a record.**

Use the sealed, anonymous pack produced by the Phase 8E intake. This procedure
requires two independent readers and an operator who can verify the isolation
of both sessions. The software does not start a reviewer, contact a provider,
create an OS sandbox, or grant scientific approval.

## Before staging

1. Verify the protocol and private pack receipt. Obtain the SHA-256 of
   `manifest.json` from the **pinned receipt**, independently of the copy.
2. Prepare two fresh, network-disabled OS sandboxes or separate restricted OS
   accounts. Install Python and NumPy in each isolated interpreter. The human
   interface also needs Tk. Python's `-I` flag alone is insufficient isolation.
3. Restrict each reader to its own anonymous bundle, an isolated temporary
   directory and required runtime files. Keep the repository, operator records,
   other reader, personal profile, cloud storage and network mounts inaccessible.
   Never expose an account name, email, project path, prior conversation,
   prompts from a previous session, predictions, or the private manifest map.
4. Allocate a stable, opaque identifier to each distinct reviewer and each
   isolated environment. Use 32 lowercase hexadecimal characters per identifier.
   Keep the mapping and the external OS isolation record private. Reuse the
   same identifier for the same reader or environment. A second token cannot
   establish independence. Preserve external evidence of the effective initial
   context, access policy and single launch for each station.

## Stage both copies before viewing any return

Run from the operator checkout. Set the PowerShell variables to the private
study directory, independently pinned manifest digest, private pseudonyms and
two unused neutral export paths outside the study. Transfer each export alone
to its designated offline environment.

```powershell
$common = @('--root', $root, '--pack', (Join-Path $root 'pack'), '--manifest', $manifest)
python -B -m agents.phase8e_review stage @common --slot 1 --reviewer $reader1 --environment $env1 --isolation sandbox --destination $out1
python -B -m agents.phase8e_review stage @common --slot 2 --reviewer $reader2 --environment $env2 --isolation sandbox --destination $out2
```

Use `--isolation account` for separately restricted accounts. Each reservation
is create-only. Each export includes just `input/`, `reader.py` and a start file
with the digest and a random challenge. The challenge binds the session to
its assigned copy. No reviewer identifiers accompany the images.

## One offline session per reader

In each isolated export directory a human reviewer can run
`python -I -B reader.py`. Inspect each full PNG on both passes. Use the pointer
to read native dB values. Record one JSON object per view with `coverage`,
`limitations` and `objects` using the displayed instructions. The second pass
starts from that reader's first response for the same window. Record incomplete
coverage honestly even though it blocks scoring.

In both modes use unique JSON keys. The reader preserves the original text of
each submitted response. Keep each response within 24 KiB, including its
newline, both as UTF-8 input and after ordinary Python JSON serialization with
ASCII escapes. The quoted reply inside the transcript is limited to 32 KiB.
Each complete log event has a 36 KiB ceiling, so even two passes over 99
images and both session markers fit within the 8 MiB file limit. Keep text
concise. If these limits prevent complete reporting, stop and record the
problem instead of omitting objects.

For a separately supervised offline vision model, run
`python -I -B reader.py --pipe` under an approved local adapter. This is a
standard-input/output interface. No model, adapter or online API is bundled.
The adapter must present the decoded visual and numerical material and capture
the model's entire effective context. Reject an adapter that silently adds
instructions, memory, account information or inaccessible system context.

- Read one UTF-8 JSON request line at a time from stdout. Fields are
  `context`, `view`, `previous`, `png_base64` and `npy_base64`. The supplied
  context is the complete allowed instruction text. Show the original PNG,
  statistics, native array and any previous answer for this view only. Load
  arrays with pickling disabled. Do not pass paths or credentials.
- Write exactly one UTF-8 JSON line of at most 24 KiB to stdin and flush.
  Use the same three response fields as the human interface. No markdown,
  prompts, tool logs, retries, extra steps or unrecorded calls are permitted.
  Store adapter audit records outside the anonymous bundle for the operator.
- The reader rereads each PNG and both native bands for each pass. Both
  passes compute valid counts and nearest-rank grid values at fractions
  0, 0.5, 0.99 and 1 of the zero-based sorted index range, rounding index
  ties up, separately per band. Missing samples at -60 dB are excluded.
  Reported values use hundredths of a dB. All second-pass responses form the
  provisional review. Neither an empty response nor reader agreement creates
  verified negatives or training labels.

The reader creates `return/` exactly once. Preserve failed or stopped attempts.
Do not rerun a copy after a failed attempt. Transfer only its `return/` to
the operator. Keep both transcripts and any exposure details private.

## Submit, inspect and decide

```powershell
python -B -m agents.phase8e_review submit --root $root --slot 1 --source $return1
python -B -m agents.phase8e_review submit --root $root --slot 2 --source $return2
python -B -m agents.phase8e_review audit @common
```

Each `--source` is a returned directory containing only `session.jsonl` and
`review.json`. A first submission consumes its slot even if invalid. Audit
checks the fixed initial instructions, anonymous challenge, portable program
digest, input hashes, two ordered passes, complete numerical coverage, output
schema, exposure patterns, and agreement with each final response. It replays
the statistics from the sealed inputs and prints one combined digest.

The operator must separately inspect the complete initial context, transcripts,
OS restrictions, adapter evidence if used, and independent identities. Matching
hashes cannot prove isolation, human attention or what a model actually saw.
If context is missing, an exposure occurred or any procedure was uneven, stop.
Keep the first returns. Do not replace them or authorize scoring.

Only after explicit acceptance of the exact audit, put the printed digest in
`$audit` and the operator's documented decision in `$decision`.

```powershell
python -B -m agents.phase8e_review accept @common --audit $audit --decision $decision --confirm-isolation
```

Acceptance is a separate create-only record. Scoring rechecks both frozen
submissions, assignments and audit against that decision. Keep all files under
`operator/` private. Neither the reader nor an automated test can grant a
production promotion or turn the provisional reviews into ground truth.
