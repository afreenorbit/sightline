"""Persistence: local files (dev, offline demo) or AWS (Amazon DynamoDB + Amazon S3)."""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import uuid
from typing import Optional, Protocol

from .config import settings
from .schemas import ActionLogEntry, LabelReading, ReviewDecision, SiteDecision, VerificationResult


class Store(Protocol):
    def put_image(self, image_id: str, jpeg: bytes) -> str: ...
    def get_image(self, image_id: str) -> Optional[bytes]: ...
    def put_reading(self, r: LabelReading) -> None: ...
    def get_reading(self, reading_id: str) -> Optional[LabelReading]: ...
    def put_result(self, r: VerificationResult) -> None: ...
    def get_result(self, result_id: str) -> Optional[VerificationResult]: ...
    def list_results(self, project_id: str) -> list[VerificationResult]: ...
    def get_idem(self, key: str) -> Optional[str]: ...
    def put_idem(self, key: str, result_id: str) -> None: ...
    def append_log(self, e: ActionLogEntry) -> None: ...
    def list_logs(self, ref: str) -> list[ActionLogEntry]: ...
    def put_decision(self, d: SiteDecision) -> None: ...
    def get_decision(self, decision_id: str) -> Optional[SiteDecision]: ...
    def list_decisions(self, project_id: str) -> list[SiteDecision]: ...
    def delete_decision(self, d: SiteDecision) -> None: ...


class LocalStore:
    def __init__(self, root: pathlib.Path):
        self.root = root
        self.log_path = root / "actions.jsonl"
        self._dirs()

    def _dirs(self):
        for d in ("images", "readings", "results", "idem"):
            (self.root / d).mkdir(parents=True, exist_ok=True)

    def _w(self, sub: str, name: str):
        d = self.root / sub
        d.mkdir(parents=True, exist_ok=True)
        return d / name

    def put_image(self, image_id, jpeg):
        p = self._w("images", f"{image_id}.jpg")
        p.write_bytes(jpeg)
        return f"local://images/{image_id}.jpg"

    def get_image(self, image_id):
        p = self.root / "images" / f"{image_id}.jpg"
        return p.read_bytes() if p.exists() else None

    def put_reading(self, r):
        self._w("readings", f"{r.reading_id}.json").write_text(r.model_dump_json(), encoding="utf-8")

    def get_reading(self, reading_id):
        p = self.root / "readings" / f"{reading_id}.json"
        return LabelReading.model_validate_json(p.read_text(encoding="utf-8")) if p.exists() else None

    def put_result(self, r):
        self._w("results", f"{r.result_id}.json").write_text(r.model_dump_json(), encoding="utf-8")

    def get_result(self, result_id):
        p = self.root / "results" / f"{result_id}.json"
        return VerificationResult.model_validate_json(p.read_text(encoding="utf-8")) if p.exists() else None

    def list_results(self, project_id):
        out = []
        for p in (self.root / "results").glob("*.json"):
            r = VerificationResult.model_validate_json(p.read_text(encoding="utf-8"))
            if r.project_id == project_id:
                out.append(r)
        return sorted(out, key=lambda r: r.created_at, reverse=True)

    def put_decision(self, d):
        self._w("decisions", f"{d.decision_id}.json").write_text(d.model_dump_json(), encoding="utf-8")

    def get_decision(self, decision_id):
        p = self.root / "decisions" / f"{decision_id}.json"
        return SiteDecision.model_validate_json(p.read_text(encoding="utf-8")) if p.exists() else None

    def list_decisions(self, project_id):
        out = [SiteDecision.model_validate_json(p.read_text(encoding="utf-8")) for p in (self.root / "decisions").glob("*.json")]
        return sorted((d for d in out if d.project_id == project_id), key=lambda d: (d.recording_id, d.start_s))

    def delete_decision(self, d):
        (self.root / "decisions" / f"{d.decision_id}.json").unlink(missing_ok=True)

    def get_idem(self, key):
        p = self.root / "idem" / f"{key}.txt"
        return p.read_text().strip() if p.exists() else None

    def put_idem(self, key, result_id):
        self._w("idem", f"{key}.txt").write_text(result_id)

    def append_log(self, e):
        self.root.mkdir(parents=True, exist_ok=True)
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(e.model_dump_json() + "\n")

    def list_logs(self, ref):
        if not self.log_path.exists():
            return []
        out = []
        for line in self.log_path.read_text(encoding="utf-8").splitlines():
            e = ActionLogEntry.model_validate_json(line)
            if ref in {"*", e.input_ref, e.output_ref} or ref in json.dumps(e.detail):
                out.append(e)
        return out


class AwsStore:
    """DynamoDB single table (pk, sk) + S3 bucket for photos."""

    def __init__(self, table: str, bucket: str, region: str):
        import boto3

        self.t = boto3.resource("dynamodb", region_name=region).Table(table)
        self.s3 = boto3.client("s3", region_name=region)
        self.bucket = bucket

    def _put(self, pk, sk, data: str, **extra):
        self.t.put_item(Item={"pk": pk, "sk": sk, "data": data, **extra})

    def _get(self, pk, sk) -> Optional[str]:
        it = self.t.get_item(Key={"pk": pk, "sk": sk}).get("Item")
        return it["data"] if it else None

    def put_image(self, image_id, jpeg):
        key = f"images/{image_id}.jpg"
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=jpeg, ContentType="image/jpeg")
        return f"s3://{self.bucket}/{key}"

    def get_image(self, image_id):
        try:
            return self.s3.get_object(Bucket=self.bucket, Key=f"images/{image_id}.jpg")["Body"].read()
        except self.s3.exceptions.NoSuchKey:
            return None

    def put_reading(self, r):
        self._put(f"READING#{r.reading_id}", "R", r.model_dump_json())

    def get_reading(self, reading_id):
        d = self._get(f"READING#{reading_id}", "R")
        return LabelReading.model_validate_json(d) if d else None

    def put_result(self, r):
        data = r.model_dump_json()
        self._put(f"RESULT#{r.result_id}", "R", data)
        self._put(f"PROJECT#{r.project_id}", f"RESULT#{r.created_at}#{r.result_id}", data)

    def get_result(self, result_id):
        d = self._get(f"RESULT#{result_id}", "R")
        return VerificationResult.model_validate_json(d) if d else None

    def list_results(self, project_id):
        from boto3.dynamodb.conditions import Key

        items, kw = [], {"KeyConditionExpression": Key("pk").eq(f"PROJECT#{project_id}") & Key("sk").begins_with("RESULT#"),
                         "ScanIndexForward": False}
        while True:
            resp = self.t.query(**kw)
            items += resp["Items"]
            if "LastEvaluatedKey" not in resp:
                break
            kw["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
        return [VerificationResult.model_validate_json(i["data"]) for i in items]

    def put_decision(self, d):
        data = d.model_dump_json()
        self._put(f"DECISION#{d.decision_id}", "R", data)
        self._put(f"PROJECT#{d.project_id}", f"DECISION#{d.recording_id}#{d.start_s:09.2f}#{d.decision_id}", data)

    def get_decision(self, decision_id):
        d = self._get(f"DECISION#{decision_id}", "R")
        return SiteDecision.model_validate_json(d) if d else None

    def list_decisions(self, project_id):
        from boto3.dynamodb.conditions import Key

        items, kw = [], {"KeyConditionExpression": Key("pk").eq(f"PROJECT#{project_id}") & Key("sk").begins_with("DECISION#")}
        while True:
            resp = self.t.query(**kw)
            items += resp["Items"]
            if "LastEvaluatedKey" not in resp:
                break
            kw["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
        return [SiteDecision.model_validate_json(i["data"]) for i in items]

    def delete_decision(self, d):
        self.t.delete_item(Key={"pk": f"DECISION#{d.decision_id}", "sk": "R"})
        self.t.delete_item(Key={"pk": f"PROJECT#{d.project_id}", "sk": f"DECISION#{d.recording_id}#{d.start_s:09.2f}#{d.decision_id}"})

    def get_idem(self, key):
        return self._get(f"IDEM#{key}", "R")

    def put_idem(self, key, result_id):
        self._put(f"IDEM#{key}", "R", result_id)

    def append_log(self, e):
        data = e.model_dump_json()
        sk = f"{e.ts}#{uuid.uuid4().hex[:6]}"
        for ref in {e.input_ref, e.output_ref, "*"} - {""}:
            self._put(f"LOG#{ref}", sk, data)

    def list_logs(self, ref):
        from boto3.dynamodb.conditions import Key

        resp = self.t.query(KeyConditionExpression=Key("pk").eq(f"LOG#{ref}"), ScanIndexForward=True, Limit=500)
        return [ActionLogEntry.model_validate_json(i["data"]) for i in resp["Items"]]


_STORE: Optional[Store] = None


def get_store() -> Store:
    global _STORE
    if _STORE is None:
        s = settings()
        if s.store == "aws":
            _STORE = AwsStore(s.ddb_table, s.s3_bucket or "", s.aws_region)
        else:
            _STORE = LocalStore(s.var_dir)
    return _STORE


def set_store(st: Optional[Store]) -> None:
    global _STORE
    _STORE = st


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def log(actor: str, action: str, input_ref: str, output_ref: str = "", model: str = "", cost_usd: float = 0.0,
        latency_ms: int = 0, **detail) -> None:
    get_store().append_log(ActionLogEntry(ts=now(), actor=actor, action=action, input_ref=input_ref, output_ref=output_ref,
                                          model=model, cost_usd=cost_usd, latency_ms=latency_ms, detail=detail))
