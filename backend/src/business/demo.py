from random import Random

from .segments import SIGNALS, STATES

CENTERS = ((.86, .82, 9, 4, 3), (.33, .86, 18, 15, 6), (.61, .38, 12, 28, 16))
SPREAD = (.027, .026, .65, 1.15, .48)


def entry(identifier, group, session, label, start, values):
    fields = {key: round(value, 4) for key, value in zip(SIGNALS, values)}
    return dict(sample_id=identifier, split=group, session=session, coach_label=label, start=start, **fields)


def demo_rows():
    rng = Random(451129)
    rows = []
    for use, prefix, count in (("教练标注", "L", 14), ("未标注", "U", 12), ("留出", "E", 9)):
        for state, center in enumerate(CENTERS):
            for i in range(count):
                values = [rng.gauss(value, spread) for value, spread in zip(center, SPREAD)]
                label = STATES[state] if use != "未标注" else None
                number = state * count + i
                rows.append(entry(f"FY-{prefix}{number+1:03d}", use, f"{'E' if prefix=='E' else 'G'}-{i%3}",
                                  label, number*9 + (3 if prefix == "U" else 0), values))
    pending = (("出航-晨一", 44, CENTERS[0]), ("出航-晨一", 127, CENTERS[1]),
               ("出航-晨一", 191, CENTERS[2]), ("出航-晨二", 104, (.21, .17, 28, 41, 24)),
               ("出航-晨二", 82, (.87, .79, 9.1, 4.8, 3.1)))
    for i, (session, start, values) in enumerate(pending, 1):
        rows.append(entry(f"FY-P{i:02d}", "待分派", session, None, start, values))
    return rows
