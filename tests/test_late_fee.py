from datetime import timedelta
from odoo import fields
from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase

class TestLateFee(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Fee = cls.env['library.late.fee']
        cls.today = fields.Date.context_today(cls.Fee)
        cls.env['ir.config_parameter'].sudo().set_param(
            'library_manager.late_fee_per_day', '2.0')
        cls.env['ir.config_parameter'].sudo().set_param(
            'library_manager.late_fee_max_amount', '0')
        cls.env['ir.config_parameter'].sudo().set_param(
            'library_manager.late_fee_grace_days', '0')
        cls.book = cls.env['library.book'].create({'name': 'Fee test book'})
        cls.member = cls.env['library.member'].create({
            'name': 'Fee test member',
            'partner_id': cls.env['res.partner'].create({
                'name': 'Fee test partner',
            }).id,
        })

    def _overdue_loan(self, days=3):
        loan = self.env['library.loan'].create({
            'book_id': self.book.id,
            'member_id': self.member.id,
            'loan_date': self.today - timedelta(days=days + 7),
            'due_date': self.today - timedelta(days=days),
        })
        loan.action_confirm()
        return loan

    def test_cron_creates_fee_for_overdue_loan(self):
        loan = self._overdue_loan()
        self.Fee._cron_update_fees()
        fee = self.Fee.search([('loan_id', '=', loan.id)])
        self.assertEqual(len(fee), 1)
        self.assertEqual(fee.days_late, 3)
        self.assertEqual(fee.amount, 6.0)
        self.assertEqual(fee.state, 'unpaid')

    def test_cron_does_not_duplicate_fees(self):
        loan = self._overdue_loan()
        self.Fee._cron_update_fees()
        self.Fee._cron_update_fees()
        self.assertEqual(self.Fee.search_count([('loan_id', '=', loan.id)]), 1)

    def test_grace_days_are_subtracted(self):
        self.env['ir.config_parameter'].sudo().set_param(
            'library_manager.late_fee_grace_days', '2')
        loan = self._overdue_loan()
        self.Fee._cron_update_fees()
        fee = self.Fee.search([('loan_id', '=', loan.id)])
        self.assertEqual(fee.days_late, 1)
        self.assertEqual(fee.amount, 2.0)

    def test_max_amount_caps_the_fee(self):
        self.env['ir.config_parameter'].sudo().set_param(
            'library_manager.late_fee_max_amount', '4.0')
        loan = self._overdue_loan()
        self.Fee._cron_update_fees()
        fee = self.Fee.search([('loan_id', '=', loan.id)])
        self.assertEqual(fee.amount, 4.0)

    def test_zero_rate_disables_fee_generation(self):
        self.env['ir.config_parameter'].sudo().set_param(
            'library_manager.late_fee_per_day', '0')
        loan = self._overdue_loan()
        self.Fee._cron_update_fees()
        self.assertFalse(self.Fee.search([('loan_id', '=', loan.id)]))

    def test_return_freezes_fee_at_return_date(self):
        loan = self._overdue_loan()
        self.Fee._cron_update_fees()
        loan.action_return()
        fee = self.Fee.search([('loan_id', '=', loan.id)])
        self.assertEqual(fee.end_date, loan.return_date)
        self.Fee._cron_update_fees()
        self.assertEqual(fee.end_date, loan.return_date)

    def test_return_creates_historical_fee(self):
        loan = self._overdue_loan()
        loan.action_return()
        fee = self.Fee.search([('loan_id', '=', loan.id)])
        self.assertEqual(len(fee), 1)
        self.assertEqual(fee.days_late, 3)

    def test_cancel_freezes_fee(self):
        loan = self._overdue_loan()
        self.Fee._cron_update_fees()
        loan.action_cancel()
        fee = self.Fee.search([('loan_id', '=', loan.id)])
        self.assertEqual(fee.end_date, self.today)
        self.Fee._cron_update_fees()
        self.assertEqual(fee.end_date, self.today)

    def test_paid_fee_is_not_updated(self):
        loan = self._overdue_loan()
        self.Fee._cron_update_fees()
        fee = self.Fee.search([('loan_id', '=', loan.id)])
        fee.action_mark_paid()
        self.assertEqual(fee.state, 'paid')
        self.assertTrue(fee.payment_date)
        self.assertEqual(fee.paid_by, self.env.user)
        self.Fee._cron_update_fees()
        self.assertEqual(fee.end_date, self.today)

    def test_cannot_pay_twice(self):
        loan = self._overdue_loan()
        self.Fee._cron_update_fees()
        fee = self.Fee.search([('loan_id', '=', loan.id)])
        fee.action_mark_paid()
        with self.assertRaises(UserError):
            fee.action_mark_paid()

    def test_reset_unpaid_restores_status(self):
        loan = self._overdue_loan()
        self.Fee._cron_update_fees()
        fee = self.Fee.search([('loan_id', '=', loan.id)])
        fee.action_mark_paid()
        fee.action_reset_unpaid()
        self.assertEqual(fee.state, 'unpaid')
        self.assertFalse(fee.payment_date)
        self.assertFalse(fee.paid_by)

    def test_paid_fee_with_invoice_payment_cannot_be_reset(self):
        loan = self._overdue_loan()
        self.Fee._cron_update_fees()
        fee = self.Fee.search([('loan_id', '=', loan.id)])
        fee.action_mark_paid()
        fee.action_create_invoice()
        fee.invoice_id.payment_state = 'paid'
        with self.assertRaises(UserError):
            fee.action_reset_unpaid()
        self.assertEqual(fee.state, 'paid')

    def test_fee_cannot_be_deleted(self):
        loan = self._overdue_loan()
        self.Fee._cron_update_fees()
        fee = self.Fee.search([('loan_id', '=', loan.id)])
        with self.assertRaises(UserError):
            fee.unlink()

    def test_unpaid_fee_cannot_be_invoiced(self):
        loan = self._overdue_loan()
        self.Fee._cron_update_fees()
        fee = self.Fee.search([('loan_id', '=', loan.id)])
        with self.assertRaises(UserError):
            fee.action_create_invoice()
        self.assertFalse(fee.invoice_id)

    def test_create_invoice_is_a_draft_out_invoice(self):
        loan = self._overdue_loan()
        self.Fee._cron_update_fees()
        fee = self.Fee.search([('loan_id', '=', loan.id)])
        fee.action_mark_paid()
        action = fee.action_create_invoice()
        self.assertEqual(action['res_model'], 'account.move')
        invoice = fee.invoice_id
        self.assertEqual(invoice.move_type, 'out_invoice')
        self.assertEqual(invoice.state, 'draft')
        self.assertEqual(invoice.partner_id, self.member.partner_id)
        self.assertEqual(invoice.amount_total, 6.0)

    def test_create_invoice_reuses_existing_one(self):
        loan = self._overdue_loan()
        self.Fee._cron_update_fees()
        fee = self.Fee.search([('loan_id', '=', loan.id)])
        fee.action_mark_paid()
        fee.action_create_invoice()
        invoice = fee.invoice_id
        fee.action_create_invoice()
        self.assertEqual(fee.invoice_id, invoice)

    def test_unpaid_fee_reactivates_member_when_paid(self):
        loan = self._overdue_loan()
        self.Fee._cron_update_fees()
        fee = self.Fee.search([('loan_id', '=', loan.id)])
        self.member.action_suspend('late_fee')
        self.assertEqual(self.member.state, 'suspended')
        loan.action_return()
        fee.action_mark_paid()
        self.assertEqual(self.member.state, 'active')
        self.assertFalse(self.member.suspension_reason)

    def test_manual_suspension_is_not_lifted(self):
        loan = self._overdue_loan()
        self.Fee._cron_update_fees()
        fee = self.Fee.search([('loan_id', '=', loan.id)])
        self.member.action_suspend('manual')
        fee.action_mark_paid()
        self.assertEqual(self.member.state, 'suspended')

    def test_smart_button_counts_return_the_fees(self):
        loan = self._overdue_loan()
        self.Fee._cron_update_fees()
        fee = self.Fee.search([('loan_id', '=', loan.id)])
        self.assertEqual(loan.late_fee_count, 1)
        self.assertEqual(self.member.late_fee_count, 1)
        self.assertEqual(self.member.late_fee_unpaid_amount, fee.amount)
