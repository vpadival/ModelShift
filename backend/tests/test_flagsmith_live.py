import os

import pytest

from app.flagsmith_service import FlagsmithService, FlagsmithSettings


@pytest.mark.skipif(
    os.getenv("MODELSHIFT_FLAGSMITH_LIVE") != "1",
    reason="opt in to read-only Flagsmith smoke checks",
)
def test_live_flagsmith_smoke() -> None:
    settings = FlagsmithSettings.from_env()
    assert settings.sdk_key, "Configure a Flagsmith SDK environment key"
    service = FlagsmithService(settings)

    status = service.status()
    assert status.sdk == "reachable"
    assert status.required_flags_present is True
    first = service.evaluate("modelshift-smoke")
    second = service.evaluate("modelshift-smoke")
    assert (first.model, first.source) == (second.model, second.source)
    if settings.management_key:
        assert status.native_warehouse_ready is True
