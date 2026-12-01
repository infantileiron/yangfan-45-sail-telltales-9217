from .replay import replay_sessions


def project_handoff(result, approved):
    return dict(rows=result["rows"], sessions=replay_sessions(result["rows"], approved))
