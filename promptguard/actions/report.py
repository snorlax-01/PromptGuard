"""User-facing report text shared by actions. Only masked values are ever printed."""


def _line_of(text, offset):
    return text.count("\n", 0, offset) + 1


def findings_table(event, findings):
    rows = []
    for f in findings:
        rows.append("  - %-6s %s  (%d번째 줄)" % (f.type, f.masked, _line_of(event.text, f.start)))
    return "\n".join(rows)
