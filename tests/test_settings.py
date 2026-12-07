from datetime import timedelta
from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase

class TestLibrarySettings(TransactionCase):
    @classmethod

    def setUpClass(cls):
        """ Ejecuta setUpClass. """
        super().setUpClass()
        cls.Settings = cls.env['res.config.settings']
        cls.Loan = cls.env['library.loan']
        cls.params = cls.env['ir.config_parameter'].sudo()
        cls.today = fields.Date.context_today(cls.Loan)
        cls.book = cls.env['library.book'].create({'name': 'Settings test book'})
        cls.member = cls.env['library.member'].create({'name': 'Settings member'})

    def _save(self, **kwargs):
        """ Gestiona save. """
        settings = self.Settings.create(kwargs)
        settings.execute()
        return settings

    def _new_loan(self, **kwargs):
        """ Gestiona new loan. """
        vals = {
            'book_id': self.book.id,
            'member_id': self.member.id,
        }
        vals.update(kwargs)
        return self.Loan.create(vals)

    def _overdue_loan(self, days_late=3):
        """ Gestiona overdue loan. """
        loan = self._new_loan(
            loan_date=self.today - timedelta(days=days_late + 7),
            due_date=self.today - timedelta(days=days_late),
        )
        loan.action_confirm()
        return loan

    def test_defaults_are_used_when_nothing_is_configured(self):
        """ Ejecuta test defaults are used when nothing is configured. """
        loan = self._new_loan()
        self.assertEqual(loan.due_date, self.today + timedelta(days=14))

    def test_loan_period_is_used_for_new_loans(self):
        """ Ejecuta test loan period is used for new loans. """
        self._save(library_loan_days=21)
        loan = self._new_loan()
        self.assertEqual(loan.due_date, self.today + timedelta(days=21))

    def test_changing_the_period_does_not_move_existing_loans(self):
        """ Ejecuta test changing the period does not move existing loans. """
        loan = self._new_loan()
        self._save(library_loan_days=30)
        self.assertEqual(loan.due_date, self.today + timedelta(days=14))

    def test_invalid_loan_period_falls_back_to_the_default(self):
        """ Ejecuta test invalid loan period falls back to the default. """
        self.params.set_param('library_manager.loan_days', 'not-a-number')
        loan = self._new_loan()
        self.assertEqual(loan.due_date, self.today + timedelta(days=14))

    def test_loan_period_must_be_positive(self):
        """ Ejecuta test loan period must be positive. """
        with self.assertRaises(ValidationError):
            self.Settings.create({'library_loan_days': 0})

    def test_no_suspension_during_the_grace_period(self):
        """ Ejecuta test no suspension during the grace period. """
        self._save(library_grace_days=5)
        self._overdue_loan(days_late=3)
        self.Loan._cron_suspend_overdue_members()
        self.assertEqual(self.member.state, 'active')

    def test_suspension_after_the_grace_period(self):
        """ Ejecuta test suspension after the grace period. """
        self._save(library_grace_days=2)
        self._overdue_loan(days_late=3)
        self.Loan._cron_suspend_overdue_members()
        self.assertEqual(self.member.state, 'suspended')

    def test_suspension_on_the_grace_day_is_not_yet_due(self):
        """ Ejecuta test suspension on the grace day is not yet due. """
        self._save(library_grace_days=5)
        self._overdue_loan(days_late=5)
        self.Loan._cron_suspend_overdue_members()
        self.assertEqual(self.member.state, 'active')

    def test_grace_period_does_not_delay_the_overdue_email(self):
        """ Ejecuta test grace period does not delay the overdue email. """
        self._save(library_grace_days=5)
        self.member.email = 'grace@example.com'
        loan = self._overdue_loan(days_late=1)
        self.Loan._cron_send_overdue_emails()
        mails = self.env['mail.mail'].search([
            ('model', '=', 'library.loan'), ('res_id', '=', loan.id)])
        self.assertEqual(len(mails), 1)

    def test_grace_period_cannot_be_negative(self):
        """ Ejecuta test grace period cannot be negative. """
        with self.assertRaises(ValidationError):
            self.Settings.create({'library_grace_days': -1})

    def test_settings_screen_reads_the_stored_values(self):
        """ Ejecuta test settings screen reads the stored values. """
        self._save(
            library_loan_days=10,
            library_grace_days=2,
            library_gemini_api_key='test-key',
            library_gemini_model='gemini-test',
        )
        values = self.Settings.default_get([
            'library_loan_days', 'library_grace_days',
            'library_gemini_api_key', 'library_gemini_model',
        ])
        self.assertEqual(values['library_loan_days'], 10)
        self.assertEqual(values['library_grace_days'], 2)
        self.assertEqual(values['library_gemini_api_key'], 'test-key')
        self.assertEqual(values['library_gemini_model'], 'gemini-test')

    def test_gemini_key_is_stored_in_the_existing_parameter(self):
        """ Ejecuta test gemini key is stored in the existing parameter. """
        self._save(library_gemini_api_key='  test-key  ')
        self.assertEqual(
            self.params.get_param('library_manager.gemini_api_key'),
            'test-key')

    def test_new_settings_use_documented_defaults(self):
        """ Ejecuta test new settings use documented defaults. """
        settings = self.Settings.create({})
        self.assertEqual(settings.library_reminder_days, 3)
        self.assertEqual(settings.library_renewal_days, 7)
        self.assertEqual(settings.library_max_renewals, 2)

    def test_new_settings_are_saved_as_parameters(self):
        """ Ejecuta test new settings are saved as parameters. """
        self._save(
            library_reminder_days=5,
            library_renewal_days=10,
            library_max_renewals=4,
        )
        self.assertEqual(
            self.params.get_param('library_manager.reminder_days'), '5')
        self.assertEqual(
            self.params.get_param('library_manager.renewal_days'), '10')
        self.assertEqual(
            self.params.get_param('library_manager.max_renewals'), '4')

    def test_new_settings_validate_their_ranges(self):
        """ Ejecuta test new settings validate their ranges. """
        with self.assertRaises(ValidationError):
            self._save(library_reminder_days=-1)
        with self.assertRaises(ValidationError):
            self._save(library_renewal_days=0)
        with self.assertRaises(ValidationError):
            self._save(library_max_renewals=-1)

    def test_invalid_renewal_parameters_fall_back_to_defaults(self):
        """ Ejecuta test invalid renewal parameters fall back to defaults. """
        self.params.set_param('library_manager.renewal_days', 'bad')
        self.params.set_param('library_manager.max_renewals', 'bad')
        loan = self._new_loan()
        loan.action_confirm()
        loan.action_renew()
        self.assertEqual(loan.due_date, self.today + timedelta(days=21))
