# Earlier S3 pilot

These commands document the earlier bounded S3 investigation. The current experiment uses GMX account activity and Binance USD-M perpetual market inputs; see the repository README. Existing S3 evidence and approval ledgers remain historical records.

## Development

The pilot uses Python 3.9 or later and a local virtual environment. Boto3 handles S3 and its CRT extra supports browser-based AWS login credentials. LZ4 decoding is streamed with bounded chunks and cumulative processing charges; adapters follow the inspected node JSONL and asset-context CSV schemas.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python scripts/s3_pilot.py offline-audit
```

Generated evidence is in `.local/s3-pilot/report.md`, `.local/s3-pilot/manifest.json` and `.local/s3-pilot/audit.json`. Local plans preserve both approvals; source notes, pricing evidence and decoded caches support the findings. The report distinguishes synthetic tests from observed archive results. Rerunning `offline-audit` uses no AWS access: it verifies raw SHA-256 hashes, reuses matching observed caches or rebuilds them within the remaining processing budget, then refreshes derived evidence while preserving cumulative ledgers.

Before a live operation, record the user's explicit approval reference, selected provider and profile in the corresponding local plan. Plans are bound to their output directory and cumulative ledger. Do not mark a plan approved merely to run a command. The metadata plan is approved and its cumulative ledger records 46 of the permitted 100 HTTP attempts. The inventory command is:

```sh
.venv/bin/python scripts/s3_pilot.py inventory --plan .local/s3-pilot/metadata-plan.json
```

The script uses explicit pages of at most 100 keys and at most three pages per prefix per invocation. Narrow a previously approved prefix with `--prefix s3://BUCKET/PREFIX/`; resume a partial listing with that single prefix and `--continuation-token TOKEN` from the manifest. The saved ceiling includes all wire attempts, pagination, retries and redirects across reruns. No CLI paginator, recursive bucket listing or object download is used by inventory. A named `--profile` must match the approved plan. Bucket HEAD requests returned 403 with usable region headers; approved Requester Pays prefix listings then succeeded. Other authentication, access and resource failures stop the invocation with a sanitized record. Preserve the ledger when retrying.

An executable download plan must have `kind: download`, `approved: true`, an `approval_reference`, `credential_provider` (`normal_sdk` or `profile`), the approved `profile`, `output_directory`, `operations: [GetObject]`, `max_requests` (at most 20), `max_attempts_per_call` (at most two), `max_objects` (at most ten), `max_transfer_bytes` (at most 268435456), `max_processing_bytes` (at most 2147483648), `selected_interval_utc` and an exact `objects` list copied from inventory. Every object requires its bucket, key, region, stored_bytes, etag and observed STANDARD storage_class; retain version_id if exposed. The completed sample plan permits at most three objects and six GET attempts, with a 256 MiB transfer ceiling and 2 GiB processing ceiling. Its three exact keys and costs were separately approved. The command below reuses verified local copies:

```sh
.venv/bin/python scripts/s3_pilot.py sample-download --plan .local/s3-pilot/download-plan.json
```

Downloaded raw objects remain unchanged under `.local/s3-pilot/raw/`. Full stored size is reserved on every GET attempt, including failed attempts; received bytes are tracked separately. The cumulative processing limit covers raw copying, hash verification, decoded bytes and charged cache reads. Source hashes and native line references link derived findings to retained objects. Increasing limits requires renewed approval and a new plan bound to a new output directory; never reset an existing ledger to reuse its approval. Request estimates exclude unknown metadata egress and tax; actual billed transfer can differ from received bytes.

Keep raw data, credentials and generated outputs outside version control.
