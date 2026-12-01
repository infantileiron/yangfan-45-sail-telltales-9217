from collections import defaultdict


def replay_sessions(rows, approved):
    sessions = defaultdict(lambda: dict(coach=[], lessons=[], signed=[]))
    for row in sorted(rows, key=lambda row: (row["session"], row["start"], row["sample_id"])):
        group = sessions[row["session"]]
        target = "coach" if row["decision"] == "教练回看" else "lessons"
        identifier = row["sample_id"]
        item = dict(sample_id=identifier, start=row["start"], sailing=row["sailing"])
        group[target].append(item)
        if identifier in approved:
            group["signed"].append(identifier)
    return dict(sessions)
