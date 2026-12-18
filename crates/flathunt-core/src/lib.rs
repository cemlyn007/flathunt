//! CPU-intensive flathunt routines.
//!
//! This crate is deliberately free of PyO3 so it can be unit-tested with a
//! plain `cargo test`. The Python bindings live in `flathunt-py`.

/// Sum a slice of floats.
///
/// Build smoke test only: it proves a numpy buffer reaches Rust without a
/// copy on every platform we deploy to. Remove once a real routine lands.
#[must_use]
pub fn sum_f64(values: &[f64]) -> f64 {
    values.iter().sum()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sums_values() {
        assert_eq!(sum_f64(&[1.0, 2.0, 3.5]), 6.5);
    }

    #[test]
    fn empty_slice_sums_to_zero() {
        assert_eq!(sum_f64(&[]), 0.0);
    }
}
