"""Period and app filters for the password-unlocked journal."""
from collections import Counter
from datetime import date, timedelta


def period_rows(rows, period, query="", today=None):
    today = today or date.today()
    query = query.strip().casefold()
    result = []
    for hour in rows:
        day = date.fromisoformat(hour["hour"][:10])
        if period == "Today" and day != today:
            continue
        if period == "Last 7 days" and not today-timedelta(days=6) <= day <= today:
            continue
        if period not in ("Today", "Last 7 days", "All dates") and day.isoformat() != period:
            continue
        evidence = [e for e in hour["evidence"] if query in e[2].casefold()]
        seconds = {k:v for k,v in hour["estimated_seconds"].items() if query in k.casefold()}
        if evidence or seconds:
            result.append(dict(hour=hour["hour"], evidence=evidence, estimated_seconds=seconds,
                               covered=sum(hour["estimated_seconds"].values())))
    return result


def overview(rows):
    times = Counter()
    observations = 0
    for row in rows:
        times.update(row["estimated_seconds"])
        observations += len(row["evidence"])
    total = sum(times.values()) / 60
    leaders = "   ·   ".join(f"{name}  {seconds/60:.0f} min" for name,seconds in times.most_common(3))
    return f"{total:.0f} estimated min   ·   {observations} observations" + ("\n"+leaders if leaders else "")
