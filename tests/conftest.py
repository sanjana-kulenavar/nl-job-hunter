from __future__ import annotations

from pathlib import Path

import pytest

from nl_job_hunter.config import load_config


@pytest.fixture(scope="session")
def config():
    return load_config(Path(__file__).resolve().parents[1] / "config.yaml")
