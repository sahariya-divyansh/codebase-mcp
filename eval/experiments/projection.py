"""Two-stage dense retrieval: a cheap low-dimensional shortlist, then exact rescoring.

Matryoshka Representation Learning (Kusupati et al., NeurIPS 2022) showed that retrieval does
not need full-capacity vectors at every stage: a coarse representation can shortlist candidates
and a full one can rank them, which AdANNS (Rege et al., NeurIPS 2023) turned into a general
recipe for adaptive semantic search.

Most code embedding models are not trained with nested representations, so truncating their
dimensions is lossy. Instead we *fit* the coarse view from the index itself: a PCA projection
learned from the chunk vectors already stored. The shortlist pass then runs in ``out_dim``
dimensions and the survivors are rescored with the original vectors, so the final ranking is
decided by the full representation and only the candidate set depends on the approximation.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

DEFAULT_DIM = 128
FIT_SAMPLE = 4096
# Below this many chunks a full scan is already trivial, and PCA would be fitted on too little.
MIN_ROWS = 512


@dataclass(frozen=True)
class Projection:
    mean: np.ndarray  # (in_dim,)
    matrix: np.ndarray  # (out_dim, in_dim), rows orthonormal

    @property
    def out_dim(self) -> int:
        return int(self.matrix.shape[0])

    def apply(self, vectors: np.ndarray) -> np.ndarray:
        """Project and L2-normalise, so shortlist scores are cosine similarities."""
        flat = vectors.ndim == 1
        mat = np.atleast_2d(vectors).astype(np.float32) - self.mean
        out = mat @ self.matrix.T
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        out = out / np.where(norms == 0, 1, norms)
        return out[0] if flat else out


def fit(vectors: np.ndarray, out_dim: int = DEFAULT_DIM, seed: int = 0) -> Projection | None:
    """Fit a PCA projection from stored chunk vectors. None when the index is too small."""
    rows, in_dim = vectors.shape
    out_dim = min(out_dim, in_dim)
    if rows < MIN_ROWS or out_dim >= in_dim:
        return None
    rng = np.random.default_rng(seed)
    sample = vectors
    if rows > FIT_SAMPLE:
        sample = vectors[rng.choice(rows, FIT_SAMPLE, replace=False)]
    sample = sample.astype(np.float32)
    mean = sample.mean(axis=0)
    centred = sample - mean
    # Randomised range finder, then an exact SVD in the small subspace (Halko et al., 2011).
    probe = rng.standard_normal((in_dim, out_dim + 8), dtype=np.float32)
    basis, _ = np.linalg.qr(centred @ probe)
    small = basis.T @ centred
    _, _, vt = np.linalg.svd(small, full_matrices=False)
    return Projection(mean=mean, matrix=np.ascontiguousarray(vt[:out_dim], dtype=np.float32))
