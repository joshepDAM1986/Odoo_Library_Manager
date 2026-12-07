from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

ACTIVE_RESERVATION_STATES = ('pending', 'available')

class LibraryReservation(models.Model):
    _name = 'library.reservation'
    _description = 'Library Reservation'
    _inherit = ['mail.thread']
    _rec_name = 'reservation_label'
    _order = 'reservation_date, id'
    book_id = fields.Many2one(
        'library.book', string='Book', required=True,
        ondelete='restrict', tracking=True, index=True)
    member_id = fields.Many2one(
        'library.member', string='Member', required=True,
        ondelete='restrict', tracking=True, index=True)
    reservation_date = fields.Datetime(
        string='Reservation Date', default=fields.Datetime.now,
        required=True, readonly=True, index=True)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('pending', 'Pending'),
        ('available', 'Available'),
        ('fulfilled', 'Fulfilled'),
        ('cancelled', 'Cancelled'),
    ], string='Status', default='draft', required=True,
        tracking=True, index=True)
    notified_at = fields.Datetime(string='Notified At', readonly=True, copy=False)
    loan_id = fields.Many2one(
        'library.loan', string='Loan', readonly=True, copy=False,
        ondelete='set null')
    reservation_label = fields.Char(
        string='Reservation Label', compute='_compute_reservation_label')
    queue_position = fields.Integer(
        string='Queue Position', compute='_compute_queue_position')
    waiting_count = fields.Integer(
        string='People Waiting', compute='_compute_waiting_count')
    expected_available_date = fields.Date(
        string='Estimated Available', compute='_compute_expected_available_date')

    @api.depends('book_id', 'member_id')
    @api.depends_context('lang')

    def _compute_reservation_label(self):
        """ Calcula la etiqueta de la reserva. """
        for reservation in self:
            reservation.reservation_label = _('%(book)s (%(member)s)') % {
                'book': reservation.book_id.name or '',
                'member': reservation.member_id.display_name or '',
            }

    def _compute_queue_position(self):
        """ Calcula la posición en la cola. """
        for reservation in self:
            is_new = not isinstance(reservation.id, int)
            if (reservation.state not in ACTIVE_RESERVATION_STATES
                    and not (is_new and reservation.state == 'draft')):
                reservation.queue_position = 0
                continue
            if not reservation.book_id:
                reservation.queue_position = 0
                continue
            domain = [
                ('book_id', '=', reservation.book_id.id),
                ('state', 'in', ACTIVE_RESERVATION_STATES),
            ]
            if isinstance(reservation.id, int):
                domain += [
                    '|', ('reservation_date', '<', reservation.reservation_date),
                    '&', ('reservation_date', '=', reservation.reservation_date),
                    ('id', '<', reservation.id),
                ]
            else:
                domain.append(
                    ('reservation_date', '<=', reservation.reservation_date))
            reservation.queue_position = self.search_count(domain) + 1

    @api.depends('book_id', 'book_id.reservation_ids.state', 'state')

    def _compute_waiting_count(self):
        """ Calcula el número de personas en espera. """
        for reservation in self:
            if not reservation.book_id:
                reservation.waiting_count = 0
                continue
            count = self.search_count([
                ('book_id', '=', reservation.book_id.id),
                ('state', 'in', ACTIVE_RESERVATION_STATES),
            ])
            if (isinstance(reservation.id, int)
                    and reservation.state in ACTIVE_RESERVATION_STATES):
                count -= 1
            reservation.waiting_count = max(count, 0)

    @api.depends('book_id', 'book_id.state',
                 'book_id.loan_ids.state', 'book_id.loan_ids.due_date')

    def _compute_expected_available_date(self):
        """ Calcula la fecha prevista de disponibilidad. """
        today = fields.Date.context_today(self)
        for reservation in self:
            book = reservation.book_id
            if not book or book.state == 'lost':
                reservation.expected_available_date = False
            elif book.state == 'available':
                reservation.expected_available_date = today
            else:
                loans = book.loan_ids.filtered(
                    lambda loan: loan.state == 'ongoing' and loan.due_date)
                reservation.expected_available_date = (
                    max(loans.mapped('due_date')) if loans else False)

    @api.constrains('member_id')

    def _check_member_is_active(self):
        """ Valida que el socio esté activo. """
        for reservation in self:
            if (reservation.member_id
                    and reservation.member_id.state != 'active'):
                raise ValidationError(_(
                    "Only active members can be put on a waiting list."))

    @api.constrains('book_id', 'member_id', 'state')

    def _check_one_active_reservation_per_member(self):
        """ Valida una sola reserva activa por socio. """
        for reservation in self:
            if reservation.state not in ACTIVE_RESERVATION_STATES:
                continue
            duplicate = self.search_count([
                ('book_id', '=', reservation.book_id.id),
                ('member_id', '=', reservation.member_id.id),
                ('state', 'in', ACTIVE_RESERVATION_STATES),
                ('id', '!=', reservation.id),
            ], limit=1)
            if duplicate:
                raise ValidationError(_(
                    "This member already has an active reservation "
                    "for this book."))

    @api.constrains('book_id', 'state')

    def _check_book_not_lost(self):
        """ Valida que el libro no esté perdido. """
        for reservation in self:
            if (reservation.book_id.state == 'lost'
                    and reservation.state in ACTIVE_RESERVATION_STATES):
                raise ValidationError(_(
                    "Reservations cannot be created for a lost book."))

    @api.constrains('book_id')

    def _check_book_has_ongoing_loan(self):
        """ Valida que el libro tenga un préstamo en curso. """
        for reservation in self:
            if not reservation.book_id:
                continue
            has_ongoing_loan = self.env['library.loan'].search_count([
                ('book_id', '=', reservation.book_id.id),
                ('state', '=', 'ongoing'),
            ], limit=1)
            if not has_ongoing_loan:
                raise ValidationError(_(
                    "A reservation requires an ongoing loan for this book."))

    @api.constrains('book_id', 'member_id')

    def _check_member_is_not_the_borrower(self):
        """ Valida que el socio no sea el prestatario. """
        for reservation in self:
            if not reservation.book_id or not reservation.member_id:
                continue
            is_borrower = self.env['library.loan'].search_count([
                ('book_id', '=', reservation.book_id.id),
                ('member_id', '=', reservation.member_id.id),
                ('state', '=', 'ongoing'),
            ], limit=1)
            if is_borrower:
                raise ValidationError(_(
                    "The member currently has this book on loan; "
                    "use renewal instead of a reservation."))

    @api.ondelete(at_uninstall=False)

    def _unlink_only_draft(self):
        """ Gestiona el borrado solo en borrador. """
        for reservation in self:
            if reservation.state != 'draft':
                raise UserError(_(
                    "Only draft reservations can be deleted. "
                    "Confirm or cancel the reservation instead."))

    @api.model

    def _notify_first_for_book(self, book):
        """ Notifica al primero en la cola del libro. """
        reservation = self.search([
            ('book_id', '=', book.id),
            ('state', '=', 'pending'),
        ], limit=1)
        if reservation:
            reservation.action_make_available()
        return reservation or self.browse()

    @api.model

    def _cancel_waiting_for_lost_book(self, book):
        """ Cancela las reservas en espera de un libro perdido. """
        reservations = self.search([
            ('book_id', '=', book.id),
            ('state', 'in', ACTIVE_RESERVATION_STATES),
        ])
        template = self.env.ref(
            'library_manager.mail_template_library_reservation_lost',
            raise_if_not_found=False)
        for reservation in reservations:
            if template and reservation.member_id.email:
                template.send_mail(
                    reservation.id, force_send=False, raise_exception=False)
        reservations.write({'state': 'cancelled'})
        for reservation in reservations:
            reservation.message_post(body=_(
                "Reservation cancelled: book %(book)s was marked as lost.") % {
                    'book': book.name,
                })
        return reservations

    def action_confirm(self):
        """ Ejecuta la acción confirmar. """
        for reservation in self:
            if reservation.state != 'draft':
                raise UserError(_("Only draft reservations can be confirmed."))
            reservation._check_book_has_ongoing_loan()
            reservation._check_member_is_not_the_borrower()
            reservation.state = 'pending'
            reservation.message_post(body=_(
                "Reservation confirmed by %(user)s.") % {
                    'user': self.env.user.name,
                })

    def action_make_available(self):
        """ Ejecuta la acción marcar como disponible. """
        for reservation in self:
            if reservation.state != 'pending':
                continue
            reservation.write({
                'state': 'available',
                'notified_at': fields.Datetime.now(),
            })
            reservation._send_available_email()
            reservation.message_post(body=_(
                "Book %(book)s is available for %(member)s.") % {
                    'book': reservation.book_id.name,
                    'member': reservation.member_id.display_name,
                })

    def _send_available_email(self):
        """ Envía el correo de disponibilidad. """
        self.ensure_one()
        if not self.member_id.email:
            return
        template = self.env.ref(
            'library_manager.mail_template_library_reservation_available',
            raise_if_not_found=False)
        if template:
            template.send_mail(
                self.id, force_send=False, raise_exception=False)

    def action_fulfill(self):
        """ Ejecuta la acción cumplir la reserva. """
        Loan = self.env['library.loan']
        for reservation in self:
            if reservation.state != 'available':
                raise UserError(_(
                    "Only available reservations can be fulfilled."))
            loan = Loan.search([
                ('book_id', '=', reservation.book_id.id),
                ('member_id', '=', reservation.member_id.id),
                ('state', '=', 'ongoing'),
            ], order='id desc', limit=1)
            created = not loan
            if created:
                loan = Loan.create({
                    'book_id': reservation.book_id.id,
                    'member_id': reservation.member_id.id,
                })
                loan.action_confirm()
                loan.message_post(body=_(
                    "Loan created from reservation %(reservation)s.") % {
                        'reservation': reservation.reservation_label,
                    })
            reservation.write({
                'state': 'fulfilled',
                'loan_id': loan.id,
            })
            reservation.message_post(body=_(
                "Reservation fulfilled by %(user)s: loan %(loan)s.") % {
                    'user': self.env.user.name,
                    'loan': loan.name,
                })

    def action_cancel(self):
        """ Ejecuta la acción cancelar. """
        for reservation in self:
            if reservation.state not in ACTIVE_RESERVATION_STATES:
                raise UserError(_(
                    "Only pending or available reservations can be cancelled."))
            book = reservation.book_id
            reservation.state = 'cancelled'
            if book.state == 'available':
                self._notify_first_for_book(book)
