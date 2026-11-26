from datetime import timedelta

from odoo import fields
from odoo.tests.common import TransactionCase


class TestLoanEvent(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Event = cls.env['library.loan.event']
        cls.today = fields.Date.context_today(cls.Event)
        cls.book = cls.env['library.book'].create({'name': 'Calendar test book'})
        cls.member = cls.env['library.member'].create({'name': 'Calendar member'})

    def _new_loan(self, **kwargs):
        vals = {
            'book_id': self.book.id,
            'member_id': self.member.id,
            'loan_date': self.today - timedelta(days=5),
            'due_date': self.today + timedelta(days=7),
        }
        vals.update(kwargs)
        return self.env['library.loan'].create(vals)

    def _events(self, loan):
        # El view SQL lee de library.loan: al cambiar el préstamo en el mismo
        # entorno de test hay que invalidar la caché del ORM para ver los
        # eventos nuevos (en una petición web cada env empieza limpio).
        self.env.invalidate_all()
        return self.Event.search([('loan_id', '=', loan.id)])

    def _by_type(self, loan):
        return {
            event.event_type: event
            for event in self._events(loan)
        }

    # --- un evento por fecha relevante -------------------------------------
    def test_one_event_per_relevant_date(self):
        loan = self._new_loan()
        self.assertEqual(set(self._by_type(loan)), {'loan', 'due'})

        # Devuelto antes del vencimiento: el fin previsto desaparece.
        loan.action_confirm()
        loan.action_return()
        self.assertEqual(set(self._by_type(loan)), {'loan', 'return'})

        # Devuelto con retraso: el vencimiento se conserva en rojo.
        late = self._new_loan(due_date=self.today - timedelta(days=2))
        late.action_confirm()
        late.action_return()
        self.assertEqual(set(self._by_type(late)), {'loan', 'due', 'return'})

    def test_event_dates_match_the_loan_dates(self):
        loan = self._new_loan(due_date=self.today - timedelta(days=2))
        loan.action_confirm()
        loan.action_return()
        events = self._by_type(loan)
        self.assertEqual(events['loan'].event_date, loan.loan_date)
        self.assertEqual(events['due'].event_date, loan.due_date)
        self.assertEqual(events['return'].event_date, loan.return_date)

    def test_event_label_shows_the_book_and_the_member(self):
        loan = self._new_loan()
        for event in self._events(loan):
            self.assertIn(self.book.name, event.event_label)
            self.assertIn(self.member.name, event.event_label)

    # --- marcadores distintos para fecha cumplida y pendiente --------------
    def test_pending_due_is_hatched_and_has_its_own_color(self):
        loan = self._new_loan()
        loan.action_confirm()
        due = self._by_type(loan)['due']
        self.assertTrue(due.is_hatched)
        self.assertEqual(due.color_index, 2)
        self.assertFalse(due.is_overdue)

    def test_overdue_due_uses_the_overdue_color(self):
        loan = self._new_loan(due_date=self.today - timedelta(days=2))
        loan.action_confirm()
        due = self._by_type(loan)['due']
        self.assertTrue(due.is_overdue)
        self.assertEqual(due.color_index, 1)

    def test_early_return_only_marks_the_return_date(self):
        loan = self._new_loan()
        loan.action_confirm()
        self.assertEqual(self._by_type(loan)['due'].event_status, 'expected')
        loan.action_return()
        events = self._by_type(loan)
        # El vencimiento ya no se pinta: sólo queda la devolución en verde.
        self.assertEqual(set(events), {'loan', 'return'})
        self.assertEqual(events['return'].event_status, 'returned')
        self.assertEqual(events['return'].color_index, 10)

    def test_late_return_keeps_the_due_marker_in_red(self):
        loan = self._new_loan(due_date=self.today - timedelta(days=2))
        loan.action_confirm()
        loan.action_return()
        events = self._by_type(loan)
        self.assertTrue(events['due'].is_overdue)
        self.assertEqual(events['due'].event_status, 'overdue')
        self.assertEqual(events['due'].color_index, 1)
        self.assertEqual(events['return'].event_status, 'returned')
        self.assertEqual(events['return'].color_index, 10)

    def test_overdue_and_cancelled_event_statuses(self):
        loan = self._new_loan(due_date=self.today - timedelta(days=2))
        loan.action_confirm()
        self.assertEqual(self._by_type(loan)['due'].event_status, 'overdue')
        cancelled = self._new_loan()
        cancelled.action_cancel()
        for event in self._events(cancelled):
            self.assertEqual(event.event_status, 'muted')

    def test_cancelled_loans_use_the_muted_color(self):
        loan = self._new_loan()
        loan.action_cancel()
        for event in self._events(loan):
            self.assertEqual(event.color_index, 0)

    def test_renewal_moves_the_due_marker(self):
        loan = self._new_loan()
        loan.action_confirm()
        old_due_date = self._by_type(loan)['due'].event_date
        loan.action_renew()
        new_due = self._by_type(loan)['due']
        self.assertEqual(new_due.event_date, loan.due_date)
        self.assertNotEqual(new_due.event_date, old_due_date)

    # --- vista, acción y permisos ------------------------------------------
    def test_calendar_uses_one_day_markers(self):
        calendar = self.env.ref('library_manager.view_library_loan_event_calendar')
        self.assertEqual(calendar.model, 'library.loan.event')
        self.assertIn('date_start="event_date"', calendar.arch_db)
        self.assertNotIn('date_stop=', calendar.arch_db)
        self.assertIn('js_class="library_loan_event_calendar"', calendar.arch_db)
        self.assertIn('create_name_field="event_label"', calendar.arch_db)
        self.assertIn('name="event_status"', calendar.arch_db)

    def test_calendar_action_and_menu_exist(self):
        action = self.env.ref('library_manager.action_library_loan_event_calendar')
        self.assertEqual(action.res_model, 'library.loan.event')
        self.assertEqual(action.name, 'Calendar')
        self.assertIn('calendar', action.view_mode)
        menu = self.env.ref('library_manager.menu_library_loan_calendar')
        self.assertEqual(menu.action.id, action.id)

    def test_calendar_menu_is_inside_the_loans_dropdown(self):
        calendar_menu = self.env.ref('library_manager.menu_library_loan_calendar')
        loans_menu = self.env.ref('library_manager.menu_library_loan')
        loans_list = self.env.ref('library_manager.menu_library_loan_list')

        self.assertEqual(calendar_menu.name, 'Calendar')
        self.assertEqual(calendar_menu.parent_id, loans_menu)
        self.assertEqual(loans_list.parent_id, loans_menu)
        self.assertEqual(loans_list.action, self.env.ref('library_manager.action_library_loan'))
        self.assertFalse(loans_menu.action)

    def test_event_model_is_read_only(self):
        access = self.env.ref('library_manager.access_library_loan_event_user')
        self.assertTrue(access.perm_read)
        self.assertFalse(access.perm_write)
        self.assertFalse(access.perm_create)
        self.assertFalse(access.perm_unlink)

    def test_open_loan_action_points_to_the_original_loan(self):
        loan = self._new_loan()
        event = self._by_type(loan)['loan']
        action = event.action_open_loan()
        self.assertEqual(action['res_model'], 'library.loan')
        self.assertEqual(action['res_id'], loan.id)
