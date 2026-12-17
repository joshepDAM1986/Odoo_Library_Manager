from datetime import timedelta
from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import TransactionCase

class TestMembership(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Type = cls.env['library.membership.type']
        cls.Member = cls.env['library.member']
        cls.Loan = cls.env['library.loan']
        cls.Payment = cls.env['library.membership.payment']
        cls.today = fields.Date.context_today(cls.Payment)

    def _type(self, **vals):
        """ Crea un tipo de membresía de prueba. """
        values = {
            'name': 'Standard',
            'monthly_fee': 20.0,
            'monthly_loan_limit': 0,
            'suspension_grace_days': 0,
            'late_interest_rate': 0.0,
        }
        values.update(vals)
        return self.Type.create(values)

    def _member(self, membership_type=None, **vals):
        """ Crea un socio de prueba. """
        values = {'name': vals.pop('name', 'Membership member')}
        if membership_type:
            values['membership_type_id'] = membership_type.id
        values.update(vals)
        return self.Member.create(values)

    def _book(self, name):
        """ Crea un libro disponible de prueba. """
        return self.env['library.book'].create({'name': name})

    def _loan(self, member, book, loan_date=None):
        """ Crea y confirma un préstamo de prueba. """
        return self.Loan.create({
            'book_id': book.id,
            'member_id': member.id,
            'loan_date': loan_date or self.today,
        })

    def _sale_tax(self, name, amount):
        """ Crea un impuesto de venta de prueba. """
        return self.env['account.tax'].create({
            'name': name,
            'amount': amount,
            'amount_type': 'percent',
            'type_tax_use': 'sale',
        })

    def test_type_values_cannot_be_negative(self):
        with self.assertRaises(ValidationError):
            self._type(monthly_fee=-1)
        with self.assertRaises(ValidationError):
            self._type(monthly_loan_limit=-1)
        with self.assertRaises(ValidationError):
            self._type(max_ongoing_loans=-1)
        with self.assertRaises(ValidationError):
            self._type(suspension_grace_days=-1)
        with self.assertRaises(ValidationError):
            self._type(late_interest_rate=-1)
        with self.assertRaises(ValidationError):
            self._type(late_interest_rate=101)

    def test_membership_tax_must_be_a_sales_tax(self):
        purchase_tax = self.env['account.tax'].create({
            'name': 'Purchase tax test',
            'amount': 15.0,
            'amount_type': 'percent',
            'type_tax_use': 'purchase',
        })
        with self.assertRaises(ValidationError):
            self._type(tax_id=purchase_tax.id)

    def test_monthly_loan_limit_is_enforced(self):
        membership_type = self._type(monthly_loan_limit=2)
        member = self._member(membership_type)
        first = self._loan(member, self._book('Limit book 1'))
        second = self._loan(member, self._book('Limit book 2'))
        third = self._loan(member, self._book('Limit book 3'))
        first.action_confirm()
        second.action_confirm()
        with self.assertRaises(UserError):
            third.action_confirm()
        self.assertEqual(third.state, 'draft')

    def test_unlimited_membership_allows_more_loans(self):
        membership_type = self._type(monthly_loan_limit=0)
        member = self._member(membership_type)
        for index in range(3):
            loan = self._loan(member, self._book('Unlimited book %s' % index))
            loan.action_confirm()
            self.assertEqual(loan.state, 'ongoing')

    def test_monthly_limit_ignores_previous_months(self):
        membership_type = self._type(monthly_loan_limit=1)
        member = self._member(membership_type)
        previous_month = self.today.replace(day=1) - timedelta(days=1)
        old_loan = self._loan(
            member, self._book('Old book'), loan_date=previous_month)
        old_loan.action_confirm()
        current_loan = self._loan(member, self._book('Current book'))
        current_loan.action_confirm()
        self.assertEqual(current_loan.state, 'ongoing')
        extra_loan = self._loan(member, self._book('Extra book'))
        with self.assertRaises(UserError):
            extra_loan.action_confirm()

    def test_monthly_limit_ignores_drafts_and_cancelled_loans(self):
        membership_type = self._type(monthly_loan_limit=1)
        member = self._member(membership_type)
        cancelled = self._loan(member, self._book('Cancelled book'))
        cancelled.action_cancel()
        self._loan(member, self._book('Draft book'))
        valid = self._loan(member, self._book('Valid book'))
        valid.action_confirm()
        self.assertEqual(valid.state, 'ongoing')

    def test_ongoing_loan_limit_is_enforced(self):
        membership_type = self._type(
            monthly_loan_limit=0, max_ongoing_loans=1)
        member = self._member(membership_type)
        first = self._loan(member, self._book('Ongoing limit book 1'))
        second = self._loan(member, self._book('Ongoing limit book 2'))
        first.action_confirm()
        with self.assertRaises(UserError):
            second.action_confirm()
        self.assertEqual(second.state, 'draft')
        first.action_return()
        second.action_confirm()
        self.assertEqual(second.state, 'ongoing')

    def test_unlimited_ongoing_loans_allows_more_loans(self):
        membership_type = self._type(
            monthly_loan_limit=0, max_ongoing_loans=0)
        member = self._member(membership_type)
        for index in range(3):
            loan = self._loan(
                member, self._book('Unlimited ongoing book %s' % index))
            loan.action_confirm()
            self.assertEqual(loan.state, 'ongoing')

    def test_ongoing_limit_ignores_drafts_and_cancelled_loans(self):
        membership_type = self._type(
            monthly_loan_limit=0, max_ongoing_loans=1)
        member = self._member(membership_type)
        cancelled = self._loan(member, self._book('Cancelled ongoing book'))
        cancelled.action_cancel()
        self._loan(member, self._book('Draft ongoing book'))
        valid = self._loan(member, self._book('Valid ongoing book'))
        valid.action_confirm()
        self.assertEqual(valid.state, 'ongoing')
        self.assertEqual(member.ongoing_loan_count, 1)

    def test_cron_generates_one_payment_per_month(self):
        membership_type = self._type(monthly_fee=25.0)
        member = self._member(membership_type)
        self.Payment._cron_process_membership_payments()
        payment = self.Payment.search([('member_id', '=', member.id)])
        self.assertEqual(len(payment), 1)
        self.assertEqual(payment.monthly_fee, 25.0)
        self.assertTrue(payment.invoice_id)
        self.assertEqual(payment.invoice_id.state, 'draft')
        self.assertEqual(payment.invoice_id.amount_total, 25.0)
        self.Payment._cron_process_membership_payments()
        self.assertEqual(self.Payment.search_count([
            ('member_id', '=', member.id)]), 1)

    def test_cancel_membership_removes_type_and_stops_fees(self):
        membership_type = self._type(monthly_fee=20.0)
        member = self._member(
            membership_type, email='cancel-membership@example.com')
        member.action_cancel_membership()
        self.assertEqual(member.state, 'cancelled')
        self.assertFalse(member.membership_type_id)
        self.assertEqual(member.membership_end_date, self.today)
        self.assertEqual(member.membership_previous_type_id, membership_type)
        mails = self.env['mail.mail'].search([
            ('model', '=', 'library.member'),
            ('res_id', '=', member.id),
        ])
        self.assertTrue(mails)
        self.Payment._cron_process_membership_payments()
        self.assertFalse(self.Payment.search([('member_id', '=', member.id)]))

    def test_renew_membership_restores_type_and_stops_fees(self):
        membership_type = self._type(
            name='Renewable', monthly_fee=20.0)
        member = self._member(
            membership_type, email='renew-membership@example.com')
        member.action_cancel_membership()
        member.action_renew_membership()
        self.assertEqual(member.state, 'active')
        self.assertEqual(member.membership_type_id, membership_type)
        self.assertFalse(member.membership_end_date)
        self.assertFalse(member.membership_previous_type_id)
        mails = self.env['mail.mail'].search([
            ('model', '=', 'library.member'),
            ('res_id', '=', member.id),
        ])
        self.assertEqual(len(mails), 2)
        self.assertTrue(member.message_ids.filtered(
            lambda message: membership_type.name in message.body))
        self.Payment._cron_process_membership_payments()
        self.assertTrue(self.Payment.search([('member_id', '=', member.id)]))

    def test_renew_membership_without_previous_type_uses_free(self):
        member = self._member(email='renew-free@example.com')
        member.membership_type_id = False
        member.action_renew_membership()
        self.assertEqual(
            member.membership_type_id,
            self.env.ref('library_manager.membership_type_free'))

    def test_renew_membership_does_nothing_for_active_member(self):
        membership_type = self._type(name='Still active')
        member = self._member(membership_type)
        mails_before = self.env['mail.mail'].search_count([
            ('model', '=', 'library.member'),
            ('res_id', '=', member.id),
        ])
        member.action_renew_membership()
        self.assertEqual(member.membership_type_id, membership_type)
        self.assertEqual(self.env['mail.mail'].search_count([
            ('model', '=', 'library.member'),
            ('res_id', '=', member.id),
        ]), mails_before)

    def test_cancel_membership_clears_suspension_reason(self):
        member = self._member(suspension_reason='manual')
        member.state = 'suspended'
        member.action_cancel_membership()
        self.assertEqual(member.state, 'cancelled')
        self.assertFalse(member.suspension_reason)

    def test_activate_does_not_reactivate_a_cancelled_member(self):
        member = self._member()
        member.action_cancel_membership()
        member.action_activate()
        self.assertEqual(member.state, 'cancelled')

    def test_paid_fee_does_not_reactivate_a_cancelled_member(self):
        membership_type = self._type(monthly_fee=20.0)
        member = self._member(membership_type, email='cancelled-fee@example.com')
        member.action_cancel_membership()
        payment = self.Payment.create({
            'member_id': member.id,
            'membership_type_id': membership_type.id,
            'period_date': self.today.replace(day=1),
            'due_date': self.today - timedelta(days=3),
            'monthly_fee': 20.0,
            'grace_days': 0,
            'interest_rate': 0.0,
            'counted_until': self.today,
        })
        payment.invoice_id.payment_state = 'paid'
        self.Payment._update_pending_payments(self.today)
        self.assertEqual(member.state, 'cancelled')

    def test_cron_sends_one_renewal_email_per_month(self):
        membership_type = self._type(monthly_fee=20.0)
        member = self._member(
            membership_type, email='renewal-membership@example.com')
        self.Payment._cron_process_membership_payments()
        payment = self.Payment.search([('member_id', '=', member.id)])
        mails = self.env['mail.mail'].search([
            ('model', '=', 'library.membership.payment'),
            ('res_id', '=', payment.id),
        ])
        self.assertEqual(len(mails), 1)
        self.Payment._cron_process_membership_payments()
        mails = self.env['mail.mail'].search([
            ('model', '=', 'library.membership.payment'),
            ('res_id', '=', payment.id),
        ])
        self.assertEqual(len(mails), 1)

    def test_invoice_applies_the_membership_type_tax(self):
        tax = self._sale_tax('Membership VAT test', 21.0)
        membership_type = self._type(monthly_fee=100.0, tax_id=tax.id)
        member = self._member(membership_type)
        self.Payment._cron_process_membership_payments()
        payment = self.Payment.search([('member_id', '=', member.id)])
        invoice = payment.invoice_id
        self.assertEqual(invoice.amount_untaxed, 100.0)
        self.assertEqual(invoice.amount_tax, 21.0)
        self.assertEqual(invoice.amount_total, 121.0)
        self.assertEqual(invoice.invoice_line_ids.tax_ids, tax)

    def test_invoice_taxes_the_late_interest(self):
        tax = self._sale_tax('Membership VAT interest test', 21.0)
        membership_type = self._type(
            monthly_fee=100.0, late_interest_rate=10.0, tax_id=tax.id)
        member = self._member(membership_type)
        self.Payment._cron_process_membership_payments()
        payment = self.Payment.search([('member_id', '=', member.id)])
        payment.write({
            'due_date': self.today - timedelta(days=2),
            'counted_until': self.today,
        })
        self.Payment._update_pending_payments(self.today)
        invoice = payment.invoice_id
        self.assertEqual(invoice.amount_untaxed, 120.0)
        self.assertAlmostEqual(invoice.amount_tax, 25.2, places=2)
        self.assertAlmostEqual(invoice.amount_total, 145.2, places=2)

    def test_members_without_type_or_free_fee_are_not_charged(self):
        free_type = self.env.ref('library_manager.membership_type_free')
        no_type_member = self._member()
        no_type_member.membership_type_id = False
        free_member = self._member(free_type)
        self.Payment._cron_process_membership_payments()
        self.assertFalse(self.Payment.search([
            ('member_id', 'in', (no_type_member | free_member).ids)]))

    def test_interest_is_computed_per_late_day(self):
        membership_type = self._type(
            monthly_fee=10.0, late_interest_rate=10.0)
        member = self._member(membership_type)
        payment = self.Payment.create({
            'member_id': member.id,
            'membership_type_id': membership_type.id,
            'period_date': self.today.replace(day=1),
            'due_date': self.today - timedelta(days=2),
            'monthly_fee': 10.0,
            'interest_rate': 10.0,
            'counted_until': self.today,
        })
        self.assertEqual(payment.days_late, 2)
        self.assertEqual(payment.interest_amount, 2.0)
        self.assertEqual(payment.total_amount, 12.0)

    def test_cron_updates_draft_invoice_with_interest(self):
        membership_type = self._type(
            monthly_fee=10.0, late_interest_rate=10.0)
        member = self._member(membership_type)
        self.Payment._cron_process_membership_payments()
        payment = self.Payment.search([('member_id', '=', member.id)])
        payment.write({
            'due_date': self.today - timedelta(days=2),
            'counted_until': self.today,
        })
        self.Payment._update_pending_payments(self.today)
        self.assertEqual(payment.interest_amount, 2.0)
        self.assertEqual(payment.invoice_id.amount_total, 12.0)

    def test_paid_invoice_marks_payment_and_reactivates_member(self):
        membership_type = self._type(monthly_fee=20.0)
        member = self._member(membership_type)
        self.Payment._cron_process_membership_payments()
        payment = self.Payment.search([('member_id', '=', member.id)])
        payment.write({'due_date': self.today - timedelta(days=3)})
        self.Payment._suspend_unpaid_members(self.today)
        self.assertEqual(member.state, 'suspended')
        self.assertEqual(member.suspension_reason, 'membership')
        payment.invoice_id.payment_state = 'paid'
        self.Payment._update_pending_payments(self.today)
        self.assertEqual(payment.state, 'paid')
        self.assertTrue(payment.payment_date)
        self.assertEqual(member.state, 'active')
        self.assertFalse(member.suspension_reason)

    def test_no_suspension_during_the_grace_period(self):
        membership_type = self._type(
            monthly_fee=20.0, suspension_grace_days=5)
        member = self._member(membership_type)
        self.Payment._cron_process_membership_payments()
        payment = self.Payment.search([('member_id', '=', member.id)])
        payment.write({'due_date': self.today - timedelta(days=3)})
        self.Payment._suspend_unpaid_members(self.today)
        self.assertEqual(member.state, 'active')

    def test_suspension_after_the_grace_period(self):
        membership_type = self._type(
            monthly_fee=20.0, suspension_grace_days=2)
        member = self._member(membership_type)
        self.Payment._cron_process_membership_payments()
        payment = self.Payment.search([('member_id', '=', member.id)])
        payment.write({'due_date': self.today - timedelta(days=3)})
        self.Payment._suspend_unpaid_members(self.today)
        self.assertEqual(member.state, 'suspended')

    def test_member_membership_counters(self):
        membership_type = self._type(monthly_fee=20.0, late_interest_rate=5.0)
        member = self._member(membership_type)
        self.Payment._cron_process_membership_payments()
        payment = self.Payment.search([('member_id', '=', member.id)])
        self.assertEqual(member.membership_payment_count, 1)
        self.assertEqual(member.membership_unpaid_count, 1)
        self.assertEqual(member.membership_unpaid_amount, payment.total_amount)
        self.assertEqual(member.membership_next_due_date, payment.due_date)

    def test_monthly_loan_count_counts_current_month(self):
        membership_type = self._type(monthly_loan_limit=5)
        member = self._member(membership_type)
        previous_month = self.today.replace(day=1) - timedelta(days=1)
        old_loan = self._loan(
            member, self._book('Count old'), loan_date=previous_month)
        old_loan.action_confirm()
        current_loan = self._loan(member, self._book('Count current'))
        current_loan.action_confirm()
        self.assertEqual(member.monthly_loan_count, 1)
