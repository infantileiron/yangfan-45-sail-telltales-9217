import numpy as np

from .propagation import TelltaleGraph
from .segments import STATES, features, partition


def analyze(rows, parameter):
    labeled, unlabeled, holdout, pending = partition(rows)
    seed_labels = [STATES.index(row["coach_label"]) for row in labeled]
    graph = TelltaleGraph(features(labeled + unlabeled), seed_labels, len(STATES))
    prediction, score, supported = graph.infer(features(holdout))
    accepted = (score >= parameter) & supported
    actual = np.array([STATES.index(row["coach_label"]) for row in holdout])
    coverage = float(accepted.mean())
    accuracy = float((prediction[accepted] == actual[accepted]).mean()) if accepted.any() else None
    labels, confidence, available = graph.infer(features(pending))
    output = []
    for row, state, score, supported in zip(pending, labels, confidence, available):
        decision = "讲解片段" if supported and score >= parameter else "教练回看"
        output.append(dict(sample_id=row["sample_id"], session=row["session"], start=row["start"],
                           sailing=STATES[state] if supported else "待判",
                           confidence=round(float(score), 5) if supported else 0., decision=decision))
    return dict(rows=output, summary=f"已整理 {len(output)} 个课节复盘片段。",
                metrics=[dict(label="留出片段覆盖率", value=round(coverage, 5)),
                         dict(label="留出已分派准确率", value=round(accuracy, 5) if accuracy is not None else None),
                         dict(label="传播迭代次数", value=graph.iterations)],
                notes=["课节隔离后独立评估分派覆盖和准确率。", "传播范围或阈值之外的片段交给教练。"])
