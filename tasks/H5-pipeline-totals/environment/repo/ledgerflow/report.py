def render(report):
    lines = [f"Report ({report.base}) - {report.count} transactions"]
    for title, data in (("Category", report.by_category), ("Month", report.by_month),
                        ("Account", report.by_account)):
        lines.append(f"{title} totals")
        width = max((len(k) for k in data), default=0)
        for k, v in data.items():
            lines.append(f"  {k.ljust(width)}  {v:>12.2f}")
    lines.append(f"Grand total  {report.grand_total:.2f}")
    return "\n".join(lines)
