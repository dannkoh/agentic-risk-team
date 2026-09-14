"""Offline unit tests using tiny synthetic rows, never downloaded S3 evidence."""

import hashlib
import io
import json
import socket
import sys
import tempfile
import unittest

import lz4.frame
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import s3_pilot


def synthetic_fill(ref, start="0", side="B", quantity="1", time_ms=1000, **extra):
    return {"account": "synthetic-account", "symbol": "SYNTHETIC-PERP", "ref": ref,
            "start_position": start, "side": side, "quantity": quantity,
            "time_ms": time_ms, **extra}


def synthetic_metadata_plan(**extra):
    return {"kind": "metadata", "approved": True, "approval_reference": "synthetic test only",
            "profile": None, "credential_provider": "normal_sdk", "max_requests": 2,
            "output_directory": str(s3_pilot.DEFAULT_OUTPUT),
            "operations": ["HeadBucket", "ListObjectsV2"], "max_attempts_per_call": 2, **extra}


class PositionArithmeticTests(unittest.TestCase):
    def test_opening_addition_partial_close_and_full_close(self):
        cases = [
            ("0", "B", "0.1", "opening", "0", "0.1", "0.1"),
            ("0.1", "B", "0.2", "increase", "0", "0.2", "0.3"),
            ("0.3", "A", "0.1", "partial_reduction", "0.1", "0", "0.2"),
            ("0.2", "A", "0.2", "full_closure", "0.2", "0", "0"),
            ("-0.2", "A", "0.1", "increase", "0", "0.1", "-0.3"),
            ("-0.3", "B", "0.1", "partial_reduction", "0.1", "0", "-0.2"),
        ]
        for start, side, size, category, closing, opening, end in cases:
            with self.subTest(start=start, side=side, quantity=size):
                self.assertEqual(s3_pilot.position_transition(start, side, size), {
                    "category": category, "closing_quantity": closing,
                    "opening_quantity": opening, "resulting_position": end})

    def test_reversal_has_closing_and_opening_portions(self):
        for start, side, end in (("1.25", "A", "-0.75"), ("-1.25", "B", "0.75")):
            with self.subTest(start=start):
                result = s3_pilot.position_transition(start, side, "2")
                self.assertEqual(result, {"category": "reversal", "closing_quantity": "1.25",
                                          "opening_quantity": "0.75", "resulting_position": end})

    def test_decimal_precision_is_not_limited_to_default_context(self):
        result = s3_pilot.position_transition("123456789012345678901234567890.1", "B", "0.000000000000000000000000000001")
        self.assertEqual(result["resulting_position"], "123456789012345678901234567890.100000000000000000000000000001")

    def test_invalid_or_float_quantities_are_rejected(self):
        for start, side, size in (("0", "B", "NaN"), ("Infinity", "B", "1"), ("0", "X", "1"),
                                  ("0", "B", "0"), ("0", "B", "-1"), ("0", "B", 0.1)):
            with self.subTest(start=start, side=side, quantity=size):
                with self.assertRaises(ValueError):
                    s3_pilot.position_transition(start, side, size)


class PositionSequenceTests(unittest.TestCase):
    def test_partial_fills_share_order_id_and_are_not_duplicates(self):
        rows = [synthetic_fill("row-1", quantity="0.1", order_id="same-order", event_id="fill-1", order=(1, 0)),
                synthetic_fill("row-2", start="0.1", quantity="0.2", order_id="same-order", event_id="fill-2", order=(1, 1))]
        result = s3_pilot.check_positions(rows)
        self.assertEqual(result["counts"]["checked_executions"], 2)
        self.assertEqual(result["counts"]["definite_duplicates"], 0)
        self.assertEqual(result["counts"]["equal_timestamp_ambiguities"], 0)
        self.assertEqual(result["series"][0]["last_implied_position"], "0.3")
        self.assertEqual(result["series"][0]["continuity"], "consistent_in_native_order")

    def test_equal_timestamp_is_ambiguous_even_if_native_quantities_connect(self):
        rows = [synthetic_fill("row-1", tid=20), synthetic_fill("row-2", start="1", tid=10)]
        result = s3_pilot.check_positions(rows)
        self.assertEqual(result["counts"]["equal_timestamp_ambiguities"], 1)
        self.assertEqual(result["ambiguities"][0]["refs"], ["row-1", "row-2"])
        self.assertEqual(result["series"][0]["native_refs"], ["row-1", "row-2"])
        self.assertEqual(result["series"][0]["continuity"], "unresolved")

    def test_explicit_unique_fill_id_duplicate_is_retained_but_not_reapplied(self):
        rows = [synthetic_fill("first-copy", event_id="fill-1"),
                synthetic_fill("second-copy", event_id="fill-1"),
                synthetic_fill("next-fill", start="1", time_ms=2000, event_id="fill-2")]
        result = s3_pilot.check_positions(rows)
        self.assertEqual(result["counts"]["input_rows"], 3)
        self.assertEqual(result["counts"]["checked_executions"], 2)
        self.assertEqual(result["counts"]["definite_duplicates"], 1)
        self.assertEqual(result["duplicates"][0]["duplicate_of"], "first-copy")
        self.assertEqual(result["checks"][1]["status"], "duplicate")
        self.assertEqual(result["series"][0]["last_implied_position"], "2")

    def test_identical_economic_rows_without_unique_id_are_not_silently_removed(self):
        result = s3_pilot.check_positions([synthetic_fill("row-1"), synthetic_fill("row-2")])
        self.assertEqual(result["counts"]["checked_executions"], 2)
        self.assertEqual(result["counts"]["possible_duplicates"], 1)
        self.assertEqual(result["counts"]["continuity_mismatches"], 1)
        self.assertEqual(result["mismatches"][0]["ref"], "row-2")
        self.assertEqual(result["mismatches"][0]["previous_ref"], "row-1")

    def test_conflicting_unique_event_id_is_unresolved(self):
        rows = [synthetic_fill("row-1", event_id="same"),
                synthetic_fill("row-2", start="1", time_ms=2000, event_id="same")]
        result = s3_pilot.check_positions(rows)
        self.assertEqual(result["duplicates"][0]["status"], "conflicting_event_id")
        self.assertEqual(result["series"][0]["continuity"], "unresolved")

    def test_duplicate_id_with_different_fee_is_not_an_identical_record(self):
        rows = [synthetic_fill("row-1", event_id="same", fee="0.01"),
                synthetic_fill("row-2", event_id="same", fee="0.02")]
        result = s3_pilot.check_positions(rows)
        self.assertEqual(result["counts"]["definite_duplicates"], 0)
        self.assertEqual(result["duplicates"][0]["status"], "conflicting_event_id")
        self.assertEqual(result["series"][0]["continuity"], "unresolved")

    def test_native_order_conflict_is_reported_without_repair(self):
        rows = [synthetic_fill("later-native-first", start="1", time_ms=2000, order=(2, 0)),
                synthetic_fill("earlier-native-second", time_ms=1000, order=(1, 0))]
        result = s3_pilot.check_positions(rows)
        self.assertEqual(result["series"][0]["native_refs"], ["later-native-first", "earlier-native-second"])
        self.assertEqual(result["ambiguities"][0]["kind"], "native_order_conflicts_with_time_or_documented_order")

    def test_left_truncated_and_still_open_are_explicit(self):
        result = s3_pilot.check_positions([synthetic_fill("row-1", start="3", side="A", quantity="1")])
        series = result["series"][0]
        self.assertTrue(series["left_truncated"])
        self.assertTrue(series["still_open"])
        self.assertEqual(series["first_reported_position"], "3")
        self.assertEqual(series["observed_closed_segments"], 0)

    def test_all_action_counts_and_observed_closed_segment(self):
        rows = [synthetic_fill("open", quantity="2", time_ms=1000),
                synthetic_fill("increase", start="2", quantity="1", time_ms=2000),
                synthetic_fill("reduce", start="3", side="A", quantity="1", time_ms=3000),
                synthetic_fill("reverse", start="2", side="A", quantity="3", time_ms=4000),
                synthetic_fill("close", start="-1", time_ms=5000)]
        result = s3_pilot.check_positions(rows)
        for category in ("opening", "increase", "partial_reduction", "reversal", "full_closure"):
            self.assertEqual(result["counts"][category], 1)
        self.assertEqual(result["series"][0]["observed_closed_segments"], 2)
        self.assertIn("source completeness remains unverified", result["series"][0]["segment_scope"])
        self.assertFalse(result["series"][0]["still_open"])

    def test_missing_start_is_invalid_without_zero_assumption(self):
        row = synthetic_fill("missing-start")
        del row["start_position"]
        result = s3_pilot.check_positions([row])
        self.assertEqual(result["counts"]["invalid_rows"], 1)
        self.assertEqual(result["counts"]["opening"], 0)
        self.assertEqual(result["checks"][0]["ref"], "missing-start")
        self.assertEqual(result["series"], [])

    def test_empty_input_does_not_establish_zero_positions(self):
        result = s3_pilot.check_positions([])
        self.assertEqual(result["series"], [])
        self.assertEqual(result["counts"]["checked_executions"], 0)


class AttributionAndAccountTests(unittest.TestCase):
    def test_liquidation_counterparty_is_not_liquidated_owner(self):
        self.assertEqual(s3_pilot.liquidation_role("owner", "other"), "counterparty")
        self.assertEqual(s3_pilot.liquidation_role("owner", "owner"), "own")
        self.assertEqual(s3_pilot.liquidation_role("owner", None), "unresolved")
        self.assertEqual(s3_pilot.liquidation_role("owner", "owner", "deleveraging"), "deleveraging")
        self.assertEqual(s3_pilot.liquidation_role("owner", "owner", "unknown-forced-type"), "unresolved")

    def test_missing_initial_state_lists_inputs_without_reconciliation(self):
        result = s3_pilot.initial_state_status()
        self.assertEqual(result["status"], "unresolved")
        for name in ("collateral_balances", "concurrent_positions", "positions_complete", "account_mode", "funding", "transfers"):
            self.assertIn(name, result["missing_inputs"])
        self.assertFalse(result["reconciliation_attempted"])

    def test_empty_known_positions_do_not_replace_a_completeness_claim(self):
        result = s3_pilot.initial_state_status({"time_ms": 0, "concurrent_positions": [], "positions_complete": False})
        self.assertNotIn("time_ms", result["missing_inputs"])
        self.assertNotIn("concurrent_positions", result["missing_inputs"])
        self.assertIn("positions_complete", result["missing_inputs"])


class MarketTimingTests(unittest.TestCase):
    def test_backward_join_skips_future_observation_and_records_age(self):
        observations = [{"time_ms": 1200, "ref": "future"}, {"time_ms": 700, "ref": "preceding"},
                        {"time_ms": 100, "ref": "older"}]
        result = s3_pilot.backward_observation(1000, observations)
        self.assertEqual(result["ref"], "preceding")
        self.assertEqual(result["age_ms"], 300)
        self.assertFalse(result["availability_known"])

    def test_delayed_publication_and_unclosed_bar_are_not_available_early(self):
        observations = [{"time_ms": 950, "available_ms": 1200, "ref": "published-late"},
                        {"time_ms": 900, "bar_end_ms": 1500, "ref": "unclosed-bar"},
                        {"time_ms": 800, "available_ms": 850, "ref": "available"}]
        result = s3_pilot.backward_observation(1000, observations)
        self.assertEqual(result["ref"], "available")
        self.assertTrue(result["availability_known"])
        self.assertEqual(result["age_ms"], 200)

    def test_no_preceding_observation_is_unresolved(self):
        self.assertIsNone(s3_pilot.backward_observation(1000, [{"time_ms": 1001}]))
        self.assertIsNone(s3_pilot.backward_observation(1000, []))


class ResourceBudgetTests(unittest.TestCase):
    def make_budget(self, **changes):
        limits = {"requests": 3, "transfer_bytes": 12, "objects": 1, "processing_bytes": 12}
        limits.update(changes)
        return s3_pilot.Budget({}, limits)

    def test_every_wire_send_including_retry_consumes_request_ceiling(self):
        budget = self.make_budget(requests=2)
        aws = object.__new__(s3_pilot.S3)
        aws.plan = synthetic_metadata_plan()
        aws.budget, aws.reservation = budget, 0
        aws.parameters, aws.manifest = {"Bucket": "synthetic-bucket"}, s3_pilot.new_manifest()
        aws.persist, aws.stage = lambda: None, "metadata"
        for _ in range(2):
            aws.before_send(None, event_name="before-send.s3.ListObjectsV2")
        with self.assertRaises(s3_pilot.ResourceLimit):
            aws.before_send(None, event_name="before-send.s3.ListObjectsV2")
        self.assertEqual(budget.state["requests"], 2)
        self.assertEqual(len(aws.manifest["operations"]), 2)

    def test_saved_counters_survive_rerun_and_changed_limits_fail(self):
        budget = self.make_budget(requests=2)
        budget.request(6)
        restored_state = json.loads(json.dumps(budget.state))
        resumed = s3_pilot.Budget(restored_state, dict(budget.state["limits"]))
        resumed.request(6)
        with self.assertRaises(s3_pilot.ResourceLimit):
            resumed.request()
        changed = dict(budget.state["limits"], requests=3)
        with self.assertRaises(s3_pilot.ResourceLimit):
            s3_pilot.Budget(restored_state, changed)
        self.assertEqual(restored_state["requests"], 2)
        self.assertEqual(restored_state["reserved_transfer_bytes"], 12)

    def test_each_failed_or_retried_object_attempt_reserves_full_size(self):
        budget = self.make_budget(requests=3)
        budget.request(6)
        budget.request(6)
        with self.assertRaises(s3_pilot.ResourceLimit):
            budget.request(6)
        self.assertEqual(budget.state["requests"], 2)
        self.assertEqual(budget.state["reserved_transfer_bytes"], 12)
        self.assertEqual(budget.state["received_bytes"], 0)

    def test_object_and_processing_caps_do_not_reset_after_failure(self):
        budget = self.make_budget(processing_bytes=10)
        budget.start_object()
        with self.assertRaises(s3_pilot.ResourceLimit):
            budget.start_object()
        budget.process(7)
        budget.process(3)
        with self.assertRaises(s3_pilot.ResourceLimit):
            budget.process(1)
        self.assertEqual(budget.state["objects_started"], 1)
        self.assertEqual(budget.state["processing_bytes"], 10)

    def test_reservation_is_persisted_before_an_attempt_can_proceed(self):
        snapshots = []
        state = {}
        budget = s3_pilot.Budget(state, {"requests": 1, "transfer_bytes": 4},
                                lambda: snapshots.append(json.loads(json.dumps(state))))
        budget.request(4)
        self.assertEqual(snapshots[0]["requests"], 1)
        self.assertEqual(snapshots[0]["reserved_transfer_bytes"], 4)

    def test_copy_handles_short_chunks_without_confusing_them_with_eof(self):
        class SmallReads(io.BytesIO):
            def read(self, size=-1):
                return super().read(min(size, 2))
        raw = b"synthetic"
        destination = io.BytesIO()
        budget = self.make_budget()
        digest, received = s3_pilot.copy_bounded(SmallReads(raw), destination, len(raw), budget)
        self.assertEqual(destination.getvalue(), raw)
        self.assertEqual(digest, hashlib.sha256(raw).hexdigest())
        self.assertEqual(received, len(raw))
        self.assertEqual(budget.state["received_bytes"], len(raw))
        self.assertEqual(budget.state["processing_bytes"], len(raw))

    def test_copy_rejects_truncated_object_and_records_actual_bytes(self):
        destination = io.BytesIO()
        budget = self.make_budget()
        with self.assertRaisesRegex(ValueError, "shorter"):
            s3_pilot.copy_bounded(io.BytesIO(b"abc"), destination, 4, budget)
        self.assertEqual(destination.getvalue(), b"abc")
        self.assertEqual(budget.state["received_bytes"], 3)
        self.assertEqual(budget.state["processing_bytes"], 3)

    def test_copy_stops_processing_before_writing_over_cap(self):
        destination = io.BytesIO()
        budget = self.make_budget(processing_bytes=2)
        with self.assertRaises(s3_pilot.ResourceLimit):
            s3_pilot.copy_bounded(io.BytesIO(b"abc"), destination, 3, budget)
        self.assertEqual(destination.getvalue(), b"")
        self.assertEqual(budget.state["processing_bytes"], 0)
        self.assertEqual(budget.state["received_bytes"], 3)


class ApprovalAndErrorTests(unittest.TestCase):
    def test_only_requested_buckets_and_prefixes_are_allowed(self):
        for bucket, prefix in (("hl-mainnet-node-data", "node_fills/20260908/"),
                               ("hyperliquid-archive", "asset_ctxs/20260908.csv.lz4")):
            s3_pilot.validate_scope(bucket, prefix)
        for bucket, prefix in (("other-bucket", "node_fills/"), ("hyperliquid-archive", ""),
                               ("hl-mainnet-node-data", "node_fills_unrelated/"),
                               ("hl-mainnet-node-data", "asset_ctxs/")):
            with self.subTest(bucket=bucket, prefix=prefix):
                with self.assertRaises(ValueError):
                    s3_pilot.validate_scope(bucket, prefix)

    def test_unapproved_or_wrong_profile_plan_cannot_pass(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "synthetic-plan.json"
            plan = synthetic_metadata_plan(approved=False, profile="synthetic-profile", credential_provider="profile")
            path.write_text(json.dumps(plan))
            with self.assertRaises(ValueError):
                s3_pilot.load_approval(path, "metadata", s3_pilot.new_manifest(), "synthetic-profile")
            plan["approved"] = True
            path.write_text(json.dumps(plan))
            with self.assertRaises(ValueError):
                s3_pilot.load_approval(path, "metadata", s3_pilot.new_manifest(), "another-profile")
            plan["approval_reference"] = ""
            path.write_text(json.dumps(plan))
            with self.assertRaises(ValueError):
                s3_pilot.load_approval(path, "metadata", s3_pilot.new_manifest(), "synthetic-profile")

    def test_changed_approved_plan_is_rejected_on_rerun(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "synthetic-plan.json"
            manifest = s3_pilot.new_manifest()
            plan = synthetic_metadata_plan()
            path.write_text(json.dumps(plan))
            s3_pilot.load_approval(path, "metadata", manifest, None)
            plan["max_requests"] = 3
            path.write_text(json.dumps(plan))
            with self.assertRaises(ValueError):
                s3_pilot.load_approval(path, "metadata", manifest, None)

    def test_approval_cannot_be_reused_in_another_output_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "synthetic-plan.json"
            path.write_text(json.dumps(synthetic_metadata_plan()))
            with self.assertRaisesRegex(ValueError, "original output directory"):
                s3_pilot.load_approval(path, "metadata", s3_pilot.new_manifest(), None, Path(temporary) / "new-ledger")

    def test_unapproved_operation_is_stopped_before_a_wire_attempt(self):
        aws = object.__new__(s3_pilot.S3)
        aws.plan, aws.budget = synthetic_metadata_plan(), s3_pilot.Budget({}, {"requests": 2})
        with self.assertRaises(ValueError):
            aws.before_send(None, event_name="before-send.s3.GetObject")
        self.assertEqual(aws.budget.state["requests"], 0)

    def test_error_categories_and_messages_are_sanitized(self):
        class SyntheticError(Exception):
            def __init__(self, code, status=None):
                super().__init__("https://example.invalid/?X-Amz-Credential=synthetic-secret")
                self.response = {"Error": {"Code": code, "Message": str(self)},
                                 "ResponseMetadata": {"HTTPStatusCode": status}}
        cases = [("AccessDenied", 403, "access_denied"),
                 ("ExpiredToken", 403, "authentication_error"),
                 ("NoSuchKey", 404, "missing_object_or_bucket"),
                 ("SyntheticFailure", 503, "service_failure"),
                 ("https://example.invalid/?secret=synthetic", None, "local_or_unclassified_error")]
        for code, status, category in cases:
            with self.subTest(code=code):
                result = s3_pilot.safe_error(SyntheticError(code, status))
                self.assertEqual(result["category"], category)
                self.assertNotIn("https://", json.dumps(result))
                self.assertNotIn("synthetic-secret", json.dumps(result))
        no_creds = type("NoCredentialsError", (Exception,), {})
        self.assertEqual(s3_pilot.safe_error(no_creds())["category"], "authentication_missing_or_expired")
        connection = type("EndpointConnectionError", (Exception,), {})
        self.assertEqual(s3_pilot.safe_error(connection())["category"], "connection_failure")
        wrapped_dns = RuntimeError("synthetic wrapper")
        wrapped_dns.__cause__ = socket.gaierror("synthetic DNS failure")
        self.assertEqual(s3_pilot.safe_error(wrapped_dns)["category"], "dns_failure")

    def test_unexpected_error_metadata_cannot_expose_a_url(self):
        error = RuntimeError("synthetic error")
        error.response = {"Error": {"Code": "AccessDenied"},
                          "ResponseMetadata": {"HTTPStatusCode": "https://example.invalid/?token=synthetic"}}
        result = s3_pilot.safe_error(error)
        self.assertIsNone(result["http_status"])
        self.assertNotIn("https://", json.dumps(result))

    def test_manual_transient_retry_is_bounded_and_denial_is_not_retried(self):
        budget = s3_pilot.Budget({}, {"requests": 2})
        aws = object.__new__(s3_pilot.S3)
        aws.plan = synthetic_metadata_plan()
        aws.manifest, aws.persist, aws.budget, aws.stage = s3_pilot.new_manifest(), lambda: None, budget, "metadata"
        connection = type("EndpointConnectionError", (Exception,), {})

        class FailingClient:
            meta = SimpleNamespace(method_to_api_mapping={"list_objects_v2": "ListObjectsV2"})

            def list_objects_v2(self, **parameters):
                aws.before_send(None, event_name="before-send.s3.ListObjectsV2")
                raise connection("synthetic connection failure")

        with mock.patch.object(s3_pilot.time, "sleep"):
            with self.assertRaises(connection):
                aws.call(FailingClient(), "list_objects_v2", {"Bucket": "synthetic-bucket"})
        self.assertEqual(budget.state["requests"], 2)
        denied = RuntimeError("synthetic denial")
        denied.response = {"Error": {"Code": "AccessDenied"}, "ResponseMetadata": {"HTTPStatusCode": 403}}
        denied_client = mock.Mock()
        denied_client.meta = SimpleNamespace(method_to_api_mapping={"list_objects_v2": "ListObjectsV2"})
        denied_client.list_objects_v2.side_effect = denied
        with self.assertRaises(RuntimeError):
            aws.call(denied_client, "list_objects_v2", {"Bucket": "synthetic-bucket"})
        self.assertEqual(denied_client.list_objects_v2.call_count, 1)


class OfflineSdkAndInventoryTests(unittest.TestCase):
    def test_actual_botocore_redirect_stops_before_second_transport_send(self):
        """Use real SDK event dispatch, synthetic credentials and a mocked transport."""
        try:
            import boto3
            from botocore import UNSIGNED
            from botocore.awsrequest import AWSResponse
            from botocore.config import Config
        except ImportError:
            self.skipTest("Optional boto3 integration dependency is not installed")
        budget = s3_pilot.Budget({}, {"requests": 1})
        aws = object.__new__(s3_pilot.S3)
        aws.plan, aws.budget = synthetic_metadata_plan(max_requests=1), budget
        aws.manifest, aws.persist, aws.stage = s3_pilot.new_manifest(), lambda: None, "metadata"
        aws.reservation, aws.parameters = 0, {"Bucket": "synthetic-pilot-bucket"}
        events = []

        def hook(request, **kwargs):
            events.append((kwargs.get("event_name"), request.url))
            aws.before_send(request, **kwargs)

        def redirected_response(request):
            raw = mock.Mock()
            raw.stream.return_value = iter(())
            return AWSResponse(request.url, 301, {"x-amz-bucket-region": "us-west-2", "content-length": "0"}, raw)

        with mock.patch("botocore.httpsession.URLLib3Session.send", side_effect=redirected_response) as transport:
            with mock.patch("botocore.session.Session.get_credentials", side_effect=AssertionError("Credential provider must not run in this offline test")):
                client = boto3.Session().client(
                    "s3", region_name="us-east-1", aws_access_key_id="synthetic-test-only",
                    aws_secret_access_key="synthetic-test-only",
                    config=Config(signature_version=UNSIGNED, retries={"total_max_attempts": 1, "mode": "standard"},
                                  ignore_configured_endpoint_urls=True))
                try:
                    client.meta.events.register("before-send.s3", hook)
                    with self.assertRaises(s3_pilot.ResourceLimit):
                        client.head_bucket(Bucket="synthetic-pilot-bucket")
                finally:
                    client.close()
        self.assertEqual(transport.call_count, 1)
        self.assertEqual([name for name, _ in events], ["before-send.s3.HeadBucket", "before-send.s3.HeadBucket"])
        self.assertIn("us-west-2", events[1][1])
        self.assertEqual(budget.state["requests"], 1)
        self.assertEqual(len(aws.manifest["operations"]), 1)

    def test_inventory_stops_at_three_pages_and_preserves_truncation_tokens(self):
        """Synthetic listing pages test the inventory adapter without any SDK calls."""
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            path = output / "synthetic-plan.json"
            scope = {"bucket": "hl-mainnet-node-data", "prefix": "node_fills/"}
            plan = synthetic_metadata_plan(output_directory=str(output), max_requests=3,
                                           max_keys=1, max_pages=3, scopes=[scope])
            path.write_text(json.dumps(plan))
            args = SimpleNamespace(plan=path, profile=None, output=output, prefix=None, continuation_token=None)
            manifest = s3_pilot.new_manifest()
            manifest["regions"][scope["bucket"]] = "us-east-1"
            responses = [{"IsTruncated": True, "NextContinuationToken": "synthetic-token-" + str(i),
                          "CommonPrefixes": [{"Prefix": "node_fills/synthetic-" + str(i) + "/"}]} for i in (1, 2, 3)]
            with mock.patch.object(s3_pilot, "S3") as sdk:
                sdk.return_value.call.side_effect = responses
                s3_pilot.inventory(args, manifest, lambda: None)
            self.assertEqual(sdk.return_value.call.call_count, 3)
            pages = manifest["inventory_pages"]
            self.assertEqual(len(pages), 3)
            self.assertTrue(all(page["is_truncated"] for page in pages))
            self.assertEqual(pages[-1]["next_continuation_token"], "synthetic-token-3")
            self.assertEqual([page["parameters"].get("ContinuationToken") for page in pages],
                             [None, "synthetic-token-1", "synthetic-token-2"])
            self.assertEqual(pages[-1]["common_prefixes"], ["node_fills/synthetic-3/"])

    def test_denied_head_with_region_allows_one_approved_payer_listing(self):
        for code in ("AccessDenied", "403"):
            with self.subTest(code=code), tempfile.TemporaryDirectory() as temporary:
                output = Path(temporary)
                path = output / "synthetic-plan.json"
                scope = {"bucket": "hl-mainnet-node-data", "prefix": "node_fills/"}
                plan = synthetic_metadata_plan(output_directory=str(output), max_requests=2,
                                               max_keys=1, max_pages=1, scopes=[scope])
                path.write_text(json.dumps(plan))
                args = SimpleNamespace(plan=path, profile=None, output=output, prefix=None, continuation_token=None)
                manifest = s3_pilot.new_manifest()
                head_error = RuntimeError("synthetic HEAD denial")
                head_error.response = {"Error": {"Code": code}, "ResponseMetadata": {
                    "HTTPStatusCode": 403, "HTTPHeaders": {"x-amz-bucket-region": "us-west-2"}}}
                with mock.patch.object(s3_pilot, "S3") as sdk:
                    sdk.return_value.call.side_effect = [head_error, {"IsTruncated": False}]
                    s3_pilot.inventory(args, manifest, lambda: None)
                calls = sdk.return_value.call.call_args_list
                self.assertEqual(len(calls), 2)
                self.assertEqual(calls[0].args[1], "head_bucket")
                self.assertNotIn("RequestPayer", calls[0].args[2])
                self.assertEqual(calls[1].args[1], "list_objects_v2")
                self.assertEqual(calls[1].args[2]["RequestPayer"], "requester")
                self.assertEqual(manifest["regions"][scope["bucket"]], "us-west-2")
                self.assertEqual(manifest["operations"][0]["status"], "region_only")
                self.assertEqual(len(manifest["inventory_pages"]), 1)

    def test_head_authentication_error_stops_even_with_a_region_header(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            path = output / "synthetic-plan.json"
            scope = {"bucket": "hl-mainnet-node-data", "prefix": "node_fills/"}
            plan = synthetic_metadata_plan(output_directory=str(output), max_requests=2,
                                           max_keys=1, max_pages=1, scopes=[scope])
            path.write_text(json.dumps(plan))
            args = SimpleNamespace(plan=path, profile=None, output=output, prefix=None, continuation_token=None)
            manifest = s3_pilot.new_manifest()
            head_error = RuntimeError("synthetic authentication failure")
            head_error.response = {"Error": {"Code": "InvalidAccessKeyId"}, "ResponseMetadata": {
                "HTTPStatusCode": 403, "HTTPHeaders": {"x-amz-bucket-region": "us-west-2"}}}
            with mock.patch.object(s3_pilot, "S3") as sdk:
                sdk.return_value.call.side_effect = head_error
                with self.assertRaises(RuntimeError):
                    s3_pilot.inventory(args, manifest, lambda: None)
            self.assertEqual(sdk.return_value.call.call_count, 1)
            self.assertEqual(sdk.return_value.call.call_args.args[1], "head_bucket")
            self.assertNotIn(scope["bucket"], manifest["regions"])
            self.assertEqual(manifest["inventory_pages"], [])


class DerivedCacheEvidenceTests(unittest.TestCase):
    def test_reuse_requires_matching_interval_adapter_version_and_all_sources(self):
        sources = {"synthetic-fills": "fill-hash", "synthetic-market": "market-hash"}
        registry = {"source_hashes": sources, "interval": {"start_ns": 100, "end_ns": 200},
                    "schema_adapter_version": s3_pilot.OBSERVED_ADAPTER_VERSION, "sha256": "cache-hash"}
        original = deepcopy(registry)
        self.assertTrue(s3_pilot.cache_binding_matches(registry, sources, 100, 200))
        for label, candidate, requested_sources, start, end in (
            ("changed start", registry, sources, 101, 200),
            ("changed end", registry, sources, 100, 201),
            ("changed source", registry, {**sources, "synthetic-fills": "new-hash"}, 100, 200),
            ("missing source", registry, {"synthetic-fills": "fill-hash"}, 100, 200),
            ("old adapter", {**registry, "schema_adapter_version": s3_pilot.OBSERVED_ADAPTER_VERSION - 1}, sources, 100, 200),
            ("legacy unbound", {"sha256": "cache-hash"}, sources, 100, 200),
            *(("missing " + field, {key: value for key, value in registry.items() if key != field}, sources, 100, 200)
              for field in ("source_hashes", "interval", "schema_adapter_version", "sha256")),
        ):
            with self.subTest(case=label):
                self.assertFalse(s3_pilot.cache_binding_matches(candidate, requested_sources, start, end))
        self.assertEqual(registry, original)

    def test_cache_hash_detects_same_size_tampering_and_charges_both_reads(self):
        payload = b'{"synthetic": 1}'
        expected = hashlib.sha256(payload).hexdigest()
        reserved = len(payload) + 1  # Includes the growth-detection sentinel read.
        state, persisted = {}, []
        budget = s3_pilot.Budget(state, {"processing_bytes": 2 * reserved},
                                 lambda: persisted.append(state["processing_bytes"]))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic-cache.json"
            path.write_bytes(payload)
            self.assertEqual(s3_pilot.read_bounded_json(path, budget, expected), ({"synthetic": 1}, expected))
            path.write_bytes(b'{"synthetic": 2}')
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                s3_pilot.read_bounded_json(path, budget, expected)
        self.assertEqual(persisted, [reserved, 2 * reserved])
        self.assertEqual(state["processing_bytes"], 2 * reserved)

    def test_cache_byte_guards_stop_before_open_and_size_changes_are_rejected(self):
        payload = b'{"synthetic": 1}'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic-cache.json"
            path.write_bytes(payload)
            for cap, maximum in ((len(payload), len(payload)), (len(payload) + 1, len(payload) - 1)):
                with self.subTest(processing_cap=cap, input_cap=maximum):
                    budget = s3_pilot.Budget({}, {"processing_bytes": cap})
                    with mock.patch.object(Path, "open") as opening:
                        with self.assertRaises(s3_pilot.ResourceLimit):
                            s3_pilot.read_bounded_json(path, budget, max_bytes=maximum)
                        opening.assert_not_called()
                    self.assertEqual(budget.state["processing_bytes"], 0)
            budget = s3_pilot.Budget({}, {"processing_bytes": len(payload) + 1})
            with mock.patch.object(Path, "open", return_value=io.BytesIO(payload + b" ")):
                with self.assertRaisesRegex(ValueError, "changed during read"):
                    s3_pilot.read_bounded_json(path, budget)
            self.assertEqual(budget.state["processing_bytes"], len(payload) + 1)


class BoundedLz4Tests(unittest.TestCase):
    def budget(self, limit=2 * 1024 ** 2, already_spent=0):
        state, persisted = {}, []
        budget = s3_pilot.Budget(state, {"processing_bytes": limit},
                                 lambda: persisted.append(state["processing_bytes"]))
        state["processing_bytes"] = already_spent
        return budget, persisted

    def read_fixture(self, compressed, budget, **kwargs):
        with mock.patch.object(Path, "open", return_value=io.BytesIO(compressed)) as opening:
            result = list(s3_pilot.iter_lz4_lines(Path("synthetic-only.lz4"), budget, **kwargs))
            opening.assert_called_once_with("rb")
        return result

    def test_native_lines_cr_blank_and_final_line_are_charged_before_yield(self):
        raw = b"third\r\n\nfirst\nfinal"
        compressed = lz4.frame.compress(raw)
        budget, persisted = self.budget()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic-only.lz4"
            path.write_bytes(compressed)
            output = []
            for number, line in s3_pilot.iter_lz4_lines(path, budget):
                self.assertTrue(persisted)
                self.assertGreaterEqual(persisted[-1], sum(len(row) + 1 for _, row in output) + len(line))
                output.append((number, line))
            self.assertEqual(path.read_bytes(), compressed)
        self.assertEqual(output, [(1, b"third\r"), (2, b""), (3, b"first"), (4, b"final")])
        self.assertEqual(budget.state["processing_bytes"], len(raw))

    def test_concatenated_frames_join_one_stream_including_empty_frame(self):
        compressed = b"".join(lz4.frame.compress(part) for part in (b"one", b"", b"\ntw", b"o\n"))
        budget, _ = self.budget()
        self.assertEqual(self.read_fixture(compressed, budget), [(1, b"one"), (2, b"two")])
        self.assertEqual(budget.state["processing_bytes"], 8)

    def test_truncated_frames_empty_input_and_bad_trailing_frame_are_rejected(self):
        complete = lz4.frame.compress(b"synthetic-line\n", content_checksum=True)
        cases = (b"", complete[:3], complete[:-1], complete[:-5], complete + b"bad-frame")
        for compressed in cases:
            with self.subTest(compressed_bytes=len(compressed)):
                budget, _ = self.budget()
                with self.assertRaises(ValueError):
                    self.read_fixture(compressed, budget)
        budget, _ = self.budget()
        self.assertEqual(self.read_fixture(lz4.frame.compress(b""), budget), [])

    def test_cumulative_processing_limit_and_persistence_failure_prevent_exposure(self):
        budget, persisted = self.budget(limit=100, already_spent=98)
        with mock.patch.object(Path, "open", return_value=io.BytesIO(lz4.frame.compress(b"a\nb\n"))):
            lines = s3_pilot.iter_lz4_lines(Path("synthetic-only.lz4"), budget)
            self.assertEqual(next(lines), (1, b"a"))
            with self.assertRaises(s3_pilot.ResourceLimit):
                next(lines)
        self.assertEqual(budget.state["processing_bytes"], 100)
        self.assertEqual(persisted, [100])
        budget, _ = self.budget()
        budget.persist = mock.Mock(side_effect=OSError("synthetic ledger failure"))
        with mock.patch.object(Path, "open", return_value=io.BytesIO(lz4.frame.compress(b"a\n"))):
            lines = s3_pilot.iter_lz4_lines(Path("synthetic-only.lz4"), budget)
            with self.assertRaises(OSError):
                next(lines)

    def test_line_limit_including_unterminated_line(self):
        for raw in (b"abcd\n", b"abcd"):
            with self.subTest(raw=raw):
                budget, _ = self.budget()
                with self.assertRaises(s3_pilot.ResourceLimit):
                    self.read_fixture(lz4.frame.compress(raw), budget, max_line_bytes=3)
                self.assertLessEqual(budget.state["processing_bytes"], 4)
        budget, _ = self.budget()
        self.assertEqual(self.read_fixture(lz4.frame.compress(b"abc\n\n"), budget,
                                           max_line_bytes=3), [(1, b"abc"), (2, b"")])

    def test_preview_stops_with_bounded_chunks_and_does_not_validate_unvisited_tail(self):
        raw = b"ok\n" + b"synthetic\n" * 100000
        compressed = lz4.frame.compress(raw)[:-1]  # Deliberately incomplete synthetic tail.
        read_sizes, decoded_sizes = [], []
        original_factory = lz4.frame.LZ4FrameDecompressor

        class TrackingReader(io.BytesIO):
            def read(self, size=-1):
                read_sizes.append(size)
                return super().read(size)

        class TrackingDecoder:
            def __init__(self):
                self.decoder = original_factory()

            def __getattr__(self, name):
                return getattr(self.decoder, name)

            def decompress(self, data, max_length=-1):
                decoded = self.decoder.decompress(data, max_length=max_length)
                decoded_sizes.append((len(data), max_length, len(decoded)))
                return decoded

        budget, _ = self.budget()
        with mock.patch.object(Path, "open", return_value=TrackingReader(compressed)), \
             mock.patch.object(lz4.frame, "LZ4FrameDecompressor", TrackingDecoder):
            result = list(s3_pilot.iter_lz4_lines(Path("synthetic-only.lz4"), budget,
                                                max_lines=1, max_output_bytes=7))
        self.assertEqual(result, [(1, b"ok")])
        self.assertEqual(read_sizes, [64 * 1024])
        self.assertEqual(budget.state["processing_bytes"], 7)
        self.assertTrue(all(0 <= input_size <= 64 * 1024 and 0 < maximum <= 64 * 1024
                            and output_size <= maximum
                            for input_size, maximum, output_size in decoded_sizes))
        budget, _ = self.budget()
        self.assertEqual(self.read_fixture(lz4.frame.compress(b"incomplete\n"), budget,
                                           max_output_bytes=4), [])
        self.assertEqual(budget.state["processing_bytes"], 4)

        # A deterministic synthetic frame larger than the compressed-input cap
        # exercises needs_input buffering and full traversal, unlike the preview.
        import random
        full_raw = random.Random(81273).randbytes(180000) + b"\n"
        full_frame = lz4.frame.compress(full_raw, block_size=lz4.frame.BLOCKSIZE_MAX4MB)
        self.assertGreater(len(full_frame), 64 * 1024)
        read_sizes.clear()
        decoded_sizes.clear()
        budget, _ = self.budget()
        with mock.patch.object(Path, "open", return_value=TrackingReader(full_frame)), \
             mock.patch.object(lz4.frame, "LZ4FrameDecompressor", TrackingDecoder):
            full_lines = list(s3_pilot.iter_lz4_lines(Path("synthetic-only.lz4"), budget))
        self.assertEqual(b"\n".join(line for _, line in full_lines) + b"\n", full_raw)
        self.assertEqual(budget.state["processing_bytes"], len(full_raw))
        self.assertTrue(all(0 < size <= 64 * 1024 for size in read_sizes))
        self.assertTrue(all(0 <= input_size <= 64 * 1024 and 0 < maximum <= 64 * 1024
                            and output_size <= maximum
                            for input_size, maximum, output_size in decoded_sizes))


SYNTHETIC_ASSET_HEADER = 'time,coin,funding,open_interest,prev_day_px,day_ntl_vlm,premium,oracle_px,mark_px,mid_px,impact_bid_px,impact_ask_px'


def synthetic_asset_row(second, coin='BTC', mark='100', oracle='101', mid='100.5'):
    return f'2025-09-27T10:00:{second:02}Z,{coin},-0.0001,10,99,200,0,{oracle},{mark},{mid},100,101'


def synthetic_asset_lines(*rows):
    return enumerate((s.encode('utf-8') for s in rows), 1)


class AssetContextAdapterTests(unittest.TestCase):
    def setUp(self):
        self.start = s3_pilot.iso_ns('2025-09-27T10:00:10Z')
        self.end = s3_pilot.iso_ns('2025-09-27T10:00:40Z')

    def test_observed_header_unknown_column_and_malformed_records(self):
        summary, obs = s3_pilot.audit_asset_contexts(synthetic_asset_lines(SYNTHETIC_ASSET_HEADER + ',observed_extra', synthetic_asset_row(10) + ',keep', 'bad,synthetic_asset_row'), 'k', self.start, self.end)
        self.assertEqual(summary['malformed_rows'], 1)
        self.assertTrue(summary['partial'])
        self.assertEqual(summary['field_presence_counts']['observed_extra'], 1)
        self.assertEqual(obs['BTC'][0]['raw_fields']['observed_extra'], 'keep')
        bad, retained = s3_pilot.audit_asset_contexts(synthetic_asset_lines('time,coin', 't,BTC'), 'k', self.start, self.end)
        self.assertTrue(bad['partial'])
        self.assertEqual(retained, {})
        json.dumps(summary, allow_nan=False)

    def test_backward_retention_zero_quotes_no_future_fallback(self):
        summary, obs = s3_pilot.audit_asset_contexts(synthetic_asset_lines(SYNTHETIC_ASSET_HEADER, synthetic_asset_row(9), synthetic_asset_row(3), synthetic_asset_row(10, mark='0', oracle='NaN', mid='0'), synthetic_asset_row(20, oracle='-1'), synthetic_asset_row(40), synthetic_asset_row(50)), 'k', self.start, self.end)
        self.assertEqual([o['raw_fields']['time'] for o in obs['BTC']], ['2025-09-27T10:00:09Z', '2025-09-27T10:00:10Z', '2025-09-27T10:00:20Z'])
        self.assertEqual(summary['before_interval_rows'], 2)
        self.assertEqual(summary['after_interval_rows'], 2)
        self.assertFalse(obs['BTC'][1]['mark_valid'])
        self.assertFalse(obs['BTC'][1]['oracle_valid'])
        self.assertEqual(obs['BTC'][1]['invalid_fields']['mid_px'], 'zero')
        self.assertEqual(obs['BTC'][1]['raw_fields']['mark_px'], '0')
        self.assertTrue(all(not o['availability_known'] for o in obs['BTC']))
        self.assertEqual(summary['per_coin']['BTC']['native_timestamp_reversals'], 1)
        self.assertEqual(summary['per_coin']['BTC']['retained_prestart_row']['line'], 2)

    def test_cadence_duplicates_refs_and_row_limit(self):
        summary, obs = s3_pilot.audit_asset_contexts(synthetic_asset_lines(SYNTHETIC_ASSET_HEADER, synthetic_asset_row(10), synthetic_asset_row(20), synthetic_asset_row(20), synthetic_asset_row(35), synthetic_asset_row(50)), 'k', self.start, self.end)
        coin = summary['per_coin']['BTC']
        self.assertEqual(coin['duplicate_coin_timestamp_rows'], 1)
        self.assertEqual(coin['cadence']['gap_min_ns'], '10000000000')
        self.assertEqual(coin['cadence']['gap_median_ns'], '15000000000')
        self.assertEqual(coin['cadence']['gap_max_ns'], '15000000000')
        self.assertEqual(coin['cadence']['largest_gap_examples'][0]['from']['ref'], {'key': 'k', 'line': 3})
        self.assertEqual(coin['interval_count'], 4)
        self.assertEqual(coin['interval_last']['ref']['line'], 5)
        partial, retained = s3_pilot.audit_asset_contexts(synthetic_asset_lines(SYNTHETIC_ASSET_HEADER, synthetic_asset_row(10), synthetic_asset_row(20), synthetic_asset_row(30)), 'k', self.start, self.end, max_rows=2)
        self.assertTrue(partial['partial'])
        self.assertEqual(partial['data_rows_seen'], 2)
        self.assertEqual(len(retained['BTC']), 2)
        json.dumps(summary, allow_nan=False)




class ExactMarketAlignmentTests(unittest.TestCase):
    def setUp(self):
        self.start = s3_pilot.iso_ns("2025-09-27T10:00:00Z")
        self.summary = {"interval": {"start_ns": str(self.start),
                                      "end_ns": str(self.start + 1000000000)}}

    def observation(self, offset, line, mark="100", oracle="101"):
        return {"time_ns": self.start + offset, "ref": {"key": "synthetic-market", "line": line},
                "raw_fields": {"mark_px": mark, "oracle_px": oracle}, "availability_known": False}

    def fill(self, coin="BTC", offset=100):
        return {"account": "synthetic-account", "fill": {"coin": coin, "time": self.start // 1000000},
                "block_time_ns": self.start + offset,
                "ref": {"key": "synthetic-fills", "line": 1, "event": 0}}

    def test_nanosecond_join_excludes_future_only_and_missing_contexts(self):
        observations = {"BTC": [self.observation(101, 2), self.observation(99, 1)],
                        "ETH": [self.observation(101, 3)], "SOL": []}
        result, joins = s3_pilot.align_selected_market_contexts(
            [self.fill(coin) for coin in ("BTC", "ETH", "SOL", "@107")], observations, self.summary)
        self.assertEqual(len(joins), 1)
        self.assertEqual(joins[0]["market_ref"], {"key": "synthetic-market", "line": 1})
        self.assertEqual(joins[0]["age_ns"], "1")
        self.assertEqual(joins[0]["fill_ref"]["event"], 0)
        self.assertEqual(result["totals"]["missing_prior_context_count"], 2)
        self.assertEqual(result["totals"]["unrecognized_name_count"], 1)
        self.assertTrue(all(int(row["market_time_ns"]) <= int(row["block_time_ns"]) for row in joins))

    def test_invalid_latest_quote_never_falls_back_to_earlier_valid_price(self):
        for invalid, reason in (("0", "zero"), ("-1", "negative"), ("NaN", "nonfinite")):
            with self.subTest(quote=invalid):
                observations = {"BTC": [self.observation(1, 1), self.observation(99, 2, invalid, invalid)]}
                result, joins = s3_pilot.align_selected_market_contexts([self.fill()], observations, self.summary)
                self.assertEqual(joins[0]["market_ref"]["line"], 2)
                self.assertEqual(joins[0]["mark_px"], invalid)
                self.assertEqual(joins[0]["invalid_mark_reason"], reason)
                self.assertEqual(joins[0]["invalid_oracle_reason"], reason)
                self.assertFalse(joins[0]["numeric_quotes_usable_under_event_time_assumption"])
                self.assertEqual(result["totals"]["invalid_mark_count"], 1)
                self.assertEqual(result["totals"]["invalid_oracle_count"], 1)
                json.dumps(result, allow_nan=False)

    def test_equal_time_candidates_preserve_ambiguity_and_unknown_availability(self):
        observations = {"BTC": [self.observation(100, 2, "102"), self.observation(100, 1)]}
        fills = [self.fill()]
        original = deepcopy((fills, observations))
        result, joins = s3_pilot.align_selected_market_contexts(fills, observations, self.summary)
        joined = joins[0]
        self.assertEqual([ref["line"] for ref in joined["market_candidate_refs"]], [1, 2])
        self.assertTrue(joined["same_event_and_observation_timestamp"])
        self.assertTrue(joined["duplicate_timestamp_ambiguous"])
        self.assertTrue(joined["quote_values_ambiguous"])
        self.assertFalse(joined["numeric_quotes_usable_under_event_time_assumption"])
        self.assertFalse(joined["availability_known"])
        self.assertIsNone(joined["market_capture_time_ns"])
        self.assertIsNone(joined["market_available_at_ns"])
        self.assertFalse(joined["usable_as_live_feature_verified"])
        self.assertEqual(result["totals"]["availability_verified_count"], 0)
        self.assertEqual((fills, observations), original)


class CompletedBudgetEstimateTests(unittest.TestCase):
    def test_stream_weighting_capacity_and_decimal_bandwidth_units(self):
        notes = {"annualized_scenarios": {"synthetic": {
            "daily": {"combined_bytes": 300, "fills_bytes": 100, "misc_bytes": 100, "asset_context_bytes": 100},
            "horizons": {"two_days": {"days": 2}, "three_days": {"days": 3}}}}, "local_storage_only": {}}
        manifest = {"downloads": [{"key": key, "status": "complete", "stored_bytes": raw, "sha256": key}
                                   for key, raw in (("fills", 10), ("misc", 20), ("market", 40))]}
        node = {"fill_summary": {"key": "fills", "complete": True, "decompressed_bytes": 20},
                "misc_summary": {"key": "misc", "complete": True, "decompressed_bytes": 60}}
        market = {"summary": {"source_key": "market", "status": "complete", "partial": False,
                              "decompressed_bytes": 160}, "source_sha256": "market"}
        original = deepcopy((notes, manifest, node, market))
        result = s3_pilot.complete_budget_estimates(notes, manifest, node, market, 4800, 2400)
        scenario = result["annualized_scenarios"]["synthetic"]
        self.assertEqual(scenario["daily"]["decoded_bytes_by_stream_estimate"],
                         {"fills": "200", "misc": "300", "asset_context": "400"})
        self.assertEqual(scenario["daily"]["decoded_bytes_estimate"], "900")
        self.assertEqual(scenario["daily"]["raw_plus_decoded_bytes_estimate"], "1200")
        capacity = scenario["local_capacity"]["working_800_GB"]
        self.assertEqual(capacity["full_days_floor"], 8)
        self.assertEqual(capacity["decoded_full_days_floor"], 2)
        self.assertEqual(capacity["raw_plus_decoded_full_days_floor"], 2)
        self.assertTrue(scenario["horizons"]["two_days"]["fits_working_allocation_raw_plus_decoded_estimate"])
        self.assertFalse(scenario["horizons"]["three_days"]["fits_working_allocation_raw_plus_decoded_estimate"])
        bandwidth = next(row for row in result["theoretical_bandwidth"]["examples"] if row["nominal_link_mbps"] == 100)
        self.assertEqual(bandwidth["ideal_one_hour_bytes"], "45000000000")
        self.assertEqual(bandwidth["ideal_one_hour_decimal_gb"], "45")
        self.assertEqual((notes, manifest, node, market), original)
        node["misc_summary"]["complete"] = False
        with self.assertRaisesRegex(ValueError, "fully decoded stream"):
            s3_pilot.complete_budget_estimates(notes, manifest, node, market)


class ObservedNodeAdapterTests(unittest.TestCase):
    """Synthetic values in the inspected envelope shape; never archive evidence."""

    account = "0x" + "1" * 40
    other_account = "0x" + "2" * 40

    def setUp(self):
        self.start = s3_pilot.iso_ns("2025-09-27T10:00:00Z")
        self.end = s3_pilot.iso_ns("2025-09-27T11:00:00Z")

    def fill(self, timestamp="2025-09-27T10:00:00.123456789", **extra):
        return {"coin": "BTC", "time": s3_pilot.iso_ns(timestamp) // 1000000,
                "sz": "0.100", "startPosition": "0", "side": "B", "dir": "Open Long",
                "feeToken": "USDC", "px": "100.25", "synthetic_extra": "retained", **extra}

    def block(self, events, number=200, timestamp="2025-09-27T10:00:00.123456789"):
        return {"block_number": number, "block_time": timestamp,
                "local_time": timestamp, "events": events, "synthetic_envelope_field": True}

    def scan(self, rows, kind="fills", selected=None, collect_fills=False, truncated=False):
        raw = b"\n".join(row if isinstance(row, bytes) else json.dumps(row).encode() for row in rows) + b"\n"
        compressed = lz4.frame.compress(raw, content_checksum=True)
        if truncated:
            compressed = compressed[:-1]
        budget = s3_pilot.Budget({}, {"processing_bytes": 2 * 1024 ** 2})
        key = ("node_fills_by_block/" if kind == "fills" else "misc_events_by_block/") + "synthetic-only.lz4"
        obj = {"key": key, "local_path": "synthetic-only.lz4"}
        with mock.patch.object(Path, "open", return_value=io.BytesIO(compressed)):
            return s3_pilot.node_scan(obj, budget, self.start, self.end, selected=selected,
                                      collect_fills=collect_fills)

    def test_account_fill_pairs_native_refs_prehour_spill_and_raw_spot_symbol(self):
        before = "2025-09-27T09:59:59.999999999"
        after = "2025-09-27T11:00:00.000000000"
        rows = [self.block([[self.account, self.fill(before)]], 199, before),
                self.block([[self.account, self.fill()],
                            [self.account, self.fill(coin="@107", dir="Buy")],
                            [self.other_account, self.fill()]]),
                self.block([[self.account, self.fill(after)]], 201, after)]
        stats, fills, funding, misc = self.scan(rows, selected={self.account}, collect_fills=True)
        self.assertTrue(stats["complete"])
        self.assertEqual(stats["events"], 5)
        self.assertEqual(stats["events_in_interval"], 3)
        self.assertEqual(stats["before_interval_events"], 1)
        self.assertEqual(stats["after_interval_events"], 1)
        self.assertEqual(stats["fill_time_vs_block_mismatches"], 0)
        self.assertEqual(stats["accounts"], {self.account: 2, self.other_account: 1})
        self.assertEqual([record["ref"]["event"] for record in fills], [0, 1])
        self.assertEqual([record["ref"]["line"] for record in fills], [2, 2])
        self.assertEqual(fills[0]["block_time_ns"], self.start + 123456789)
        self.assertEqual(fills[0]["fill"]["sz"], "0.100")
        self.assertEqual(fills[0]["fill"]["synthetic_extra"], "retained")
        self.assertEqual(fills[1]["fill"]["coin"], "@107")
        self.assertEqual(stats["interval_symbols"]["@107"], 1)
        self.assertNotIn("position_transition", fills[1])  # Classification belongs to the later perp adapter.
        self.assertEqual(funding, [])
        self.assertEqual(misc, [])

    def test_funding_delta_coverage_signs_and_source_refs(self):
        delta = {"user": self.account, "coin": "BTC", "funding_amount": "-0.0100",
                 "szi": "1", "funding_rate": "0.0001", "synthetic_extra": "preserved"}
        before = {"time": "2025-09-27T09:59:59Z", "inner": {"Funding": {"deltas": [delta]}}}
        inside = {"time": "2025-09-27T10:00:00Z", "inner": {"Funding": {
            "deltas": [delta, {**delta, "funding_amount": "0.0100"}, {"user": self.account}]}}}
        stats, fills, funding, misc = self.scan([self.block([before, inside])], "misc", selected={self.account})
        self.assertTrue(stats["complete"])
        self.assertEqual(stats["funding_delta_count"], 3)
        self.assertEqual(stats["funding_delta_count_in_interval"], 2)
        self.assertEqual(stats["funding_sign_mismatches"], 1)
        self.assertEqual(stats["malformed_records"], 1)
        self.assertEqual(len(funding), 2)
        self.assertEqual([record["ref"]["delta"] for record in funding], [0, 1])
        self.assertTrue(all(record["ref"]["event"] == 1 for record in funding))
        self.assertEqual(funding[0]["raw"]["funding_amount"], "-0.0100")
        self.assertEqual(funding[0]["raw"]["synthetic_extra"], "preserved")
        self.assertEqual(fills, [])
        self.assertEqual(misc, [])

    def test_malformed_records_and_unknown_event_payload_are_retained_in_audit(self):
        payload = {"user": self.account, "nested": {"amount": "1.2300"}, "numeric_extra": 2.5}
        unknown = {"time": "2025-09-27T10:00:00Z", "inner": {"SyntheticUnknown": payload}}
        malformed = {"time": "2025-09-27T10:00:00Z", "inner": {}}
        stats, _, _, misc = self.scan([b"not JSON", {}, self.block([malformed, unknown, 7])],
                                      "misc", selected={self.account})
        self.assertTrue(stats["complete"])
        self.assertEqual(stats["malformed_records"], 4)
        self.assertEqual(stats["unknown_event_types"], {"SyntheticUnknown": 1})
        self.assertEqual(stats["event_examples"]["SyntheticUnknown"][0]["ref"]["line"], 3)
        self.assertEqual(misc[0]["raw"]["inner"]["SyntheticUnknown"]["nested"], payload["nested"])
        self.assertEqual(misc[0]["raw"]["inner"]["SyntheticUnknown"]["numeric_extra"], "2.5")
        json.dumps(stats, allow_nan=False)
        json.dumps(misc, allow_nan=False)

    def test_derived_json_preserves_decimal_precision_and_rejects_unknown_objects(self):
        original = {"nested": [s3_pilot.Decimal("0.123456789012345678901234567890"),
                               {"amount": s3_pilot.Decimal("-0.0000")}], "count": 2}
        converted = s3_pilot.json_safe_exact_numbers(original)
        self.assertEqual(converted, {"nested": ["0.123456789012345678901234567890",
                                               {"amount": "-0.0000"}], "count": 2})
        self.assertIsInstance(original["nested"][0], s3_pilot.Decimal)
        json.dumps(converted, allow_nan=False)
        for unsupported in (SimpleNamespace(secret="synthetic-only"), {1: "not-a-string-key"}, 2.5):
            with self.subTest(kind=type(unsupported).__name__):
                with self.assertRaises(TypeError):
                    s3_pilot.json_safe_exact_numbers(unsupported)
        with self.assertRaises(ValueError):
            s3_pilot.json_safe_exact_numbers(s3_pilot.Decimal("NaN"))

    def test_null_and_absent_fill_metadata_are_explicitly_missing(self):
        nulls = self.fill(dir=None, feeToken=None)
        absent = self.fill()
        del absent["dir"]
        del absent["feeToken"]
        stats, fills, _, _ = self.scan([self.block([[self.account, nulls], [self.account, absent]])],
                                       selected={self.account}, collect_fills=True)
        self.assertEqual(stats["malformed_records"], 0)
        self.assertEqual(stats["directions"], {"missing": 2})
        self.assertEqual(stats["fee_tokens"], {"missing": 2})
        self.assertIsNone(fills[0]["fill"]["dir"])
        self.assertNotIn("dir", fills[1]["fill"])
        json.dumps(stats, allow_nan=False)

    def test_retaining_fills_requires_selection_before_opening_source(self):
        budget = s3_pilot.Budget({}, {"processing_bytes": 1024})
        obj = {"key": "node_fills_by_block/synthetic-only.lz4", "local_path": "synthetic-only.lz4"}
        with mock.patch.object(Path, "open") as opening:
            with self.assertRaisesRegex(ValueError, "Selected accounts"):
                s3_pilot.node_scan(obj, budget, self.start, self.end, collect_fills=True)
            opening.assert_not_called()
        self.assertEqual(budget.state["processing_bytes"], 0)

    def test_nonfinite_json_constants_are_malformed_without_poisoning_audit_output(self):
        malformed = [self.block([[self.account, self.fill(synthetic_numeric=value)]])
                     for value in (float("nan"), float("inf"), float("-inf"))]
        stats, fills, _, _ = self.scan(malformed + [self.block([[self.account, self.fill()]])],
                                       selected={self.account}, collect_fills=True)
        self.assertTrue(stats["complete"])
        self.assertEqual(stats["malformed_records"], 3)
        self.assertEqual(len(fills), 1)
        json.dumps(stats, allow_nan=False)

    def test_unhashable_fill_and_funding_fields_are_counted_as_malformed(self):
        bad_fills = [[self.account, self.fill(**extra)]
                     for extra in ({"coin": []}, {"dir": {}}, {"feeToken": []})]
        stats, fills, _, _ = self.scan([self.block(bad_fills)], selected={self.account}, collect_fills=True)
        self.assertTrue(stats["complete"])
        self.assertEqual(stats["malformed_records"], 3)
        self.assertEqual(fills, [])
        delta = {"user": self.account, "coin": "BTC", "funding_amount": "-0.01",
                 "szi": "1", "funding_rate": "0.0001"}
        funding = {"time": "2025-09-27T10:00:00Z", "inner": {"Funding": {
            "deltas": [{**delta, "user": []}, {**delta, "coin": []}]}}}
        stats, _, retained, _ = self.scan([self.block([funding])], "misc", selected={self.account})
        self.assertTrue(stats["complete"])
        self.assertEqual(stats["malformed_records"], 2)
        self.assertEqual(retained, [])

    def test_truncated_frame_does_not_report_complete_scan(self):
        stats, _, _, _ = self.scan([self.block([[self.account, self.fill()]])], truncated=True)
        self.assertFalse(stats["complete"])
        self.assertEqual(stats["processing_stop"]["type"], "ValueError")
        self.assertGreater(stats["decompressed_bytes"], 0)


if __name__ == "__main__":
    unittest.main()
