import pytest


@pytest.fixture(autouse=True)
def disable_ambient_slack_notifications(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only tests that set their own Slack configuration may dispatch alerts."""
    monkeypatch.setenv("PIPELINEGUARD_ALERT_ENABLED", "false")
