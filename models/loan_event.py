from odoo import _, api, fields, models, tools


class LibraryLoanEvent(models.Model):
    """Un registro por fecha relevante de cada préstamo.

    El calendario de ``library.loan`` dibujaba una barra desde la fecha de
    préstamo hasta la de vencimiento. Eso llenaba la pantalla y no distinguía
    fechas concretas. Este modelo expone cada fecha como un evento de un solo
    día: inicio, fin previsto (solo si sigue pendiente o se incumplió) y
    devolución (si existe). Es de solo lectura: los datos siguen viviendo en
    ``library.loan``.
    """

    _name = 'library.loan.event'
    _description = 'Loan Calendar Event'
    _auto = False
    _rec_name = 'event_label'
    _order = 'event_date, id'

    loan_id = fields.Many2one('library.loan', string='Loan', readonly=True)
    book_id = fields.Many2one('library.book', string='Book', readonly=True)
    member_id = fields.Many2one('library.member', string='Member', readonly=True)

    event_date = fields.Date(string='Date', readonly=True)
    event_type = fields.Selection([
        ('loan', 'Loan start'),
        ('due', 'Expected end'),
        ('return', 'Return date'),
    ], string='Event type', readonly=True)
    # El vencimiento sólo es un marcador mientras está pendiente o cuando se
    # incumplió (se pinta en rojo). Si el libro se devuelve a tiempo, ese día
    # desaparece y sólo queda la fecha de devolución, en verde.
    event_status = fields.Selection([
        ('start', 'Loan start'),
        ('expected', 'Expected end'),
        ('overdue', 'Overdue'),
        ('returned', 'Return date'),
        ('muted', 'Cancelled / lost'),
    ], string='Event status', compute='_compute_event_status')
    loan_state = fields.Selection([
        ('draft', 'Draft'),
        ('ongoing', 'Ongoing'),
        ('returned', 'Returned'),
        ('cancelled', 'Cancelled'),
        ('lost', 'Lost'),
    ], string='Loan Status', readonly=True)
    return_date = fields.Date(string='Return Date', readonly=True)
    is_overdue = fields.Boolean(string='Overdue', readonly=True)

    # El titulo del evento reutiliza la etiqueta "libro (socio)" del préstamo.
    event_label = fields.Char(
        string='Calendar Label', compute='_compute_event_label')
    # Índice de color de Odoo: azul inicio, naranja fin previsto pendiente,
    # rojo vencimiento incumplido, verde devolución, gris cancelado/perdido.
    color_index = fields.Integer(string='Color', compute='_compute_color_index')
    # Los fines previstos todavía pendientes se pintan en naranja sólido; los
    # vencimientos incumplidos pasan a rojo y las devoluciones a verde.
    is_hatched = fields.Boolean(string='Pending', compute='_compute_is_hatched')

    @api.depends('event_type', 'loan_state', 'is_overdue', 'return_date')
    def _compute_event_status(self):
        for event in self:
            if event.loan_state in ('cancelled', 'lost'):
                event.event_status = 'muted'
            elif event.event_type == 'loan':
                event.event_status = 'start'
            elif event.event_type == 'due':
                if event.is_overdue:
                    event.event_status = 'overdue'
                else:
                    event.event_status = 'expected'
            elif event.event_type == 'return':
                event.event_status = 'returned'
            else:
                event.event_status = False

    @api.depends('loan_id', 'loan_id.calendar_display_name')
    def _compute_event_label(self):
        for event in self:
            event.event_label = (
                event.loan_id.calendar_display_name or event.loan_id.name or '')

    @api.depends('event_type', 'loan_state', 'is_overdue', 'return_date')
    def _compute_color_index(self):
        for event in self:
            if event.loan_state in ('cancelled', 'lost'):
                event.color_index = 0
            elif event.event_type == 'loan':
                event.color_index = 4
            elif event.event_type == 'due':
                if event.is_overdue:
                    event.color_index = 1
                else:
                    event.color_index = 2
            elif event.event_type == 'return':
                event.color_index = 10
            else:
                event.color_index = 0

    @api.depends('event_type', 'return_date')
    def _compute_is_hatched(self):
        for event in self:
            event.is_hatched = bool(
                event.event_type == 'due' and not event.return_date)

    def action_open_loan(self):
        """Abre el préstamo original desde un evento del calendario."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.loan_id.name,
            'res_model': 'library.loan',
            'res_id': self.loan_id.id,
            'views': [(False, 'form')],
            'view_mode': 'form',
            'target': 'current',
        }

    def _query(self):
        return """
            SELECT
                ROW_NUMBER() OVER (ORDER BY event_date, loan_id, event_type) AS id,
                events.*
            FROM (
                SELECT
                    l.id AS loan_id,
                    l.book_id AS book_id,
                    l.member_id AS member_id,
                    l.loan_date AS event_date,
                    'loan' AS event_type,
                    l.state AS loan_state,
                    l.return_date AS return_date,
                    FALSE AS is_overdue
                FROM library_loan l
                WHERE l.loan_date IS NOT NULL
                UNION ALL
                SELECT
                    l.id AS loan_id,
                    l.book_id AS book_id,
                    l.member_id AS member_id,
                    l.due_date AS event_date,
                    'due' AS event_type,
                    l.state AS loan_state,
                    l.return_date AS return_date,
                    (l.state IN ('ongoing', 'returned')
                     AND l.due_date < COALESCE(l.return_date, CURRENT_DATE))
                FROM library_loan l
                WHERE l.due_date IS NOT NULL
                  -- Si se devolvió a tiempo, el vencimiento ya no se marca:
                  -- sólo queda el evento verde de la fecha de devolución.
                  AND (l.return_date IS NULL OR l.return_date > l.due_date)
                UNION ALL
                SELECT
                    l.id AS loan_id,
                    l.book_id AS book_id,
                    l.member_id AS member_id,
                    l.return_date AS event_date,
                    'return' AS event_type,
                    l.state AS loan_state,
                    l.return_date AS return_date,
                    FALSE AS is_overdue
                FROM library_loan l
                WHERE l.return_date IS NOT NULL
            ) AS events
        """

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(
            "CREATE OR REPLACE VIEW %s AS (%s)" % (self._table, self._query()))
