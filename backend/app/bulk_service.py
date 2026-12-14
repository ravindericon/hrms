"""Bulk staff import (CSV / XLSX). One bad row never aborts the batch: each row runs in its own savepoint."""
import csv
import io
import logging
import re
from uuid import UUID

from openpyxl import load_workbook
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import staff_fields
from app.audit import write_log
from app.deps import Principal
from app.models import BulkUploadBatch, Staff, Station, Vendor

logger = logging.getLogger("hrms.bulk")
REQUIRED = ["employee_code", "name", "contact_number", "station_code"]
PHONE = re.compile(r"^\+?\d{10,15}$")
MAX_ROWS = 20000


class UnsupportedFormat(ValueError):
    pass


def parse_file(content: bytes, filename: str) -> list[dict]:
    name = filename.lower()
    if name.endswith(".csv"):
        reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
        rows = [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()} for r in reader]
    elif name.endswith(".xlsx"):
        ws = load_workbook(io.BytesIO(content), read_only=True, data_only=True).active
        it = ws.iter_rows(values_only=True)
        header = [str(h or "").strip().lower() for h in next(it, [])]
        rows = [{h: ("" if v is None else str(v).strip()) for h, v in zip(header, r)} for r in it if any(v not in (None, "") for v in r)]
    else:
        raise UnsupportedFormat("Unsupported file format. Use .csv or .xlsx")
    if len(rows) > MAX_ROWS:
        raise UnsupportedFormat(f"Too many rows (max {MAX_ROWS})")
    return rows


def import_rows(db: Session, p: Principal, rows: list[dict], filename: str) -> BulkUploadBatch:
    stations = {s.code: s for s in db.query(Station).all()}
    vendors = {v.code: v for v in db.query(Vendor).all()}
    defs = {d.key for d in staff_fields.active_defs(db)}
    batch = BulkUploadBatch(uploaded_by=p.user.id, filename=filename, total_rows=len(rows))
    failures, imported = [], 0
    for i, row in enumerate(rows, start=2):  # row 1 is the header
        try:
            missing = [c for c in REQUIRED if not row.get(c)]
            if missing:
                raise ValueError(f"missing: {', '.join(missing)}")
            if not PHONE.match(row["contact_number"].replace(" ", "")):
                raise ValueError("invalid contact_number")
            st = stations.get(row["station_code"])
            if not st:
                raise ValueError(f"unknown station_code '{row['station_code']}'")
            if not p.scope.allows_station(st.id):
                raise ValueError("station outside your scope")
            vendor = None
            if row.get("vendor_code"):
                vendor = vendors.get(row["vendor_code"])
                if not vendor:
                    raise ValueError(f"unknown vendor_code '{row['vendor_code']}'")
            if p.scope.vendor_id and (not vendor or vendor.id != p.scope.vendor_id):
                raise ValueError("vendor outside your scope")
            try:  # columns named after active custom-field keys; unknown extra columns are ignored
                custom = staff_fields.clean(db, {k: v for k, v in row.items() if k in defs}, require_all=True)
            except staff_fields.FieldError as e:
                raise ValueError(str(e))
            with db.begin_nested():
                staff = Staff(employee_code=row["employee_code"], name=row["name"], contact_number=row["contact_number"],
                              station_id=st.id, vendor_id=vendor.id if vendor else None, status="pending_kyc",
                              enrolled_via="bulk_upload", custom_fields=custom)
                db.add(staff)
                db.flush()
                write_log(db, p.actor, "staff_create", "Staff", staff.id, st.id, "bulk upload")
            imported += 1
        except IntegrityError:
            failures.append({"row": i, "error": f"duplicate employee_code '{row.get('employee_code')}'", "data": row})
        except Exception as e:  # noqa: BLE001 - per-row isolation is the point
            failures.append({"row": i, "error": str(e), "data": row})
    batch.imported, batch.failed, batch.failures = imported, len(failures), failures
    db.add(batch)
    db.flush()
    write_log(db, p.actor, "bulk_upload", "BulkUploadBatch", batch.id, None, filename,
              {"imported": imported, "failed": len(failures)})
    db.commit()
    logger.info(f"[Station: *] Bulk upload '{batch.id}': {imported} imported, {len(failures)} failed.")
    for f in failures:
        logger.warning(f"[Station: *] Skipped: row {f['row']} {f['error']}")
    return batch
