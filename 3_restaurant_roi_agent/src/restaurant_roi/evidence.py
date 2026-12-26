"""证据库：每个关键数字都可追溯到来源、工具、参数、口径、时间、置信度与血缘。"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from restaurant_roi.models import Evidence

SOURCE_TYPES = ("user", "mock", "mcp", "assumption", "computed")
SOURCE_TYPE_SET = set(SOURCE_TYPES)


def new_evidence_id() -> str:
    return "EV-" + uuid.uuid4().hex[:8].upper()


@dataclass
class PendingEvidence:
    evidence_id: str
    key: str
    source_type: str
    source_name: str
    tool_name: str | None
    metric: str
    label: str
    value_num: float | None
    value_text: str | None
    unit: str | None
    params: dict[str, Any]
    caliber: str
    confidence: float
    as_of: str
    is_sample: bool
    lineage: list[str] = field(default_factory=list)

    def to_index_entry(self) -> dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "key": self.key,
            "metric": self.metric,
            "label": self.label,
            "source_type": self.source_type,
            "source_name": self.source_name,
            "tool_name": self.tool_name,
            "value_num": self.value_num,
            "value_text": self.value_text,
            "unit": self.unit,
            "params": self.params,
            "caliber": self.caliber,
            "confidence": self.confidence,
            "as_of": self.as_of,
            "is_sample": self.is_sample,
            "lineage": self.lineage,
        }


class EvidenceCollector:
    """一次测算过程中的内存证据收集器；落库后由 Evidence 表作为唯一事实来源。"""

    def __init__(self) -> None:
        self._records: list[PendingEvidence] = []
        self._by_key: dict[str, str] = {}
        self._by_id: dict[str, PendingEvidence] = {}

    def add(
        self,
        key: str,
        *,
        source_type: str,
        source_name: str,
        metric: str | None = None,
        label: str | None = None,
        value_num: float | None = None,
        value_text: str | None = None,
        unit: str | None = None,
        tool_name: str | None = None,
        params: dict[str, Any] | None = None,
        caliber: str = "",
        confidence: float = 1.0,
        as_of: str = "",
        is_sample: bool = False,
        parents: list[str] | None = None,
    ) -> str:
        if source_type not in SOURCE_TYPE_SET:
            raise ValueError(f"非法 source_type：{source_type}")
        if key in self._by_key:
            raise ValueError(f"证据 key 重复：{key}")
        eid = new_evidence_id()
        while eid in self._by_id:
            eid = new_evidence_id()
        lineage: list[str] = []
        for parent in parents or []:
            if parent in self._by_key:
                lineage.append(self._by_key[parent])
            elif parent in self._by_id:
                lineage.append(parent)
            else:
                raise KeyError(f"证据血缘引用了不存在的父级：{parent}")
        record = PendingEvidence(
            evidence_id=eid,
            key=key,
            source_type=source_type,
            source_name=source_name,
            tool_name=tool_name,
            metric=metric or key,
            label=label or key,
            value_num=value_num,
            value_text=value_text,
            unit=unit,
            params=params or {},
            caliber=caliber,
            confidence=float(max(0.0, min(1.0, confidence))),
            as_of=as_of,
            is_sample=bool(is_sample),
            lineage=lineage,
        )
        self._records.append(record)
        self._by_key[key] = eid
        self._by_id[eid] = record
        return eid

    def id(self, key: str) -> str:
        return self._by_key[key]

    def has(self, key: str) -> bool:
        return key in self._by_key

    def record(self, key: str) -> PendingEvidence:
        return self._by_id[self._by_key[key]]

    def records(self) -> list[PendingEvidence]:
        return list(self._records)

    def key_to_eid(self) -> dict[str, str]:
        return dict(self._by_key)

    def metric_map(self) -> dict[str, dict[str, Any]]:
        result: dict[str, dict[str, Any]] = {}
        for rec in self._records:
            result[rec.key] = {
                "value": rec.value_num,
                "value_text": rec.value_text,
                "unit": rec.unit,
                "evidence_id": rec.evidence_id,
            }
        return result

    def to_index(self) -> dict[str, dict[str, Any]]:
        return {rec.evidence_id: rec.to_index_entry() for rec in self._records}

    def summary_counts(self) -> dict[str, int]:
        counts = {source: 0 for source in SOURCE_TYPES}
        for rec in self._records:
            counts[rec.source_type] += 1
        return counts


def save_evidence(
    session: Session,
    *,
    project_id: str,
    scenario_id: str | None,
    version_id: str | None,
    collector: EvidenceCollector,
) -> list[Evidence]:
    rows: list[Evidence] = []
    for rec in collector.records():
        rows.append(
            Evidence(
                evidence_id=rec.evidence_id,
                project_id=project_id,
                scenario_id=scenario_id,
                version_id=version_id,
                source_type=rec.source_type,
                source_name=rec.source_name,
                tool_name=rec.tool_name,
                metric=rec.metric,
                label=rec.label,
                value_num=rec.value_num,
                value_text=rec.value_text,
                unit=rec.unit,
                params_json=rec.params,
                caliber=rec.caliber,
                confidence=rec.confidence,
                as_of=rec.as_of,
                is_sample=rec.is_sample,
                lineage_json=list(rec.lineage),
            )
        )
    session.add_all(rows)
    return rows


def evidence_to_dict(row: Evidence) -> dict[str, Any]:
    return {
        "evidence_id": row.evidence_id,
        "project_id": row.project_id,
        "scenario_id": row.scenario_id,
        "version_id": row.version_id,
        "source_type": row.source_type,
        "source_name": row.source_name,
        "tool_name": row.tool_name,
        "metric": row.metric,
        "label": row.label,
        "value_num": row.value_num,
        "value_text": row.value_text,
        "unit": row.unit,
        "params": row.params_json or {},
        "caliber": row.caliber,
        "confidence": row.confidence,
        "as_of": row.as_of,
        "is_sample": row.is_sample,
        "lineage": row.lineage_json or [],
        "created_at": row.created_at,
    }


def get_evidence(session: Session, evidence_id: str) -> Evidence | None:
    return session.get(Evidence, evidence_id)


def list_evidence(
    session: Session,
    project_id: str,
    *,
    scenario_id: str | None = None,
    version_id: str | None = None,
    source_type: str | None = None,
    metric_contains: str | None = None,
    limit: int = 500,
) -> list[Evidence]:
    stmt = select(Evidence).where(Evidence.project_id == project_id)
    if scenario_id:
        stmt = stmt.where(Evidence.scenario_id == scenario_id)
    if version_id:
        stmt = stmt.where(Evidence.version_id == version_id)
    if source_type:
        stmt = stmt.where(Evidence.source_type == source_type)
    if metric_contains:
        stmt = stmt.where(Evidence.metric.contains(metric_contains))
    stmt = stmt.order_by(Evidence.created_at.desc(), Evidence.metric.asc()).limit(limit)
    return list(session.scalars(stmt))


def lineage_records(session: Session, ids: list[str]) -> list[dict[str, Any]]:
    if not ids:
        return []
    rows = list(session.scalars(select(Evidence).where(Evidence.evidence_id.in_(ids))))
    by_id = {row.evidence_id: row for row in rows}
    return [evidence_to_dict(by_id[i]) for i in ids if i in by_id]
