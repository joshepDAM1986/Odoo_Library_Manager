from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase


class TestReservation(TransactionCase):

    @classmethod
    def setUpClass(cls):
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
        return self.env['library.loan'].search([
            ('book_id', '=', (book or self.book).id),
            ('state', '=', 'ongoing'),
        ], limit=1)

    def _reserve(self, member=None, book=None, ensure_loan=True,
                 confirm=True, **kwargs):
        book = book or self.book
        if ensure_loan and not self._ongoing_loan(book):
            # El libro debe estar prestado: otro socio lo tiene en curso.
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
        vals = {
            'book_id': (book or self.book).id,
            'member_id': (member or self.member).id,
            'loan_date': self.today - timedelta(days=5),
            'due_date': self.today + timedelta(days=7),
        }
        vals.update(kwargs)
        return self.env['library.loan'].create(vals)

    def _mails_for(self, reservations):
        return self.env['mail.mail'].search([
            ('model', '=', 'library.reservation'),
            ('res_id', 'in', reservations.ids),
        ])

    def _admin_sender(self):
        admin = self.env.ref('base.user_admin')
        return '%s <%s>' % (admin.name, admin.email)

    def _user_in_group(self, login, group_xmlid):
        return self.env['res.users'].create({
            'name': login,
            'login': login,
            'groups_id': [(6, 0, [
                self.env.ref('base.group_user').id,
                self.env.ref(group_xmlid).id,
            ])],
        })

    # --- cola por libro -----------------------------------------------------
    def test_reservations_are_ordered_fifo_per_book(self):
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
        first = self._reserve()
        second = self._reserve(member=self.second_member)
        first.action_cancel()
        self.assertEqual(first.queue_position, 0)
        self.assertEqual(second.queue_position, 1)

    def test_label_shows_the_book_and_the_member(self):
        reservation = self._reserve()
        self.assertIn(self.book.name, reservation.reservation_label)
        self.assertIn(self.member.name, reservation.reservation_label)

    # --- validaciones -------------------------------------------------------
    def test_member_must_be_active(self):
        suspended = self.env['library.member'].create({
            'name': 'Suspended member', 'state': 'suspended'})
        with self.assertRaises(ValidationError):
            self._reserve(member=suspended)

    def test_member_cannot_be_twice_in_the_same_queue(self):
        self._reserve()
        with self.assertRaises(ValidationError):
            self._reserve(member=self.member)
        # El mismo socio sí puede esperar otro libro distinto.
        self._reserve(book=self.other_book, member=self.member)
        self.assertEqual(self.Reservation.search_count([
            ('book_id', 'in', (self.book | self.other_book).ids)]), 2)

    def test_book_without_a_loan_cannot_be_reserved(self):
        with self.assertRaises(ValidationError):
            self._reserve(ensure_loan=False)

    def test_book_with_a_loan_can_be_reserved(self):
        loan = self._new_loan(member=self.second_member)
        loan.action_confirm()
        reservation = self._reserve()
        self.assertEqual(reservation.book_id, loan.book_id)
        self.assertEqual(reservation.state, 'pending')

    def test_returned_book_cannot_be_reserved(self):
        loan = self._new_loan(member=self.second_member)
        loan.action_confirm()
        loan.action_return()
        with self.assertRaises(ValidationError):
            self._reserve(ensure_loan=False)

    def test_draft_loan_is_not_enough_to_reserve(self):
        self._new_loan(member=self.second_member)
        with self.assertRaises(ValidationError):
            self._reserve(ensure_loan=False)

    def test_borrower_cannot_reserve_their_own_book(self):
        loan = self._new_loan(member=self.second_member)
        loan.action_confirm()
        with self.assertRaises(ValidationError):
            self._reserve(member=self.second_member)
        # Otro socio sí puede entrar en la lista de espera y bloquea la
        # renovación; al cancelar esa reserva, el prestatario puede renovar.
        reservation = self._reserve()
        with self.assertRaises(UserError):
            loan.action_renew()
        reservation.action_cancel()
        loan.action_renew()
        self.assertEqual(loan.renewal_count, 1)

    def test_reservation_cannot_be_moved_to_a_book_without_a_loan(self):
        reservation = self._reserve()
        no_loan_book = self.env['library.book'].create({'name': 'No loan book'})
        with self.assertRaises(ValidationError):
            reservation.book_id = no_loan_book

    # --- borrador y borrado --------------------------------------------------
    def test_new_reservation_starts_as_draft(self):
        reservation = self._reserve(confirm=False)
        self.assertEqual(reservation.state, 'draft')
        self.assertEqual(reservation.queue_position, 0)
        self.assertEqual(reservation.waiting_count, 0)

    def test_draft_does_not_block_renewal(self):
        loan = self._new_loan(member=self.holder)
        loan.action_confirm()
        self._reserve(confirm=False)
        loan.action_renew()
        self.assertEqual(loan.renewal_count, 1)

    def test_draft_reservation_can_be_deleted(self):
        reservation = self._reserve(confirm=False)
        reservation.unlink()
        self.assertFalse(reservation.exists())

    def test_confirmed_reservation_cannot_be_deleted(self):
        reservation = self._reserve()
        with self.assertRaises(UserError):
            reservation.unlink()
        self.assertTrue(reservation.exists())

    def test_cancelled_reservation_is_kept_as_history(self):
        reservation = self._reserve()
        reservation.action_cancel()
        with self.assertRaises(UserError):
            reservation.unlink()
        self.assertTrue(reservation.exists())

    def test_reader_cannot_create_reservations(self):
        reader = self._user_in_group(
            'reader_reservation_test', 'library_manager.group_library_user')
        with self.assertRaises(AccessError):
            self.Reservation.with_user(reader).create({
                'book_id': self.book.id,
                'member_id': self.member.id,
            })

    # --- devolución y aviso -------------------------------------------------
    def test_return_notifies_only_the_first_reservation(self):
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
        first = self._reserve()
        first.action_make_available()
        self._ongoing_loan().action_return()
        self.assertEqual(len(self._mails_for(first)), 1)

    def test_return_without_reservations_sends_no_notice(self):
        loan = self._new_loan()
        loan.action_confirm()
        loan.action_return()
        self.assertFalse(self._mails_for(self.Reservation.search([
            ('book_id', '=', self.book.id)])))

    def test_member_without_email_is_still_marked_available(self):
        self.member.email = False
        reservation = self._reserve()
        self._ongoing_loan().action_return()
        self.assertEqual(reservation.state, 'available')
        self.assertFalse(self._mails_for(reservation))

    # --- vista previa en el formulario -------------------------------------
    def test_form_preview_shows_waiting_count_and_estimated_date(self):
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

    # --- libro perdido -----------------------------------------------------
    def test_marking_book_lost_cancels_and_notifies_every_waiter(self):
        first = self._reserve()
        second = self._reserve(member=self.second_member)
        first.action_make_available()
        self.assertEqual(len(self._mails_for(first)), 1)

        self.book.action_mark_lost()

        self.assertEqual(self.book.state, 'lost')
        self.assertEqual(first.state, 'cancelled')
        self.assertEqual(second.state, 'cancelled')
        mails = self._mails_for(first | second)
        # 1 aviso de disponibilidad + 1 cancelación para cada reserva activa.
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
        loan = self._new_loan(member=self.second_member)
        loan.action_confirm()
        reservation = self._reserve()
        self.book.action_mark_lost()
        self.assertEqual(loan.state, 'lost')
        self.assertEqual(reservation.state, 'cancelled')
        self.assertEqual(len(self._mails_for(reservation)), 1)

    def test_lost_book_cannot_be_reserved(self):
        self.book.action_mark_lost()
        with self.assertRaises(ValidationError):
            self._reserve(ensure_loan=False)

    # --- avisos cuando cambia la cabeza de la cola -------------------------
    def test_cancelling_available_reservation_notifies_the_next_one(self):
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
        first = self._reserve()
        second = self._reserve(member=self.second_member)

        first.action_cancel()
        self.assertEqual(second.state, 'pending')
        self.assertFalse(self._mails_for(second))

    def test_loan_cancellation_notifies_the_first_reservation(self):
        reservation = self._reserve()
        self._ongoing_loan().action_cancel()

        self.assertEqual(self.book.state, 'available')
        self.assertEqual(reservation.state, 'available')
        mails = self._mails_for(reservation)
        self.assertEqual(len(mails), 1)

    # --- confirmación desde el formulario ----------------------------------
    def test_confirm_moves_the_draft_to_pending_and_logs_it(self):
        reservation = self._reserve(confirm=False)
        self.assertEqual(reservation.state, 'draft')
        messages_before = len(reservation.message_ids)
        reservation.action_confirm()
        self.assertEqual(reservation.state, 'pending')
        self.assertGreater(len(reservation.message_ids), messages_before)

    def test_confirm_requires_a_draft_reservation(self):
        reservation = self._reserve()
        with self.assertRaises(UserError):
            reservation.action_confirm()

    def test_confirm_rechecks_the_ongoing_loan(self):
        reservation = self._reserve(confirm=False)
        self._ongoing_loan().action_return()
        with self.assertRaises(ValidationError):
            reservation.action_confirm()
        self.assertEqual(reservation.state, 'draft')

    # --- cumplimiento y renovación -----------------------------------------
    def test_fulfill_creates_the_loan_and_borrows_the_book(self):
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
        other_loan = self._new_loan(member=self.second_member)
        other_loan.action_confirm()
        reservation = self._reserve()
        reservation.action_make_available()
        with self.assertRaises(UserError):
            reservation.action_fulfill()
        self.assertEqual(reservation.state, 'available')
        self.assertEqual(self.book.state, 'borrowed')

    def test_fulfill_links_the_loan_created_by_the_librarian(self):
        reservation = self._reserve()
        self._ongoing_loan().action_return()
        loan = self._new_loan()
        loan.action_confirm()
        reservation.action_fulfill()
        self.assertEqual(reservation.state, 'fulfilled')
        self.assertEqual(reservation.loan_id, loan)
        self.assertEqual(reservation.queue_position, 0)

    def test_fulfill_requires_an_available_reservation(self):
        reservation = self._reserve()
        with self.assertRaises(UserError):
            reservation.action_fulfill()

    def test_cancel_requires_an_active_reservation(self):
        reservation = self._reserve()
        reservation.action_cancel()
        with self.assertRaises(UserError):
            reservation.action_cancel()

    def test_pending_reservation_blocks_renewal(self):
        loan = self._new_loan(member=self.holder)
        loan.action_confirm()
        self._reserve()
        with self.assertRaises(UserError):
            loan.action_renew()
        self.assertEqual(loan.renewal_count, 0)

    def test_available_reservation_blocks_renewal(self):
        loan = self._new_loan(member=self.holder)
        loan.action_confirm()
        reservation = self._reserve()
        reservation.action_make_available()
        with self.assertRaises(UserError):
            loan.action_renew()

    def test_renewal_is_allowed_after_cancelling_the_reservation(self):
        loan = self._new_loan(member=self.holder)
        loan.action_confirm()
        reservation = self._reserve()
        reservation.action_cancel()
        loan.action_renew()
        self.assertEqual(loan.renewal_count, 1)

    def test_renewal_is_allowed_without_reservations(self):
        loan = self._new_loan()
        loan.action_confirm()
        loan.action_renew()
        self.assertEqual(loan.renewal_count, 1)

    # --- libro, acción y menú -----------------------------------------------
    def test_book_counter_counts_only_active_reservations(self):
        first = self._reserve()
        second = self._reserve(member=self.second_member)
        self.assertEqual(self.book.reservation_count, 2)
        first.action_cancel()
        self.assertEqual(self.book.reservation_count, 1)
        second.action_cancel()
        self.assertEqual(self.book.reservation_count, 0)

    def test_book_action_opens_its_reservations(self):
        action = self.book.action_view_reservations()
        self.assertEqual(action['res_model'], 'library.reservation')
        self.assertEqual(action['domain'], [('book_id', '=', self.book.id)])
        self.assertEqual(action['context']['default_book_id'], self.book.id)

    def test_action_and_menu_exist(self):
        action = self.env.ref('library_manager.action_library_reservation')
        self.assertEqual(action.name, 'Reservations')
        self.assertEqual(action.res_model, 'library.reservation')
        menu = self.env.ref('library_manager.menu_library_reservation')
        self.assertEqual(menu.action, action)
        self.assertEqual(
            menu.parent_id,
            self.env.ref('library_manager.menu_library_loan'))
