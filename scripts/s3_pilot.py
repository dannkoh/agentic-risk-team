#!/usr/bin/env python3
"""Bounded read-only S3 pilot for inspected block JSONL and asset-context CSV.

Metadata and downloads require separate approved plans. Offline audit never uses
AWS. Exact arithmetic checks retain source references and missing-state limits.
"""

import argparse
import calendar
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import sys
import time
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / ".local/s3-pilot"
MIB = 1024 ** 2
GIB = 1024 ** 3
OBSERVED_ADAPTER_VERSION = 2
SCOPES = {
    "hl-mainnet-node-data": ("node_fills_by_block/", "node_fills/", "node_trades/", "misc_events_by_block/"),
    "hyperliquid-archive": ("asset_ctxs/", "market_data/"),
}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def save_json(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(json_safe_exact_numbers(value), indent=2, ensure_ascii=True, allow_nan=False) + "\n")
    os.replace(temporary, path)


def new_manifest():
    return {
        "schema_version": 1, "created_at": utc_now(), "selected_interval_utc": None,
        "regions": {}, "operations": [], "inventory_pages": [], "objects": [],
        "downloads": [], "budgets": {}, "approvals": {},
        "blocker": "Metadata spending/provider approval pending; local login readiness unverified.",
        "source_content_inspected": False,
        "source_leads": [{"source_uri": f"s3://{bucket}/{prefix}", "status": "documented_not_observed",
                          "source": "https://hyperliquid.gitbook.io/hyperliquid-docs/historical-data"}
                         for bucket, prefixes in SCOPES.items() for prefix in prefixes],
        "notes": ["No third-party GitHub counts are S3 evidence.",
                  "LastModified is upload metadata, not event time. ETags are not SHA-256 hashes."],
    }


class ResourceLimit(RuntimeError):
    pass


class Budget:
    """Persist reservations before network sends, including SDK redirects/retries.

    A GET reserves its entire approved size on every wire attempt, even if it
    fails. This conservatively covers failed/aborted response bodies in flight.
    Received bytes are a separate measure and are not a guaranteed billed total.
    """

    def __init__(self, state, limits, persist=lambda: None):
        self.state, self.persist = state, persist
        if state and state.get("limits") != limits:
            raise ResourceLimit("Saved limits differ; renewed approval needs a new pilot output directory.")
        if not state:
            state.update(limits=limits, requests=0, reserved_transfer_bytes=0,
                         received_bytes=0, objects_started=0, processing_bytes=0)

    def request(self, transfer_bytes=0):
        if transfer_bytes < 0:
            raise ValueError("Negative reservation")
        limits = self.state["limits"]
        if self.state["requests"] >= limits["requests"]:
            raise ResourceLimit("Cumulative HTTP request ceiling reached")
        if self.state["reserved_transfer_bytes"] + transfer_bytes > limits.get("transfer_bytes", 0):
            raise ResourceLimit("Remaining transfer reservation cannot fit this object attempt")
        self.state["requests"] += 1
        self.state["reserved_transfer_bytes"] += transfer_bytes
        self.persist()

    def start_object(self):
        if self.state["objects_started"] >= self.state["limits"].get("objects", 0):
            raise ResourceLimit("Object ceiling reached")
        self.state["objects_started"] += 1
        self.persist()

    def process(self, size):
        if size < 0 or self.state["processing_bytes"] + size > self.state["limits"].get("processing_bytes", 0):
            raise ResourceLimit("Decompression/processing ceiling reached")
        self.state["processing_bytes"] += size
        self.persist()


def copy_bounded(body, destination, expected_size, budget):
    """No decompression; retain raw bytes and hash, bounded by approved size."""
    digest, received = hashlib.sha256(), 0
    while received < expected_size:
        chunk = body.read(min(MIB, expected_size - received))
        if not chunk:
            break
        budget.state["received_bytes"] += len(chunk)
        budget.persist()
        budget.process(len(chunk))
        destination.write(chunk)
        digest.update(chunk)
        received += len(chunk)
    if received != expected_size:
        raise ValueError("Response shorter than approved object size")
    return digest.hexdigest(), received


def file_hash(path, budget=None):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while True:
            chunk = source.read(MIB)
            if not chunk:
                return digest.hexdigest()
            if budget:
                budget.process(len(chunk))
            digest.update(chunk)


def iter_lz4_lines(path, budget, *, max_line_bytes=16 * MIB,
                   max_lines=None, max_output_bytes=None):
    """Yield ``(one_based_line_number, bytes_without_LF)`` from immutable LZ4.

    Input and output chunks are at most 64 KiB. Decompressed bytes, including
    newlines and any bounded read-ahead, are charged and persisted before any
    line is exposed. Consecutive frames are one byte stream; native line order,
    blank lines and CR bytes are retained. A final nonempty line need not have
    a trailing LF. Invalid/truncated frames fail on full exhaustion.

    ``max_lines`` and ``max_output_bytes`` intentionally return only a preview:
    reaching either stops further reads, does not yield a partial line and
    does not assert that unvisited frame endings are valid. A preview can
    decode up to one output chunk beyond its last yielded line (all charged).
    Close the generator if abandoning it before exhaustion to close the file.
    """
    import lz4.frame

    for name, value in (("max_line_bytes", max_line_bytes),
                        ("max_lines", max_lines),
                        ("max_output_bytes", max_output_bytes)):
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError(name + " must be a nonnegative integer")
    if max_line_bytes is None:
        raise ValueError("max_line_bytes must be a nonnegative integer")

    chunk_bytes = 64 * 1024
    line_number = emitted_bytes = frame_count = 0
    line_buffer = bytearray()
    compressed_pending = b""
    decoder = None
    with Path(path).open("rb") as source:
        while True:
            if max_lines is not None and line_number >= max_lines:
                return
            if max_output_bytes is not None and emitted_bytes >= max_output_bytes:
                return

            if decoder is None:
                if not compressed_pending:
                    compressed_pending = source.read(chunk_bytes)
                if not compressed_pending:
                    if not frame_count:
                        raise ValueError("Missing LZ4 frame")
                    if line_buffer:
                        line_number += 1
                        yield line_number, bytes(line_buffer)
                    return
                decoder = lz4.frame.LZ4FrameDecompressor()
                frame_count += 1

            remaining = (budget.state["limits"].get("processing_bytes", 0)
                         - budget.state["processing_bytes"])
            if remaining <= 0:
                raise ResourceLimit("Decompression/processing ceiling reached")
            output_limit = min(chunk_bytes, remaining,
                               max_line_bytes - len(line_buffer) + 1)
            if max_output_bytes is not None:
                output_limit = min(output_limit, max_output_bytes - emitted_bytes)

            if decoder.needs_input:
                compressed = compressed_pending or source.read(chunk_bytes)
                compressed_pending = b""
                if not compressed:
                    raise ValueError("Truncated LZ4 frame at physical EOF")
            else:
                compressed = b""
            try:
                decoded = decoder.decompress(compressed, max_length=output_limit)
            except RuntimeError as exc:
                raise ValueError("Invalid LZ4 frame") from exc
            if decoded:
                budget.process(len(decoded))
                emitted_bytes += len(decoded)
                line_buffer.extend(decoded)
            if decoder.eof:
                compressed_pending = decoder.unused_data
                decoder = None

            while True:
                newline = line_buffer.find(b"\n")
                if newline < 0:
                    if len(line_buffer) > max_line_bytes:
                        raise ResourceLimit("Decompressed line exceeds max_line_bytes")
                    break
                if newline > max_line_bytes:
                    raise ResourceLimit("Decompressed line exceeds max_line_bytes")
                line = bytes(line_buffer[:newline])
                del line_buffer[:newline + 1]
                line_number += 1
                yield line_number, line
                if max_lines is not None and line_number >= max_lines:
                    return


def safe_error(exc):
    """Never stringify SDK exceptions: they can contain URLs or auth context."""
    response = getattr(exc, "response", {})
    code = str(response.get("Error", {}).get("Code", ""))
    code = code if re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", code) else None
    status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    status = status if type(status) is int and 100 <= status <= 599 else None
    name = type(exc).__name__
    name = name if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,99}", name) else "UnknownException"
    chain, current = set(), exc
    dns = False
    while current and id(current) not in chain:
        chain.add(id(current))
        dns |= isinstance(current, socket.gaierror)
        current = current.__cause__ or current.__context__
    if isinstance(exc, ResourceLimit):
        category = "resource_limit"
    elif dns:
        category = "dns_failure"
    elif name in {"NoCredentialsError", "PartialCredentialsError", "ProfileNotFound", "SSOTokenLoadError", "UnauthorizedSSOTokenError", "TokenRetrievalError"}:
        category = "authentication_missing_or_expired"
    elif name == "MissingDependencyException":
        category = "local_dependency_missing"
    elif code in {"InvalidAccessKeyId", "SignatureDoesNotMatch", "ExpiredToken", "InvalidToken", "TokenRefreshRequired"}:
        category = "authentication_error"
    elif code in {"AccessDenied", "AllAccessDisabled"}:
        category = "access_denied"
    elif status == 403:
        category = "authorization_or_access_unspecified"
    elif code in {"NoSuchKey", "NoSuchBucket", "NoSuchVersion"}:
        category = "missing_object_or_bucket"
    elif status == 404:
        category = "not_found_unspecified"
    elif name in {"EndpointConnectionError", "ConnectTimeoutError", "ReadTimeoutError", "ConnectionClosedError", "ProxyConnectionError", "SSLError"}:
        category = "connection_failure"
    elif status and status >= 500:
        category = "service_failure"
    else:
        category = "local_or_unclassified_error"
    return {"category": category, "exception_type": name, "aws_error_code": code, "http_status": status}


def validate_scope(bucket, prefix):
    if not any(prefix.startswith(root) for root in SCOPES.get(bucket, ())):
        raise ValueError("Only the six requested nonempty source prefixes are allowed")


def load_approval(path, kind, manifest, profile, output=DEFAULT_OUTPUT):
    plan = json.loads(path.read_text())
    if plan.get("kind") != kind or plan.get("approved") is not True or not plan.get("approval_reference"):
        raise ValueError("Explicit user approval and its reference must be recorded in the plan first")
    if profile is not None and profile != plan.get("profile"):
        raise ValueError("Profile does not match approved plan")
    if plan.get("credential_provider") not in ("normal_sdk", "profile"):
        raise ValueError("An explicitly approved credential provider is required")
    if (plan["credential_provider"] == "profile") != bool(plan.get("profile")):
        raise ValueError("Profile and credential-provider selection disagree")
    if not plan.get("output_directory") or Path(plan["output_directory"]).resolve() != output.resolve():
        raise ValueError("Approval is bound to its original output directory and cumulative ledger")
    allowed = {"HeadBucket", "ListObjectsV2"} if kind == "metadata" else {"GetObject"}
    if not plan.get("operations") or not set(plan["operations"]).issubset(allowed):
        raise ValueError("Plan contains missing or unsupported operations")
    if not 1 <= plan.get("max_attempts_per_call", 2) <= 2:
        raise ValueError("At most two attempts per explicit call are permitted")
    ceiling = 100 if kind == "metadata" else 20
    if not 1 <= plan["max_requests"] <= ceiling:
        raise ValueError("Request ceiling exceeds initial pilot scope")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    previous = manifest["approvals"].get(kind)
    if previous and previous["plan_sha256"] != digest:
        raise ValueError("Approved plan changed; preserve it and obtain renewed approval in a new output directory")
    manifest["approvals"][kind] = {"plan_sha256": digest, "plan": plan}
    return plan


class S3:
    def __init__(self, plan, manifest, persist, budget, stage):
        # Imports and provider resolution occur only after explicit approval.
        import boto3
        from botocore.config import Config
        self.session = boto3.Session(profile_name=plan.get("profile"))
        self.config = Config(retries={"total_max_attempts": 1, "mode": "standard"},
                             connect_timeout=10, read_timeout=30,
                             s3={"use_accelerate_endpoint": False},
                             ignore_configured_endpoint_urls=True)
        self.plan, self.manifest, self.persist = plan, manifest, persist
        self.budget, self.stage = budget, stage
        self.reservation, self.parameters = 0, {}

    def before_send(self, request, **kwargs):
        operation = kwargs.get("event_name", "").split(".")[-1]
        if operation not in self.plan["operations"]:
            raise ValueError("SDK attempted an operation outside the approved plan")
        self.budget.request(self.reservation)
        self.manifest["operations"].append({"at": utc_now(), "stage": self.stage,
            "operation": operation,
            "parameters": self.parameters.copy(), "status": "attempted"})
        self.persist()

    def client(self, region):
        client = self.session.client("s3", region_name=region, config=self.config)
        client.meta.events.register("before-send.s3", self.before_send)
        return client

    def call(self, client, operation, parameters, reservation=0):
        api_name = client.meta.method_to_api_mapping[operation]
        if api_name not in self.plan["operations"]:
            raise ValueError("Operation is not in the approved plan")
        self.reservation, self.parameters = reservation, parameters
        attempts = min(self.plan.get("max_attempts_per_call", 2), 2)
        for attempt in range(attempts):
            try:
                response = getattr(client, operation)(**parameters)
                self.manifest["operations"].append({"at": utc_now(), "stage": self.stage,
                    "operation": operation, "parameters": parameters, "status": "succeeded",
                    "request_id": response.get("ResponseMetadata", {}).get("RequestId")})
                self.persist()
                return response
            except Exception as exc:
                error = safe_error(exc)
                self.manifest["operations"].append({"at": utc_now(), "stage": self.stage,
                    "operation": operation, "parameters": parameters, "status": "failed", "error": error})
                self.persist()
                if error["category"] not in {"dns_failure", "connection_failure", "service_failure"} or attempt + 1 >= attempts:
                    raise
                time.sleep(0.2)


def inventory(args, manifest, persist):
    plan = load_approval(args.plan, "metadata", manifest, args.profile, args.output)
    max_keys, max_pages = plan["max_keys"], plan["max_pages"]
    if not 1 <= max_keys <= 100 or not 1 <= max_pages <= 3:
        raise ValueError("Inventory requires MaxKeys <=100 and at most three explicit pages per prefix")
    budget = Budget(manifest["budgets"].setdefault("metadata", {}), {"requests": plan["max_requests"]}, persist)
    scopes = plan["scopes"]
    if args.prefix:
        scopes = []
        for uri in args.prefix:
            bucket, prefix = uri.removeprefix("s3://").split("/", 1)
            if not uri.startswith("s3://") or not any(bucket == s["bucket"] and prefix.startswith(s["prefix"]) for s in plan["scopes"]):
                raise ValueError("Requested prefix lies outside approved scopes")
            scopes.append({"bucket": bucket, "prefix": prefix})
    for scope in scopes:
        validate_scope(scope["bucket"], scope["prefix"])
    aws = S3(plan, manifest, persist, budget, "metadata")
    for scope in scopes:
        bucket, prefix = scope["bucket"], scope["prefix"]
        region = manifest["regions"].get(bucket)
        if not region:
            # HeadBucket has no modeled RequestPayer parameter. A generic 403
            # with region can establish discovery, not prefix LIST permission.
            try:
                response = aws.call(aws.client("us-east-1"), "head_bucket", {"Bucket": bucket})
            except Exception as exc:
                headers = getattr(exc, "response", {}).get("ResponseMetadata", {}).get("HTTPHeaders", {})
                region = headers.get("x-amz-bucket-region")
                error = safe_error(exc)
                if not (error["http_status"] == 403 and error["category"] in {"access_denied", "authorization_or_access_unspecified"} and region):
                    raise
                manifest["operations"].append({"at": utc_now(), "operation": "region_discovery", "bucket": bucket,
                    "status": "region_only", "note": "HEAD denied; LIST permission remains untested. Proceed to one separately approved payer-enabled prefix LIST; do not retry HEAD."})
            else:
                region = response.get("BucketRegion") or response.get("ResponseMetadata", {}).get("HTTPHeaders", {}).get("x-amz-bucket-region")
            if not region or not re.fullmatch(r"[a-z]{2}-[a-z]+-\d", region):
                raise ValueError("Region not exposed; do not guess a regional cost")
            manifest["regions"][bucket] = region
        client = aws.client(region)
        token = args.continuation_token
        for page_index in range(max_pages):
            params = {"Bucket": bucket, "Prefix": prefix, "Delimiter": "/", "MaxKeys": max_keys, "RequestPayer": "requester"}
            if token:
                params["ContinuationToken"] = token
            response = aws.call(client, "list_objects_v2", params)
            next_token = response.get("NextContinuationToken")
            page = {"retrieved_at": utc_now(), "bucket": bucket, "region": region, "parameters": params,
                    "is_truncated": response.get("IsTruncated"), "next_continuation_token": next_token,
                    "common_prefixes": [p["Prefix"] for p in response.get("CommonPrefixes", [])],
                    "object_count": len(response.get("Contents", [])), "page_index": page_index}
            manifest["inventory_pages"].append(page)
            for item in response.get("Contents", []):
                obj = {"bucket": bucket, "key": item["Key"], "source_uri": f"s3://{bucket}/{item['Key']}",
                       "region": region, "stored_bytes": item["Size"], "last_modified": item["LastModified"].isoformat(),
                       "etag": item.get("ETag"), "version_id": None, "storage_class": item.get("StorageClass"),
                       "listed_at": page["retrieved_at"], "event_time_coverage": None}
                if obj not in manifest["objects"]:
                    manifest["objects"].append(obj)
            persist()
            if not response.get("IsTruncated"):
                break
            if not next_token or next_token == token:
                raise ValueError("Truncated listing has missing or repeated continuation token")
            token = next_token
    manifest["blocker"] = "Inventory is prefix-scoped. Select exact overlapping candidate objects and obtain separate download approval."


def download(args, manifest, persist):
    plan = load_approval(args.plan, "download", manifest, args.profile, args.output)
    objects = plan["objects"]
    if not 1 <= len(objects) <= plan["max_objects"] <= 10:
        raise ValueError("Download requires 1..10 exact approved objects")
    if not 0 < plan["max_transfer_bytes"] <= 256 * MIB or not 0 < plan["max_processing_bytes"] <= 2 * GIB:
        raise ValueError("Initial transfer/processing ceilings exceeded")
    if len({(o["bucket"], o["key"]) for o in objects}) != len(objects):
        raise ValueError("Duplicate approved object")
    if sum(o["stored_bytes"] for o in objects) > plan["max_transfer_bytes"]:
        raise ValueError("Combined stored bytes exceed transfer budget")
    for obj in objects:
        validate_scope(obj["bucket"], obj["key"])
        if not obj.get("region") or not obj.get("etag") or obj["stored_bytes"] < 0:
            raise ValueError("Each object requires region, nonnegative size and observed ETag")
        if not any(all(item.get(k) == obj.get(k) for k in ("bucket", "key", "stored_bytes", "etag", "region", "storage_class")) for item in manifest["objects"]):
            raise ValueError("Candidate does not match an inventoried object")
        if obj.get("storage_class") != "STANDARD":
            raise ValueError("Non-Standard retrieval pricing requires a revised plan")
    budget = Budget(manifest["budgets"].setdefault("download", {}),
        {"requests": plan["max_requests"], "objects": plan["max_objects"],
         "transfer_bytes": plan["max_transfer_bytes"], "processing_bytes": plan["max_processing_bytes"]}, persist)
    aws = S3(plan, manifest, persist, budget, "download")
    manifest["selected_interval_utc"] = plan["selected_interval_utc"]
    for obj in objects:
        identity = hashlib.sha256((obj["bucket"] + "/" + obj["key"] + obj["etag"]).encode()).hexdigest()
        raw = args.output / "raw" / identity
        old = next((d for d in manifest["downloads"] if d.get("local_path") == str(raw) and d.get("status") == "complete"), None)
        if old and raw.is_file():
            if raw.stat().st_size != obj["stored_bytes"] or file_hash(raw, budget) != old["sha256"]:
                raise ValueError("Saved raw object failed local verification; preserve for investigation")
            old["last_reused_at"] = utc_now()
            persist()
            continue
        if raw.exists():
            raise ValueError("Unverified existing raw path; preserve it for investigation")
        record = dict(obj, local_path=str(raw), status="pending", retrieved_at=None, sha256=None)
        manifest["downloads"].append(record)
        remaining = plan["max_transfer_bytes"] - budget.state["reserved_transfer_bytes"]
        processing_remaining = plan["max_processing_bytes"] - budget.state["processing_bytes"]
        if obj["stored_bytes"] > min(remaining, processing_remaining):
            record.update(status="skipped", reason="Object exceeds remaining transfer or processing budget")
            persist()
            continue
        budget.start_object()
        params = {"Bucket": obj["bucket"], "Key": obj["key"], "RequestPayer": "requester", "IfMatch": obj["etag"]}
        if obj.get("version_id"):
            params["VersionId"] = obj["version_id"]
        partial = raw.with_suffix(".partial")
        try:
            if partial.exists():
                raise ValueError("Partial object already exists; preserve before retrying")
            response = aws.call(aws.client(obj["region"]), "get_object", params, obj["stored_bytes"])
            with contextlib.closing(response["Body"]) as body:
                if response["ContentLength"] != obj["stored_bytes"] or response.get("ETag") != obj["etag"]:
                    raise ValueError("Object metadata changed since approval")
                with partial.open("xb") as target:
                    digest, received = copy_bounded(body, target, obj["stored_bytes"], budget)
            os.replace(partial, raw)
            record.update(status="complete", retrieved_at=utc_now(), sha256=digest,
                          received_bytes=received, version_id=response.get("VersionId"), etag=response.get("ETag"),
                          command_parameters=params)
        except Exception as exc:
            record.update(status="failed", error=safe_error(exc), partial_path=str(partial) if partial.exists() else None)
            persist()
            raise
        persist()
    manifest["blocker"] = "Raw objects retained. Archive parser and decompression must follow actual schema inspection within the approved processing ceiling."


def preliminary_audit(args, manifest, persist):
    completed = [d for d in manifest["downloads"] if d.get("status") == "complete"]
    stage = "unresolved" if manifest["objects"] or completed else "blocked"
    capabilities = {name: {"status": stage, "finding": "No archive records have been parsed."} for name in
                    ("account_linked_executions", "position_continuity", "liquidation_roles", "initial_equity_and_cash_movements", "historical_margin_inputs", "market_overlap_and_timing")}
    metadata_requests = manifest["budgets"].get("metadata", {}).get("requests", 0)
    evidence_kind = "Public documentation and offline validation; no S3 operations" if not metadata_requests and not completed else "S3 inventory/acquisition metadata; no archive parsing"
    if not manifest["approvals"].get("metadata"):
        next_action = "Confirm a locally authenticated profile or normal SDK provider and explicitly approve the saved metadata plan."
    elif not completed:
        next_action = "Approve the exact-object download plan before schema inspection and feasibility analysis." if manifest["objects"] else "Resolve the recorded access failure before continuing within the metadata budget."
    else:
        next_action = "Inspect retained raw bytes within the processing limit and implement only the observed schema adapter."
    proposed = args.output / "metadata-plan.json"
    if proposed.exists():
        manifest["proposed_metadata_plan"] = json.loads(proposed.read_text())
    proposed_download = args.output / "download-plan.json"
    if proposed_download.exists():
        manifest["proposed_download_plan"] = json.loads(proposed_download.read_text())
    candidate = manifest.get("proposed_download_plan", {})
    unique_objects = {(o["bucket"], o["key"]): o for o in manifest["objects"]}
    inventory_sources = []
    for bucket, prefixes in SCOPES.items():
        for prefix in prefixes:
            objects = [o for (b, k), o in unique_objects.items() if b == bucket and k.startswith(prefix)]
            inventory_sources.append({"source_uri": f"s3://{bucket}/{prefix}", "listed_objects": len(objects),
                                      "listed_stored_bytes": sum(o["stored_bytes"] for o in objects),
                                      "region": manifest["regions"].get(bucket),
                                      "scope": "Only returned objects and directory prefixes; not a full recursive source inventory"})
    audit = {"generated_at": utc_now(), "evidence_kind": evidence_kind,
             "capabilities": capabilities, "listed_objects": len({(o["bucket"], o["key"]) for o in manifest["objects"]}),
             "inventory_pages": len(manifest["inventory_pages"]), "downloaded_objects": len(completed),
             "metadata_http_attempts": metadata_requests,
             "inventory_sources": inventory_sources,
             "candidate_sample": candidate,
             "metadata_cost_estimate": manifest.get("metadata_cost_estimate"),
             "planned_interval_utc": manifest["selected_interval_utc"],
             "stored_bytes_downloaded": sum(d["stored_bytes"] for d in completed),
             "received_object_bytes": manifest["budgets"].get("download", {}).get("received_bytes", 0),
             "transfer_bytes_reserved": manifest["budgets"].get("download", {}).get("reserved_transfer_bytes", 0),
             "processing_bytes": manifest["budgets"].get("download", {}).get("processing_bytes", 0),
             "event_coverage_utc": None, "source_records": None, "symbols": None, "distinct_accounts": None,
             "selected_accounts": [], "malformed_records": None, "unknown_event_types": None,
             "sampling_gaps": None, "quantity_tolerance": "0 (exact decimal synthetic checks only)",
             "account_selection_rule": "After actual parsing, rank active accounts by descending observed fill count then account ID; select at most five and retain all instruments. Not a representative cohort.",
             "live_checks_untested": ["Archive decoding/schema", "Position reconstruction", "Own-account liquidation", "Balance/equity reconciliation", "Historical margin", "Backward market alignment"],
             "initial_state_missing": ["Historical balance anchor", "All concurrent positions including idle exposure", "Complete fees/funding/transfers", "Historical account mode", "Historical identifier metadata", "Independent prices", "Applicable historical margin rules"],
             "larger_pilot_volume_estimate": None, "blocker": manifest["blocker"], "next_action": next_action,
             "offline_validation": manifest.get("offline_validation", {"status": "not_recorded"})}
    save_json(args.output / "audit.json", audit)
    docs = args.output / "source-notes.json"
    source_notes = json.loads(docs.read_text()) if docs.exists() else {"sources": []}
    manifest["documentation_review"] = source_notes
    manifest["implementation"] = {"script": "scripts/s3_pilot.py", "script_sha256": file_hash(Path(__file__)),
                                  "python_version": sys.version.split()[0]}
    sources = "\n".join(f"- [{s['id']}]({s['url']}): {s['status']}." for s in source_notes["sources"])
    rows = "\n".join(f"| {k.replace('_', ' ')} | {v['status']} | {v['finding']} |" for k, v in capabilities.items())
    counts = audit["offline_validation"]
    inventory_table = "\n".join(f"| `{s['source_uri']}` | {s['region'] or 'unknown'} | {s['listed_objects']} | {s['listed_stored_bytes']} |" for s in inventory_sources)
    candidate_table = "\n".join(f"| `{o['source_uri']}` | {o['region']} | {o['stored_bytes']} |" for o in candidate.get("objects", []))
    candidate_text = f"The proposed sample contains {len(candidate.get('objects', []))} objects totalling {candidate.get('combined_stored_bytes', 'unknown')} stored bytes. {candidate.get('selection_rule', 'No interval has been selected.')}"
    report = f"""# Official S3 feasibility pilot

Generated {audit['generated_at']}. {manifest['blocker']}

## Observed evidence

The pilot made {metadata_requests} metadata HTTP attempts, listed {audit['listed_objects']} unique objects across {audit['inventory_pages']} response pages and downloaded {len(completed)} objects. Completed objects contain {audit['stored_bytes_downloaded']} stored bytes. The client received {audit['received_object_bytes']} object-body bytes and reserved {audit['transfer_bytes_reserved']} bytes across download attempts. Processing consumed {audit['processing_bytes']} bytes. Metadata wire bytes are not measured when requests occur. Received bytes do not guarantee billed egress. Exact operations, keys, regions, sizes, modification times and exposed ETags or versions are recorded in manifest.json. No source content has been parsed. Event interval, record counts, accounts, instruments, errors in records and observable gaps remain unknown. Zero downloads is not evidence of zero archive records.

Listings are bounded by prefix, MaxKeys and explicit page limits. Each response retains IsTruncated and its continuation token. A completed page sequence establishes only that listed prefix at that time; a partial sequence does not establish the bucket's coverage. Object modification time does not establish event time. Planned interval: {json.dumps(manifest['selected_interval_utc'])}. Actual event coverage and account selection remain unestablished.

| Requested source | Observed region | Unique object keys returned | Stored bytes of returned objects |
|---|---|---|---|
{inventory_table}

These counts exclude directory prefixes and do not describe a common interval. A zero object count can mean that only directory prefixes were listed. Earlier asset-context pages and the later candidate day were deliberately narrow listings, not a continuous coverage claim. ListObjectsV2 exposes ETags but not object versions; VersionId remains unknown unless a later response supplies it. Multipart ETags are retained separately from the SHA-256 hashes that will be calculated after retrieval.

## Candidate sample

{candidate_text}

| Exact candidate object | Region | Stored bytes |
|---|---|---|
{candidate_table}

Download approval state: {candidate.get('approved', False)}. The asset-context object is partitioned by day. All broad objects must be transferred before selecting wallets, so selecting a few accounts does not reduce these bytes. Native record times must confirm the proposed hour, and account analysis must preserve positions in other instruments.

## Capability findings

| Capability | Status | Evidence |
|---|---|---|
{rows}

The official documentation names the six requested archive prefixes, describes daily compressed asset-context files and hourly book paths, and describes fills and non-trade events. It warns of missing or delayed asset data. Neither bucket region nor overlap is established by the reviewed pages. The supplied reading-L1-data page is missing; the official node repository supplies related documentation. Local node snapshots are a software capability, not evidence that usable historical snapshots are publicly archived. These are documented leads, not inspected file contents.

The API examples expose position quantities, fees and order identifiers. The websocket documentation defines crossed as taker status and tid as a hash, so neither establishes margin mode or chronological order. Liquidation attribution requires the affected account. Historical instrument mappings, subaccount relationships, funding granularity and non-trade currencies remain unverified in archive files. The earlier GitHub export audit is separate and none of its counts is reused here.

## Validation and missing state

Offline validation record: {json.dumps(counts, ensure_ascii=True)}. Synthetic helper tests are not downloaded observations. The helpers use exact Decimal arithmetic with zero quantity tolerance, preserve row references and native order, expose timestamp ambiguity, distinguish reversal portions and separate a liquidation counterparty from the affected account. No continuity result, liquidation frequency or balance reconciliation has been calculated from S3 data. Real parsing and all six capability checks remain untested. No unknown value is treated as zero.

A usable initial balance anchor, all concurrent positions, complete cash movements, fees, funding, historical account mode, independent prices and applicable margin rules are missing. No accounting or margin amount can be reproduced from the present evidence. A current API snapshot cannot establish a past decision's state. BTC prices alone would leave other cross-margin positions unresolved. Snapshot-implied prices could support only internal consistency, not independent price validation.

Event timestamp units, UTC coverage, block ordering and capture/publication times remain unknown. A future parser must preserve native order and use only preceding observations, retain their ages and flag unknown historical availability. A bar value requires its close time. Upload time is not observation time. No forward fill, usable market cadence or supported forecast horizon has been demonstrated. Even a successful one-hour pilot could not establish days or months of forecast support.

## Request plan and next decision

metadata-plan.json records the provider, allowed buckets and prefixes, approval state and cumulative 100-request ceiling. No credential values are recorded. Pricing evidence is in pricing.json and the candidate download plan. The original regional standard LIST envelope was $0.007 per 1,000 requests, yielding a $0.0007 estimate for 100 attempts. Discovered bucket regions are {json.dumps(manifest['regions'])}. Recorded metadata request estimate: {json.dumps(manifest.get('metadata_cost_estimate'))}. Metadata response internet egress to the local Dubai computer is additional and unmeasured. Tax is excluded and no free allowance is assumed. These are estimates, not a guaranteed bill. [AWS pricing](https://aws.amazon.com/s3/pricing/).

Candidate cost details: {json.dumps(candidate.get('cost_estimate', {}))}. The GB conversion is an explicit estimation assumption. Stored bytes, reserved transferred bytes and processing bytes are separate quantities. A sample's listed bytes do not establish a five-year volume estimate.

The initial proposed ceilings are ten objects, 256 MiB cumulative transfer reservations and 2 GiB processing. The selected plan can lower these limits. Failed attempts consume reservations. These ceilings are not spending authorization. If no common sample fits, report the smallest measured alternative without expanding scope. Broader coverage and larger-pilot cost remain unknown beyond the listed objects; an hour cannot establish support for long forecast horizons.

Next action: {next_action} If an actual request fails, its sanitized category and operation are preserved in manifest.json. Do not substitute unrelated dates or third-party data. After retrieval, inspect the actual bytes before implementing the smallest schema adapter. Preserve raw objects and verify hashes on reuse. Initial state snapshots or state replay may be follow-up options; neither has been started.

## Primary documentation

{sources}

- [Requester Pays](https://docs.aws.amazon.com/AmazonS3/latest/userguide/RequesterPaysBuckets.html).
- [ListObjectsV2](https://docs.aws.amazon.com/cli/latest/reference/s3api/list-objects-v2.html).
- [S3 pricing](https://aws.amazon.com/s3/pricing/).
"""
    (args.output / "report.md").write_text(report)
    persist()
    return audit


"""Observed asset-context CSV adapter. The caller supplies bounded decoded lines.

Integration dependency: global iso_ns(ISO_timestamp) -> integer nanoseconds.
No I/O occurs here, and record timestamps do not establish data availability.
"""


def audit_asset_contexts(lines, source_key, start_ns, end_ns, max_rows=2000000):
    """Return (JSON-safe audit, retained observations indexed by coin).

    Keep every parseable row in [start_ns, end_ns), including invalid quotes,
    and one maximum-time pre-start row per coin. Ties for the pre-start row
    select the first source occurrence and are reported as ambiguous. Numeric
    strings are preserved exactly under raw_fields; callers must check
    field_validity before using them. Whole-day metadata stores only timestamp
    and line-number arrays, never whole-day observation dictionaries.
    """
    import csv
    from array import array
    from collections import Counter
    from decimal import Decimal, InvalidOperation

    if not isinstance(start_ns, int) or not isinstance(end_ns, int) or end_ns <= start_ns:
        raise ValueError("asset-context interval must be increasing integer nanoseconds")
    if not isinstance(max_rows, int) or isinstance(max_rows, bool) or max_rows < 1:
        raise ValueError("asset-context max_rows must be a positive integer")

    expected = ["time", "coin", "funding", "open_interest", "prev_day_px",
                "day_ntl_vlm", "premium", "oracle_px", "mark_px", "mid_px",
                "impact_bid_px", "impact_ask_px"]
    numeric = expected[2:]
    positive = {"prev_day_px", "oracle_px", "mark_px", "mid_px", "impact_bid_px", "impact_ask_px"}
    nonnegative = {"open_interest", "day_ntl_vlm"}
    out = {
        "source_key": source_key, "status": "complete", "partial": False,
        "time_semantics": "CSV time parsed as a source observation timestamp; capture/publication time is absent",
        "availability_known": False, "available_at": None,
        "interval": {"start_ns": str(start_ns), "end_ns": str(end_ns), "end_exclusive": True},
        "header": None, "fields_present": [], "field_presence_counts": {}, "data_rows_seen": 0,
        "parseable_rows": 0, "interval_rows": 0, "before_interval_rows": 0,
        "after_interval_rows": 0, "malformed_rows": 0,
        "malformed_examples": [], "partial_reasons": [],
        "invalid_numeric_fields": {}, "invalid_numeric_examples": [],
        "native_timestamp_reversals": 0, "native_timestamp_reversal_examples": [],
        "duplicate_coin_timestamp_rows": 0, "duplicate_examples": [],
        "retention": "one latest pre-start row per coin plus all rows in the half-open interval; no interpolation or future-row fallback",
        "per_coin": {},
    }
    observations, anchors, work = {}, {}, {}
    invalid_counts = Counter()
    header = None
    previous_global = None

    def example(target, value):
        if len(target) < 10:
            target.append(value)

    def malformed(line_no, reason):
        out["malformed_rows"] += 1
        example(out["malformed_examples"], {"ref": {"key": source_key, "line": line_no}, "reason": reason})

    def endpoint(t, line_no, raw_time=None):
        item = {"time_ns": str(t), "ref": {"key": source_key, "line": line_no}}
        if raw_time is not None:
            item["raw_time"] = raw_time
        return item

    for line_no, raw in lines:
        if header is not None and out["data_rows_seen"] >= max_rows:
            out["partial_reasons"].append({"kind": "row_limit", "max_rows": max_rows,
                                           "first_unprocessed_ref": {"key": source_key, "line": line_no}})
            break
        if header is not None:
            out["data_rows_seen"] += 1
        try:
            decoded = raw.decode("utf-8-sig" if header is None else "utf-8")
            row = next(csv.reader([decoded], strict=True))
        except (UnicodeDecodeError, csv.Error, StopIteration):
            if header is None:
                out["partial_reasons"].append({"kind": "invalid_header", "ref": {"key": source_key, "line": line_no}})
                break
            malformed(line_no, "UTF-8 or single-line CSV decoding failed")
            continue
        if header is None:
            header = row
            out["header"] = list(header)
            out["fields_present"] = sorted(set(header))
            missing = sorted(set(expected) - set(header))
            if missing or len(header) != len(set(header)) or any(not field for field in header):
                out["partial_reasons"].append({"kind": "unsupported_header", "missing_fields": missing,
                                               "duplicate_or_empty_fields": len(header) != len(set(header)) or any(not field for field in header)})
                break
            continue
        if len(row) != len(header):
            malformed(line_no, "CSV field count does not match header")
            continue
        fields = dict(zip(header, row))
        if not fields["coin"]:
            malformed(line_no, "empty coin")
            continue
        try:
            t = iso_ns(fields["time"])
            if not isinstance(t, int) or not -(2 ** 63) <= t < 2 ** 63:
                raise ValueError("timestamp is outside supported nanosecond range")
        except (ValueError, TypeError, OverflowError):
            malformed(line_no, "invalid source timestamp")
            continue
        coin = fields["coin"]
        ref = {"key": source_key, "line": line_no}
        validity, invalid = {}, {}
        for field in numeric:
            try:
                value = Decimal(fields[field])
                if not value.is_finite():
                    reason = "nonfinite"
                elif field in positive and value <= 0:
                    reason = "zero" if value == 0 else "negative"
                elif field in nonnegative and value < 0:
                    reason = "negative"
                else:
                    reason = None
            except InvalidOperation:
                reason = "not_decimal"
            validity[field] = reason is None
            if reason:
                invalid[field] = reason
                invalid_counts[(field, reason)] += 1
                example(out["invalid_numeric_examples"], {"ref": ref, "coin": coin, "field": field,
                                                          "value": fields[field], "reason": reason})
        out["parseable_rows"] += 1
        for field in fields:
            out["field_presence_counts"][field] = out["field_presence_counts"].get(field, 0) + 1
        if previous_global is not None and t < previous_global[0]:
            out["native_timestamp_reversals"] += 1
            example(out["native_timestamp_reversal_examples"],
                    {"previous": endpoint(*previous_global), "current": endpoint(t, line_no)})
        previous_global = (t, line_no)
        if coin not in work:
            work[coin] = {"times": array("q"), "lines": array("q"), "count": 0,
                          "interval_count": 0, "interval_first": None, "interval_last": None,
                          "before_interval_count": 0, "after_interval_count": 0,
                          "first": endpoint(t, line_no, fields["time"]), "last": endpoint(t, line_no, fields["time"]),
                          "native_timestamp_reversals": 0, "native_timestamp_reversal_examples": [],
                          "invalid_numeric_fields": Counter(), "previous": None}
        w = work[coin]
        if w["previous"] is not None and t < w["previous"][0]:
            w["native_timestamp_reversals"] += 1
            example(w["native_timestamp_reversal_examples"],
                    {"previous": endpoint(*w["previous"]), "current": endpoint(t, line_no)})
        w["previous"] = (t, line_no)
        w["times"].append(t)
        w["lines"].append(line_no)
        w["count"] += 1
        if t < int(w["first"]["time_ns"]):
            w["first"] = endpoint(t, line_no, fields["time"])
        if t > int(w["last"]["time_ns"]):
            w["last"] = endpoint(t, line_no, fields["time"])
        w["invalid_numeric_fields"].update((field, reason) for field, reason in invalid.items())
        if t >= end_ns:
            out["after_interval_rows"] += 1
            w["after_interval_count"] += 1
            continue
        if t < start_ns:
            out["before_interval_rows"] += 1
            w["before_interval_count"] += 1
            if coin in anchors and t <= anchors[coin]["time_ns"]:
                continue
        else:
            out["interval_rows"] += 1
            w["interval_count"] += 1
            if w["interval_first"] is None or t < int(w["interval_first"]["time_ns"]):
                w["interval_first"] = endpoint(t, line_no, fields["time"])
            if w["interval_last"] is None or t > int(w["interval_last"]["time_ns"]):
                w["interval_last"] = endpoint(t, line_no, fields["time"])
        obs = {"raw_fields": fields, "time_ns": t, "time_ms": t // 1000000,
               "ref": ref, "availability_known": False, "available_at": None,
               "field_validity": validity, "invalid_fields": invalid,
               "mark_valid": validity["mark_px"], "oracle_valid": validity["oracle_px"]}
        if t < start_ns:
            anchors[coin] = obs
        else:
            observations.setdefault(coin, []).append(obs)

    def counts_json(counts):
        result = {}
        for (field, reason), count in sorted(counts.items()):
            result.setdefault(field, {})[reason] = count
        return result

    for coin, w in sorted(work.items()):
        # Sort timestamp/line metadata only; original input rows remain untouched.
        ordered = sorted(zip(w.pop("times"), w.pop("lines")))
        gaps, duplicate_count, unique_count = Counter(), 0, 0
        largest_gaps, duplicate_examples = [], []
        prior = None
        for t, line_no in ordered:
            if prior is not None:
                if t == prior[0]:
                    duplicate_count += 1
                    e = {"coin": coin, "first": endpoint(*prior), "duplicate": endpoint(t, line_no)}
                    example(duplicate_examples, e)
                    example(out["duplicate_examples"], e)
                    continue
                gap = t - prior[0]
                gaps[gap] += 1
                e = {"gap_ns": str(gap), "from": endpoint(*prior), "to": endpoint(t, line_no)}
                if len(largest_gaps) < 10 or gap > int(largest_gaps[-1]["gap_ns"]):
                    largest_gaps.append(e)
                    largest_gaps.sort(key=lambda e: int(e["gap_ns"]), reverse=True)
                    del largest_gaps[10:]
            unique_count += 1
            prior = (t, line_no)
        n_gaps = sum(gaps.values())
        median = None
        if n_gaps:
            ranks = ((n_gaps - 1) // 2, n_gaps // 2)
            accumulated, middle = 0, []
            for gap, count in sorted(gaps.items()):
                for rank in ranks:
                    if accumulated <= rank < accumulated + count:
                        middle.append(gap)
                accumulated += count
            median = format(Decimal(middle[0] + middle[1]) / 2, "f")
        w.pop("previous")
        w["invalid_numeric_fields"] = counts_json(w["invalid_numeric_fields"])
        w["duplicate_coin_timestamp_rows"] = duplicate_count
        w["duplicate_examples"] = duplicate_examples
        w["unique_timestamps"] = unique_count
        w["cadence"] = {"basis": "chronologically adjacent distinct source timestamps across all parsed rows for this coin",
                        "gap_count": n_gaps, "gap_min_ns": str(min(gaps)) if gaps else None,
                        "gap_median_ns": median, "gap_max_ns": str(max(gaps)) if gaps else None,
                        "largest_gap_examples": largest_gaps,
                        "expected_cadence_known": False}
        w["retained_prestart_row"] = anchors[coin]["ref"] if coin in anchors else None
        w["retained_interval_rows"] = w["interval_count"]
        out["per_coin"][coin] = w
        out["duplicate_coin_timestamp_rows"] += duplicate_count
        if coin in anchors:
            observations.setdefault(coin, []).append(anchors[coin])
        if coin in observations:
            observations[coin].sort(key=lambda obs: (obs["time_ns"], obs["ref"]["line"]))
    out["invalid_numeric_fields"] = counts_json(invalid_counts)
    if header is None and not out["partial_reasons"]:
        out["partial_reasons"].append({"kind": "missing_header"})
    if out["malformed_rows"]:
        out["partial_reasons"].append({"kind": "malformed_rows", "count": out["malformed_rows"]})
    out["partial"] = bool(out["partial_reasons"])
    out["status"] = "partial" if out["partial"] else "complete"
    out["coin_count"] = len(work)
    out["retained_observations"] = sum(len(rows) for rows in observations.values())
    return out, observations


def iso_ns(value):
    """Preserve source nanoseconds. Zone-less node times are treated as UTC.

    This assumption is checked against fill epoch milliseconds in node_scan.
    CSV timestamps explicitly end in Z. No float conversion is used.
    """
    match = re.fullmatch(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d{1,9}))?(Z)?", value)
    if not match:
        raise ValueError("Unsupported timestamp syntax")
    base = datetime.strptime(match[1], "%Y-%m-%dT%H:%M:%S")
    return calendar.timegm(base.timetuple()) * 10 ** 9 + int((match[2] or "0").ljust(9, "0"))


def ns_utc(value):
    if value is None:
        return None
    seconds, fraction = divmod(value, 10 ** 9)
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + f".{fraction:09d}Z"


def explicit_accounts(value):
    found = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if key in {"user", "users", "destination", "liquidated_user", "liquidatedUser", "liquidator"}:
                for address in item if isinstance(item, list) else [item]:
                    if isinstance(address, str) and re.fullmatch(r"0x[0-9a-fA-F]{40}", address):
                        found.add(address)
            if isinstance(item, (dict, list)):
                found.update(explicit_accounts(item))
    elif isinstance(value, list):
        for item in value:
            found.update(explicit_accounts(item))
    return found


def json_safe_exact_numbers(value):
    """Retain Decimal values as exact strings in JSON-safe audit structures.

    Source objects remain immutable; this conversion is only for derived
    output. Reject unsupported objects instead of exposing object attributes
    or silently approximating numeric values with binary floats.
    """
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Nonfinite decimal cannot enter audit JSON")
        return str(value)
    if value is None or type(value) in (str, int, bool):
        return value
    if isinstance(value, (list, tuple)):
        return [json_safe_exact_numbers(item) for item in value]
    if isinstance(value, dict):
        if any(not isinstance(key, str) for key in value):
            raise TypeError("Audit JSON object keys must be strings")
        return {key: json_safe_exact_numbers(item) for key, item in value.items()}
    raise TypeError("Unsupported value in audit JSON")


def reject_nonfinite_json_constant(value):
    """JSON NaN/Infinity extensions are malformed archive records."""
    raise ValueError("Nonfinite JSON numeric constant")


def node_scan(obj, budget, start_ns, end_ns, selected=None, collect_fills=False):
    """Adapter for the inspected block JSONL envelopes, not other node formats."""
    from collections import Counter
    if collect_fills and selected is None:
        raise ValueError("Selected accounts are required when retaining fills")
    kind = "fills" if obj["key"].startswith("node_fills_by_block/") else "misc"
    stats = {"key": obj["key"], "kind": kind, "interval": {"start_ns": start_ns, "end_ns": end_ns}, "complete": False, "blocks": 0,
             "empty_blocks": 0, "events": 0, "events_in_interval": 0,
             "before_interval_events": 0, "after_interval_events": 0,
             "malformed_records": 0, "malformed_examples": [], "unknown_event_types": {},
             "first_block": None, "last_block": None, "missing_block_numbers": 0,
             "block_order_problems": 0, "block_gap_examples": [], "event_time_min_ns": None,
             "event_time_max_ns": None, "capture_lag_min_ns": None, "capture_lag_max_ns": None,
             "fill_time_vs_block_mismatches": 0, "funding_delta_count": 0,
             "funding_delta_count_in_interval": 0, "funding_sign_mismatches": 0,
             "funding_settlements": [], "liquidations": {}, "liquidation_examples": [],
             "event_examples": {}, "ledger_subtypes": {}, "max_line_bytes": 0, "parse_limits": {"line_bytes": 64 * MIB, "events": 2000000}}
    counters = {name: Counter() for name in ("accounts", "symbols", "interval_symbols", "fields", "envelope_fields", "types", "directions", "fee_tokens", "funding_fields", "liquidation_roles")}
    addresses, funding_users, previous = set(), set(), None
    fills, funding, misc = [], [], []
    sequence_hash = hashlib.sha256()
    begin = budget.state["processing_bytes"]

    def problem(ref, reason):
        stats["malformed_records"] += 1
        if len(stats["malformed_examples"]) < 10:
            stats["malformed_examples"].append({"ref": ref, "reason": reason})

    def coverage(t):
        stats["event_time_min_ns"] = t if stats["event_time_min_ns"] is None else min(t, stats["event_time_min_ns"])
        stats["event_time_max_ns"] = t if stats["event_time_max_ns"] is None else max(t, stats["event_time_max_ns"])
        inside = start_ns <= t < end_ns
        stats["events_in_interval"] += int(inside)
        stats["before_interval_events"] += int(t < start_ns)
        stats["after_interval_events"] += int(t >= end_ns)
        return inside

    try:
        for line_no, raw in iter_lz4_lines(obj["local_path"], budget, max_line_bytes=64 * MIB):
            ref = {"key": obj["key"], "line": line_no}
            stats["max_line_bytes"] = max(stats["max_line_bytes"], len(raw))
            try:
                block = json.loads(raw, parse_float=Decimal,
                                   parse_constant=reject_nonfinite_json_constant)
                height = block["block_number"]
                t, captured = iso_ns(block["block_time"]), iso_ns(block["local_time"])
                if type(height) is not int or not isinstance(block["events"], list):
                    raise ValueError("Envelope types")
            except (ValueError, KeyError, TypeError, UnicodeDecodeError):
                problem(ref, "Unsupported/malformed block envelope")
                continue
            counters["envelope_fields"].update(block.keys())
            ref["block"] = height
            stats["blocks"] += 1
            stats["empty_blocks"] += int(not block["events"])
            endpoint = {"number": height, "block_time": block["block_time"], "local_time": block["local_time"], "ref": dict(ref)}
            if stats["first_block"] is None:
                stats["first_block"] = endpoint
            stats["last_block"] = endpoint
            sequence_hash.update(f"{height}:{block['block_time']}\n".encode())
            lag = captured - t
            stats["capture_lag_min_ns"] = lag if stats["capture_lag_min_ns"] is None else min(lag, stats["capture_lag_min_ns"])
            stats["capture_lag_max_ns"] = lag if stats["capture_lag_max_ns"] is None else max(lag, stats["capture_lag_max_ns"])
            if previous is not None and height != previous + 1:
                stats["missing_block_numbers"] += max(0, height - previous - 1)
                stats["block_order_problems"] += int(height <= previous)
                if len(stats["block_gap_examples"]) < 10:
                    stats["block_gap_examples"].append({"previous": previous, "current": height, "ref": dict(ref)})
            previous = height
            for index, event in enumerate(block["events"]):
                stats["events"] += 1
                if stats["events"] > 2000000:
                    raise ResourceLimit("Node event-count guard reached")
                event_ref = dict(ref, event=index)
                if kind == "fills":
                    try:
                        owner, fill = event
                        if not isinstance(owner, str) or not owner or not isinstance(fill, dict) or type(fill["time"]) is not int:
                            raise ValueError("Fill types")
                        coin = fill["coin"]
                        if not isinstance(coin, str) or not coin or any(fill.get(k) is not None and not isinstance(fill[k], str) for k in ("dir", "feeToken")):
                            raise ValueError("Fill symbol/metadata types")
                        _pilot_decimal(fill["sz"]); _pilot_decimal(fill["startPosition"])
                    except (KeyError, ValueError, TypeError):
                        problem(event_ref, "Unsupported/malformed account-fill pair")
                        continue
                    inside = coverage(fill["time"] * 1000000)
                    addresses.add(owner)
                    counters["symbols"][coin] += 1
                    counters["fields"].update(fill.keys())
                    counters["directions"][fill.get("dir") or "missing"] += 1
                    counters["fee_tokens"][fill.get("feeToken") or "missing"] += 1
                    stats["fill_time_vs_block_mismatches"] += int(fill["time"] != t // 1000000)
                    if inside:
                        counters["accounts"][owner] += 1
                        counters["interval_symbols"][coin] += 1
                    if fill.get("liquidation") is not None:
                        annotation = fill["liquidation"]
                        affected = annotation.get("liquidatedUser") if isinstance(annotation, dict) else None
                        role = liquidation_role(owner, affected)
                        counters["liquidation_roles"][role] += 1
                        if len(stats["liquidation_examples"]) < 10:
                            stats["liquidation_examples"].append({"ref": event_ref, "account": owner, "annotation": annotation, "role": role, "in_interval": inside})
                    if collect_fills and inside and owner in selected:
                        if len(fills) >= 100000:
                            raise ResourceLimit("Selected fill retention guard reached")
                        fills.append({"account": owner, "fill": fill, "ref": event_ref,
                                      "block_time_ns": t, "capture_time_ns": captured})
                else:
                    try:
                        event_t = iso_ns(event["time"])
                        inner = event["inner"]
                        if not isinstance(inner, dict) or len(inner) != 1:
                            raise ValueError("Event type")
                        variant, payload = next(iter(inner.items()))
                    except (KeyError, ValueError, TypeError):
                        problem(event_ref, "Unsupported/malformed misc event")
                        continue
                    inside = coverage(event_t)
                    counters["types"][variant] += 1
                    counters["fields"].update(event.keys())
                    if variant == "Funding" and isinstance(payload, dict) and isinstance(payload.get("deltas"), list):
                        stats["funding_settlements"].append({"ref": event_ref, "time": event["time"], "delta_count": len(payload["deltas"]), "in_interval": inside})
                        for delta_index, delta in enumerate(payload["deltas"]):
                            delta_ref = dict(event_ref, delta=delta_index)
                            try:
                                owner, coin = delta["user"], delta["coin"]
                                if not isinstance(owner, str) or not owner or not isinstance(coin, str) or not coin:
                                    raise ValueError("Funding identity/symbol types")
                                amount, pos, rate = (_pilot_decimal(delta[k]) for k in ("funding_amount", "szi", "funding_rate"))
                            except (KeyError, ValueError, TypeError):
                                problem(delta_ref, "Unsupported funding delta")
                                continue
                            stats["funding_delta_count"] += 1
                            if stats["funding_delta_count"] > 2000000:
                                raise ResourceLimit("Funding-delta count guard reached")
                            stats["funding_delta_count_in_interval"] += int(inside)
                            stats["funding_sign_mismatches"] += int(amount != 0 and pos != 0 and rate != 0 and amount.is_signed() == (pos.is_signed() != rate.is_signed()))
                            addresses.add(owner); funding_users.add(owner)
                            counters["symbols"][coin] += 1
                            counters["funding_fields"].update(delta.keys())
                            if inside:
                                counters["interval_symbols"][coin] += 1
                            if selected is not None and owner in selected and inside:
                                funding.append({"ref": delta_ref, "event_time_ns": event_t, "block": height, "raw": delta})
                    else:
                        if variant == "LedgerUpdate":
                            delta = payload.get("delta") if isinstance(payload, dict) else None
                            subtype = delta.get("type") if isinstance(delta, dict) else None
                            if not isinstance(subtype, str):
                                problem(event_ref, "Missing LedgerUpdate delta type")
                            else:
                                ledger = stats["ledger_subtypes"].setdefault(subtype, {"count": 0, "fields": {}, "currency_values": {}, "example": {"ref": event_ref, "payload": payload, "time": event["time"]}})
                                ledger["count"] += 1
                                for field in delta:
                                    ledger["fields"][field] = ledger["fields"].get(field, 0) + 1
                                for field in ("token", "feeToken", "coin"):
                                    if isinstance(delta.get(field), str):
                                        label = field + ":" + delta[field]
                                        ledger["currency_values"][label] = ledger["currency_values"].get(label, 0) + 1
                        if variant not in {"LedgerUpdate", "CDeposit", "Delegation", "CWithdrawal", "ValidatorRewards"}:
                            stats["unknown_event_types"][variant] = stats["unknown_event_types"].get(variant, 0) + 1
                        users = explicit_accounts(payload)
                        addresses.update(users)
                        examples = stats["event_examples"].setdefault(variant, [])
                        if len(examples) < 2:
                            examples.append({"ref": event_ref, "payload": payload, "time": event["time"]})
                        if selected is not None and users.intersection(selected) and inside:
                            if len(misc) >= 10000:
                                raise ResourceLimit("Selected misc retention guard reached")
                            misc.append({"ref": event_ref, "event_time_ns": event_t, "raw": event})
            if len(addresses) > 1000000:
                raise ResourceLimit("Account-identity retention guard reached")
        stats["complete"] = True
    except (ResourceLimit, ValueError) as exc:
        stats["processing_stop"] = {"type": type(exc).__name__, "reason": str(exc)}
    stats.update({name: dict(counter) for name, counter in counters.items()})
    stats["distinct_accounts"] = len(addresses)
    stats["distinct_funding_accounts"] = len(funding_users)
    stats["decompressed_bytes"] = budget.state["processing_bytes"] - begin
    stats["block_sequence_sha256"] = sequence_hash.hexdigest()
    stats["event_coverage_utc"] = {"first": ns_utc(stats["event_time_min_ns"]), "last": ns_utc(stats["event_time_max_ns"])}
    return tuple(json_safe_exact_numbers(value) for value in (stats, fills, funding, misc))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("inventory", "sample-download", "offline-audit"))
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--profile")
    parser.add_argument("--prefix", action="append", help="One approved s3://bucket/prefix, repeatable")
    parser.add_argument("--continuation-token", help="Explicit continuation, only with one --prefix")
    args = parser.parse_args()
    args.output = args.output.resolve()
    if not args.output.is_relative_to(DEFAULT_OUTPUT.resolve()):
        parser.error("Generated evidence must remain under .local/s3-pilot/")
    if args.operation != "offline-audit" and not args.plan:
        parser.error("Live operations require --plan containing explicit user approval")
    if args.continuation_token and len(args.prefix or []) != 1:
        parser.error("A continuation token must have exactly one explicit prefix")
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "raw").mkdir(exist_ok=True)
    with (args.output / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        manifest_path = args.output / "manifest.json"
        manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else new_manifest()
        persist = lambda: save_json(manifest_path, manifest)
        persist()
        try:
            if args.operation == "inventory":
                inventory(args, manifest, persist)
            elif args.operation == "sample-download":
                download(args, manifest, persist)
            audit = offline_audit(args, manifest, persist)
            print(json.dumps({k: audit[k] for k in ("listed_objects", "downloaded_objects", "received_object_bytes", "blocker")}))
            return 0
        except Exception as exc:
            error = safe_error(exc)
            manifest["operations"].append({"at": utc_now(), "operation": args.operation, "status": "stopped", "error": error})
            manifest["blocker"] = f"{args.operation} stopped: {error['category']} ({error['exception_type']}, AWS code {error['aws_error_code']})."
            persist()
            manifest["latest_audit_run"] = {"status": "stopped", "at": utc_now(), "error": error}
            persist()
            if not (args.output / "audit.json").exists():
                preliminary_audit(args, manifest, persist)
            print(json.dumps(error), file=sys.stderr)
            return 2


"""Pure checks for explicitly normalized rows, not an archive-format parser."""

from collections import defaultdict
from decimal import Decimal, InvalidOperation, localcontext


def _pilot_decimal(value):
    if not isinstance(value, str):
        raise ValueError("decimal quantities must be strings, never binary floats")
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("invalid decimal quantity") from exc
    if not result.is_finite():
        raise ValueError("decimal quantities must be finite")
    return result


def _pilot_decimal_text(value):
    if value.is_zero():
        return "0"
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _pilot_time(value):
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError("timestamps must be integer milliseconds")
    return value


def position_transition(start_position, side, quantity):
    """Classify one execution using exact signed position arithmetic.

    The caller must establish that B means buying and A means selling in the
    inspected source schema. Quantities are decimal strings and must be positive.
    A reversal has both a closing portion and an opening portion; this does not
    define a training decision or group partial fills into orders.
    """
    start = _pilot_decimal(start_position)
    amount = _pilot_decimal(quantity)
    if side not in ("B", "A") or amount <= 0:
        raise ValueError("side must be B or A and execution quantity must be positive")
    change = amount if side == "B" else amount.copy_negate()
    lowest_exponent = min(start.as_tuple().exponent, amount.as_tuple().exponent)
    highest_digit = max(start.adjusted(), amount.adjusted(), 0)
    with localcontext() as context:
        context.prec = max(28, highest_digit - lowest_exponent + 3)
        end = start + change
        opposing = not start.is_zero() and start.is_signed() != change.is_signed()
        closing = min(start.copy_abs(), amount) if opposing else Decimal(0)
        opening = amount - closing
    if start.is_zero():
        category = "opening"
    elif not opposing:
        category = "increase"
    elif end.is_zero():
        category = "full_closure"
    elif amount < start.copy_abs():
        category = "partial_reduction"
    else:
        category = "reversal"
    return {
        "category": category,
        "closing_quantity": _pilot_decimal_text(closing),
        "opening_quantity": _pilot_decimal_text(opening),
        "resulting_position": _pilot_decimal_text(end),
    }


def check_positions(rows):
    """Check normalized fills in native order without repairing or inferring order.

    Each row requires account, symbol, start_position, side, quantity, time_ms
    and a source ref. Optional order is a tuple/list of documented integer order
    components. Optional event_id must be documented as uniquely identifying a
    fill within account/instrument, never merely an order ID or an assumed tid.
    All checks retain refs. Equal-time uncertainty and discontinuities prevent a
    series from claiming fully observed segments. Consistency is not completeness.
    """
    categories = ("opening", "increase", "partial_reduction", "full_closure", "reversal")
    counts = dict.fromkeys(categories, 0)
    counts.update(input_rows=0, checked_executions=0, invalid_rows=0,
                  definite_duplicates=0, possible_duplicates=0)
    checks, mismatches, duplicates, ambiguities = [], [], [], []
    groups, seen_ids, seen_payloads = defaultdict(list), {}, {}
    invalid_series = set()
    for index, source in enumerate(rows):
        counts["input_rows"] += 1
        ref = source.get("ref", {"native_index": index})
        try:
            account, symbol = source["account"], source["symbol"]
            if not isinstance(account, str) or not account or not isinstance(symbol, str) or not symbol:
                raise ValueError("account and symbol must be nonempty strings")
            key = (account, symbol)
            if "ref" not in source or ref is None:
                raise ValueError("a source ref is required")
            timestamp = _pilot_time(source["time_ms"])
            transition = position_transition(source["start_position"], source["side"], source["quantity"])
            start = _pilot_decimal_text(_pilot_decimal(source["start_position"]))
            amount = _pilot_decimal_text(_pilot_decimal(source["quantity"]))
            order = source.get("order")
            if order is not None:
                if not isinstance(order, (tuple, list)) or not order or any(not isinstance(v, int) or isinstance(v, bool) for v in order):
                    raise ValueError("documented order must be a nonempty integer tuple")
                order = tuple(order)
            event_id = source.get("event_id")
            if event_id is not None and (not isinstance(event_id, (str, int)) or isinstance(event_id, bool)):
                raise ValueError("documented event_id must be a string or integer")
        except (KeyError, ValueError) as exc:
            counts["invalid_rows"] += 1
            checks.append({"ref": ref, "native_index": index, "status": "invalid", "reason": str(exc)})
            if isinstance(source.get("account"), str) and isinstance(source.get("symbol"), str):
                invalid_series.add((source["account"], source["symbol"]))
            continue
        payload = (timestamp, start, source["side"], amount, order)
        duplicate_payload = {name: value for name, value in source.items() if name != "ref"}
        duplicate_payload.update(start_position=start, quantity=amount, order=order)
        identity = (key, event_id) if event_id is not None else None
        if identity is not None and identity in seen_ids:
            prior = seen_ids[identity]
            definite = prior[0] == duplicate_payload
            duplicates.append({"ref": ref, "duplicate_of": prior[1], "event_id": event_id,
                               "status": "definite" if definite else "conflicting_event_id"})
            if definite:
                counts["definite_duplicates"] += 1
                checks.append({"ref": ref, "native_index": index, "status": "duplicate", "duplicate_of": prior[1]})
                continue
            invalid_series.add(key)
            mismatches.append({"ref": ref, "previous_ref": prior[1], "kind": "conflicting_event_id"})
        elif identity is not None:
            seen_ids[identity] = (duplicate_payload, ref)
        possible_key = (key, payload)
        if event_id is None and possible_key in seen_payloads:
            counts["possible_duplicates"] += 1
            duplicates.append({"ref": ref, "duplicate_of": seen_payloads[possible_key], "status": "possible_not_removed"})
        seen_payloads.setdefault(possible_key, ref)
        row = {"ref": ref, "native_index": index, "time_ms": timestamp, "start_position": start,
               "order": order, **transition}
        groups[key].append(row)
        counts["checked_executions"] += 1
        counts[transition["category"]] += 1
        checks.append({"status": "checked", "account": account, "symbol": symbol, **row})
    series = []
    for (account, symbol), group in groups.items():
        unresolved = (account, symbol) in invalid_series
        ties = defaultdict(list)
        for row in group:
            ties[row["time_ms"]].append(row)
        for timestamp, tied in ties.items():
            orders = [row["order"] for row in tied]
            if len(tied) > 1 and (None in orders or len(set(orders)) != len(orders)):
                unresolved = True
                ambiguities.append({"account": account, "symbol": symbol, "time_ms": timestamp,
                                    "refs": [row["ref"] for row in tied], "kind": "equal_timestamp_order_unresolved"})
        completed, segment_started = 0, False
        previous = None
        for row in group:
            if previous is not None:
                if row["start_position"] != previous["resulting_position"]:
                    unresolved = True
                    mismatches.append({"ref": row["ref"], "previous_ref": previous["ref"], "kind": "position_discontinuity",
                                       "expected_start_position": previous["resulting_position"], "reported_start_position": row["start_position"]})
                if row["time_ms"] < previous["time_ms"] or (row["order"] is not None and previous["order"] is not None and row["order"] <= previous["order"]):
                    unresolved = True
                    ambiguities.append({"refs": [previous["ref"], row["ref"]], "kind": "native_order_conflicts_with_time_or_documented_order"})
            if row["category"] in ("full_closure", "reversal"):
                completed += int(segment_started)
                segment_started = False
            if row["category"] in ("opening", "reversal"):
                segment_started = True
            previous = row
        first, last = group[0], group[-1]
        series.append({"account": account, "symbol": symbol, "first_ref": first["ref"], "last_ref": last["ref"],
                       "native_refs": [row["ref"] for row in group], "first_reported_position": first["start_position"],
                       "left_truncated": first["start_position"] != "0", "last_implied_position": last["resulting_position"],
                       "still_open": last["resulting_position"] != "0", "observed_closed_segments": 0 if unresolved else completed,
                       "segment_scope": "Only supplied rows; source completeness remains unverified",
                       "continuity": "unresolved" if unresolved else "consistent_in_native_order"})
    counts["continuity_mismatches"] = sum(item["kind"] == "position_discontinuity" for item in mismatches)
    counts["equal_timestamp_ambiguities"] = sum(item["kind"] == "equal_timestamp_order_unresolved" for item in ambiguities)
    return {"counts": counts, "checks": checks, "mismatches": mismatches, "duplicates": duplicates,
            "ambiguities": ambiguities, "series": series, "ordering_policy": "native_order_preserved_no_repair",
            "limitation": "Only supplied executions are checked; idle open positions and missing account history are not inferred."}


def liquidation_role(account, liquidated_account, forced_type=None):
    """Attribute only an explicit liquidated-account identifier, not a price estimate."""
    if forced_type is not None:
        kind = str(forced_type).strip().lower()
        if kind in ("deleveraging", "adl", "auto_deleveraging"):
            return "deleveraging"
        if kind not in ("liquidation", "liquidated"):
            return "unresolved"
    if not account or not liquidated_account:
        return "unresolved"
    return "own" if account == liquidated_account else "counterparty"


def initial_state_status(anchor=None):
    """List required evidence without inventing an anchor or reconciling equity.

    A present value is only a supplied input, not proof of completeness or that
    its historical timing, units or margin semantics have been validated.
    """
    required = ("time_ms", "collateral_balances", "concurrent_positions", "positions_complete",
                "account_mode", "fees", "funding", "transfers", "historical_prices", "historical_margin_rules")
    supplied = {} if anchor is None else anchor
    missing = [name for name in required if supplied.get(name) is None or (name == "positions_complete" and supplied.get(name) is not True)]
    return {"status": "unresolved" if missing else "inputs_present_not_reconciled",
            "missing_inputs": missing, "reconciliation_attempted": False,
            "limitation": "Input presence does not establish historical completeness or independent price validation."}


def backward_observation(event_ms, observations):
    """Choose the latest eligible observation without interpolating or forward fill.

    Millisecond observation time must precede the event. When supplied,
    publication/availability time and bar end must also precede it. Missing
    historical availability is recorded, not treated as proof of timely access.
    Equal observation timestamps choose the first supplied record deterministically.
    """
    event_ms = _pilot_time(event_ms)
    eligible = []
    for observation in observations:
        timestamp = _pilot_time(observation["time_ms"])
        available = observation.get("available_ms")
        bar_end = observation.get("bar_end_ms")
        if available is not None:
            _pilot_time(available)
        if bar_end is not None:
            _pilot_time(bar_end)
        if timestamp <= event_ms and (available is None or available <= event_ms) and (bar_end is None or bar_end <= event_ms):
            eligible.append(observation)
    if not eligible:
        return None
    selected = max(eligible, key=lambda observation: observation["time_ms"])
    return {"observation": dict(selected), "ref": selected.get("ref"), "age_ms": event_ms - selected["time_ms"],
            "availability_known": selected.get("available_ms") is not None,
            "availability_note": "supplied publication time respected" if selected.get("available_ms") is not None else "historical availability not supplied"}


def analyze_selected_positions(node, market):
    """Audit observed native sequences without inventing account balances/order."""
    from collections import Counter, defaultdict
    rows, excluded, raw_duplicates = [], [], []
    accounts = {a: {"account": a, "fill_records": 0, "perpetual_fill_records": 0,
                    "spot_fill_records": 0, "unresolved_fill_records": 0, "symbols": set(),
                    "fees_by_token": defaultdict(Decimal), "fee_refs": defaultdict(list)}
                for a in node["selected_accounts"]}
    seen, order_groups, tid_groups, timestamp_groups = {}, defaultdict(list), defaultdict(list), defaultdict(list)
    known = set(market["summary"]["per_coin"])
    for entry in node["selected_fills"]:
        fill, account, ref = entry["fill"], entry["account"], entry["ref"]
        coin = fill["coin"]
        kind = "perpetual" if coin in known else "spot" if coin.startswith("@") or coin == "PURR/USDC" else "unresolved"
        a = accounts[account]
        a["fill_records"] += 1
        a[kind + "_fill_records"] += 1
        a["symbols"].add(coin)
        token = fill.get("feeToken") or "denomination_unresolved"
        a["fees_by_token"][token] += _pilot_decimal(fill["fee"])
        a["fee_refs"][token].append(ref)
        signature = (account, json.dumps(fill, sort_keys=True, separators=(",", ":")))
        if signature in seen:
            raw_duplicates.append({"ref": ref, "previous_ref": seen[signature], "status": "identical_payload_not_removed"})
        seen.setdefault(signature, ref)
        order_groups[(account, coin, fill.get("oid"))].append(ref)
        tid_groups[(account, coin, entry["block_time_ns"], fill.get("tid"))].append(ref)
        if kind != "perpetual":
            excluded.append({"ref": ref, "account": account, "symbol": coin, "reason": kind})
            continue
        timestamp_groups[(account, coin, fill["time"])].append(ref)
        rows.append({"account": account, "symbol": coin, "start_position": fill["startPosition"],
                     "side": fill["side"], "quantity": fill["sz"], "time_ms": fill["time"],
                     "order": [ref["block"], ref["event"]], "ref": ref})
    position = check_positions(rows)
    position["same_timestamp_groups"] = [{"account": a, "symbol": c, "time_ms": t, "refs": refs}
                                            for (a, c, t), refs in timestamp_groups.items() if len(refs) > 1]
    position["ordering_scope"] = "Block order and original event-array occurrence order, without repair. Event-array chronology is not independently guaranteed. Same-timestamp groups remain conditional on native occurrence order; tid and oid are not used for sorting."
    position["fully_observed_account_histories"] = 0
    position["conditional_closed_segments"] = sum(s["observed_closed_segments"] for s in position["series"])
    position["left_truncated_series"] = sum(s["left_truncated"] for s in position["series"])
    position["still_open_series"] = sum(s["still_open"] for s in position["series"])
    position["consistent_series"] = sum(s["continuity"] == "consistent_in_native_order" for s in position["series"])
    for a in accounts.values():
        a["symbols"] = sorted(a["symbols"])
    return {"selection_rule": "Five highest fill-record counts within the half-open interval, ties broken lexicographically by account ID; no profit/loss criterion. All instruments retained. This is an ingestion cohort, not a representative sample.",
            "accounts": list(accounts.values()), "positions": position, "excluded_from_perpetual_arithmetic": excluded,
            "identical_account_fill_payloads": raw_duplicates,
            "repeated_execution_identity_candidates": [{"account": a, "symbol": c, "block_time_ns": t, "tid": tid, "refs": refs}
                                                       for (a, c, t, tid), refs in tid_groups.items() if len(refs) > 1],
            "orders_with_multiple_fill_records": sum(len(refs) > 1 for refs in order_groups.values()),
            "partial_fill_order_examples": [{"account": a, "symbol": c, "oid": oid, "refs": refs}
                                             for (a, c, oid), refs in list(order_groups.items()) if len(refs) > 1][:10],
            "fee_policy": "Exact signed fee sums by explicit token; negative values are rebates. builderFee is already included in fee and is not added again. All spot fills are retained but excluded from perpetual position arithmetic.",
            "identifier_policy": "Historical asset-context coin names establish a contemporaneous perpetual-name match. Documented @index and PURR/USDC spot identifiers remain spot. Current meta/spotMeta are reference-only; historical token mappings, contract specifications and master/subaccount relationships remain unverified. Account IDs are never merged."}


def position_mismatch_diagnostics(position_analysis, node):
    from collections import defaultdict
    lookup = {(e['ref']['block'], e['ref']['event']): e for e in node['selected_fills']}
    per_coin, details = defaultdict(list), []
    for mismatch in position_analysis['positions']['mismatches']:
        if mismatch['kind'] != 'position_discontinuity':
            continue
        e = lookup[(mismatch['ref']['block'], mismatch['ref']['event'])]
        delta = _pilot_decimal(mismatch['reported_start_position']) - _pilot_decimal(mismatch['expected_start_position'])
        per_coin[e['fill']['coin']].append(abs(delta))
        details.append(dict(mismatch, account=e['account'], symbol=e['fill']['coin'], residual=str(delta)))
    return {'per_coin': {c: {'mismatches': len(v), 'min_absolute_residual': str(min(v)), 'max_absolute_residual': str(max(v))} for c, v in per_coin.items()},
            'details': details,
            'interpretation': 'Residuals are measured in native asset quantity units, not USD. Tiny decimal tails are consistent with numeric serialization effects, but that cause is not proven. No rounding, tolerance, reordering or source correction is applied; affected series remain unresolved.'}

"""Pure backward joins for already-decoded source caches; no archive I/O."""


def align_selected_market_contexts(selected_fills, observations_by_coin, market_summary, max_examples=20):
    """Return (JSON-safe summary, joins) without mutating the supplied caches.

    Match an exact coin name to the source's contemporaneous context universe.
    Join on source observation time <= exact block_time_ns. This describes a
    retrospective event-time match; absent publication/capture timestamps make
    live feature availability unverified. Never substitute a future observation
    or an earlier valid quote when the latest quote is invalid.
    """
    from bisect import bisect_left, bisect_right
    from collections import Counter
    from decimal import Decimal, InvalidOperation
    from datetime import datetime, timezone

    if not isinstance(max_examples, int) or isinstance(max_examples, bool) or max_examples < 1:
        raise ValueError("max_examples must be a positive integer")
    start_ns = int(market_summary["interval"]["start_ns"])
    end_ns = int(market_summary["interval"]["end_ns"])
    if end_ns <= start_ns:
        raise ValueError("market interval must be increasing")

    def ns_utc(ns):
        seconds, fraction = divmod(int(ns), 1000000000)
        return datetime.fromtimestamp(seconds, timezone.utc).strftime('%Y-%m-%dT%H:%M:%S') + ('.%09d' % fraction).rstrip('0').rstrip('.') + 'Z'

    def stats(values):
        if not values:
            return {"count": 0, "min_ns": None, "median_ns": None, "max_ns": None,
                    "min_ms": None, "median_ms": None, "max_ms": None}
        ordered = sorted(values)
        median = Decimal(ordered[(len(ordered) - 1) // 2] + ordered[len(ordered) // 2]) / 2
        return {"count": len(ordered), "min_ns": str(ordered[0]), "median_ns": format(median, 'f'),
                "max_ns": str(ordered[-1]), "min_ms": format(Decimal(ordered[0]) / 1000000, 'f'),
                "median_ms": format(median / 1000000, 'f'), "max_ms": format(Decimal(ordered[-1]) / 1000000, 'f')}

    def positive_quote(raw):
        try:
            value = Decimal(raw)
        except (InvalidOperation, TypeError, ValueError):
            return False, "not_decimal"
        if not value.is_finite():
            return False, "nonfinite"
        if value <= 0:
            return False, "zero" if value == 0 else "negative"
        return True, None

    def accumulator():
        return {"selected_fill_count": 0, "recognized_context_name_count": 0,
                "joined_count": 0, "unrecognized_name_count": 0,
                "missing_prior_context_count": 0, "outside_retained_interval_count": 0,
                "invalid_fill_time_count": 0, "ambiguous_latest_timestamp_count": 0,
                "same_event_and_observation_time_count": 0,
                "invalid_mark_count": 0, "invalid_oracle_count": 0,
                "valid_mark_and_oracle_count": 0, "unambiguous_valid_quote_count": 0,
                "availability_verified_count": 0, "age_above_60_seconds_count": 0,
                "_ages": [], "first_join": None, "last_join": None}

    indexed = {}
    for coin, observations in observations_by_coin.items():
        rows = sorted(observations, key=lambda row: (int(row["time_ns"]), row["ref"]["line"]))
        indexed[coin] = ([int(row["time_ns"]) for row in rows], rows)
    total = accumulator()
    by_account, by_coin, by_account_coin = {}, {}, {}
    joins, excluded_examples = [], []
    for record in selected_fills:
        account, coin = record["account"], record["fill"]["coin"]
        a = by_account.setdefault(account, accumulator())
        c = by_coin.setdefault(coin, accumulator())
        ac = by_account_coin.setdefault(account, {}).setdefault(coin, accumulator())
        buckets = [total, a, c, ac]
        for b in buckets:
            b["selected_fill_count"] += 1
        result = {"account": account, "coin": coin, "fill_ref": dict(record["ref"]),
                  "fill_time_ms": record["fill"].get("time"),
                  "availability_known": False, "market_capture_time_ns": None, "market_available_at_ns": None,
                  "usable_as_live_feature_verified": False}
        if coin not in indexed:
            result["status"] = "unrecognized_asset_context_name"
            for b in buckets:
                b["unrecognized_name_count"] += 1
            if len(excluded_examples) < max_examples:
                excluded_examples.append(result)
            continue
        for b in buckets:
            b["recognized_context_name_count"] += 1
        event_time = record.get("block_time_ns")
        if not isinstance(event_time, int) or isinstance(event_time, bool):
            result["status"] = "invalid_fill_block_time"
            for b in buckets:
                b["invalid_fill_time_count"] += 1
            if len(excluded_examples) < max_examples:
                excluded_examples.append(result)
            continue
        result["block_time_ns"] = str(event_time)
        result["block_time_utc"] = ns_utc(event_time)
        capture = record.get("capture_time_ns")
        result["fill_capture_time_ns"] = str(capture) if capture is not None else None
        if not start_ns <= event_time < end_ns:
            result["status"] = "outside_retained_market_interval"
            for b in buckets:
                b["outside_retained_interval_count"] += 1
            if len(excluded_examples) < max_examples:
                excluded_examples.append(result)
            continue
        times, rows = indexed[coin]
        index = bisect_right(times, event_time) - 1
        if index < 0:
            result["status"] = "no_preceding_observation"
            for b in buckets:
                b["missing_prior_context_count"] += 1
            if len(excluded_examples) < max_examples:
                excluded_examples.append(result)
            continue
        matched_time = times[index]
        first = bisect_left(times, matched_time)
        tied = rows[first:index + 1]
        # Keep every equal-time reference. The deterministic representative is
        # for inspection only and is not an assertion of within-time ordering.
        observation = tied[0]
        mark, oracle = observation["raw_fields"].get("mark_px"), observation["raw_fields"].get("oracle_px")
        mark_valid, mark_reason = positive_quote(mark)
        oracle_valid, oracle_reason = positive_quote(oracle)
        age = event_time - matched_time
        result.update({"status": "event_time_joined", "market_time_ns": str(matched_time),
                       "market_time_utc": ns_utc(matched_time), "market_ref": dict(observation["ref"]),
                       "market_candidate_refs": [dict(row["ref"]) for row in tied],
                       "latest_timestamp_candidate_count": len(tied),
                       "duplicate_timestamp_ambiguous": len(tied) > 1,
                       "same_event_and_observation_timestamp": matched_time == event_time,
                       "age_ns": str(age), "age_ms": format(Decimal(age) / 1000000, 'f'),
                       "mark_px": mark, "oracle_px": oracle,
                       "mark_valid": mark_valid, "oracle_valid": oracle_valid,
                       "invalid_mark_reason": mark_reason, "invalid_oracle_reason": oracle_reason,
                       "invalid_market_fields": dict(observation.get("invalid_fields", {})),
                       "quote_values_ambiguous": len({(row["raw_fields"].get("mark_px"), row["raw_fields"].get("oracle_px")) for row in tied}) > 1,
                       "numeric_quotes_usable_under_event_time_assumption": mark_valid and oracle_valid and len(tied) == 1})
        joins.append(result)
        for b in buckets:
            b["joined_count"] += 1
            b["_ages"].append(age)
            b["ambiguous_latest_timestamp_count"] += int(len(tied) > 1)
            b["same_event_and_observation_time_count"] += int(matched_time == event_time)
            b["invalid_mark_count"] += int(not mark_valid)
            b["invalid_oracle_count"] += int(not oracle_valid)
            b["valid_mark_and_oracle_count"] += int(mark_valid and oracle_valid)
            b["unambiguous_valid_quote_count"] += int(mark_valid and oracle_valid and len(tied) == 1)
            b["age_above_60_seconds_count"] += int(age > 60000000000)
            if b["first_join"] is None or event_time < int(b["first_join"]["block_time_ns"]):
                b["first_join"] = result
            if b["last_join"] is None or event_time > int(b["last_join"]["block_time_ns"]):
                b["last_join"] = result

    def finish(bucket):
        bucket["age"] = stats(bucket.pop("_ages"))
        recognized = bucket["recognized_context_name_count"]
        bucket["recognized_name_join_fraction"] = format(Decimal(bucket["joined_count"]) / recognized, 'f') if recognized else None
        return bucket

    finish(total)
    for bucket in by_account.values():
        finish(bucket)
    for bucket in by_coin.values():
        finish(bucket)
    for coins in by_account_coin.values():
        for bucket in coins.values():
            finish(bucket)

    cadence_by_coin, cadence_profiles, full_day_profiles = {}, {}, {}
    for coin, (times, rows) in sorted(indexed.items()):
        hour = [(t, row) for t, row in zip(times, rows) if start_ns <= t < end_ns]
        distinct = []
        for t, row in hour:
            if not distinct or t != distinct[-1][0]:
                distinct.append((t, row))
        gaps = [current[0] - previous[0] for previous, current in zip(distinct, distinct[1:])]
        prior = [row for t, row in zip(times, rows) if t < start_ns]
        full = market_summary.get("per_coin", {}).get(coin, {})
        full_cadence = full.get("cadence", {})
        hour_summary = {"row_count": len(hour), "unique_timestamps": len(distinct),
                        "gap": stats(gaps), "positive_gap_histogram_ns": {str(g): n for g, n in sorted(Counter(gaps).items())},
                        "gaps_above_60_seconds": sum(g > 60000000000 for g in gaps),
                        "first": {"time_ns": str(distinct[0][0]), "ref": dict(distinct[0][1]["ref"])} if distinct else None,
                        "last": {"time_ns": str(distinct[-1][0]), "ref": dict(distinct[-1][1]["ref"])} if distinct else None,
                        "prestart_anchor_ref": dict(prior[-1]["ref"]) if prior else None,
                        "end_boundary_distance_ns": str(end_ns - distinct[-1][0]) if distinct else None,
                        "end_boundary_note": "Time from last retained source observation to excluded interval end, not an observed gap or an imputed price"}
        day_summary = {"row_count": full.get("count"), "unique_timestamps": full.get("unique_timestamps"),
                       "first": full.get("first"), "last": full.get("last"),
                       "gap_min_ns": full_cadence.get("gap_min_ns"), "gap_median_ns": full_cadence.get("gap_median_ns"),
                       "gap_max_ns": full_cadence.get("gap_max_ns"),
                       "largest_gap_examples": full_cadence.get("largest_gap_examples", []),
                       "duplicate_timestamp_rows": full.get("duplicate_coin_timestamp_rows"),
                       "native_timestamp_reversals": full.get("native_timestamp_reversals"),
                       "invalid_numeric_fields": full.get("invalid_numeric_fields", {}),
                       "gap_histogram_available": False}
        cadence_by_coin[coin] = {"retained_hour": hour_summary, "full_day": day_summary}
        profile = (len(hour), hour_summary["gap"]["min_ns"], hour_summary["gap"]["median_ns"], hour_summary["gap"]["max_ns"])
        cadence_profiles.setdefault(profile, []).append(coin)
        day_profile = (day_summary["row_count"], day_summary["gap_min_ns"], day_summary["gap_median_ns"], day_summary["gap_max_ns"])
        full_day_profiles.setdefault(day_profile, []).append(coin)
    examples = []
    if joins:
        # Deterministic spread across time/input positions, plus youngest/oldest.
        indices = sorted({i * (len(joins) - 1) // max(1, max_examples - 1) for i in range(min(max_examples, len(joins)))})
        examples = [joins[i] for i in indices]
    youngest = min(joins, key=lambda row: int(row["age_ns"])) if joins else None
    oldest = max(joins, key=lambda row: int(row["age_ns"])) if joins else None
    summary = {"status": "complete_for_supplied_decoded_caches", "source_market_partial": bool(market_summary.get("partial")),
               "classification": "Exact name match to source asset-context symbols observed at or before the fill; unmatched names remain unclassified and are excluded",
               "join_rule": "latest source market time <= exact fill block_time_ns, within retained half-open interval",
               "assumption": "Retrospective source-event-time alignment only; source market capture/public availability times are absent",
               "availability_known": False, "available_at": None,
               "no_future_fallback": True, "invalid_latest_quote_policy": "retain and flag; never replace with an earlier quote",
               "duplicate_timestamp_policy": "retain candidate refs; deterministic first-source-row representative is ambiguous and not usable",
               "interval": {"start_ns": str(start_ns), "end_ns": str(end_ns), "end_exclusive": True},
               "totals": total, "by_account": by_account, "by_coin": by_coin, "by_account_coin": by_account_coin,
               "sampled_joins": examples, "youngest_join": youngest, "oldest_join": oldest,
               "excluded_examples": excluded_examples, "market_cadence": cadence_by_coin,
               "hour_cadence_profiles": [{"rows_per_coin": p[0], "gap_min_ns": p[1], "gap_median_ns": p[2], "gap_max_ns": p[3], "coins": coins} for p, coins in cadence_profiles.items()],
               "full_day_cadence_profiles": [{"rows_per_coin": p[0], "gap_min_ns": p[1], "gap_median_ns": p[2], "gap_max_ns": p[3], "coins": coins} for p, coins in full_day_profiles.items()],
               "gap_interpretation": "Observed spacing, not a promised schedule. Whole-day gap histogram is absent from cache; report its measured min/median/max and saved examples only."}
    return summary, joins

"""Pure capacity/bandwidth calculations; no I/O, network or archive decoding."""


def complete_budget_estimates(notes, manifest, node_cache, market_cache,
                              nominal_bytes=1000000000000, working_bytes=800000000000):
    """Return a new budget evidence object using completed decoded-cache counts.

    Estimates retain paired measured-day source mixes and apply one observed
    decompression ratio per stream. Low/median/high refer to compressed daily
    volume, not probability bounds or separately ranked decoded totals. No
    input is mutated. Decimal strings report calculations at 40-digit precision.
    """
    from copy import deepcopy
    from decimal import Decimal, localcontext

    if type(nominal_bytes) is not int or type(working_bytes) is not int or not 0 < working_bytes <= nominal_bytes:
        raise ValueError("Storage allocations must be positive whole bytes with working <= nominal")
    output = deepcopy(notes)
    download_by_key = {}
    for obj in manifest.get("downloads", []):
        if obj.get("status") == "complete":
            if obj["key"] in download_by_key:
                raise ValueError("Ambiguous completed download key")
            download_by_key[obj["key"]] = obj

    def positive_integer(value, label):
        if type(value) is not int or value <= 0:
            raise ValueError(label + " must be positive whole bytes")
        return value

    with localcontext() as context:
        context.prec = 40
        d = Decimal
        gib = d(2 ** 30)
        gb = d(10 ** 9)
        tib = d(2 ** 40)
        samples = {}
        specifications = (("fills", node_cache["fill_summary"], "key", "one hourly fill object"),
                          ("misc", node_cache["misc_summary"], "key", "one hourly misc-event object"),
                          ("asset_context", market_cache["summary"], "source_key", "one daily asset-context object"))
        for stream, summary, key_field, coverage in specifications:
            if stream == "asset_context":
                complete = summary.get("status") == "complete" and summary.get("partial") is False
            else:
                complete = summary.get("complete") is True
            if not complete:
                raise ValueError("Expansion requires a fully decoded stream: " + stream)
            key = summary[key_field]
            obj = download_by_key[key]
            if stream == "asset_context" and market_cache.get("source_sha256") != obj.get("sha256"):
                raise ValueError("Asset cache source hash differs from completed download")
            raw = positive_integer(obj["stored_bytes"], "stored_bytes")
            decoded = positive_integer(summary["decompressed_bytes"], "decompressed_bytes")
            samples[stream] = {
                "key": key, "source_uri": obj.get("source_uri"), "source_sha256": obj.get("sha256"),
                "raw_bytes": raw, "decoded_bytes": decoded,
                "decoded_to_raw_ratio": str(d(decoded) / d(raw)),
                "exact_ratio_numerator": decoded, "exact_ratio_denominator": raw,
                "sample_count": 1, "sample_coverage": coverage,
                "basis": "Complete decoded-byte count from cached scan; source object not reread by this calculation.",
            }

        fields = {"fills": "fills_bytes", "misc": "misc_bytes", "asset_context": "asset_context_bytes"}

        def extend_scenario(scenario):
            daily = scenario["daily"]
            raw = d(daily["combined_bytes"])
            raw_components = {stream: d(daily[field]) for stream, field in fields.items()}
            if raw <= 0 or any(value <= 0 for value in raw_components.values()) or sum(raw_components.values()) != raw:
                raise ValueError("Scenario stream sizes must be positive and sum to combined bytes")
            decoded_components = {
                stream: amount * d(samples[stream]["decoded_bytes"]) / d(samples[stream]["raw_bytes"])
                for stream, amount in raw_components.items()
            }
            decoded = sum(decoded_components.values())
            both = raw + decoded
            daily["decoded_bytes_by_stream_estimate"] = {key: str(value) for key, value in decoded_components.items()}
            daily["decoded_bytes_estimate"] = str(decoded)
            daily["decoded_decimal_gb_estimate"] = str(decoded / gb)
            daily["decoded_gib_estimate"] = str(decoded / gib)
            daily["weighted_decoded_to_raw_ratio_estimate"] = str(decoded / raw)
            daily["raw_plus_decoded_bytes_estimate"] = str(both)
            daily["raw_plus_decoded_decimal_gb_estimate"] = str(both / gb)
            daily["raw_plus_decoded_gib_estimate"] = str(both / gib)
            daily["ideal_average_mbps_to_acquire_each_day_within_one_hour"] = str(raw * 8 / d(3600 * 1000000))
            scenario["local_capacity"] = {}
            for name, allocation in (("nominal_1_TB", nominal_bytes), ("working_800_GB", working_bytes)):
                capacity = d(allocation)
                scenario["local_capacity"][name] = {
                    "capacity_bytes": str(allocation),
                    "compressed_raw_days": str(capacity / raw),
                    "compressed_raw_years_365_day": str(capacity / raw / 365),
                    "full_days_floor": int(capacity / raw),
                    "decoded_days": str(capacity / decoded),
                    "decoded_years_365_day": str(capacity / decoded / 365),
                    "decoded_full_days_floor": int(capacity / decoded),
                    "raw_plus_decoded_days": str(capacity / both),
                    "raw_plus_decoded_years_365_day": str(capacity / both / 365),
                    "raw_plus_decoded_full_days_floor": int(capacity / both),
                    "status": "Expansion scenario from one decoded object per stream. Excludes indexes, parser RAM, features, checkpoints, backups and extra scratch. Actual free disk capacity not checked.",
                }
            for horizon in scenario.get("horizons", {}).values():
                days = d(horizon["days"])
                if days <= 0:
                    raise ValueError("Horizon days must be positive")
                horizon.update({
                    "decoded_bytes_estimate": str(decoded * days),
                    "decoded_decimal_gb_estimate": str(decoded * days / gb),
                    "decoded_gib_estimate": str(decoded * days / gib),
                    "decoded_tib_estimate": str(decoded * days / tib),
                    "raw_plus_decoded_bytes_estimate": str(both * days),
                    "raw_plus_decoded_decimal_gb_estimate": str(both * days / gb),
                    "raw_plus_decoded_gib_estimate": str(both * days / gib),
                    "raw_plus_decoded_tib_estimate": str(both * days / tib),
                    "fits_working_allocation_raw_only": raw * days <= working_bytes,
                    "fits_working_allocation_raw_plus_decoded_estimate": both * days <= working_bytes,
                })

        for scenario in output["annualized_scenarios"].values():
            extend_scenario(scenario)
        for scenario in output.get("measured_day_scenarios", []):
            extend_scenario(scenario)
        output["observed_expansion"] = {
            "streams": samples,
            "calculation_precision_decimal_digits": 40,
            "method": "Daily decoded bytes = sum of each day's compressed stream bytes times that stream's exact sampled decoded/raw ratio. Repeated parsing passes are not additional stored decoded data.",
            "limits": "One decoded object per stream; node objects cover an hour while the asset-context object covers a day. Ratios may change with activity, schema, dates and compression. Mixed sample totals are not a representative daily compression ratio.",
        }
        output["processing_note"] = "Observed per-stream expansion ratios now support raw-plus-decoded storage scenarios. Streaming avoids retaining all decoded text. Feature/index sizes, peak parser RAM, repeated I/O and model training costs remain unmeasured."
        output["local_capacity_scenarios"] = "See measured-day and paired low/median/high scenarios for raw-only, decoded-only and raw-plus-all-decoded capacity. Low/median/high are ordered by compressed daily size; they are not statistical bounds."
        output["local_storage_only"].update({
            "nominal_capacity_bytes": nominal_bytes,
            "nominal_capacity_gib": str(d(nominal_bytes) / gib),
            "working_allocation_bytes": working_bytes,
            "working_allocation_gib": str(d(working_bytes) / gib),
            "headroom_bytes": nominal_bytes - working_bytes,
        })
        sample_bytes = sum(item["raw_bytes"] for item in samples.values())
        examples = []
        for mbps in (10, 100, 1000):
            bits_per_second = d(mbps * 1000000)
            bytes_per_hour = bits_per_second * 3600 / 8
            examples.append({
                "nominal_link_mbps": mbps,
                "ideal_one_hour_bytes": str(bytes_per_hour),
                "ideal_one_hour_decimal_gb": str(bytes_per_hour / gb),
                "ideal_one_hour_gib": str(bytes_per_hour / gib),
                "ideal_seconds_for_one_gib": str(gib * 8 / bits_per_second),
                "ideal_seconds_for_selected_three_object_raw_sample": str(d(sample_bytes) * 8 / bits_per_second),
            })
        output["theoretical_bandwidth"] = {
            "status": "Arithmetic only; actual link speed and sustained transfer throughput were not measured.",
            "units": "Mbps means 1,000,000 bits/second; 1 GiB means 1,073,741,824 bytes; one hour means 3,600 seconds.",
            "assumptions": "Continuous payload transfer at nominal rate, excluding protocol overhead, latency, request setup, contention, throttling, retries, disk limits and decoding. Capacities are ideal upper bounds and durations/minimum rates are ideal lower bounds.",
            "examples": examples,
            "one_gib_within_one_hour_minimum_payload_mbps": str(gib * 8 / d(3600 * 1000000)),
            "selected_three_object_raw_sample_bytes": sample_bytes,
            "selected_sample_composition": "One hourly fills file, one hourly misc file and one daily asset-context file, not three hourly files.",
            "selected_sample_within_one_hour_minimum_payload_mbps": str(d(sample_bytes) * 8 / d(3600 * 1000000)),
        }
    return output

"""Pure analysis of the already decoded pilot cache; never reads S3 or raw files."""
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation


def analyze_cash_and_checkpoints(node_cache):
    """Return observed token movements and funding/quantity consistency evidence.

    Zero event totals mean only no such event in this selected cache. No balance,
    equity, account mode, complete portfolio, or funding currency is inferred.
    """
    selected = list(node_cache["selected_accounts"])
    selected_set = set(selected)
    accounts = {}
    accumulators = {}
    issues = []
    selected_types = Counter()

    def number(value):
        value = Decimal(str(value))
        if not value.is_finite():
            raise ValueError("Non-finite amount")
        return value

    def source_lines(refs):
        return sorted({r["line"] for r in refs if "line" in r})

    for account in selected:
        accounts[account] = {
            "nonfunding_event_count": 0,
            "nonfunding_event_types": Counter(),
            "external_usdc_deposit": None,
            "account_class_transfer": None,
            "spot_token_movements": [],
            "unresolved_fee_events": [],
            "funding_checkpoints": {},
            "account_equity": None,
            "reconciliation_status": "Unresolved: no initial balances, complete account state or margin-mode history.",
        }
        accumulators[account] = {
            "deposits": [], "class_transfers": [],
            "spot": defaultdict(lambda: {"in": Decimal(0), "out": Decimal(0),
                                         "in_count": 0, "out_count": 0, "refs": []}),
        }

    # Count shared events once per selected account; roles never come from array order.
    for event in node_cache.get("selected_misc", []):
        ref = event.get("ref", {})
        inner = event.get("raw", {}).get("inner", {})
        if len(inner) != 1:
            issues.append({"kind": "unknown_outer_encoding", "ref": ref})
            continue
        outer, payload = next(iter(inner.items()))
        if outer != "LedgerUpdate":
            kind = outer
            involved = {payload.get("user")} & selected_set if isinstance(payload, dict) else set()
        else:
            delta = payload.get("delta", {})
            kind = delta.get("type", "missing_type")
            involved = set(payload.get("users", [])) & selected_set
            involved |= {delta.get("user"), delta.get("destination")} & selected_set
        selected_types[kind] += 1
        for account in involved:
            accounts[account]["nonfunding_event_count"] += 1
            accounts[account]["nonfunding_event_types"][kind] += 1
        if outer != "LedgerUpdate":
            issues.append({"kind": "selected_nonledger_semantics_not_posted", "variant": outer, "ref": ref})
            continue
        try:
            if kind == "spotTransfer":
                token = delta.get("token")
                sender, receiver = delta.get("user"), delta.get("destination")
                amount = number(delta["amount"])
                if not token or not sender or not receiver or amount < 0:
                    raise ValueError("Missing direction/token or negative gross amount")
                for account in involved:
                    if account not in (sender, receiver):
                        issues.append({"kind": "users_entry_has_no_explicit_transfer_role", "account": account, "ref": ref})
                        continue
                    rec = accumulators[account]["spot"][token]
                    if account == sender:
                        rec["out"] += amount
                        rec["out_count"] += 1
                    if account == receiver:
                        rec["in"] += amount
                        rec["in_count"] += 1
                    rec["refs"].append(ref)
                    for field in ("fee", "nativeTokenFee"):
                        if field in delta and number(delta[field]) != 0:
                            accounts[account]["unresolved_fee_events"].append({
                                "field": field, "raw_amount": delta[field],
                                "raw_feeToken": delta.get("feeToken"), "ref": ref,
                                "reason": "Fee denomination/allocation is not established; excluded from gross token-flow totals.",
                            })
            elif kind in ("deposit", "accountClassTransfer"):
                users = payload.get("users", [])
                if len(users) != 1 or users[0] not in selected_set:
                    raise ValueError("Expected one explicitly indexed selected account")
                amount = number(delta["usdc"])
                if amount < 0:
                    raise ValueError("Negative gross USDC amount")
                account = users[0]
                if kind == "deposit":
                    accumulators[account]["deposits"].append((amount, ref))
                else:
                    if type(delta.get("toPerp")) is not bool:
                        raise ValueError("Unknown account-class direction")
                    accumulators[account]["class_transfers"].append((amount, delta["toPerp"], ref))
            else:
                issues.append({"kind": "selected_subtype_not_posted", "variant": kind, "ref": ref})
        except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
            issues.append({"kind": "selected_event_not_posted", "variant": kind, "reason": str(exc), "ref": ref})

    for account in selected:
        result, acc = accounts[account], accumulators[account]
        result["nonfunding_event_types"] = dict(result["nonfunding_event_types"])
        if acc["deposits"]:
            result["external_usdc_deposit"] = {
                "count": len(acc["deposits"]), "currency": "USDC",
                "gross_in": str(sum((v for v, _ in acc["deposits"]), Decimal(0))),
                "source_lines": source_lines([r for _, r in acc["deposits"]]),
                "basis": "LedgerUpdate deposit, explicit usdc field and exactly one indexed account; official schema describes Arbitrum USDC bridge deposits.",
            }
        if acc["class_transfers"]:
            to_perp = sum((v for v, to, _ in acc["class_transfers"] if to), Decimal(0))
            to_spot = sum((v for v, to, _ in acc["class_transfers"] if not to), Decimal(0))
            result["account_class_transfer"] = {
                "count": len(acc["class_transfers"]), "currency": "USDC",
                "spot_to_perp": str(to_perp), "perp_to_spot": str(to_spot),
                "perp_book_change_from_class_transfers_only": str(to_perp - to_spot),
                "spot_book_change_from_class_transfers_only": str(to_spot - to_perp),
                "whole_account_external_cash_flow": "0",
                "source_lines": source_lines([r for _, _, r in acc["class_transfers"]]),
                "basis": "Internal movement between this account's spot and perp books, not new capital or whole-account withdrawal.",
            }
        for token, rec in sorted(acc["spot"].items()):
            result["spot_token_movements"].append({
                "raw_token_label": token, "incoming_count": rec["in_count"], "outgoing_count": rec["out_count"],
                "gross_in": str(rec["in"]), "gross_out": str(rec["out"]),
                "net_before_fees": str(rec["in"] - rec["out"]),
                "source_lines": source_lines(rec["refs"]),
                "basis": "Explicit amount in the named token, signed using user/destination. usdcValue is not posted as a separate USDC movement. Beneficial ownership of counterparties and historical token-ID mapping are unverified.",
            })

    first_fill = {}
    for fill in node_cache.get("selected_fills", []):
        first_fill.setdefault((fill["account"], fill["fill"]["coin"]), fill)
    checkpoints = defaultdict(list)
    for funding in node_cache.get("selected_funding", []):
        checkpoints[funding["raw"]["user"]].append(funding)
    all_checkpoint_counts = Counter()
    for account in selected:
        rows = checkpoints[account]
        counts, seen = Counter(), Counter()
        missing_coins, mismatch_examples, same_block_examples = [], [], []
        for row in rows:
            raw = row["raw"]
            coin = raw["coin"]
            seen[(row["event_time_ns"], coin)] += 1
            counts["funding_delta_count"] += 1
            try:
                anchor = number(raw["szi"])
                amount, rate = number(raw["funding_amount"]), number(raw["funding_rate"])
                expected_sign = -(anchor * rate)
                if amount != 0 and (expected_sign == 0 or (amount > 0) != (expected_sign > 0)):
                    counts["funding_sign_mismatches"] += 1
                fill = first_fill.get((account, coin))
                if fill is None:
                    counts["funded_coin_without_fill_in_selected_hour"] += 1
                    missing_coins.append(coin)
                    continue
                counts["funded_coin_with_selected_fill"] += 1
                start = number(fill["fill"]["startPosition"])
                block = fill["ref"]["block"]
                if block > row["block"]:
                    counts["first_fill_in_later_block"] += 1
                    key = "later_first_start_exact_match" if anchor == start else "later_first_start_mismatch"
                    counts[key] += 1
                    if anchor != start:
                        mismatch_examples.append({"coin": coin, "funding_szi": str(anchor), "first_start": str(start), "funding_ref": row["ref"], "fill_ref": fill["ref"]})
                elif block == row["block"]:
                    counts["first_fill_in_same_block"] += 1
                    counts["same_block_first_start_exact_match"] += int(anchor == start)
                    same_block_examples.append({"coin": coin, "funding_szi": str(anchor), "first_start": str(start), "matches_start": anchor == start, "funding_ref": row["ref"], "fill_ref": fill["ref"]})
                else:
                    counts["first_fill_before_funding_block"] += 1
            except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
                counts["malformed_funding_checkpoints"] += 1
                issues.append({"kind": "funding_checkpoint_not_interpreted", "ref": row.get("ref"), "reason": str(exc)})
        counts["duplicate_account_coin_time_deltas"] = sum(v - 1 for v in seen.values() if v > 1)
        for key in ("funding_sign_mismatches", "later_first_start_mismatch", "malformed_funding_checkpoints"):
            counts.setdefault(key, 0)
        all_checkpoint_counts.update(counts)
        accounts[account]["funding_checkpoints"] = {
            "counts": dict(counts),
            "event_times_ns": sorted({r["event_time_ns"] for r in rows}),
            "funded_coins_without_selected_fills": sorted(set(missing_coins)),
            "mismatch_examples": mismatch_examples[:5], "same_block_examples": same_block_examples[:5],
            "funding_currency": None, "funding_currency_total": None,
            "note": "Observed funding_amount has no currency field; no USDC total is asserted. szi is an independent observed checkpoint for present pairs, not complete account state. Same-block start matches do not prove universal cross-stream event ordering.",
        }

    census = node_cache.get("misc_summary", {}).get("ledger_subtypes", {})
    interpretation = {
        "accountClassTransfer": "Internal spot/perp USDC movement using toPerp; not external capital.",
        "spotTransfer": "Token amount and explicit sender/destination; usdcValue is valuation. Fees need denomination/allocation checks.",
        "subAccountTransfer": "Explicit user/destination USDC movement; consolidated owner cash flow depends on account hierarchy.",
        "cStakingTransfer": "Observed token and isDeposit describe staking/spot movement. May duplicate CDeposit/CWithdrawal representation; pair before posting.",
        "withdraw": "Arbitrum USDC withdrawal event; fee inclusion and lifecycle timing require explicit reconciliation before posting net debit.",
        "rewardsClaim": "Observed token amount, but wallet/book allocation still requires context.",
        "deposit": "USDC bridge deposit indexed to account; selected singleton users can be attributed.",
        "internalTransfer": "Explicit sender/destination perp USDC transfer; fee treatment must be verified.",
        "vaultWithdraw": "Use explicit user/vault roles and netWithdrawnUsd where validated; requestedUsd is not necessarily settled cash.",
        "vaultDeposit": "Moves wallet cash into a vault claim; do not assume users list ordering or treat as loss of total beneficial equity.",
        "deployGasAuction": "Token amount present; retained as a distinct protocol-charge event without guessed ledger allocation.",
        "accountActivationGas": "Token amount present; retained as a distinct protocol-charge event without guessed ledger allocation.",
        "vaultLeaderCommission": "Explicit user/usdc identifies commission, but complete account reconciliation remains unavailable.",
    }
    ledger_census = [{"subtype": name, "count": value["count"],
                     "observed_fields": sorted(value.get("fields", {})),
                     "currency_values": value.get("currency_values", {}),
                     "interpretation_status": interpretation.get(name, "Uninterpreted subtype; no cash-flow posting.")}
                    for name, value in sorted(census.items())]
    staking_examples = []
    stake = census.get("cStakingTransfer", {}).get("example", {})
    if stake:
        for outer in ("CDeposit", "CWithdrawal"):
            for example in node_cache.get("misc_summary", {}).get("event_examples", {}).get(outer, []):
                raw = example.get("payload", {})
                ledger = stake.get("payload", {})
                delta = ledger.get("delta", {})
                if (example.get("time") == stake.get("time")
                        and raw.get("user") in ledger.get("users", [])
                        and raw.get("amount") == delta.get("amount")):
                    staking_examples.append({"outer_variant": outer, "amount": raw["amount"],
                                             "ledger_token": delta.get("token"),
                                             "event_ref": example.get("ref"), "ledger_ref": stake.get("ref")})
    return {
        "scope": "Pure analysis of already decoded node-cache; no network, raw reads or manifest changes. Token flows are observed event totals, not account balances or a completed reconciliation.",
        "selected_account_count": len(selected),
        "selected_misc_count": len(node_cache.get("selected_misc", [])),
        "selected_misc_types": dict(selected_types),
        "selected_accounts": accounts,
        "checkpoint_totals": dict(all_checkpoint_counts),
        "ledger_census": ledger_census,
        "structurally_unknown_outer_types": node_cache.get("misc_summary", {}).get("unknown_event_types", {}),
        "unknown_ledger_subtypes": sorted(set(census) - set(interpretation)),
        "unposted_selected_events_or_issues": issues,
        "staking_treatment": {
            "selected_CDeposit_count": selected_types.get("CDeposit", 0),
            "selected_CWithdrawal_count": selected_types.get("CWithdrawal", 0),
            "meaning": "CDeposit transfers native token from spot into staking. CWithdrawal transfers from staking toward spot, with is_finalized distinguishing lifecycle state. These are not USDC bridge deposits/withdrawals.",
            "double_count_evidence_from_cached_examples": staking_examples,
            "rule": "Preserve both records and reconcile equivalent lifecycle representations before counting. Raw CDeposit/CWithdrawal amount alone does not explicitly name its denomination.",
        },
        "missing_accounting_state": [
            "Starting balances across perp, spot, staking, vault and subaccount books.",
            "Historical account abstraction, cross/isolated leverage settings, collateral allocations and applicable margin tables.",
            "Verified completeness of all account cash and position adjustments, including assets absent from fills or funding entries.",
            "Historical token mappings, fee denominations and authoritative state checkpoints for reconciliation.",
            "Market observation availability times and complete valuation inputs for margin/equity reconstruction.",
        ],
        "suspicious_assumptions_to_avoid": [
            "Counting a deposit followed by accountClassTransfer as two additions of external capital.",
            "Treating spotTransfer.usdcValue as an actual USDC movement or summing heterogeneous token quantities.",
            "Treating fills-only holdings as a complete portfolio: funding exposes coins with no selected fill.",
            "Treating the Funding funding_amount field as explicitly USDC-denominated when no currency field exists.",
            "Treating an empty unknown_event_types object as proof all observed fields/subtypes have fully verified accounting semantics.",
            "Counting CDeposit/CWithdrawal and equivalent cStakingTransfer ledger entries twice.",
            "Assigning an address's entity owner or treating transfers to system-looking addresses as externally withdrawn capital without evidence.",
            "Inferring zero balances, full account mode or margin state from absent records.",
        ],
        "sources": [
            "https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/nodes/l1-data-schemas",
            "https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/exchange-endpoint",
            "https://hyperliquid.gitbook.io/hyperliquid-docs/trading/funding",
            "https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint/perpetuals",
        ],
    }

def read_bounded_json(path, budget, expected_sha256=None, max_bytes=128 * MIB):
    size = path.stat().st_size
    if size > max_bytes:
        raise ResourceLimit("Derived evidence cache exceeds input guard")
    # Reserve the extra byte used to detect growth before making the read.
    budget.process(size + 1)
    with path.open("rb") as source:
        payload = source.read(size + 1)
    if len(payload) != size:
        raise ValueError("Evidence cache changed during read")
    digest = hashlib.sha256(payload).hexdigest()
    if expected_sha256 is not None and digest != expected_sha256:
        raise ValueError("Derived evidence cache hash mismatch")
    return json.loads(payload), digest


def cache_binding_matches(registry, source_hashes, start, end):
    return (registry.get("source_hashes") == source_hashes
            and registry.get("interval") == {"start_ns": start, "end_ns": end}
            and registry.get("schema_adapter_version") == OBSERVED_ADAPTER_VERSION
            and isinstance(registry.get("sha256"), str))


def load_observed_caches(args, manifest, persist):
    """Verify raw hashes, then reuse verified caches or make bounded full scans."""
    state = manifest["budgets"]["download"]
    budget = Budget(state, state["limits"], persist)
    completed = [d for d in manifest["downloads"] if d.get("status") == "complete"]
    source_hashes = {}
    for obj in completed:
        path = Path(obj["local_path"]).resolve()
        if not path.is_relative_to((args.output / "raw").resolve()):
            raise ValueError("Raw source must stay in the approved output directory")
        if path.stat().st_size != obj["stored_bytes"] or file_hash(path, budget) != obj["sha256"]:
            raise ValueError("Immutable source integrity check failed")
        source_hashes[obj["key"]] = obj["sha256"]
    start = iso_ns(manifest["selected_interval_utc"]["start"])
    end = iso_ns(manifest["selected_interval_utc"]["end_exclusive"])
    caches = {}
    for name in ("node", "market"):
        path = args.output / (name + "-cache.json")
        if not path.resolve().is_relative_to(args.output.resolve()):
            raise ValueError("Derived cache must stay in the approved output directory")
        registry = manifest.get(name + "_cache", {})
        if path.exists() and cache_binding_matches(registry, source_hashes, start, end):
            caches[name], digest = read_bounded_json(path, budget, registry["sha256"])
        else:
            if name == "node":
                fills_obj = next(d for d in completed if d["key"].startswith("node_fills_by_block/"))
                misc_obj = next(d for d in completed if d["key"].startswith("misc_events_by_block/"))
                fill_stats, _, _, _ = node_scan(fills_obj, budget, start, end)
                selected = sorted(fill_stats["accounts"], key=lambda a: (-fill_stats["accounts"][a], a))[:5]
                second, fills, _, _ = node_scan(fills_obj, budget, start, end, set(selected), collect_fills=True)
                misc_stats, _, funding, misc = node_scan(misc_obj, budget, start, end, set(selected))
                if not all(s["complete"] for s in (fill_stats, second, misc_stats)):
                    raise ResourceLimit("Node scan incomplete; consult the cumulative processing ledger")
                caches[name] = {"fill_summary": fill_stats, "selected_accounts": selected,
                                "fill_second_pass": {"complete": True, "decompressed_bytes": second["decompressed_bytes"]},
                                "selected_fills": fills, "misc_summary": misc_stats,
                                "selected_funding": funding, "selected_misc": misc}
            else:
                obj = next(d for d in completed if d["key"].startswith("asset_ctxs/"))
                before = state["processing_bytes"]
                summary, observations = audit_asset_contexts(iter_lz4_lines(Path(obj["local_path"]), budget), obj["key"], start, end)
                summary["decompressed_bytes"] = state["processing_bytes"] - before
                caches[name] = {"summary": summary, "observations": observations, "source_sha256": obj["sha256"]}
            save_json(path, caches[name])
            digest = file_hash(path, budget)
        manifest[name + "_cache"] = {"path": str(path), "sha256": digest, "source_hashes": source_hashes,
                                    "interval": {"start_ns": start, "end_ns": end},
                                    "schema_adapter_version": OBSERVED_ADAPTER_VERSION}
        persist()
    node, market = caches["node"], caches["market"]
    intervals = [node["fill_summary"]["interval"], node["misc_summary"]["interval"], market["summary"]["interval"]]
    if any(int(interval["start_ns"]) != start or int(interval["end_ns"]) != end for interval in intervals):
        raise ValueError("Cached observations have the wrong selected interval")
    if not node["fill_summary"]["complete"] or not node["misc_summary"]["complete"] or market["summary"]["partial"]:
        raise ValueError("Saved scan is partial; no completed-audit claim is allowed")
    notes_path = args.output / "budget-basis.json"
    notes = read_bounded_json(notes_path, budget)[0] if notes_path.exists() else None
    return node, market, notes


def offline_audit(args, manifest, persist):
    prefixes = {d["key"].split('/')[0] for d in manifest["downloads"] if d.get("status") == "complete"}
    if prefixes != {"node_fills_by_block", "misc_events_by_block", "asset_ctxs"}:
        return preliminary_audit(args, manifest, persist)
    node, market, notes = load_observed_caches(args, manifest, persist)
    position = analyze_selected_positions(node, market)
    position["mismatch_diagnostics"] = position_mismatch_diagnostics(position, node)
    cash = analyze_cash_and_checkpoints(node)
    alignment, joins = align_selected_market_contexts(node["selected_fills"], market["observations"], market["summary"])
    budget = complete_budget_estimates(notes, manifest, node, market) if notes else None
    fs, ms, cs = node["fill_summary"], node["misc_summary"], market["summary"]
    p = position["positions"]
    capabilities = {
        "account_linked_executions": {"status": "demonstrated in this sample", "finding": f"{fs['events_in_interval']} in-hour account-fill records; account identity, coin, side, quantity, price, startPosition, fee/token and order/trade IDs observed. Spot and perps are kept separate."},
        "position_continuity": {"status": "partially supported", "finding": f"{p['counts']['checked_executions']} selected perpetual fills; {p['consistent_series']}/{len(p['series'])} native sequences consistent at zero tolerance. {p['counts']['continuity_mismatches']} tiny residual mismatches retained; same-timestamp chronology and full history remain unverified."},
        "liquidation_roles": {"status": "demonstrated in this sample" if fs['liquidation_roles'].get('own', 0) else "unresolved", "finding": f"{fs['liquidation_roles'].get('own', 0)} fill annotations identify their owner as liquidated; {fs['liquidation_roles'].get('counterparty', 0)} identify a counterparty. These are fill-record counts, not distinct liquidation events, account counts or population frequencies."},
        "initial_equity_and_cash_movements": {"status": "partially supported", "finding": "Explicit funding and ledger movements exist, including asset-denominated transfers. Funding provides position checkpoints but no complete initial collateral/equity anchor; equity reconciliation is not possible."},
        "historical_margin_inputs": {"status": "unresolved", "finding": "Historical account mode, complete balances/positions, margin rules and instrument specifications are missing. No maintenance margin, margin buffer or liquidation distance is reproduced."},
        "market_overlap_and_timing": {"status": "partially supported", "finding": f"{alignment['totals']['joined_count']} selected perpetual fills match preceding mark/oracle contexts. In-hour cadence is one minute; source publication/capture time is absent, so live feature availability is unverified."},
    }
    metadata_cost = Decimal(0)
    attempted = []
    for op in manifest["operations"]:
        if op.get("stage") != "metadata" or op.get("status") != "attempted":
            continue
        region = manifest["regions"].get(op["parameters"].get("Bucket"))
        rate = Decimal("0.0000004") if op["operation"] == "HeadBucket" else Decimal("0.0000047" if region == "ap-northeast-1" else "0.000005")
        metadata_cost += rate
        attempted.append({"operation": op["operation"], "region": region, "usd_rate": str(rate)})
    manifest["metadata_cost_estimate"] = {"request_only_usd": str(metadata_cost), "attempt_count": len(attempted), "basis": "Conservative charge for every observed wire attempt; HEAD uses the higher regional GET rate. Metadata transfer/error bytes and taxes not measured. No free allowance assumed."}
    manifest["source_content_inspected"] = True
    manifest["selected_interval_utc"]["status"] = "Observed overlapping source timestamps; end exclusive"
    manifest["blocker"] = "Pilot complete. Training-data decision remains blocked by missing initial account equity, historical account mode/margin inputs, precision/order uncertainty and unverified history completeness."
    manifest["latest_audit_run"] = {"status": "complete", "at": utc_now(), "raw_hashes_verified": True, "network_used": False}
    manifest["live_checks_completed"] = ["Approved bounded Requester Pays metadata listing", "Three exact conditional GETs", "Raw SHA-256 integrity", "Bounded LZ4/JSONL/CSV decoding", "Native position continuity and explicit liquidation roles", "Funding/ledger field census", "Backward event-time market joins", "Public current meta/spotMeta identifier reference"]
    manifest["live_checks_not_yet_authorized"] = ["Any larger object download beyond the approved plan"]
    manifest["live_checks_untested"] = ["Historical equity reconciliation", "Historical margin reconstruction", "Public market availability timing", "Representative cohort and long forecast support", "Other archive schemas and full order books", "Historical state snapshots or replay"]
    manifest["implementation"] = {"script": "scripts/s3_pilot.py", "script_sha256": file_hash(Path(__file__)), "python_version": sys.version.split()[0]}
    for obj in manifest["downloads"]:
        summary = fs if obj["key"] == fs["key"] else ms if obj["key"] == ms["key"] else cs
        if summary is cs:
            first = min(v["first"]["time_ns"] for v in cs["per_coin"].values())
            last = max(v["last"]["time_ns"] for v in cs["per_coin"].values())
            coverage = {"first": ns_utc(int(first)), "last": ns_utc(int(last))}
        else:
            coverage = summary["event_coverage_utc"]
        obj["event_time_coverage"] = coverage
        obj["decompressed_bytes"] = summary["decompressed_bytes"]
    audit = {"generated_at": utc_now(), "evidence_kind": "Observed official S3 objects and calculated checks; synthetic tests reported separately",
             "capabilities": capabilities, "listed_objects": len({(o["bucket"], o["key"]) for o in manifest["objects"]}),
             "metadata_http_attempts": manifest["budgets"]["metadata"]["requests"], "downloaded_objects": len(manifest["downloads"]),
             "received_object_bytes": manifest["budgets"]["download"]["received_bytes"],
             "reserved_transfer_bytes": manifest["budgets"]["download"]["reserved_transfer_bytes"],
             "processing_bytes": manifest["budgets"]["download"]["processing_bytes"],
             "processing_definition": "Cumulative raw copying/hashing, decoded bytes from every pass and serialized cache input bytes. This is not retained dataset size, peak RAM or CPU time.",
             "interval": manifest["selected_interval_utc"], "source_objects": manifest["downloads"],
             "source_census": {"fills": fs, "misc": ms, "market": cs}, "account_analysis": position,
             "cash_and_state": cash, "market_alignment": alignment, "market_join_checks": joins,
             "initial_state": initial_state_status(), "budget_estimates": budget,
             "metadata_cost_estimate": manifest["metadata_cost_estimate"],
             "offline_validation": manifest.get("offline_validation", {}), "blocker": manifest["blocker"],
             "next_data_decision": "Obtain a historically valid account-state anchor and numerical/margin semantics, then assess a broader cohort and coverage. A measured complete day near 1 GiB is a concrete larger ingestion pilot, requiring a new explicitly approved plan under the original spending limits.",
             "limitations": ["Internal consistency does not prove complete history or exchange authenticity.", "All whole archive objects are downloaded before account filtering.", "Current metadata cannot establish historical balances, account mode, token mapping or margin rules.", "No candles, full L2 data, replay or training run is included.", "A source-hour and a one-hour transfer window are different quantities."]}
    save_json(args.output / "audit.json", audit)
    write_completed_report(args.output / "report.md", audit, manifest)
    manifest["handoff"] = {name: {"path": str(args.output / name)} for name in ("report.md", "manifest.json", "audit.json")}
    persist()
    return audit


def write_completed_report(path, audit, manifest):
    # The detailed narrative below is a reviewed case study of these exact files.
    # Other approved intervals get a computed summary, never stale case-study claims.
    study_keys = {'node_fills_by_block/hourly/20250927/10.lz4',
                  'misc_events_by_block/hourly/20250927/10.lz4', 'asset_ctxs/20250927.csv.lz4'}
    if ({o['key'] for o in audit['source_objects']} != study_keys
            or audit['interval']['start'] != '2025-09-27T10:00:00Z'
            or audit['interval']['end_exclusive'] != '2025-09-27T11:00:00Z'):
        decisions = '\n'.join(f"| {k} | {v['status']} | {v['finding']} |" for k, v in audit['capabilities'].items())
        path.write_text(f"# Official S3 audit\n\nGenerated {audit['generated_at']}. Interval: {json.dumps(audit['interval'])}. {audit['received_object_bytes']} received bytes. Full computed census, quantity checks, timing evidence and limitations are retained in audit.json; exact source identities and cumulative budgets are in manifest.json. This interval has no separately reviewed narrative case study.\n\n| Capability | Status | Finding |\n|---|---|---|\n{decisions}\n\n{audit['blocker']}\n")
        return
    fs, ms, cs = (audit['source_census'][k] for k in ('fills', 'misc', 'market'))
    account, cash, market = audit['account_analysis'], audit['cash_and_state'], audit['market_alignment']
    pos, counts = account['positions'], account['positions']['counts']
    refs = lambda r: f"{r['key']} line {r['line']}" + (f" block {r['block']} event {r['event']}" if 'block' in r else '')
    rows = '\n'.join(f"| `{o['source_uri']}` | {o['region']} | {o['stored_bytes']:,} | {o['decompressed_bytes']:,} |" for o in audit['source_objects'])
    capability_rows = '\n'.join(f"| {k.replace('_', ' ')} | {v['status']} | {v['finding']} |" for k, v in audit['capabilities'].items())
    account_rows = '\n'.join(f"| `{a['account']}` | {a['fill_records']:,} | {a['perpetual_fill_records']:,} | {a['spot_fill_records']:,} | {len(a['symbols'])} |" for a in account['accounts'])
    first_mismatch = account['mismatch_diagnostics']['details'][0] if account['mismatch_diagnostics']['details'] else None
    failure_example = (f"For example, {refs(first_mismatch['ref'])} reports starting {first_mismatch['symbol']} quantity {first_mismatch['reported_start_position']} after the prior fill implies {first_mismatch['expected_start_position']}; residual {first_mismatch['residual']}." if first_mismatch else 'No strict quantity mismatch was observed.')
    ledger_rows = '\n'.join(f"| {kind} | {value['count']} | {', '.join(value['fields'])} |" for kind, value in ms['ledger_subtypes'].items())
    cp = cash['checkpoint_totals']
    age = market['totals']['age']
    join_rows = '\n'.join(f"| {j['coin']} | {j['block_time_utc']} | {j['market_time_utc']} | {j['age_ms']} | {j['mark_px']} / {j['oracle_px']} | {j['fill_ref']['line']} / {j['market_ref']['line']} |" for j in market['sampled_joins'][:5])
    source_notes = manifest.get('documentation_review', {}).get('sources', [])
    doc_rows = '\n'.join(f"- [{s['id']}]({s['url']}): {s['status']}." for s in source_notes)
    text = f"""# Official S3 feasibility audit and local storage budget

Generated {audit['generated_at']}. The bounded pilot is complete. Account-linked executions, non-trade movements and overlapping mark/oracle observations are present. Complete historical equity and margin reconstruction remain unresolved. Internal consistency does not prove complete history or exchange authenticity; this is not a training-readiness claim.

## Acquisition and coverage

The approved pilot made {audit['metadata_http_attempts']} metadata HTTP attempts out of 100, returned {audit['listed_objects']} unique object keys and downloaded three exact objects in three GET attempts with no retry. Object bodies received and transfer reservations both total {audit['received_object_bytes']:,} bytes, or {audit['received_object_bytes']/MIB:.2f} MiB. The client used the approved local profile without recording credentials. Source storage remains with the archive owner; all retained copies are local. Metadata response bytes were not measured.

| Retrieved object | Region | Stored/transferred bytes | Fully decoded bytes, one pass |
|---|---|---:|---:|
{rows}

The nominal interval is [2025-09-27 10:00:00, 11:00:00) UTC. Fills and misc files each contain {fs['blocks']:,} blocks, from {fs['first_block']['number']} through {fs['last_block']['number']}; their block-sequence/time SHA-256 values match: {fs['block_sequence_sha256'] == ms['block_sequence_sha256']}. No missing block numbers or native block reversals were found. This checks the two supplied files, not upstream completeness. The fills file contains {fs['events']:,} records with {fs['before_interval_events']} just before the interval, leaving {fs['events_in_interval']:,} inside. It covers {fs['event_coverage_utc']['first']} through {fs['event_coverage_utc']['last']}; misc events cover {ms['event_coverage_utc']['first']} through {ms['event_coverage_utc']['last']}. Empty block counts are {fs['empty_blocks']:,} for fills and {ms['empty_blocks']:,} for misc.

There are {fs['distinct_accounts']:,} distinct fill accounts and {len(fs['symbols'])} fill symbols in the file. These are account-side fill records, not unique market trades, orders or model examples. Misc contains {ms['events']:,} outer events, including one funding batch with {ms['funding_delta_count']:,} account/instrument deltas for {ms['distinct_funding_accounts']:,} accounts and {len(ms['symbols'])} funding instruments. Its explicit recognized account fields identify {ms['distinct_accounts']:,} addresses; validator tuple identities are not included in that count. Market CSV contains {cs['data_rows_seen']:,} observations over {cs['coin_count']} coins, with {cs['interval_rows']:,} rows inside the hour. Each stream completed decoding; malformed counts are fills {fs['malformed_records']}, misc {ms['malformed_records']} and CSV {cs['malformed_rows']}. Unknown outer misc variants: {json.dumps(ms['unknown_event_types'])}. Ledger subtype semantics are separately limited below.

The one-pass decoded total is {sum(o['decompressed_bytes'] for o in audit['source_objects']):,} bytes. Cumulative processing is {audit['processing_bytes']:,} bytes of the 2 GiB limit, including repeated scans, raw integrity checks and serialized cache reads. It is neither stored dataset size nor peak RAM. The largest observed misc line is {ms['max_line_bytes']:,} bytes because a funding batch occupies one line. The decoder bounds input/output chunks and line size; the parser explicitly permits this inspected 64 MiB line ceiling. Raw bytes stay unchanged. Manifest records exact keys, retrieval/upload times, ETags, nullable versions, SHA-256 values, parameters and sanitized failures. Multipart ETags are not content hashes.

Listings were explicit bounded pages. The 901 keys span several sources and dates; they are not a continuous dataset. Directory prefixes do not count as object bodies. First sorted leads observed are market_data 2023-04-15, asset_ctxs 2023-05-20, node_trades 2025-03-22, node_fills 2025-05-25, node_fills_by_block 2025-07-27 and misc_events_by_block 2025-09-27. Legacy formats were not downloaded or parsed. All broad objects must be downloaded before wallet filtering; five selected accounts do not reduce network volume. A daily context object was needed to inspect one hour.

## Capability decisions

| Capability | Status | Evidence |
|---|---|---|
{capability_rows}

## Observed schemas and identity

Fill envelopes contain local_time, block_time, block_number and events. Each observed fill is an account/address paired with coin, px, sz, side, time, startPosition, dir, closedPnl, hash, oid, crossed, fee, tid, feeToken and twapId. Optional cloid, builderFee, builder and liquidation fields are counted in audit.json. B/A is the execution side; crossed means taker status, not margin mode. closedPnl is an outcome and is not treated as information available before entry. Fee sums preserve explicit token denominations and signed rebates; builderFee is already included in fee and is not added again. Repeated order IDs can describe legitimate partial fills.

Spot @index identifiers and PURR/USDC are kept separate from perpetual arithmetic. Contemporaneous asset-context coin names support exact perpetual-name matches. Current public meta and spotMeta responses were fetched solely as identifier references; they cannot certify historical token/index mappings, account mode or contract specifications. Exact account addresses are preserved. Master/subaccount links remain unverified and no addresses are merged. The observed subAccountTransfer variant gives transfer endpoints, not a complete historical ownership map. [Info endpoint](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint).

## Selected-account position checks

Selection ranks accounts by descending in-hour fill count, then lexicographic account ID, taking five. It uses no later profit/loss criterion. All instruments remain in the retained records. This activity-biased cohort tests ingestion and does not establish representative risk outcomes.

| Account | All fills | Perpetual fills | Spot fills retained separately | Symbols |
|---|---:|---:|---:|---:|
{account_rows}

Exact Decimal arithmetic with zero quantity tolerance checks {counts['checked_executions']:,} perpetual fills across {len(pos['series'])} account/instrument sequences. Results: {counts['opening']} openings, {counts['increase']:,} increases, {counts['partial_reduction']:,} partial reductions, {counts['full_closure']} full closures and {counts['reversal']} reversals, whose closing/opening portions are retained separately. No identical account-fill payload or repeated documented execution-identity candidate was found among the selected fills. {account['orders_with_multiple_fill_records']:,} account/instrument/order groups have multiple records; these are not discarded as duplicates. Training-example grouping remains undecided.

{pos['consistent_series']} of {len(pos['series'])} sequences are consistent in native occurrence order. The other {len(pos['series']) - pos['consistent_series']} contain {counts['continuity_mismatches']} strict discontinuities. Their absolute residuals range from 0.0000000001 to 0.0000000008 native asset units across eight coins. Decimal serialization is a plausible explanation, not a proven cause. No source value, tolerance or ordering was repaired. {failure_example} Full failure references and per-coin residual ranges are in audit.json.

All {pos['left_truncated_series']} sequences begin with nonzero reported positions and all {pos['still_open_series']} remain nonzero after their last supplied fill. {pos['conditional_closed_segments']} interior segments close through reversals within otherwise consistent native sequences, conditional on source occurrence order and the supplied history. These do not make whole-account histories fully observed. There are {len(pos['same_timestamp_groups'])} same-millisecond account/instrument groups. Block numbers and original event-array indices preserve native order, but an independent intra-block chronology guarantee was not established. The helper's unique occurrence indices are not proof that timestamp ambiguity is resolved. No order is inferred from tid/oid and no tie is reordered.

## Liquidations, cash and historical state

Across the full fills file, {fs['liquidation_roles'].get('own', 0)} annotated records explicitly name the fill owner as liquidated and {fs['liquidation_roles'].get('counterparty', 0)} name another affected account. The annotations contain liquidatedUser and markPx with a liquidation method. These are record counts, not numbers of unique liquidation incidents or a population rate. The direction census contains no separately labelled deleveraging fill in this sample; unsupported forced-event semantics remain separate. Annotation prices are not independently reconstructed liquidation thresholds. Role evidence includes source block/event references in audit.json.

Funding is a single batch of explicit per-account/per-instrument deltas, with user, coin, funding_amount, szi and funding_rate. It occurs at 10:00:00.021257816 UTC, not an hourly average inferred from market rates. All {ms['funding_delta_count']:,} deltas pass the observed payment-sign relation to signed position and rate, subject to zero values. The file does not explicitly name the settlement currency, so no asserted USDC total replaces that missing field. The market CSV funding column is not used as an account payment.

Among selected accounts, {cp['first_fill_in_later_block']} funded pairs first trade in a later block and {cp['later_first_start_exact_match']} exact starting quantities match the funding checkpoint. Another {cp['first_fill_in_same_block']} match same-block starts, which is consistency evidence rather than a cross-stream ordering guarantee. {cp['funded_coin_without_fill_in_selected_hour']} funded pairs never trade in the hour and still have exposure. Missing funding rows are not interpreted as zero positions. These checks do not erase later trajectory discontinuities or establish a complete portfolio.

The selected 70 non-funding events comprise 66 spot transfers, two explicit USDC deposits and two perp-to-spot class transfers. The deposits total 1,126,331.332876 USDC; later class transfers move the same total between account classes. Class transfers are not a second external deposit or a whole-account withdrawal. Transfer token amounts and directions are retained separately; usdcValue is valuation, not USDC cash. Empty feeToken with a nonzero nativeTokenFee leaves fee denomination unresolved. No fees, transfers or valuations are silently added into a fabricated equity total.

| Full-file LedgerUpdate subtype | Events | Observed delta fields |
|---|---:|---|
{ledger_rows}

Other outer variants are CDeposit, CWithdrawal, Delegation and ValidatorRewards. These relate to staking, not automatically to trading collateral. A cached same-time, same-user, same-amount CWithdrawal/cStakingTransfer example shows why adding both records as separate cash flows can double count. The selected-account cash checker interprets only its three observed ledger subtypes; the full-file census is not a completed cash ledger. Field presence does not settle net/gross fee semantics for every variant. [L1 schemas](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/nodes/l1-data-schemas).

No usable initial collateral/balance snapshot, historical account mode, complete concurrent portfolio or independently verified ending equity is available. Funding szi is a position checkpoint, not an equity anchor. Equity reconciliation was not attempted because its inputs are absent. For an observed fill or position checkpoint, quantity and price permit an explicitly timestamped notional under the contract-unit assumption; account equity, maintenance requirement, margin buffer and liquidation distance remain unresolved. Historical margin schedules, instrument specifications and all relevant independent prices/state are required. Current API state and node software snapshot support cannot establish a historical account snapshot. No node or state replay was started.

## Market overlap and timing

Fill time is integer Unix milliseconds. Every observed fill agrees with its block_time truncated to milliseconds; this supports interpreting zone-less node ISO timestamps as UTC. Block/local timestamps preserve nanoseconds. The observed fill capture lag ranges from {fs['capture_lag_min_ns']} to {fs['capture_lag_max_ns']} ns; it is recorder timing, not proof of public availability. S3 LastModified is upload time. The context file was uploaded days after its observations.

The CSV header is {', '.join(cs['header'])}. All 213 coins have 60 minute-spaced observations inside the hour. Across the full day, distinct-timestamp gaps are generally 60 seconds with observed extremes 16 and 104 seconds; BTC's 104-second gap spans 09:27:00 to 09:28:44 UTC. APEX begins at 06:29 UTC with 1,051 rows; 212 other coins have 1,440 rows. There are no duplicate coin/timestamp rows or native reversals. Zero mid, impact bid and impact ask prices each occur 50,400 times across the day and are flagged unusable; mark and oracle validity is checked separately.

All {market['totals']['joined_count']:,} selected perpetual fills over 177 recognized coins match the latest preceding context at exact block nanoseconds. No future observation is used and an invalid latest quote would not be replaced by an earlier valid one. Observed ages are {age['min_ms']} ms minimum, {age['median_ms']} ms median and {age['max_ms']} ms maximum. No selected match has an invalid mark/oracle, duplicate latest timestamp or age above 60 seconds. The 13,185 spot fills have no matching asset context and are excluded. Source row references for every calculated join are in audit.json.

| Coin | Event UTC | Prior observation UTC | Age ms | Mark / oracle | Fill / CSV source lines |
|---|---|---|---:|---|---|
{join_rows}

Market capture/publication time is absent, so zero joins have verified live information availability. Mark/oracle observations are source observations independent of a position-snapshot valuation, but they are not independent feeds proving exchange authenticity. Minute-resolution retrospective exposure and price joins are supported under this timing assumption. Subsecond price paths, live entry-time features and days/months of forecast follow-up are not established. No interpolation, bar-close leakage, hidden zero filling or final-PnL entry feature is used.
"""
    budget = audit['budget_estimates']
    if budget:
        scenarios = budget['annualized_scenarios']
        budget_rows = []
        for label, scenario in scenarios.items():
            day, year, five = scenario['daily'], scenario['horizons']['one_year_run_rate'], scenario['horizons']['five_year_hypothetical']
            capacity = scenario['local_capacity']['working_800_GB']
            budget_rows.append(f"| {label.replace('_measured_day', '')} | {Decimal(day['combined_bytes'])/10**9:.3f} | {Decimal(year['decimal_gb']):.0f} | ${Decimal(year['acquisition_cost_usd_binary_assumption']):.2f} | {Decimal(five['decimal_gb'])/1000:.2f} | ${Decimal(five['acquisition_cost_usd_binary_assumption']):.2f} | {capacity['full_days_floor']} | {capacity['raw_plus_decoded_full_days_floor']} |")
        text += f"""
## Local 1 TB storage and acquisition budget

Only fills, misc and compact asset contexts are priced. Full order books, replicas, historical state, indexes and training features are excluded. Four complete key-days were measured: 2025-09-28, 2026-01-15, 2026-07-15 and 2026-09-06, each with 24 fill objects, 24 misc objects and one daily context object. The first startup day is excluded from daily-rate extrapolation. The dates are a small non-random sample; low/median/high are measured-day scenarios, not statistical bounds or a complete annual inventory. The median averages the middle two days and their paired source mixes.

| Daily scenario | Raw GB/day | Raw GB/365 days | One-pass acquisition/year | Raw TB/1,825 days | Hypothetical acquisition/5 years | Raw days in 800 GB | Raw + decoded days in 800 GB |
|---|---:|---:|---:|---:|---:|---:|---:|
{chr(10).join(budget_rows)}

Disk units are decimal: 1 TB = 1,000,000,000,000 bytes. This assumes 800 GB allocated to raw data and 200 GB reserved for working space; actual free space was not inspected. At these rates, raw-only capacity is 1.9 to 3.1 years with that headroom, or 2.4 to 3.9 years if the entire nominal drive were filled. A compressed year fits comfortably. Five hypothetical years require 1.29 to 2.10 TB before working space or backups, so they do not fit this drive.

Measured expansion is 4.8842 times for fills, 4.7417 times for misc and 3.1614 times for contexts, based on one inspected object per stream. Applying each ratio to its stream gives about 1.24 to 2.03 TB of decoded text per annualized year, plus the compressed originals. Thus raw plus all decoded text fits only 119 to 195 days in the 800 GB allocation. Keep immutable LZ4 originals, stream one day or a bounded batch, and retain compact derived outputs only as needed. Sorting should be partitioned by date/account; feature size, indexes, peak parser RAM and training compute need separate benchmarks. No derived-format compression saving has been assumed.

There is no AWS storage rental for copies kept on your HPC or Mac Studio. Requester Pays charges acquisition requests and downloads; the source owner pays archive storage. Rates checked against official versioned catalogs are Tokyo egress $0.114/GB and Virginia $0.090/GB, with GET $0.00000037/$0.00000040 and LIST $0.0000047/$0.000005 respectively. The main estimate treats the catalog GB transfer unit as 2^30 bytes explicitly. Using decimal GB instead gives about $29 to $48 per annualized year and $146 to $239 per hypothetical five years. Allow roughly $50 for one year's one-pass acquisition at these measured rates, plus a separate reserve for any redownloads. A full second copy downloaded over the network approximately doubles acquisition cost; a local duplicate consumes disk instead. These are estimates, not bills. No free allowance, credits, tax, local ISP charge, metadata/error response traffic or compute cost is assumed. [AWS Requester Pays](https://docs.aws.amazon.com/AmazonS3/latest/userguide/RequesterPaysBuckets.html), [S3 pricing](https://aws.amazon.com/s3/pricing/), [Tokyo catalog](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonS3/20260831092225/ap-northeast-1/index.json), [Virginia catalog](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonS3/20260831092225/us-east-1/index.json), [Data transfer catalog](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AWSDataTransfer/20260831121448/index.json).

The current three-object acquisition estimate is about $0.00355 before metadata requests. Metadata request-only estimate is ${manifest['metadata_cost_estimate']['request_only_usd']}; unmeasured response bytes and taxes remain extra. Charged transfers may differ from received bytes. The original 256 MiB ceiling was your approved feasibility-pilot limit, not an economic or storage limit. Compression explains why this 34 MiB sample contains hundreds of thousands of records.

## Available history and one-hour transfer window

The candidate common date span is 2025-09-27 through 2026-09-06: 345 calendar days, with 344 context dates observed because 2026-07-08 is missing. Node directories extend through 2026-09-08, but the context stream ends earlier. Every node hour across that span was not inventoried. Therefore a complete one-year joint dataset is not yet established in these streams, and five years were not found under the requested prefixes. Earlier market-only history does not provide earlier account cash histories. The 1-year and 5-year rows above are annualized volume/cost scenarios, not claims that these periods can now be downloaded. [Historical-data availability](https://hyperliquid.gitbook.io/hyperliquid-docs/historical-data).

A source-hour already gives 197,170 in-hour fill records and one 211,086-delta funding batch, plus 12,780 minute observations. At the measured whole-day byte rates, 1 GiB of compressed data corresponds to roughly 22 to 37 source-hours, subject to hourly variation and daily context boundaries. Its one-pass transfer cost is roughly 9 to 11.4 cents under the binary-unit assumption, with tiny request charges; decimal-unit costing is slightly higher. A complete measured 2026-07-15 candidate has 49 objects and 1,148,621,868 bytes, or about 1.07 GiB, with estimated acquisition $0.122 to $0.131. No larger download has been made.

A one-hour wall-clock download window is a bandwidth question. Ideal 10, 100 and 1,000 Mbps links move 4.5, 45 and 450 GB per hour respectively before protocol overhead, per-request latency, contention, disk limits or decoding. Acquiring 1 GiB in an hour requires at least 2.386 Mbps payload throughput. The actual sustained link speed was not benchmarked, so these are arithmetic limits rather than promised transfer volumes. Source availability still limits obtainable history even on a fast connection.
"""
    text += f"""
## Validation and next data decision

Offline validation: {json.dumps(audit['offline_validation'], ensure_ascii=True)}. Synthetic fixtures cover resource enforcement, approval binding, retries/redirects, bounded decoding, decimal transitions, malformed schemas, liquidation roles, missing state, precise backward joins and storage arithmetic. They are separate from the downloaded observations above. Live checks completed: bounded inventory, conditional exact-object GETs, full source decoding, hashes, schema census, native quantity checks and retrospective joins. Historical equity/margin reconciliation, market-publication timing, other archive schemas, state replay, model training and long-horizon outcomes remain untested.

Before a training collection, obtain a historically valid balance/state anchor, historical account modes and instrument/margin rules, and resolve numerical precision plus ordering semantics. Validate broader dates and less active accounts, then measure labelled outcome coverage and derived-feature storage. A roughly 1 GiB full-day ingestion pilot is affordable and fits local storage, but increasing the original request/object/transfer/processing ceilings requires a new explicit approval under the original task. Its exact measured candidate can be reviewed without authorizing a year-long download. No cloud storage or service deployment is needed.

Reproduce offline with `.venv/bin/python -m unittest discover -s tests -v` and `.venv/bin/python scripts/s3_pilot.py offline-audit`. The audit verifies immutable raw hashes, reuses hash-bound decoded caches or rebuilds them within the remaining processing budget, and performs no AWS operation. Preserve the manifest and plans across reruns. Acquisition commands, approved keys and request parameters are in manifest.json and the two approved plans. No commit or push was made. The model, proposal and earlier GitHub account audit are unchanged.

The handoff files are report.md, manifest.json and audit.json in `.local/s3-pilot/`. The audit is intentionally detailed and includes per-check source references. Generated files and raw objects are ignored by Git.

## Primary documentation review

{doc_rows}

The requested reading-l1-data page was unavailable; the official node README provides related documentation. Documentation describes capabilities and leads, while the counts above come from inspected bytes. Current docs and metadata can differ from the historical format; the observed Funding batch is one concrete example. Node snapshot support is not evidence of a publicly accessible historical-state archive.
"""
    path.write_text(text)

if __name__ == "__main__":
    sys.exit(main())
