//! Python bindings for `flathunt-core`, importable as `flathunt._core`.
//!
//! Keep this crate thin: convert arguments, release the GIL, call into
//! `flathunt-core`, convert the result. Anything worth unit-testing belongs
//! in the core crate.

use numpy::PyReadonlyArray1;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

/// Sum a 1-D float64 array. Build smoke test; see `flathunt_core::sum_f64`.
#[pyfunction]
fn sum_f64(py: Python<'_>, values: PyReadonlyArray1<'_, f64>) -> PyResult<f64> {
    let values = values
        .as_slice()
        .map_err(|_| PyValueError::new_err("values must be a contiguous array"))?;
    Ok(py.detach(|| flathunt_core::sum_f64(values)))
}

// gil_used = false: the Streamlit app runs on free-threaded CPython, where a
// module that does not declare this re-enables the GIL for the whole process.
#[pymodule(gil_used = false)]
fn _core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(sum_f64, m)?)?;
    Ok(())
}
