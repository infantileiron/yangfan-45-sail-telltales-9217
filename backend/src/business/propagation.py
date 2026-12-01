import numpy as np
from scipy.sparse import csr_matrix
from scipy.spatial.distance import cdist
from sklearn.preprocessing import StandardScaler

NEIGHBORS = 6


def neighbors(distances):
    indices = np.argsort(distances, axis=1, kind="stable")[:, :NEIGHBORS]
    return indices, np.take_along_axis(distances, indices, axis=1)


class TelltaleGraph:
    def __init__(self, features, seed_labels, classes):
        self.scaler = StandardScaler().fit(features)
        self.vertices = self.scaler.transform(features)
        distances = cdist(self.vertices, self.vertices, metric="sqeuclidean")
        np.fill_diagonal(distances, np.inf)
        indices, nearest = neighbors(distances)
        positive = nearest[nearest > 0]
        if not positive.size:
            raise ValueError("传播池的片段特征没有可用差异。")
        self.bandwidth = float(np.median(positive))
        self.cutoff = max(1e-8, float(np.quantile(nearest[:, -1], .95) * 1.75))
        weighted = np.zeros_like(distances)
        np.put_along_axis(weighted, indices, np.exp(-nearest/(2*self.bandwidth)), axis=1)
        weighted = np.maximum(weighted, weighted.T)
        edge_weight = weighted.sum(axis=1)
        if (edge_weight <= 0).any():
            raise ValueError("传播池含数值上孤立的片段。")
        transition = csr_matrix(weighted / edge_weight[:, None])
        size = len(seed_labels)
        targets = np.eye(classes)[seed_labels]
        values = np.zeros((len(features), classes))
        values[:size] = targets
        for i in range(800):
            proposed = transition @ values
            proposed[:size] = targets
            if np.max(np.abs(proposed - values)) <= 1e-8:
                self.distributions = proposed
                self.iterations = i + 1
                return
            values = proposed
        raise ValueError("标签传递未收敛。请检查传播池连接或增加教练标注。")

    def infer(self, features):
        query = self.scaler.transform(features)
        indices, distances = neighbors(cdist(query, self.vertices, metric="sqeuclidean"))
        logits = -distances / (2*self.bandwidth)
        weights = np.exp(logits - logits[:, :1])
        weights /= weights.sum(axis=1)[:, None]
        blended = np.einsum("nk,nkc->nc", weights, self.distributions[indices])
        supported = (distances[:, -1] <= self.cutoff) & (blended.sum(axis=1) >= .8)
        return blended.argmax(axis=1), blended.max(axis=1), supported
