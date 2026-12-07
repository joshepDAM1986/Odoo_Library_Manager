from lxml import etree
from odoo.tests.common import TransactionCase

class TestStateSearchPanel(TransactionCase):
    def _assert_state_panel(self, xmlid):
        """ Gestiona assert state panel. """
        arch = etree.fromstring(self.env.ref(xmlid).arch_db)
        fields = arch.xpath('.//searchpanel/field[@name="state"]')
        self.assertEqual(len(fields), 1, xmlid)
        self.assertEqual(fields[0].get('enable_counters'), '1', xmlid)

    def test_loan_search_has_state_panel(self):
        """ Ejecuta test loan search has state panel. """
        self._assert_state_panel('library_manager.view_library_loan_search')

    def test_reservation_search_has_state_panel(self):
        """ Ejecuta test reservation search has state panel. """
        self._assert_state_panel('library_manager.view_library_reservation_search')

    def test_late_fee_search_has_state_panel(self):
        """ Ejecuta test late fee search has state panel. """
        self._assert_state_panel('library_manager.view_library_late_fee_search')
