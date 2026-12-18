"""The Rust extension builds, imports and exchanges numpy arrays."""

import numpy as np
import pytest

from flathunt import _core


def test_sum_f64_reads_numpy_array() -> None:
    assert _core.sum_f64(np.array([1.0, 2.0, 3.5])) == 6.5


def test_sum_f64_rejects_non_contiguous_array() -> None:
    strided = np.arange(10, dtype=np.float64)[::2]
    with pytest.raises(ValueError, match="contiguous"):
        _core.sum_f64(strided)
