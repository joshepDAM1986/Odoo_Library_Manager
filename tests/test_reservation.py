from datetime import timedelta
from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase

class TestReservation(TransactionCase):
    @classmethod

    def setUpClass(cls):
        """ Ejecuta setUpClass. """
        super().setUpClass()
        cls.Reservation = cls.env['library.reservation']
        cls.today = fields.Date.context_today(cls.Reservation)
        cls.stamp = '2026-01-01 10:00:00'
        cls.book = cls.env['library.book'].create({'name': 'Reservation test book'})
        cls.other_book = cls.env['library.book'].create({'name': 'Another test book'})
        cls.member = cls.env['library.member'].create({
            'name': 'First member',
            'email': 'first@example.com',
        })
        cls.second_member = cls.env['library.member'].create({
            'name': 'Second member',
            'email': 'second@example.com',
        })
        cls.holder = cls.env['library.member'].create({
            'name': 'Loan holder',
            'email': 'holder@example.com',
        })

    def _ongoing_loan(self, book=None):
        """ Gestiona ongoing loan. """
        return self.env['library.loan'].search([
            ('book_id', '=', (book or self.book).id),
            ('state', '=', 'ongoing'),
        ], limit=1)

    def _reserve(self, member=None, book=None, ensure_loan=True,
                 confirm=True, **kwargs):
        """ Gestiona reserve. """
        book = book or self.book
        if ensure_loan and not self._ongoing_loan(book):
            self._new_loan(book=book, member=self.holder).action_confirm()
        vals = {
            'book_id': book.id,
            'member_id': (member or self.member).id,
            'reservation_date': self.stamp,
        }
        vals.update(kwargs)
        reservation = self.Reservation.create(vals)
        if confirm and 'state' not in kwargs:
            reservation.action_confirm()
        return reservation

    def _new_loan(self, book=None, member=None, **kwargs):
        """ Gestiona new loan. """
        vals = {
            'book_id': (book or self.book).id,
            'member_id': (member or self.member).id,
            'loan_date': self.today - timedelta(days=5),
            'due_date': self.today + timedelta(days=7),
        }
        vals.update(kwargs)
        return self.env['library.loan'].create(vals)

    def _mails_for(self, reservations):
        """ Gestiona mails for. """
        return self.env['mail.mail'].search([
            ('model', '=', 'library.reservation'),
            ('res_id', 'in', reservations.ids),
        ])

    def _admin_sender(self):
        """ Gestiona admin sender. """
        admin = self.env.ref('base.user_admin')
        return '%s <%s>' % (admin.name, admin.email)

    def _user_in_group(self, login, group_xmlid):
        """ Gestiona user in group. """
        return self.env['res.users'].create({
            'name': login,
            'login': login,
            'groups_id': [(6, 0, [
                self.env.ref('base.group_user').id,
                self.env.ref(group_xmlid).id,
            ])],
        })

    def test_reservations_are_ordered_fifo_per_book(self):
        """ Ejecuta test reservations are ordered fifo per book. """
        first = self._reserve()
        second = self._reserve(member=self.second_member)
        other = self._reserve(book=self.other_book)
        domain = [('book_id', 'in', (self.book | self.other_book).ids)]
        reservations = self.Reservation.search(domain)
        self.assertEqual(reservations[0], first)
        self.assertEqual(reservations[1], second)
        self.assertEqual(first.queue_position, 1)
        self.assertEqual(second.queue_position, 2)
        self.assertEqual(other.queue_position, 1)

    def test_cancelling_the_first_moves_the_second_up(self):
        """ Ejecuta test cancelling the first moves the second up. """
        first = self._reserve()
        second = self._reserve(member=self.second_member)
        first.action_cancel()
        self.assertEqual(first.queue_position, 0)
        self.assertEqual(second.queue_position, 1)

    def test_label_shows_the_book_and_the_member(self):
        """ Ejecuta test label shows the book and the member. """
        reservation = self._reserve()
        self.assertIn(self.book.name, reservation.reservation_label)
        self.assertIn(self.member.name, reservation.reservation_label)

    def test_member_must_be_active(self):
        """ Ejecuta test member must be active. """
        suspended = self.env['library.member'].create({
            'name': 'Suspended member', 'state': 'suspended'})
        with self.assertRaises(ValidationError):
            self._reserve(member=suspended)

    def test_member_cannot_be_twice_in_the_same_queue(self):
        """ Ejecuta test member cannot be twice in the same queue. """
        self._reserve()
        with self.assertRaises(ValidationError):
            self._reserve(member=self.member)
        self._reserve(book=self.other_book, member=self.member)
        self.assertEqual(self.Reservation.search_count([
            ('book_id', 'in', (self.book | self.other_book).ids)]), 2)

    def test_book_without_a_loan_cannot_be_reserved(self):
        """ Ejecuta test book without a loan cannot be reserved. """
        with self.assertRaises(ValidationError):
            self._reserve(ensure_loan=False)

    def test_book_with_a_loan_can_be_reserved(self):
        """ Ejecuta test book with a loan can be reserved. """
        loan = self._new_loan(member=self.second_member)
        loan.action_confirm()
        reservation = self._reserve()
        self.assertEqual(reservation.book_id, loan.book_id)
        self.assertEqual(reservation.state, 'pending')

    def test_returned_book_cannot_be_reserved(self):
        """ Ejecuta test returned book cannot be reserved. """
        loan = self._new_loan(member=self.second_member)
        loan.action_confirm()
        loan.action_return()
        with self.assertRaises(ValidationError):
            self._reserve(ensure_loan=False)

    def test_draft_loan_is_not_enough_to_reserve(self):
        """ Ejecuta test draft loan is not enough to reserve. """
        self._new_loan(member=self.second_member)
        with self.assertRaises(ValidationError):
            self._reserve(ensure_loan=False)

    def test_borrower_cannot_reserve_their_own_book(self):
        """ Ejecuta test borrower cannot reserve their own book. """
        loan = self._new_loan(member=self.second_member)
        loan.action_confirm()
        with self.assertRaises(ValidationError):
            self._reserve(member=self.second_member)
        reservation = self._reserve()
        with self.assertRaises(UserError):
            loan.action_renew()
        reservation.action_cancel()
        loan.action_renew()
        self.assertEqual(loan.renewal_count, 1)

    def test_reservation_cannot_be_moved_to_a_book_without_a_loan(self):
        """ Ejecuta test reservation cannot be moved to a book without a loan. """
        reservation = self._reserve()
        no_loan_book = self.env['library.book'].create({'name': 'No loan book'})
        with self.assertRaises(ValidationError):
            reservation.book_id = no_loan_book

    def test_new_reservation_starts_as_draft(self):
        """ Ejecuta test new reservation starts as draft. """
        reservation = self._reserve(confirm=False)
        self.assertEqual(reservation.state, 'draft')
        self.assertEqual(reservation.queue_position, 0)
        self.assertEqual(reservation.waiting_count, 0)

    def test_draft_does_not_block_renewal(self):
        """ Ejecuta test draft does not block renewal. """
        loan = self._new_loan(member=self.holder)
        loan.action_confirm()
        self._reserve(confirm=False)
        loan.action_renew()
        self.assertEqual(loan.renewal_count, 1)

    def test_draft_reservation_can_be_deleted(self):
        """ Ejecuta test draft reservation can be deleted. """
        reservation = self._reserve(confirm=False)
        reservation.unlink()
        self.assertFalse(reservation.exists())

    def test_confirmed_reservation_cannot_be_deleted(self):
        """ Ejecuta test confirmed reservation cannot be deleted. """
        reservation = self._reserve()
        with self.assertRaises(UserError):
            reservation.unlink()
        self.assertTrue(reservation.exists())

    def test_cancelled_reservation_is_kept_as_history(self):
        """ Ejecuta test cancelled reservation is kept as history. """
        reservation = self._reserve()
        reservation.action_cancel()
        with self.assertRaises(UserError):
            reservation.unlink()
        self.assertTrue(reservation.exists())

    def test_reader_cannot_create_reservations(self):
        """ Ejecuta test reader cannot create reservations. """
        reader = self._user_in_group(
            'reader_reservation_test', 'library_manager.group_library_user')
        with self.assertRaises(AccessError):
            self.Reservation.with_user(reader).create({
                'book_id': self.book.id,
                'member_id': self.member.id,
            })

    def test_return_notifies_only_the_first_reservation(self):
        """ Ejecuta test return notifies only the first reservation. """
        first = self._reserve()
        second = self._reserve(member=self.second_member)
        self._ongoing_loan().action_return()
        self.assertEqual(first.state, 'available')
        self.assertTrue(first.notified_at)
        self.assertEqual(second.state, 'pending')
        mails = self._mails_for(first | second)
        self.assertEqual(len(mails), 1)
        self.assertEqual(mails.res_id, first.id)
        self.assertEqual(mails.email_to, self.member.email)
        self.assertEqual(mails.email_from, self._admin_sender())

    def test_available_reservation_is_not_notified_twice(self):
        """ Ejecuta test available reservation is not notified twice. """
        first = self._reserve()
        first.action_make_available()
        self._ongoing_loan().action_return()
        self.assertEqual(len(self._mails_for(first)), 1)

    def test_return_without_reservations_sends_no_notice(self):
        """ Ejecuta test return without reservations sends no notice. """
        loan = self._new_loan()
        loan.action_confirm()
        loan.action_return()
        self.assertFalse(self._mails_for(self.Reservation.search([
            ('book_id', '=', self.book.id)])))

    def test_member_without_email_is_still_marked_available(self):
        """ Ejecuta test member without email is still marked available. """
        self.member.email = False
        reservation = self._reserve()
        self._ongoing_loan().action_return()
        self.assertEqual(reservation.state, 'available')
        self.assertFalse(self._mails_for(reservation))

    def test_form_preview_shows_waiting_count_and_estimated_date(self):
        """ Ejecuta test form preview shows waiting count and estimated date. """
        loan = self._new_loan(
            member=self.holder, due_date=self.today + timedelta(days=9))
        loan.action_confirm()
        self._reserve()
        preview = self.Reservation.new({
            'book_id': self.book.id,
            'member_id': self.second_member.id,
        })
        self.assertEqual(preview.waiting_count, 1)
        self.assertEqual(preview.queue_position, 2)
        self.assertEqual(preview.expected_available_date, loan.due_date)
        loan.action_return()
        available_preview = self.Reservation.new({
            'book_id': self.book.id,
            'member_id': self.second_member.id,
        })
        self.assertEqual(available_preview.expected_available_date, self.today)

    def test_marking_book_lost_cancels_and_notifies_every_waiter(self):
        """ Ejecuta test marking book lost cancels and notifies every waiter. """
        first = self._reserve()
        second = self._reserve(member=self.second_member)
        first.action_make_available()
        self.assertEqual(len(self._mails_for(first)), 1)
        self.book.action_mark_lost()
        self.assertEqual(self.book.state, 'lost')
        self.assertEqual(first.state, 'cancelled')
        self.assertEqual(second.state, 'cancelled')
        mails = self._mails_for(first | second)
        self.assertEqual(len(mails.filtered(lambda m: m.res_id == first.id)), 2)
        self.assertEqual(
            len(mails.filtered(lambda m: m.res_id == second.id)), 1)
        self.assertEqual(set(mails.mapped('email_from')), {self._admin_sender()})
        preview = self.Reservation.new({
            'book_id': self.book.id,
            'member_id': self.second_member.id,
        })
        self.assertFalse(preview.expected_available_date)

    def test_marking_lost_book_with_loan_cancels_the_queue(self):
        """ Ejecuta test marking lost book with loan cancels the queue. """
        loan = self._new_loan(member=self.second_member)
        loan.action_confirm()
        reservation = self._reserve()
        self.book.action_mark_lost()
        self.assertEqual(loan.state, 'lost')
        self.assertEqual(reservation.state, 'cancelled')
        self.assertEqual(len(self._mails_for(reservation)), 1)

    def test_lost_book_cannot_be_reserved(self):
        """ Ejecuta test lost book cannot be reserved. """
        self.book.action_mark_lost()
        with self.assertRaises(ValidationError):
            self._reserve(ensure_loan=False)

    def test_cancelling_available_reservation_notifies_the_next_one(self):
        """ Ejecuta test cancelling available reservation notifies the next one. """
        first = self._reserve()
        second = self._reserve(member=self.second_member)
        self._ongoing_loan().action_return()
        self.assertEqual(first.state, 'available')
        self.assertEqual(len(self._mails_for(first)), 1)
        first.action_cancel()
        self.assertEqual(second.state, 'available')
        self.assertTrue(second.notified_at)
        mails = self._mails_for(second)
        self.assertEqual(len(mails), 1)
        self.assertEqual(mails.email_to, self.second_member.email)

    def test_cancelling_a_reservation_does_not_notify_while_on_loan(self):
        """ Ejecuta test cancelling a reservation does not notify while on loan. """
        first = self._reserve()
        second = self._reserve(member=self.second_member)
        first.action_cancel()
        self.assertEqual(second.state, 'pending')
        self.assertFalse(self._mails_for(second))

    def test_loan_cancellation_notifies_the_first_reservation(self):
        """ Ejecuta test loan cancellation notifies the first reservation. """
        reservation = self._reserve()
        self._ongoing_loan().action_cancel()
        self.assertEqual(self.book.state, 'available')
        self.assertEqual(reservation.state, 'available')
        mails = self._mails_for(reservation)
        self.assertEqual(len(mails), 1)

    def test_confirm_moves_the_draft_to_pending_and_logs_it(self):
        """ Ejecuta test confirm moves the draft to pending and logs it. """
        reservation = self._reserve(confirm=False)
        self.assertEqual(reservation.state, 'draft')
        messages_before = len(reservation.message_ids)
        reservation.action_confirm()
        self.assertEqual(reservation.state, 'pending')
        self.assertGreater(len(reservation.message_ids), messages_before)

    def test_confirm_requires_a_draft_reservation(self):
        """ Ejecuta test confirm requires a draft reservation. """
        reservation = self._reserve()
        with self.assertRaises(UserError):
            reservation.action_confirm()

    def test_confirm_rechecks_the_ongoing_loan(self):
        """ Ejecuta test confirm rechecks the ongoing loan. """
        reservation = self._reserve(confirm=False)
        self._ongoing_loan().action_return()
        with self.assertRaises(ValidationError):
            reservation.action_confirm()
        self.assertEqual(reservation.state, 'draft')

    def test_fulfill_creates_the_loan_and_borrows_the_book(self):
        """ Ejecuta test fulfill creates the loan and borrows the book. """
        reservation = self._reserve()
        self._ongoing_loan().action_return()
        reservation.action_fulfill()
        loan = reservation.loan_id
        self.assertEqual(reservation.state, 'fulfilled')
        self.assertTrue(loan)
        self.assertEqual(loan.book_id, self.book)
        self.assertEqual(loan.member_id, self.member)
        self.assertEqual(loan.state, 'ongoing')
        self.assertEqual(self.book.state, 'borrowed')
        self.assertIn(loan.name, ' '.join(reservation.message_ids.mapped('body')))

    def test_fulfill_rejects_a_book_borrowed_by_someone_else(self):
        """ Ejecuta test fulfill rejects a book borrowed by someone else. """
        other_loan = self._new_loan(member=self.second_member)
        other_loan.action_confirm()
        reservation = self._reserve()
        reservation.action_make_available()
        with self.assertRaises(UserError):
            reservation.action_fulfill()
        self.assertEqual(reservation.state, 'available')
        self.assertEqual(self.book.state, 'borrowed')

    def test_fulfill_links_the_loan_created_by_the_librarian(self):
        """ Ejecuta test fulfill links the loan created by the librarian. """
        reservation = self._reserve()
        self._ongoing_loan().action_return()
        loan = self._new_loan()
        loan.action_confirm()
        reservation.action_fulfill()
        self.assertEqual(reservation.state, 'fulfilled')
        self.assertEqual(reservation.loan_id, loan)
        self.assertEqual(reservation.queue_position, 0)

    def test_fulfill_requires_an_available_reservation(self):
        """ Ejecuta test fulfill requires an available reservation. """
        reservation = self._reserve()
        with self.assertRaises(UserError):
            reservation.action_fulfill()

    def test_cancel_requires_an_active_reservation(self):
        """ Ejecuta test cancel requires an active reservation. """
        reservation = self._reserve()
        reservation.action_cancel()
        with self.assertRaises(UserError):
            reservation.action_cancel()

    def test_pending_reservation_blocks_renewal(self):
        """ Ejecuta test pending reservation blocks renewal. """
        loan = self._new_loan(member=self.holder)
        loan.action_confirm()
        self._reserve()
        with self.assertRaises(UserError):
            loan.action_renew()
        self.assertEqual(loan.renewal_count, 0)

    def test_available_reservation_blocks_renewal(self):
        """ Ejecuta test available reservation blocks renewal. """
        loan = self._new_loan(member=self.holder)
        loan.action_confirm()
        reservation = self._reserve()
        reservation.action_make_available()
        with self.assertRaises(UserError):
            loan.action_renew()

    def test_renewal_is_allowed_after_cancelling_the_reservation(self):
        """ Ejecuta test renewal is allowed after cancelling the reservation. """
        loan = self._new_loan(member=self.holder)
        loan.action_confirm()
        reservation = self._reserve()
        reservation.action_cancel()
        loan.action_renew()
        self.assertEqual(loan.renewal_count, 1)

    def test_renewal_is_allowed_without_reservations(self):
        """ Ejecuta test renewal is allowed without reservations. """
        loan = self._new_loan()
        loan.action_confirm()
        loan.action_renew()
        self.assertEqual(loan.renewal_count, 1)

    def test_book_counter_counts_only_active_reservations(self):
        """ Ejecuta test book counter counts only active reservations. """
        first = self._reserve()
        second = self._reserve(member=self.second_member)
        self.assertEqual(self.book.reservation_count, 2)
        first.action_cancel()
        self.assertEqual(self.book.reservation_count, 1)
        second.action_cancel()
        self.assertEqual(self.book.reservation_count, 0)

    def test_book_action_opens_its_reservations(self):
        """ Ejecuta test book action opens its reservations. """
        action = self.book.action_view_reservations()
        self.assertEqual(action['res_model'], 'library.reservation')
        self.assertEqual(action['domain'], [('book_id', '=', self.book.id)])
        self.assertEqual(action['context']['default_book_id'], self.book.id)
