use aerobrowse::TurboSession;
use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use std::collections::HashMap;
use tokio::runtime::{Builder, Runtime};

#[pyclass]
struct NativeTurbo {
    runtime: Runtime,
    session: TurboSession,
}

#[pymethods]
impl NativeTurbo {
    #[new]
    #[pyo3(signature = (allow_networks = None))]
    fn new(allow_networks: Option<Vec<String>>) -> PyResult<Self> {
        let runtime = Builder::new_multi_thread()
            .enable_all()
            .build()
            .map_err(|_| PyRuntimeError::new_err("Could not initialize Rust runtime"))?;
        let session =
            TurboSession::new(allow_networks.unwrap_or_default()).map_err(PyValueError::new_err)?;
        Ok(Self { runtime, session })
    }

    fn fetch_json(
        &self,
        py: Python<'_>,
        url: String,
        headers: Option<HashMap<String, String>>,
    ) -> PyResult<String> {
        py.detach(|| {
            self.runtime
                .block_on(self.session.fetch_json(&url, headers.as_ref()))
                .map_err(PyRuntimeError::new_err)
        })
    }
}

#[pymodule]
fn _native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<NativeTurbo>()?;
    Ok(())
}
