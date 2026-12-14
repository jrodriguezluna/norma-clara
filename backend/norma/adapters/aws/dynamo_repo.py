"""Repository sobre Amazon DynamoDB (Req. 9, 14.6, 15.10).

Las escrituras críticas son condicionadas (fuente y acciones) y los contadores
usan `ADD` atómico. Metadatos y contadores viven en `WatchSources` bajo
`source_id = "__meta__"`.
"""
from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

from ...models import CHECK_RUN_TTL_DAYS, CheckRun, Event, Version, WatchSource, iso_now, parse_iso

META_ID = "__meta__"


def to_dynamo(value: Any) -> Any:
    return json.loads(json.dumps(value), parse_float=Decimal)


def from_dynamo(value: Any) -> Any:
    if isinstance(value, list):
        return [from_dynamo(v) for v in value]
    if isinstance(value, dict):
        return {k: from_dynamo(v) for k, v in value.items()}
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return value


def _conditional_failed(exc: ClientError) -> bool:
    return exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"


class DynamoRepository:
    service_label = "Amazon DynamoDB"  # Recorrido (Req. 40.3)
    def __init__(
        self,
        sources_table: str,
        versions_table: str,
        events_table: str,
        region: str = "us-east-1",
        resource=None,
        check_runs_table: str = "CheckRuns",
    ) -> None:
        ddb = resource or boto3.resource("dynamodb", region_name=region)
        self.check_runs = ddb.Table(check_runs_table)
        self.sources = ddb.Table(sources_table)
        self.versions = ddb.Table(versions_table)
        self.events = ddb.Table(events_table)

    # ------------------------------------------------------------------ fuentes
    def get_source(self, source_id: str) -> WatchSource | None:
        if source_id == META_ID:
            return None
        item = self.sources.get_item(Key={"source_id": source_id}, ConsistentRead=True).get("Item")
        return WatchSource.model_validate(from_dynamo(item)) if item else None

    def put_source(self, s: WatchSource) -> None:
        self.sources.put_item(Item=to_dynamo(s.model_dump(mode="json")))

    def list_sources(self) -> list[WatchSource]:
        items: list[dict] = []
        kwargs: dict[str, Any] = {"ConsistentRead": True}
        while True:
            page = self.sources.scan(**kwargs)
            items.extend(page.get("Items", []))
            if "LastEvaluatedKey" not in page:
                break
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
        out = [WatchSource.model_validate(from_dynamo(i)) for i in items if i.get("source_id") != META_ID]
        return sorted(out, key=lambda s: s.source_id)

    def update_source_version(
        self,
        source_id: str,
        expected_sha: str | None,
        new_sha: str,
        label: str,
        version_ts: str,
        status: str | None,
    ) -> bool:
        names = {"#sha": "last_sha256"}
        values: dict[str, Any] = {":sha": new_sha, ":label": label, ":ts": version_ts, ":now": iso_now()}
        sets = ["#sha = :sha", "latest_version_label = :label", "latest_version_ts = :ts", "last_checked_at = :now"]
        if status is not None:
            sets.append("current_status = :st")
            values[":st"] = status
        if expected_sha is None:
            cond = "attribute_exists(source_id) AND (attribute_not_exists(#sha) OR attribute_type(#sha, :null))"
            values[":null"] = "NULL"
        else:
            cond = "attribute_exists(source_id) AND #sha = :expected"
            values[":expected"] = expected_sha
        try:
            self.sources.update_item(
                Key={"source_id": source_id},
                UpdateExpression="SET " + ", ".join(sets),
                ConditionExpression=cond,
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
            )
            return True
        except ClientError as exc:
            if _conditional_failed(exc):
                return False
            raise

    def set_source_fields(self, source_id: str, patch: dict[str, Any]) -> None:
        if not patch:
            return
        names = {f"#f{i}": k for i, k in enumerate(patch)}
        values = {f":v{i}": to_dynamo(v) for i, v in enumerate(patch.values())}
        expr = "SET " + ", ".join(f"#f{i} = :v{i}" for i in range(len(patch)))
        try:
            self.sources.update_item(
                Key={"source_id": source_id},
                UpdateExpression=expr,
                ConditionExpression="attribute_exists(source_id)",
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
            )
        except ClientError as exc:
            if not _conditional_failed(exc):
                raise

    def claim_manual_check(self, source_id: str, now: str, not_after: str) -> bool:
        try:
            self.sources.update_item(
                Key={"source_id": source_id},
                UpdateExpression="SET last_manual_check_at = :now",
                ConditionExpression=(
                    "attribute_exists(source_id) AND (attribute_not_exists(last_manual_check_at) "
                    "OR attribute_type(last_manual_check_at, :null) OR last_manual_check_at < :limit)"
                ),
                ExpressionAttributeValues={":now": now, ":limit": not_after, ":null": "NULL"},
            )
            return True
        except ClientError as exc:
            if _conditional_failed(exc):
                return False
            raise

    def incr_noise(self, source_id: str) -> None:
        self.sources.update_item(
            Key={"source_id": source_id},
            UpdateExpression="ADD noise_discarded_count :one",
            ExpressionAttributeValues={":one": 1},
        )

    def append_checklist(self, source_id: str, item: dict[str, Any]) -> None:
        self.sources.update_item(
            Key={"source_id": source_id},
            UpdateExpression="SET checklist = list_append(if_not_exists(checklist, :empty), :item)",
            ExpressionAttributeValues={":empty": [], ":item": [to_dynamo(item)]},
        )

    # ---------------------------------------------------------------- versiones
    def put_version(self, v: Version) -> None:
        try:
            self.versions.put_item(
                Item=to_dynamo(v.model_dump(mode="json")),
                ConditionExpression="attribute_not_exists(version_ts)",
            )
        except ClientError as exc:
            if _conditional_failed(exc):
                raise FileExistsError(f"La versión {v.source_id}/{v.version_ts} ya existe") from exc
            raise

    def update_version_outcome(self, source_id: str, version_ts: str, outcome: str) -> None:
        self.versions.update_item(
            Key={"source_id": source_id, "version_ts": version_ts},
            UpdateExpression="SET pipeline_outcome = :o",
            ConditionExpression="attribute_exists(version_ts)",
            ExpressionAttributeValues={":o": outcome},
        )

    def get_version(self, source_id: str, version_ts: str) -> Version | None:
        item = self.versions.get_item(
            Key={"source_id": source_id, "version_ts": version_ts}, ConsistentRead=True
        ).get("Item")
        return Version.model_validate(from_dynamo(item)) if item else None

    def _query_all(self, table, **kwargs) -> list[dict]:
        items: list[dict] = []
        while True:
            page = table.query(**kwargs)
            items.extend(page.get("Items", []))
            if "LastEvaluatedKey" not in page:
                return items
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def find_pending_version(self, source_id: str, sha256: str) -> Version | None:
        items = self._query_all(
            self.versions,
            KeyConditionExpression=Key("source_id").eq(source_id),
            FilterExpression=Attr("sha256").eq(sha256) & Attr("pipeline_outcome").eq("ANALYSIS_FAILED"),
            ScanIndexForward=False,
            ConsistentRead=True,
        )
        return Version.model_validate(from_dynamo(items[0])) if items else None

    def list_versions(self, source_id: str) -> list[Version]:
        items = self._query_all(
            self.versions, KeyConditionExpression=Key("source_id").eq(source_id), ConsistentRead=True
        )
        return sorted((Version.model_validate(from_dynamo(i)) for i in items), key=lambda v: v.version_ts)

    # ------------------------------------------------------- metadatos/contadores
    def incr_counter(self, key: str) -> int:
        resp = self.sources.update_item(
            Key={"source_id": META_ID},
            UpdateExpression="ADD #k :one",
            ExpressionAttributeNames={"#k": key},
            ExpressionAttributeValues={":one": 1},
            ReturnValues="UPDATED_NEW",
        )
        return int(resp["Attributes"][key])

    def get_meta(self, key: str) -> str | None:
        item = self.sources.get_item(Key={"source_id": META_ID}, ConsistentRead=True).get("Item") or {}
        value = item.get(key)
        return None if value is None else str(from_dynamo(value))

    def put_meta(self, key: str, value: str) -> None:
        self.sources.update_item(
            Key={"source_id": META_ID},
            UpdateExpression="SET #k = :v",
            ExpressionAttributeNames={"#k": key},
            ExpressionAttributeValues={":v": value},
        )

    # ------------------------------------------------------------------ eventos
    def put_event(self, e: Event) -> None:
        self.events.put_item(
            Item=to_dynamo(e.model_dump(mode="json")),
            ConditionExpression="attribute_not_exists(event_id)",
        )

    def get_event(self, source_id: str, event_id: str) -> Event | None:
        item = self.events.get_item(Key={"source_id": source_id, "event_id": event_id}, ConsistentRead=True).get(
            "Item"
        )
        return Event.model_validate(from_dynamo(item)) if item else None

    def list_events_by_type(self, event_type: str) -> list[Event]:
        items = self._query_all(
            self.events,
            IndexName="StatusIndex",
            KeyConditionExpression=Key("event_type").eq(event_type),
            ScanIndexForward=False,
        )
        events = [Event.model_validate(from_dynamo(i)) for i in items]
        return sorted(events, key=lambda e: (e.created_at, e.event_id), reverse=True)

    def list_events_for_source(self, source_id: str) -> list[Event]:
        items = self._query_all(
            self.events, KeyConditionExpression=Key("source_id").eq(source_id), ConsistentRead=True
        )
        events = [Event.model_validate(from_dynamo(i)) for i in items]
        return sorted(events, key=lambda e: (e.created_at, e.event_id))

    def transition_action(
        self,
        source_id: str,
        event_id: str,
        action_id: str,
        to_status: str,
        patch: dict[str, Any],
        expected_status: str = "PENDING_APPROVAL",
    ) -> bool:
        event = self.get_event(source_id, event_id)
        if event is None:
            return False
        idx = next((i for i, a in enumerate(event.proposed_actions) if a.action_id == action_id), None)
        if idx is None:
            return False
        path = f"proposed_actions[{idx}]"
        names = {"#st": "status"}
        values: dict[str, Any] = {":to": to_status, ":expected": expected_status, ":aid": action_id}
        sets = [f"{path}.#st = :to"]
        for i, (k, v) in enumerate(patch.items()):
            names[f"#p{i}"] = k
            values[f":p{i}"] = to_dynamo(v)
            sets.append(f"{path}.#p{i} = :p{i}")
        try:
            self.events.update_item(
                Key={"source_id": source_id, "event_id": event_id},
                UpdateExpression="SET " + ", ".join(sets),
                ConditionExpression=f"{path}.action_id = :aid AND {path}.#st = :expected",
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
            )
            return True
        except ClientError as exc:
            if _conditional_failed(exc):
                return False
            raise

    def set_event_notification(
        self,
        source_id: str,
        event_id: str,
        patch: dict[str, Any],
        expected_status: str,
        expected_attempts: int,
        expected_claimed_at: str | None = None,
    ) -> bool:
        if not patch:
            return False
        names = {"#n": "notification", "#st": "status", "#at": "attempts"}
        values: dict[str, Any] = {":es": expected_status, ":ea": expected_attempts}
        cond = "#n.#st = :es AND #n.#at = :ea"
        if expected_claimed_at is not None:
            names["#cl"] = "claimed_at"
            values[":ec"] = expected_claimed_at
            cond += " AND #n.#cl = :ec"
        sets = []
        for i, (k, v) in enumerate(patch.items()):
            names[f"#p{i}"] = k
            values[f":p{i}"] = to_dynamo(v)
            sets.append(f"#n.#p{i} = :p{i}")
        try:
            self.events.update_item(
                Key={"source_id": source_id, "event_id": event_id},
                UpdateExpression="SET " + ", ".join(sets),
                ConditionExpression=cond,
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
            )
            return True
        except ClientError as exc:
            if _conditional_failed(exc):
                return False
            raise

    # --------------------------------------------------------------- revisiones
    def put_check_run(self, run: CheckRun) -> None:
        item = to_dynamo(run.model_dump(mode="json"))
        item.update(
            pk="RUN",
            sk=f"{run.started_at}#{run.run_id}",
            expires_at=int(parse_iso(run.started_at).timestamp()) + CHECK_RUN_TTL_DAYS * 86400,
        )
        self.check_runs.put_item(Item=item)

    def list_check_runs(self, before: str | None = None, limit: int = 200) -> list[CheckRun]:
        cond = Key("pk").eq("RUN") & Key("sk").lt(before or "9999")
        resp = self.check_runs.query(KeyConditionExpression=cond, ScanIndexForward=False, Limit=limit)
        fields = set(CheckRun.model_fields)
        return [
            CheckRun.model_validate({k: v for k, v in from_dynamo(i).items() if k in fields})
            for i in resp.get("Items", [])
        ]

    # ------------------------------------------------------------ reinicio demo
    def delete_source_data(self, source_id: str) -> None:
        for table, sk in ((self.versions, "version_ts"), (self.events, "event_id")):
            items = self._query_all(
                table,
                KeyConditionExpression=Key("source_id").eq(source_id),
                ProjectionExpression="source_id, #sk",
                ExpressionAttributeNames={"#sk": sk},
            )
            with table.batch_writer() as batch:
                for item in items:
                    batch.delete_item(Key={"source_id": item["source_id"], sk: item[sk]})

    def delete_source(self, source_id: str) -> None:
        """Borra versiones, eventos y el registro (con su checklist). No toca `__meta__`."""
        if source_id == META_ID:
            raise ValueError("No se puede borrar el registro __meta__")
        self.delete_source_data(source_id)
        self.sources.delete_item(Key={"source_id": source_id})
