import numpy as np

STATES = ("顺畅", "迎风过紧", "换舷回稳")
SIGNALS = ("windward", "leeward", "heel", "yaw", "settle")


def partition(rows):
    groups = {key: [] for key in ("教练标注", "未标注", "留出", "待分派")}
    sessions = {}
    locations = set()
    for row in sorted(rows, key=lambda row: row["sample_id"]):
        use, session = row["split"], row["session"]
        has_label = row.get("coach_label") is not None
        if has_label != (use in {"教练标注", "留出"}):
            raise ValueError(f"{row['sample_id']} 的标签与数据用途不匹配。")
        cohort = "传播池" if use in {"教练标注", "未标注"} else use
        if sessions.setdefault(session, cohort) != cohort:
            raise ValueError(f"课节 {session} 跨数据用途。")
        location = (session, row["start"])
        if location in locations:
            raise ValueError(f"课节 {session} 的秒位 {row['start']} 重复。")
        locations.add(location)
        groups[use].append(row)
    labeled, unlabeled, holdout, pending = groups.values()
    if any(sum(row["coach_label"] == state for row in labeled) < 3 for state in STATES):
        raise ValueError("每类至少需要 3 条教练标注。")
    if {row["coach_label"] for row in holdout} != set(STATES) or len(unlabeled) < 6 or not pending:
        raise ValueError("需要覆盖三类的留出、至少 6 条未标注，以及待分派课节。")
    if len(labeled) + len(unlabeled) > 800:
        raise ValueError("传播池最多包含 800 条记录。")
    return labeled, unlabeled, holdout, pending


def features(rows):
    return np.array([[row[key] for key in SIGNALS] for row in rows], dtype=float)
