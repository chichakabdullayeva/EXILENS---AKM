import csv
import io


def report_rows(findings, level_filter, source_filter):
    return [
        {
            "Finding ID": f.id,
            "Detected UTC": f.created_at.isoformat(timespec="seconds"),
            "Source": f.source_type,
            "Source name": f.source_name,
            "Type": f.entity_type,
            "Indicator (masked)": f.entity_masked,
            "Risk": f.risk_level,
            "Score": f.risk_score,
            "Reason": f.reason,
            "URL": f.source_url,
        }
        for f in findings if f.risk_level in level_filter and f.source_type in source_filter
    ]


def export_csv(rows):
    buffer = io.StringIO(newline="")
    if rows:
        writer = csv.DictWriter(buffer, fieldnames=rows[0].keys())
        writer.writeheader()
        for row in rows:
            writer.writerow({key: "'" + value if isinstance(value, str) and
                             (value.lstrip().startswith(("=", "+", "-", "@")) or
                              value.startswith(("\t", "\r", "\n"))) else value
                             for key, value in row.items()})
    return buffer.getvalue().encode("utf-8")
