"""Bounded public-PDF source audit helper, outside the production data path.

Only five pre-observed CNInfo announcement URLs are allowed. No login, cookies,
secrets, arbitrary URL, retries or browser automation are used. Extraction locates
pages for human verification; extracted text alone does not prove table semantics.
"""
from __future__ import annotations

import argparse
import decimal
import datetime as dt
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
OLD = ROOT / "artifacts/validation/source-probe-20261014T121431Z-host-e17eef"
AS_OF = "2026-10-15"
DOCUMENTS = (
    ("600519", "2025-06-30", "finalpage/2025-08-13/1224462930.PDF"),
    ("000858", "2026-06-30", "finalpage/2026-08-29/1225531252.PDF"),
    ("000858", "2025-06-30", "finalpage/2026-04-30/1225273126.PDF"),
    ("300750", "2026-06-30", "finalpage/2026-07-25/1225441586.PDF"),
    ("300750", "2025-06-30", "finalpage/2025-07-31/1224342874.PDF"),
)

FIELDS = {
    "TOTAL_ASSETS": ("balance_sheet", "资产总计", "point_in_time"),
    "TOTAL_LIABILITIES": ("balance_sheet", "负债合计", "point_in_time"),
    "OPERATE_INCOME": ("income_statement", "其中：营业收入", "year_to_date"),
    "PARENT_NETPROFIT": ("income_statement", "归属于母公司股东的净利润", "year_to_date"),
    "NETPROFIT": ("income_statement", "五、净利润", "year_to_date"),
    "NETCASH_OPERATE": ("cash_flow", "经营活动产生的现金流量净额", "year_to_date"),
}
# Expected PDF amounts were transcribed from located official tables, not from the
# API. Field order is the insertion order of FIELDS. CATL amounts remain thousand
# yuan here; comparison explicitly multiplies by 1000 once and only once.
TRANSCRIPTIONS = {
    ("600519", "2026-06-30"): {
        "pages": [26, 27, 30, 31, 31, 34], "headers": [25, 30, 33], "currency_page": 25,
        "amounts": ["309050784569.31", "46954432394.95", "90703260964.48", "44516880421.86", "46033330566.78", "70690750119.06"],
    },
    ("600519", "2025-06-30"): {
        "pages": [25, 26, 28, 29, 29, 32], "headers": [24, 28, 31], "currency_page": 24,
        "amounts": ["292257789095.51", "43122202832.76", "89389354416.84", "45402962298.10", "46986681449.24", "13119061031.33"],
    },
    ("000858", "2026-06-30"): {
        "pages": [34, 35, 38, 39, 39, 42], "headers": [33, 38, 41], "currency_page": 54,
        "amounts": ["184999362605.88", "64054972918.06", "28416674541.77", "8752942991.31", "8996132822.30", "-2153568792.32"],
    },
    ("000858", "2025-06-30"): {
        "pages": [32, 33, 35, 37, 36, 39], "headers": [31, 35, 39], "currency_page": 54,
        "amounts": ["202980749343.69", "74104467263.57", "23509972048.65", "4623850715.13", "4880304115.28", "31136736628.58"],
    },
    ("300750", "2026-06-30"): {
        "pages": [73, 74, 77, 78, 78, 81], "headers": [72, 77, 80], "currency_page": 95,
        "amounts": ["1138880789", "724925558", "276916580", "43284002", "47030638", "60216851"],
    },
    ("300750", "2025-06-30"): {
        "pages": [64, 65, 68, 69, 69, 72], "headers": [63, 68, 71], "currency_page": 84,
        "amounts": ["867181431", "542792019", "178886253", "30485139", "32365447", "58687066"],
    },
}


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def save(path: pathlib.Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def download(out: pathlib.Path) -> int:
    """No request is made until all five paths match prior preserved responses."""
    candidates = {}
    for p in OLD.glob("*periodic_announcements*.body"):
        raw = p.read_bytes()
        for a in json.loads(raw)["announcements"]:
            candidates[a["adjunctUrl"]] = {"path": str(p.relative_to(ROOT)), "sha256": digest(raw), "announcement": a}
    for _, _, adjunct in DOCUMENTS:
        if adjunct not in candidates:
            raise ValueError("allowed document no longer matches preserved response")
    curl = shutil.which("curl.exe") or shutil.which("curl")
    if not curl:
        raise RuntimeError("curl unavailable")
    manifest = {"schema_version": "s2-public-pdf-audit.v1", "as_of": AS_OF,
                "limits": {"requests_max": 5, "per_request_seconds": 15, "max_response_bytes": 8 * 1024 * 1024,
                           "retries": 0, "redirects": 0}, "records": []}
    out.mkdir(parents=True, exist_ok=False)
    for code, period, adjunct in DOCUMENTS:
        path = out / f"{code}-{period}.pdf"
        url = "https://static.cninfo.com.cn/" + adjunct
        record = {"company_code": code, "period": period, "url": url,
                  "started_at": dt.datetime.now(dt.timezone.utc).isoformat(), "file": str(path.relative_to(ROOT)),
                  "announcement_source": candidates[adjunct]}
        start = time.monotonic()
        try:
            r = subprocess.run([curl, "-q", "--silent", "--show-error", "--proto", "=https", "--max-redirs", "0",
                                "--max-time", "15", "--connect-timeout", "8", "--retry", "0", "--max-filesize", str(8 * 1024 * 1024),
                                "--header", "User-Agent: FinRunSourceAudit/0.1", "--header", "Referer: https://www.cninfo.com.cn/",
                                "--output", str(path), "--write-out", "%{http_code}|%{content_type}|%{size_download}", url],
                               capture_output=True, timeout=18, check=False)
            record.update(exit_code=r.returncode, response=r.stdout.decode("utf-8", "replace"),
                          error=r.stderr.decode("utf-8", "replace")[:500])
        except subprocess.TimeoutExpired:
            record.update(exit_code=28, response="000", error="bounded process timeout")
        raw = path.read_bytes() if path.exists() else b""
        record.update(bytes=len(raw), sha256=digest(raw), seconds=round(time.monotonic() - start, 3),
                      status="pass" if record["exit_code"] == 0 and record["response"].startswith("200|") and raw.startswith(b"%PDF") else "fail")
        manifest["records"].append(record)
        save(out / "manifest.json", manifest)
        print(code, period, record["status"], record["response"], flush=True)
        if record["status"] != "pass":
            # All PDFs share this host: stop rather than repeatedly hitting a blocked host.
            return 1
    return 0


def extract(out: pathlib.Path) -> int:
    import pymupdf
    original_audit = json.loads((ROOT / "artifacts/validation/source-probe-600519-field-audit.json").read_text(encoding="utf-8"))
    records = [{"company_code": "600519", "period": "2026-06-30", "file": "artifacts/validation/source-probe-600519-2026h1-official.pdf",
                "sha256": original_audit["pdf_sha256"], "url": original_audit["official_url"]}]
    records += json.loads((out / "manifest.json").read_text(encoding="utf-8"))["records"]
    result = []
    for record in records:
        if record.get("status", "pass") != "pass":
            continue
        path = ROOT / record["file"]
        if digest(path.read_bytes()) != record["sha256"]:
            raise ValueError("PDF content no longer matches recorded download hash")
        with pymupdf.open(path) as doc:
            stem = f"{record['company_code']}-{record['period']}"
            selected = []
            for n, page in enumerate(doc):
                text = page.get_text()
                if any(x in text.replace(" ", "") for x in ("合并资产负债表", "合并利润表", "合并现金流量表")):
                    selected.extend(range(n, min(n + 4, len(doc))))
            selected = sorted(set([0, *selected]))
            text = "\n\n".join(f"=== PHYSICAL PAGE {n + 1} ===\n{doc[n].get_text()}" for n in selected)
            (out / f"{stem}-located.txt").write_text(text, encoding="utf-8")
            result.append({"company_code": record["company_code"], "period": record["period"], "file": record["file"],
                           "official_url": record["url"], "sha256": digest(path.read_bytes()), "bytes": path.stat().st_size,
                           "page_count": len(doc), "pdf_metadata": doc.metadata,
                           "physical_pages_extracted": [n + 1 for n in selected]})
            print(stem, "pages", len(doc), "located", [n + 1 for n in selected], flush=True)
    save(out / "extraction.json", result)
    return 0


def verify(out: pathlib.Path, visual_reviewed: bool) -> int:
    import pymupdf
    from PIL import Image, ImageDraw

    extraction = json.loads((out / "extraction.json").read_text(encoding="utf-8"))
    index = {(r["company_code"], r["period"]): r for r in extraction}
    raw_index = {}
    manifest = json.loads((OLD / "manifest.json").read_text(encoding="utf-8"))
    for record in manifest["records"]:
        if record["kind"] in {"balance_sheet", "income_statement", "cash_flow"}:
            path = OLD / record["raw_response_path"]
            raw = path.read_bytes()
            if digest(raw) != record["raw_response_sha256"]:
                raise ValueError("preserved response hash mismatch")
            obj = json.loads(raw, parse_float=decimal.Decimal)
            for row in obj["data"]:
                raw_index[(record["company_code"], row["REPORT_DATE"][:10], record["kind"])] = (row, str(path.relative_to(ROOT)), digest(raw))
    checks, documents, previews = [], [], []
    header_terms = ["合并资产负债表", "合并利润表", "合并现金流量表"]
    for (code, period), transcription in TRANSCRIPTIONS.items():
        record = index[(code, period)]
        file = ROOT / record["file"]
        with pymupdf.open(file) as doc:
            pieces = []

            def clip(page_n: int, term: str, before: float, after: float, last: bool = False) -> None:
                page = doc[page_n - 1]
                rects = page.search_for(term)
                if not rects:
                    raise ValueError(f"missing clip label {code} {period} page {page_n} {term}")
                rect = rects[-1] if last else rects[0]
                region = pymupdf.Rect(0, max(0, rect.y0 - before), page.rect.width, min(page.rect.height, rect.y1 + after))
                pix = page.get_pixmap(matrix=pymupdf.Matrix(1.6, 1.6), clip=region, alpha=False)
                image = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                pieces.append((f"p.{page_n}: {term}", image))

            for page_n, term in zip(transcription["headers"], header_terms):
                clip(page_n, term, 5, 125)
            currency_page = transcription["currency_page"]
            currency_term = "币种" if code == "600519" else "记账本位币"
            clip(currency_page, currency_term, 6, 70)
            unit_factor = decimal.Decimal(1000 if code == "300750" else 1)
            for (field, (kind, label, grain)), page_n, amount in zip(FIELDS.items(), transcription["pages"], transcription["amounts"]):
                formatted = f"{decimal.Decimal(amount):,.2f}" if unit_factor == 1 else f"{decimal.Decimal(amount):,.0f}"
                if formatted not in doc[page_n - 1].get_text():
                    raise ValueError(f"transcription not found on exact official page: {code} {period} {field}")
                row, source_path, source_hash = raw_index[(code, period, kind)]
                expected = decimal.Decimal(amount) * unit_factor
                checks.append({"company_code": code, "period": period, "field": field, "official_label": label,
                               "pdf": record["file"], "pdf_sha256": record["sha256"], "pdf_physical_page": page_n,
                               "pdf_amount_decimal": amount, "pdf_unit": "thousand_yuan" if code == "300750" else "yuan",
                               "pdf_to_yuan_factor": str(unit_factor), "normalized_pdf_yuan_decimal": str(expected),
                               "source_yuan_decimal": str(row[field]), "source_raw_path": source_path, "source_raw_sha256": source_hash,
                               "currency": row["CURRENCY"], "scope": "consolidated", "grain": grain,
                               "match": expected == decimal.Decimal(str(row[field]))})
                clip(page_n, label, 5, 62, last=(field == "TOTAL_LIABILITIES"))
            width = max(im.width for _, im in pieces)
            height = sum(im.height + 30 for _, im in pieces)
            sheet = Image.new("RGB", (width, height), "white")
            draw = ImageDraw.Draw(sheet)
            y = 0
            for label, im in pieces:
                # ASCII page labels avoid machine-specific font dependencies.
                draw.text((8, y + 5), label.split(":")[0], fill="black")
                sheet.paste(im, (0, y + 30))
                y += im.height + 30
            preview = out / f"{code}-{period}-review.png"
            sheet.save(preview)
            previews.append(str(preview.relative_to(ROOT)))
            document = {**record, "table_header_physical_pages": dict(zip(["balance_sheet", "income_statement", "cash_flow"], transcription["headers"])),
                        "currency_evidence_physical_page": currency_page, "visual_review_file": str(preview.relative_to(ROOT)),
                        "visual_review_confirmed": visual_reviewed, "unit": "thousand_yuan" if code == "300750" else "yuan"}
            compact_cover = "".join(doc[0].get_text().split())
            document["cover_period_year_matches"] = period[:4] + "年半年度报告" in compact_cover
            creation = record["pdf_metadata"].get("creationDate", "")
            document["pdf_metadata_date_not_after_as_of"] = creation.startswith("D:") and creation[2:10] <= AS_OF.replace("-", "")
            if code == "000858" and period == "2025-06-30":
                document["metadata_caveat"] = "PDF creationDate has unusual +10'02' offset; preserve verbatim, do not interpret as trusted disclosure timestamp. Cover retains original 2025-08-28; corrected-announcement metadata is 2026-04-30."
            documents.append(document)
    # Verify prior-period income/cash rows against comparative columns in the
    # latest report too. The balance-sheet comparative columns are YEAR END and
    # are deliberately excluded from this prior-year-H1 comparison.
    for code in ("600519", "000858", "300750"):
        current = index[(code, "2026-06-30")]
        prior = TRANSCRIPTIONS[(code, "2025-06-30")]
        layout = TRANSCRIPTIONS[(code, "2026-06-30")]
        with pymupdf.open(ROOT / current["file"]) as doc:
            for i, (field, (kind, label, grain)) in enumerate(FIELDS.items()):
                if kind == "balance_sheet":
                    continue
                amount = prior["amounts"][i]
                amount_dec = decimal.Decimal(amount)
                factor = decimal.Decimal(1000 if code == "300750" else 1)
                formatted = f"{amount_dec:,.0f}" if factor == 1000 else f"{amount_dec:,.2f}"
                page_n = layout["pages"][i]
                found = formatted in doc[page_n - 1].get_text()
                row, source_path, source_hash = raw_index[(code, "2025-06-30", kind)]
                checks.append({"company_code": code, "period": "2025-06-30", "field": field,
                               "comparison": "prior-year-H1 comparative column in latest official H1 report",
                               "pdf": current["file"], "pdf_sha256": current["sha256"], "pdf_physical_page": page_n,
                               "pdf_amount_decimal": amount, "pdf_to_yuan_factor": str(factor),
                               "source_yuan_decimal": str(row[field]), "source_raw_path": source_path,
                               "source_raw_sha256": source_hash,
                               "match": found and amount_dec * factor == decimal.Decimal(str(row[field]))})
    output = {"schema_version": "s2-source-audit-evidence.v1", "as_of": AS_OF,
              "status": "pass_limited_field_audit" if visual_reviewed and all(c["match"] for c in checks) else "pending_visual_review",
              "scope": "Three companies, 2026/2025 H1, six fields in consolidated statements only. Does not prove current latest among all periodic report categories or automatic binding of corrections to provider values.",
              "new_public_pdf_requests": 5, "reused_public_pdfs": 1, "documents": documents,
              "audit_helper_sha256": digest(pathlib.Path(__file__).read_bytes()),
              "download_manifest": {"path": str((out / "manifest.json").relative_to(ROOT)), "sha256": digest((out / "manifest.json").read_bytes())},
              "checks_count": len(checks), "checks": checks, "preview_files": previews,
              "warnings": ["CATL PDF uses thousand yuan while API already uses yuan; do not multiply API values by 1000.",
                           "H1 balance-sheet comparison is prior-year end; prior-year H1 point values were checked against separate official H1 reports.",
                           "Latest-report selection across annual/Q1/H1/Q3 categories remains a separate runtime validation.",
                           "UPDATE_DATE is source metadata, not proof that every corrected announcement is incorporated."]}
    save(out / "field-audit.json", output)
    shared = ROOT / "docs/evidence/s2-source-audit-20261015.json"
    shared.parent.mkdir(parents=True, exist_ok=True)
    save(shared, output)
    print(json.dumps({"checks": len(checks), "matched": sum(c["match"] for c in checks), "status": output["status"], "previews": previews}, ensure_ascii=False))
    return 0 if all(c["match"] for c in checks) else 1


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("download", "extract", "verify"))
    p.add_argument("--output", default="artifacts/validation/s2-source-audit-20261015")
    p.add_argument("--confirm-visual-review", action="store_true", help="Only after all six review sheets have actually been visually inspected")
    a = p.parse_args()
    out = (ROOT / a.output).resolve()
    allowed = (ROOT / "artifacts/validation").resolve()
    if not out.is_relative_to(allowed) or not out.name.startswith("s2-source-audit-"):
        p.error("output must be a new s2-source-audit-* directory under artifacts/validation")
    if a.action == "download":
        return download(out)
    return extract(out) if a.action == "extract" else verify(out, a.confirm_visual_review)


if __name__ == "__main__":
    raise SystemExit(main())
