from datetime import timedelta
from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import TransactionCase

class TestLoan(TransactionCase):
    @classmethod

    def setUpClass(cls):
        """ Ejecuta setUpClass. """
        super().setUpClass()
        cls.Loan = cls.env['library.loan']
        cls.today = fields.Date.context_today(cls.Loan)
        cls.book = cls.env['library.book'].create({'name': 'Loan test book'})
        cls.member = cls.env['library.member'].create({'name': 'Active Member'})
        cls.suspended = cls.env['library.member'].create({
            'name': 'Suspended Member', 'state': 'suspended'})

    def _new_loan(self, **kwargs):
        """ Gestiona new loan. """
        vals = {
            'book_id': self.book.id,
            'member_id': self.member.id,
            'due_date': self.today + timedelta(days=7),
        }
        vals.update(kwargs)
        return self.Loan.create(vals)

    def test_reference_is_generated(self):
        """ Ejecuta test reference is generated. """
        loan = self._new_loan()
        self.assertTrue(loan.name.startswith('LN'))

    def test_confirm_borrows_the_book(self):
        """ Ejecuta test confirm borrows the book. """
        loan = self._new_loan()
        loan.action_confirm()
        self.assertEqual(loan.state, 'ongoing')
        self.assertEqual(self.book.state, 'borrowed')

    def test_return_releases_the_book(self):
        """ Ejecuta test return releases the book. """
        loan = self._new_loan()
        loan.action_confirm()
        loan.action_return()
        self.assertEqual(loan.state, 'returned')
        self.assertEqual(loan.return_date, self.today)
        self.assertEqual(self.book.state, 'available')

    def test_cannot_confirm_for_suspended_member(self):
        """ Ejecuta test cannot confirm for suspended member. """
        loan = self._new_loan(member_id=self.suspended.id)
        with self.assertRaises(UserError):
            loan.action_confirm()
        self.assertEqual(loan.state, 'draft')
        self.assertEqual(self.book.state, 'available')

    def test_cannot_confirm_unavailable_book(self):
        """ Ejecuta test cannot confirm unavailable book. """
        self.book.action_mark_lost()
        loan = self._new_loan()
        with self.assertRaises(UserError):
            loan.action_confirm()
        self.assertEqual(loan.state, 'draft')

    def test_cannot_return_a_draft_loan(self):
        """ Ejecuta test cannot return a draft loan. """
        loan = self._new_loan()
        with self.assertRaises(UserError):
            loan.action_return()

    def test_cancel_draft_loan(self):
        """ Ejecuta test cancel draft loan. """
        loan = self._new_loan()
        loan.action_cancel()
        self.assertEqual(loan.state, 'cancelled')

    def test_cancel_ongoing_loan_releases_the_book(self):
        """ Ejecuta test cancel ongoing loan releases the book. """
        loan = self._new_loan()
        loan.action_confirm()
        loan.action_cancel()
        self.assertEqual(loan.state, 'cancelled')
        self.assertEqual(self.book.state, 'available')

    def test_cannot_cancel_returned_loan(self):
        """ Ejecuta test cannot cancel returned loan. """
        loan = self._new_loan()
        loan.action_confirm()
        loan.action_return()
        with self.assertRaises(UserError):
            loan.action_cancel()

    def test_due_date_before_loan_date_is_rejected(self):
        """ Ejecuta test due date before loan date is rejected. """
        with self.assertRaises(ValidationError):
            self._new_loan(due_date=self.today - timedelta(days=1))

    def test_due_date_equal_to_loan_date_is_accepted(self):
        """ Ejecuta test due date equal to loan date is accepted. """
        loan = self._new_loan(due_date=self.today)
        self.assertEqual(loan.due_date, loan.loan_date)

    def test_return_date_before_loan_date_is_rejected(self):
        """ Ejecuta test return date before loan date is rejected. """
        loan = self._new_loan()
        with self.assertRaises(ValidationError):
            loan.write({'return_date': loan.loan_date - timedelta(days=1)})

    def test_draft_loan_can_be_deleted(self):
        """ Ejecuta test draft loan can be deleted. """
        loan = self._new_loan()
        loan.unlink()
        self.assertFalse(loan.exists())

    def test_confirmed_loan_cannot_be_deleted(self):
        """ Ejecuta test confirmed loan cannot be deleted. """
        loan = self._new_loan()
        loan.action_confirm()
        with self.assertRaises(UserError):
            loan.unlink()

    def test_days_overdue_for_ongoing_loan(self):
        """ Ejecuta test days overdue for ongoing loan. """
        loan = self._new_loan(
            loan_date=self.today - timedelta(days=10),
            due_date=self.today - timedelta(days=3))
        loan.action_confirm()
        self.assertEqual(loan.days_overdue, 3)

    def test_no_overdue_when_due_date_is_in_the_future(self):
        """ Ejecuta test no overdue when due date is in the future. """
        loan = self._new_loan()
        loan.action_confirm()
        self.assertEqual(loan.days_overdue, 0)

    def test_days_overdue_when_returned_late(self):
        """ Ejecuta test days overdue when returned late. """
        loan = self._new_loan(
            loan_date=self.today - timedelta(days=10),
            due_date=self.today - timedelta(days=3))
        loan.action_confirm()
        loan.action_return()
        self.assertEqual(loan.days_overdue, 3)

    def test_mark_lost_closes_the_ongoing_loan(self):
        """ Ejecuta test mark lost closes the ongoing loan. """
        loan = self._new_loan()
        loan.action_confirm()
        self.book.action_mark_lost()
        self.assertEqual(loan.state, 'lost')
        self.assertEqual(self.book.state, 'lost')

    def test_lost_loan_cannot_be_returned_or_cancelled(self):
        """ Ejecuta test lost loan cannot be returned or cancelled. """
        loan = self._new_loan()
        loan.action_confirm()
        self.book.action_mark_lost()
        with self.assertRaises(UserError):
            loan.action_return()
        with self.assertRaises(UserError):
            loan.action_cancel()

    def test_recovering_the_book_keeps_the_loan_as_lost(self):
        """ Ejecuta test recovering the book keeps the loan as lost. """
        loan = self._new_loan()
        loan.action_confirm()
        self.book.action_mark_lost()
        self.book.action_recover()
        self.assertEqual(loan.state, 'lost')
        self.assertEqual(self.book.state, 'available')

    def test_lost_loan_is_not_overdue(self):
        """ Ejecuta test lost loan is not overdue. """
        loan = self._new_loan(
            loan_date=self.today - timedelta(days=10),
            due_date=self.today - timedelta(days=3))
        loan.action_confirm()
        self.book.action_mark_lost()
        self.assertEqual(loan.days_overdue, 0)

    def test_lost_loan_cannot_be_deleted(self):
        """ Ejecuta test lost loan cannot be deleted. """
        loan = self._new_loan()
        loan.action_confirm()
        self.book.action_mark_lost()
        with self.assertRaises(UserError):
            loan.unlink()

    def _overdue_loan(self, email='member@example.com'):
        """ Gestiona overdue loan. """
        self.member.email = email
        loan = self._new_loan(
            loan_date=self.today - timedelta(days=10),
            due_date=self.today - timedelta(days=3))
        loan.action_confirm()
        return loan

    def _mails_for(self, loan):
        """ Gestiona mails for. """
        return self.env['mail.mail'].search([
            ('model', '=', 'library.loan'), ('res_id', '=', loan.id)])

    def _admin_sender(self):
        """ Gestiona admin sender. """
        admin = self.env.ref('base.user_admin')
        return '%s <%s>' % (admin.name, admin.email)

    def test_cron_is_unlimited_and_active(self):
        """ Ejecuta test cron is unlimited and active. """
        cron = self.env.ref('library_manager.ir_cron_library_overdue_email')
        self.assertEqual(cron.numbercall, -1)
        self.assertTrue(cron.active)

    def test_cron_sends_one_notice_per_overdue_loan(self):
        """ Ejecuta test cron sends one notice per overdue loan. """
        loan = self._overdue_loan()
        self.Loan._cron_send_overdue_emails()
        self.assertEqual(len(self._mails_for(loan)), 1)
        self.assertTrue(loan.overdue_email_sent_at)
        self.Loan._cron_send_overdue_emails()
        self.assertEqual(len(self._mails_for(loan)), 1)

    def test_overdue_notice_uses_admin_as_sender(self):
        """ Ejecuta test overdue notice uses admin as sender. """
        loan = self._overdue_loan()
        self.Loan.sudo()._cron_send_overdue_emails()
        mail = self._mails_for(loan)
        self.assertEqual(len(mail), 1)
        self.assertEqual(mail.email_from, self._admin_sender())

    def test_cron_skips_members_without_email(self):
        """ Ejecuta test cron skips members without email. """
        loan = self._overdue_loan(email=False)
        self.Loan._cron_send_overdue_emails()
        self.assertFalse(self._mails_for(loan))
        self.assertFalse(loan.overdue_email_sent_at)

    def test_cron_ignores_lost_loans(self):
        """ Ejecuta test cron ignores lost loans. """
        loan = self._overdue_loan()
        self.book.action_mark_lost()
        self.Loan._cron_send_overdue_emails()
        self.assertFalse(self._mails_for(loan))

    def test_changing_due_date_resets_the_overdue_notice(self):
        """ Ejecuta test changing due date resets the overdue notice. """
        loan = self._overdue_loan()
        self.Loan._cron_send_overdue_emails()
        self.assertTrue(loan.overdue_email_sent_at)
        loan.due_date = self.today + timedelta(days=5)
        self.assertFalse(loan.overdue_email_sent_at)

    def _soon_loan(self, email='member@example.com'):
        """ Gestiona soon loan. """
        self.member.email = email
        loan = self._new_loan(due_date=self.today + timedelta(days=3))
        loan.action_confirm()
        return loan

    def test_due_soon_cron_is_unlimited_and_active(self):
        """ Ejecuta test due soon cron is unlimited and active. """
        cron = self.env.ref('library_manager.ir_cron_library_due_soon_email')
        self.assertEqual(cron.numbercall, -1)
        self.assertTrue(cron.active)

    def test_due_soon_cron_sends_one_reminder(self):
        """ Ejecuta test due soon cron sends one reminder. """
        loan = self._soon_loan()
        self.Loan._cron_send_due_soon_emails()
        self.assertEqual(len(self._mails_for(loan)), 1)
        self.assertTrue(loan.reminder_email_sent_at)
        self.Loan._cron_send_due_soon_emails()
        self.assertEqual(len(self._mails_for(loan)), 1)

    def test_due_soon_notice_uses_admin_as_sender(self):
        """ Ejecuta test due soon notice uses admin as sender. """
        loan = self._soon_loan()
        self.Loan.sudo()._cron_send_due_soon_emails()
        mail = self._mails_for(loan)
        self.assertEqual(len(mail), 1)
        self.assertEqual(mail.email_from, self._admin_sender())

    def test_due_soon_cron_skips_members_without_email(self):
        """ Ejecuta test due soon cron skips members without email. """
        loan = self._soon_loan(email=False)
        self.Loan._cron_send_due_soon_emails()
        self.assertFalse(self._mails_for(loan))
        self.assertFalse(loan.reminder_email_sent_at)

    def test_due_soon_cron_ignores_other_due_dates(self):
        """ Ejecuta test due soon cron ignores other due dates. """
        loan = self._new_loan(due_date=self.today + timedelta(days=7))
        loan.action_confirm()
        self.Loan._cron_send_due_soon_emails()
        self.assertFalse(self._mails_for(loan))

    def test_changing_due_date_resets_the_reminder_notice(self):
        """ Ejecuta test changing due date resets the reminder notice. """
        loan = self._soon_loan()
        self.Loan._cron_send_due_soon_emails()
        self.assertTrue(loan.reminder_email_sent_at)
        loan.due_date = self.today + timedelta(days=10)
        self.assertFalse(loan.reminder_email_sent_at)

    def test_renew_extends_due_date_and_counts(self):
        """ Ejecuta test renew extends due date and counts. """
        loan = self._new_loan(due_date=self.today + timedelta(days=7))
        loan.action_confirm()
        loan.action_renew()
        self.assertEqual(loan.due_date, self.today + timedelta(days=14))
        self.assertEqual(loan.renewal_count, 1)
        self.assertIn(loan.name, ' '.join(loan.message_ids.mapped('body')))

    def test_renew_rejects_draft_loans(self):
        """ Ejecuta test renew rejects draft loans. """
        loan = self._new_loan()
        with self.assertRaises(UserError):
            loan.action_renew()
        self.assertEqual(loan.renewal_count, 0)

    def test_renew_requires_an_active_member(self):
        """ Ejecuta test renew requires an active member. """
        loan = self._new_loan()
        loan.action_confirm()
        self.member.state = 'suspended'
        with self.assertRaises(UserError):
            loan.action_renew()

    def test_renew_respects_the_maximum(self):
        """ Ejecuta test renew respects the maximum. """
        loan = self._new_loan()
        loan.action_confirm()
        loan.renewal_count = 2
        with self.assertRaises(UserError):
            loan.action_renew()

    def test_renew_starts_from_today_when_overdue(self):
        """ Ejecuta test renew starts from today when overdue. """
        loan = self._new_loan(
            loan_date=self.today - timedelta(days=10),
            due_date=self.today - timedelta(days=3))
        loan.action_confirm()
        loan.action_renew()
        self.assertEqual(loan.due_date, self.today + timedelta(days=7))

    def test_loan_action_does_not_use_the_old_bar_calendar(self):
        """ Ejecuta test loan action does not use the old bar calendar. """
        action = self.env.ref('library_manager.action_library_loan')
        self.assertNotIn('calendar', action.view_mode)
        calendar = self.env.ref('library_manager.view_library_loan_calendar')
        self.assertFalse(calendar.active)

    def test_calendar_label_shows_the_book_and_the_member(self):
        """ Ejecuta test calendar label shows the book and the member. """
        loan = self._new_loan()
        self.assertIn(self.book.name, loan.calendar_display_name)
        self.assertIn(self.member.name, loan.calendar_display_name)

    def test_suspend_cron_is_unlimited_and_active(self):
        """ Ejecuta test suspend cron is unlimited and active. """
        cron = self.env.ref('library_manager.ir_cron_library_suspend_overdue')
        self.assertEqual(cron.numbercall, -1)
        self.assertTrue(cron.active)

    def test_cron_suspends_member_with_overdue_loan(self):
        """ Ejecuta test cron suspends member with overdue loan. """
        self._overdue_loan()
        self.Loan._cron_suspend_overdue_members()
        self.assertEqual(self.member.state, 'suspended')

    def test_suspension_notice_uses_admin_as_sender(self):
        """ Ejecuta test suspension notice uses admin as sender. """
        self._overdue_loan()
        self.Loan.sudo()._cron_suspend_overdue_members()
        mail = self.env['mail.mail'].search([
            ('model', '=', 'library.member'), ('res_id', '=', self.member.id)])
        self.assertEqual(len(mail), 1)
        self.assertEqual(mail.email_from, self._admin_sender())

    def test_cron_suspends_even_without_email(self):
        """ Ejecuta test cron suspends even without email. """
        self._overdue_loan(email=False)
        self.Loan._cron_suspend_overdue_members()
        self.assertEqual(self.member.state, 'suspended')

    def test_cron_does_not_suspend_when_not_overdue(self):
        """ Ejecuta test cron does not suspend when not overdue. """
        loan = self._new_loan()
        loan.action_confirm()
        self.Loan._cron_suspend_overdue_members()
        self.assertEqual(self.member.state, 'active')

    def test_late_fee_keeps_suspension_after_returning_the_book(self):
        """ Ejecuta test late fee keeps suspension after returning the book. """
        loan = self._overdue_loan()
        loan.action_return()
        self.Loan._cron_suspend_overdue_members()
        self.assertEqual(self.member.state, 'suspended')
        self.assertEqual(self.member.suspension_reason, 'late_fee')

    def test_suspension_leaves_the_reason_in_the_chatter(self):
        """ Ejecuta test suspension leaves the reason in the chatter. """
        loan = self._overdue_loan()
        self.Loan._cron_suspend_overdue_members()
        bodies = ' '.join(self.member.message_ids.mapped('body'))
        self.assertIn(loan.name, bodies)

    def test_second_cron_run_does_not_post_again(self):
        """ Ejecuta test second cron run does not post again. """
        self._overdue_loan()
        self.Loan._cron_suspend_overdue_members()
        count = len(self.member.message_ids)
        self.Loan._cron_suspend_overdue_members()
        self.assertEqual(len(self.member.message_ids), count)

    def test_suspended_member_cannot_borrow_again(self):
        """ Ejecuta test suspended member cannot borrow again. """
        self._overdue_loan()
        self.Loan._cron_suspend_overdue_members()
        other_book = self.env['library.book'].create({'name': 'Another book'})
        new_loan = self._new_loan(book_id=other_book.id)
        with self.assertRaises(UserError):
            new_loan.action_confirm()

    def test_returning_the_late_book_does_not_reactivate_the_member(self):
        """ Ejecuta test returning the late book does not reactivate the member. """
        loan = self._overdue_loan()
        self.Loan._cron_suspend_overdue_members()
        loan.action_return()
        self.assertEqual(loan.state, 'returned')
        self.assertEqual(self.member.state, 'suspended')

    def test_marking_the_book_as_lost_suspends_the_member(self):
        """ Ejecuta test marking the book as lost suspends the member. """
        loan = self._new_loan()
        loan.action_confirm()
        self.book.action_mark_lost()
        self.assertEqual(self.member.state, 'suspended')
        self.assertIn(loan.name, ' '.join(self.member.message_ids.mapped('body')))

    def test_recovering_the_book_does_not_reactivate_the_member(self):
        """ Ejecuta test recovering the book does not reactivate the member. """
        loan = self._new_loan()
        loan.action_confirm()
        self.book.action_mark_lost()
        self.book.action_recover()
        self.assertEqual(self.book.state, 'available')
        self.assertEqual(self.member.state, 'suspended')

    def test_librarian_can_reactivate_manually(self):
        """ Ejecuta test librarian can reactivate manually. """
        self._overdue_loan()
        self.Loan._cron_suspend_overdue_members()
        self.member.action_activate()
        self.assertEqual(self.member.state, 'active')
