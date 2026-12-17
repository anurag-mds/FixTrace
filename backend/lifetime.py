from datetime import datetime


def lifetime(events):
    """Use only observations after the latest completion. Never infer from silence."""
    repair = intact = damage = previous = None
    for event in events:
        at = datetime.fromisoformat(event["at"])
        if at.tzinfo is None or (previous and at < previous):
            raise ValueError("Invalid observation chronology")
        previous = at
        kind = event["status"]
        if kind == "Repair Completed":
            repair, intact, damage = at, None, None
        elif kind == "Reopened":
            repair = intact = damage = None
        elif kind in ("Verified", "Still intact") and damage is None:
            intact = at
        elif kind == "Damage observed" and damage is None:
            damage = at

    def stamp(value):
        return value.isoformat() if value else None

    result = dict(repair=stamp(repair), intact=stamp(intact), damage=stamp(damage), bounds=None)
    if repair and intact and damage:
        if not repair <= intact < damage:
            raise ValueError("Damage must follow an intact observation")
        result["bounds"] = [(intact-repair).total_seconds(), (damage-repair).total_seconds(),
                            (damage-intact).total_seconds()]
    return result


def example(preset="A"):
    events = [dict(status=kind, at=f"2026-12-{day:02}T10:00:00+05:30", note=note)
              for day, kind, note in [
                  (1, "Repair Completed", "Officer recorded completion."),
                  (2, "Verified", "Resident confirmed the patch."),
                  (8, "Still intact", "Patch checked again."),
                  (15, "Damage observed", "Resident identified the same defect.")]]
    if preset == "B":
        events = [events[0], dict(status="Reopened", at=events[1]["at"],
                                  note="Resident reported the hole was still present.")]
    elif preset == "C":
        events = events[:2]
    return dict(events=events, lifetime=lifetime(events))
