"""Type stubs for the Rust extension module built from crates/flathunt-py."""

import numpy as np
from numpy.typing import NDArray

def sum_f64(values: NDArray[np.float64]) -> float: ...
