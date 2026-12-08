import os
import threading
import unittest
from unittest.mock import Mock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.audit_log import AuditLog
from app.models.security_event import SecurityEvent
from app.services import notifications


class SlackNotificationTests(unittest.TestCase):
    def setUp(self):
        notifications.register_notification_hooks()

    def test_disabled_when_webhook_env_missing(self):
        with patch.dict(os.environ, {}, clear=True):
            cfg = notifications.get_notification_config()
            self.assertFalse(cfg.is_active)
            ok = notifications.send_slack_payload({"text": "hello"}, cfg)
            self.assertFalse(ok)

    def test_rejects_plain_http_unless_explicitly_enabled(self):
        with patch.dict(
            os.environ,
            {"PIPELINEGUARD_SLACK_WEBHOOK_URL": "http://example.com/hook"},
            clear=True,
        ):
            self.assertFalse(notifications.get_notification_config().is_active)

        with patch.dict(
            os.environ,
            {
                "PIPELINEGUARD_SLACK_WEBHOOK_URL": "http://127.0.0.1/hook",
                "PIPELINEGUARD_ALERT_ALLOW_INSECURE_HTTP": "true",
            },
            clear=True,
        ):
            self.assertTrue(notifications.get_notification_config().is_active)

    def test_sanitizes_secrets_and_slack_mentions(self):
        cfg = notifications.NotificationConfig(
            webhook_url="https://hooks.slack.com/services/T00/B00/XXX",
            enabled=True,
            min_severity="HIGH",
            alert_on_new_event=True,
            alert_on_status_change=False,
            timeout_seconds=3.0,
            project_name="PipelineGuard",
            allow_insecure_http=False,
        )
        payload = notifications.build_event_slack_payload(
            {
                "event_id": "EVT-SEC-99",
                "pipeline_id": "pipe-auth",
                "source": "secrets",
                "event_type": "leaked_secret",
                "severity": "CRITICAL",
                "risk_score": 95,
                "status": "OPEN",
                "description": "<!channel> Found AKIAIOSFODNN7EXAMPLE and ghp_AbCdEfGhIjKlMnOpQrStUvWxYz",
            },
            cfg,
        )
        text = payload["text"]
        self.assertNotIn("AKIAIOSFODNN7EXAMPLE", text)
        self.assertNotIn("ghp_AbCdEfGhIjKlMnOpQrStUvWxYz", text)
        self.assertNotIn("<!channel>", text)
        self.assertIn("[REDACTED]", text)
        self.assertIn("&lt;!channel&gt;", text)
        self.assertIn("EVT-SEC-99", text)
        self.assertIn("Risk 95/100", text)

    def test_session_commit_triggers_and_rollback_discards(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=engine)
        LocalSession = sessionmaker(bind=engine, autocommit=False, autoflush=False)

        delivered = []
        done = threading.Event()

        def fake_post(url, json):
            delivered.append((url, json))
            done.set()
            resp = Mock()
            resp.status_code = 200
            return resp

        env = {
            "PIPELINEGUARD_SLACK_WEBHOOK_URL": "https://hooks.slack.com/services/T01/B01/TESTKEY",
            "PIPELINEGUARD_ALERT_MIN_SEVERITY": "HIGH",
            "PIPELINEGUARD_ALERT_ON_NEW_EVENT": "true",
            "PIPELINEGUARD_ALERT_ON_STATUS_CHANGE": "true",
        }
        with patch.dict(os.environ, env, clear=True):
            with patch("app.services.notifications.httpx.Client") as mock_client_cls:
                mock_client = mock_client_cls.return_value.__enter__.return_value
                mock_client.post.side_effect = fake_post

                db = LocalSession()
                # 1. Rolled back event MUST NOT notify
                ev_bad = SecurityEvent(
                    event_id="EVT-RB-1",
                    pipeline_id="pipe-1",
                    source="workflow",
                    event_type="injection",
                    severity="CRITICAL",
                    risk_score=95,
                    status="OPEN",
                    description="Should roll back",
                )
                db.add(ev_bad)
                db.flush()
                db.rollback()
                self.assertEqual(len(delivered), 0)

                # 2. Below threshold severity (MEDIUM < HIGH) MUST NOT notify
                ev_med = SecurityEvent(
                    event_id="EVT-MED-1",
                    pipeline_id="pipe-1",
                    source="workflow",
                    event_type="permissions",
                    severity="MEDIUM",
                    risk_score=60,
                    status="OPEN",
                    description="Below HIGH threshold",
                )
                db.add(ev_med)
                db.commit()
                self.assertEqual(len(delivered), 0)

                # 3. Committed HIGH event notifies dynamically
                ev_high = SecurityEvent(
                    event_id="EVT-HIGH-1",
                    pipeline_id="pipe-payments",
                    source="workflow",
                    event_type="script_injection",
                    severity="HIGH",
                    risk_score=85,
                    status="OPEN",
                    description="Untrusted PR title in run step",
                )
                db.add(ev_high)
                db.commit()
                self.assertTrue(done.wait(timeout=2.0), "Async notification thread did not finish")
                self.assertEqual(len(delivered), 1)
                self.assertIn("EVT-HIGH-1", delivered[0][1]["text"])
                self.assertIn("pipe-payments", delivered[0][1]["text"])

                # 4. Status transition notification when enabled
                done.clear()
                audit = AuditLog(
                    event_id="EVT-HIGH-1",
                    previous_status="OPEN",
                    new_status="INVESTIGATING",
                    actor="admin",
                )
                db.add(audit)
                db.commit()
                self.assertTrue(done.wait(timeout=2.0), "Async status notification did not finish")
                self.assertEqual(len(delivered), 2)
                self.assertIn("OPEN", delivered[1][1]["text"])
                self.assertIn("INVESTIGATING", delivered[1][1]["text"])
                db.close()

    def test_webhook_failure_never_raises_to_caller(self):
        cfg = notifications.NotificationConfig(
            webhook_url="https://hooks.slack.com/services/T00/B00/ERR",
            enabled=True,
            min_severity="HIGH",
            alert_on_new_event=True,
            alert_on_status_change=False,
            timeout_seconds=1.0,
            project_name="PipelineGuard",
            allow_insecure_http=False,
        )
        with patch("app.services.notifications.httpx.Client") as mock_client_cls:
            mock_client_cls.return_value.__enter__.return_value.post.side_effect = RuntimeError("Network down")
            ok = notifications.send_slack_payload({"text": "test"}, cfg)
            self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main(verbosity=2)
