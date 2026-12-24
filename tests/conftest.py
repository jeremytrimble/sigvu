"""Shared fixtures/helpers for SigVU tests."""

import numpy as np
import pytest
from pathlib import Path
from sigmf import SigMFFile

# The vendored pyqtschema installs the unscoped Qt enum aliases (Qt.UserRole,
# Qt.AscendingOrder, ...) that sigvu's own modules rely on. A full-suite run
# applies them at collection time (test_annotation_from_selection ->
# sigvu.menu -> sigvu.main -> ... -> pyqtschema); import it here so
# single-file runs are stable too.
import pyqtschema  # noqa: F401

from sigvu.app_state import AppState
from sigvu.loaded_file_mgmt import LoadedFilesCollection
from sigvu.chunkwise_compute import CacheManager


@pytest.fixture
def qapp():
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    # Fresh AppState per test: Qt signal connections from widgets created in
    # earlier tests would otherwise keep firing against a swapped-out
    # LoadedFilesCollection (see load_capture) and crash in stale slots.
    app.app_state = AppState(parent=app)
    if not hasattr(app, "thread_pool"):
        from PyQt6.QtCore import QThreadPool

        app.thread_pool = QThreadPool()
        app.thread_pool.setMaxThreadCount(4)
    yield app


def make_sigmf_file(
    tmpdir,
    annotations: list[dict],
    sample_rate: float = 1e6,
    total_samples: int = 3_000_000,
) -> Path:
    """Write a minimal 1-capture cf32_le SigMF file; return the .sigmf-meta path.

    Each annotation dict may contain: core keys (e.g. "core:label") and any
    custom JSON fields. Start/length given via start_index/length keys.
    """
    data_path = Path(tmpdir) / "test.sigmf-data"
    np.zeros(total_samples, dtype=np.complex64).tofile(data_path)
    smf = SigMFFile()
    smf.set_global_field(SigMFFile.DATATYPE_KEY, "cf32_le")
    smf.set_global_field(SigMFFile.SAMPLE_RATE_KEY, sample_rate)
    smf.add_capture(start_index=0, metadata={SigMFFile.FREQUENCY_KEY: 2.4e9})
    for ann in annotations:
        meta = {k: v for k, v in ann.items() if k not in ("start_index", "length")}
        smf.add_annotation(
            start_index=ann.get("start_index", 0),
            length=ann.get("length", 100_000),
            metadata=meta,
        )
    smf.set_data_file(str(data_path))
    meta_path = Path(tmpdir) / "test.sigmf-meta"
    smf.tofile(meta_path)
    return meta_path


def load_capture(qapp, tmpdir, annotations):
    """Load a generated file into a fresh LoadedFilesCollection wired to app_state.
    Returns (loaded_file, capture_id)."""
    meta_path = make_sigmf_file(tmpdir, annotations)
    cache_manager = CacheManager(base_path=Path(tmpdir) / "cache")
    lfc = LoadedFilesCollection(cache_manager=cache_manager)
    lfc.set_annotation_changed_callback(qapp.app_state._on_annotation_changed)
    lfc.set_file_load_or_unload_callback(qapp.app_state._on_file_load_or_unload)
    lfc.set_file_saved_status_changed(qapp.app_state._on_file_saved_status_changed)
    qapp.app_state._loaded_files = lfc
    lf = lfc.load_file(meta_path)
    capture_id = list(lf._capture_id_to_capture.keys())[0]
    return lf, capture_id
