import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
import config


def _read_log() -> dict:
    path = Path(config.LOG_PATH)
    if not path.exists() or path.stat().st_size == 0:
        return {"commentaries": []}
    return json.loads(path.read_text())


def _write_log(data: dict):
    Path(config.LOG_PATH).write_text(json.dumps(data, indent=2))


def get_all() -> list:
    return _read_log()["commentaries"]


def get_approved_in_fy(fy_label: str | None) -> list:
    records = get_all()
    if fy_label:
        records = [r for r in records if r.get("fy_label") == fy_label]
    return [r for r in records if r.get("status") == "approved"]


def get_pending() -> list[dict]:
    return [r for r in get_all() if r.get("status") == "pending_review"]


def get_revision_requested() -> list[dict]:
    return [r for r in get_all() if r.get("status") == "revision_requested"]


def next_sequence(fy_label: str, quarter: str) -> str:
    fy_safe = fy_label.replace("/", "")
    existing = [
        r for r in get_all()
        if r.get("fy_label") == fy_label and r.get("quarter") == quarter
    ]
    seq = len(existing) + 1
    return f"{fy_safe}-{quarter}-{seq:03d}"


def create_record(
    preparer: str, fy_label: str, quarter: str,
    qtd_start, qtd_end, fytd_start, fytd_end,
    qtd_text: str, fytd_text: str,
) -> str:
    data = _read_log()
    commentary_id = next_sequence(fy_label, quarter)
    record = {
        "commentary_id": commentary_id,
        "fy_label": fy_label,
        "quarter": quarter,
        "version": 1,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "preparer": preparer,
        "reviewer": "",
        "period_qtd_start": str(qtd_start),
        "period_qtd_end": str(qtd_end),
        "period_fytd_start": str(fytd_start),
        "period_fytd_end": str(fytd_end),
        "qtd_commentary": qtd_text,
        "fytd_commentary": fytd_text,
        "qtd_commentary_submitted": qtd_text,
        "fytd_commentary_submitted": fytd_text,
        "qtd_commentary_reviewer_version": "",
        "fytd_commentary_reviewer_version": "",
        "status": "pending_review",
    }
    data["commentaries"].append(record)
    _write_log(data)
    return commentary_id


def update_record(commentary_id: str, **kwargs):
    data = _read_log()
    for r in data["commentaries"]:
        if r["commentary_id"] == commentary_id:
            r.update(kwargs)
            break
    _write_log(data)


def get_record(commentary_id: str) -> dict | None:
    for r in get_all():
        if r["commentary_id"] == commentary_id:
            return r
    return None


def approve(commentary_id: str, reviewer: str, qtd_final: str, fytd_final: str):
    update_record(
        commentary_id,
        reviewer=reviewer,
        qtd_commentary=qtd_final,
        fytd_commentary=fytd_final,
        qtd_commentary_reviewer_version=qtd_final,
        fytd_commentary_reviewer_version=fytd_final,
        status="approved",
        timestamp=datetime.now(timezone.utc).isoformat(),
    )


def return_for_revision(commentary_id: str, reviewer: str, qtd_rev: str, fytd_rev: str):
    update_record(
        commentary_id,
        reviewer=reviewer,
        qtd_commentary_reviewer_version=qtd_rev,
        fytd_commentary_reviewer_version=fytd_rev,
        status="revision_requested",
    )


def resubmit(commentary_id: str, qtd_text: str, fytd_text: str):
    record = get_record(commentary_id)
    new_version = (record or {}).get("version", 1) + 1
    update_record(
        commentary_id,
        qtd_commentary=qtd_text,
        fytd_commentary=fytd_text,
        qtd_commentary_submitted=qtd_text,
        fytd_commentary_submitted=fytd_text,
        status="pending_review",
        version=new_version,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )
