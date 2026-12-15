from django.test import TestCase

from estimate.services import ImportBusyError, processing_slot


class ProcessingSlotTests(TestCase):
    def test_local_slot_rejects_a_second_active_computation(self):
        with processing_slot():
            with self.assertRaises(ImportBusyError):
                with processing_slot():
                    pass
