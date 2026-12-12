
from django.test import TestCase

from apps.audit.services import AuditService


# ---------------------------------------------------------------------
# Audit Log Immutability Tests
# ---------------------------------------------------------------------

class AuditLogImmutabilityTests(TestCase):

    def test_audit_log_cannot_be_updated_or_deleted(self):
        log = AuditService.log(
            action="A",
            entity_type="X",
        )

        log.action = "TAMPERED"

        with self.assertRaises(ValueError):
            log.save()

        with self.assertRaises(ValueError):
            log.delete()

        log.refresh_from_db()

        self.assertEqual(log.action, "A")
