//! PyO3 bindings: `import primer_py` from Python (maturin-built).
//!
//! These expose the hot-path functions from `primer_core` so that e.g.
//! FASTA scanning and k-mer indexing in `primer3/web/genome/` can be
//! transparently accelerated without changing Python call sites beyond an
//! optional import:
//!
//! ```python
//! try:
//!     import primer_py as _rust  # type: ignore
//! except ImportError:
//!     _rust = None
//! ```

use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict, PyList};
use primer_core::{
    complement, find_orfs, gc_content, gc_sliding, hamming, kmer_counts, pack_seq,
    reverse_complement, tm_wallace, FastaParser, Strand,
};

/// Reverse complement of a bytes-like sequence; returns bytes.
#[pyfunction]
fn py_reverse_complement<'py>(py: Python<'py>, seq: &[u8]) -> Bound<'py, PyBytes> {
    PyBytes::new_bound(py, &reverse_complement(seq))
}

#[pyfunction]
fn py_complement(b: u8) -> u8 { complement(b) }

#[pyfunction]
fn py_gc_content(seq: &[u8]) -> f64 { gc_content(seq) }

#[pyfunction]
fn py_hamming(a: &[u8], b: &[u8]) -> PyResult<usize> {
    hamming(a, b).map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))
}

#[pyfunction]
fn py_tm_wallace(seq: &[u8]) -> f64 { tm_wallace(seq) }

#[pyfunction]
fn py_pack_seq<'py>(py: Python<'py>, raw: &[u8]) -> Bound<'py, PyBytes> {
    PyBytes::new_bound(py, &pack_seq(raw))
}

/// Parse FASTA bytes into a list of dicts {header, seq, seq_offset}.
#[pyfunction]
fn py_parse_fasta<'py>(py: Python<'py>, data: &[u8]) -> PyResult<Vec<PyObject>> {
    let mut parser = FastaParser::new(data);
    let records = parser.collect_all()
        .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
    let mut out = Vec::with_capacity(records.len());
    for r in records {
        let d = PyDict::new_bound(py);
        d.set_item("header", r.header)?;
        d.set_item("seq", PyBytes::new_bound(py, r.seq))?;
        d.set_item("seq_offset", r.seq_offset as i64)?;
        out.push(d.into_any().unbind());
    }
    Ok(out)
}

/// Sliding GC windows -> list[(center_i, gc_fraction)].
#[pyfunction]
fn py_gc_sliding<'py>(py: Python<'py>, seq: &[u8], window: usize, step: usize) -> Bound<'py, PyList> {
    let v = gc_sliding(seq, window, step);
    let list = PyList::empty_bound(py);
    for (c, g) in v {
        let t = (c as i64, g);
        list.append(t).expect("append to a fresh list cannot fail");
    }
    list
}

/// K-mer counts: dict[bytes, int].
#[pyfunction]
fn py_kmer_counts<'py>(py: Python<'py>, seq: &[u8], k: usize) -> Bound<'py, PyDict> {
    let c = kmer_counts(seq, k);
    let d = PyDict::new_bound(py);
    for (kmer, n) in c {
        d.set_item(PyBytes::new_bound(py, &kmer), n as i64).ok();
    }
    d
}

/// ORF scanning returns list of dicts {start, end, strand, frame, length}.
#[pyfunction]
fn py_find_orfs<'py>(py: Python<'py>, seq: &[u8], min_len_codons: usize) -> PyResult<Bound<'py, PyList>> {
    let orfs = find_orfs(seq, min_len_codons);
    let list = PyList::empty_bound(py);
    for o in orfs {
        let d = PyDict::new_bound(py);
        d.set_item("start", o.start as i64)?;
        d.set_item("end", o.end as i64)?;
        d.set_item("strand", match o.strand { Strand::Forward => "+", Strand::Reverse => "-" })?;
        d.set_item("frame", o.frame as i64)?;
        d.set_item("length", o.length as i64)?;
        list.append(d)?;
    }
    Ok(list)
}

#[pymodule]
fn primer_py(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(py_reverse_complement, m)?)?;
    m.add_function(wrap_pyfunction!(py_complement, m)?)?;
    m.add_function(wrap_pyfunction!(py_gc_content, m)?)?;
    m.add_function(wrap_pyfunction!(py_hamming, m)?)?;
    m.add_function(wrap_pyfunction!(py_tm_wallace, m)?)?;
    m.add_function(wrap_pyfunction!(py_pack_seq, m)?)?;
    m.add_function(wrap_pyfunction!(py_parse_fasta, m)?)?;
    m.add_function(wrap_pyfunction!(py_gc_sliding, m)?)?;
    m.add_function(wrap_pyfunction!(py_kmer_counts, m)?)?;
    m.add_function(wrap_pyfunction!(py_find_orfs, m)?)?;
    Ok(())
}
