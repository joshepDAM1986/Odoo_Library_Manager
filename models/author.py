import base64
import html
import logging
import re
import unicodedata
from datetime import date, datetime
import time
import requests
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from .name_initial import INITIAL_SELECTION, name_initial

_logger = logging.getLogger(__name__)
OPEN_LIBRARY_AUTHOR_URL = 'https://openlibrary.org/authors/%s.json'
OPEN_LIBRARY_AUTHOR_SEARCH_URL = 'https://openlibrary.org/search/authors.json'
OPEN_LIBRARY_TIMEOUT = 30
MAX_AUTHOR_PHOTO_BYTES = 5 * 1024 * 1024

class LibraryAuthor(models.Model):
    _name = 'library.author'
    _description = 'Library Author'
    _inherit = ['mail.thread']
    _order = 'name'
    name = fields.Char(string='Author Name', required=True, index=True)
    openlibrary_key = fields.Char(
        string='Open Library ID',
        index=True,
        copy=False,
        help='Open Library author key (for example, OL23919A). Set it '
             'manually to link an existing author when their name differs.',
    )
    birth_date = fields.Date(string='Birth Date')
    death_date = fields.Date(string='Death Date')
    bio = fields.Text(string='Biography')
    alternate_names = fields.Text(string='Alternate Names')
    external_links = fields.Text(string='External Links')
    photo = fields.Image(string='Author Photo')
    photo_128 = fields.Image(
        string='Author Photo Thumbnail',
        related='photo',
        max_width=128,
        max_height=128,
        store=True,
    )
    name_initial = fields.Selection(
        INITIAL_SELECTION, string='Initial',
        compute='_compute_name_initial', store=True,
        help='First letter of the name, used by the side panel filter.')
    book_ids = fields.One2many(
        'library.book',
        'author_id',
        string='Books',
    )
    book_count = fields.Integer(string='Book Count', compute='_compute_book_count')
    total_pages = fields.Integer(
        string='Total Pages Written',
        compute='_compute_total_pages',
        store=True,
    )
    _sql_constraints = [
        ('name_unique', 'UNIQUE(name)', 'The author name must be unique.'),
        ('openlibrary_key_unique', 'UNIQUE(openlibrary_key)',
         'The Open Library ID must be unique.'),
    ]

    @api.depends('name')

    def _compute_name_initial(self):
        """ Calcula la inicial del nombre. """
        for author in self:
            author.name_initial = name_initial(author.name)

    @api.depends('book_ids')

    def _compute_book_count(self):
        """ Calcula el número de libros. """
        data = self.env['library.book']._read_group(
            [('author_id', 'in', self.ids)], ['author_id'], ['__count'])
        counts = {author.id: count for author, count in data}
        for author in self:
            author.book_count = counts.get(author.id, 0)

    @api.depends('book_ids.pages')

    def _compute_total_pages(self):
        """ Calcula el total de páginas. """
        for author in self:
            author.total_pages = sum(author.book_ids.mapped('pages'))

    @api.model

    def _normalize_openlibrary_name(self, name):
        """ Normaliza el nombre para Open Library. """
        decomposed = unicodedata.normalize('NFKD', name or '')
        without_accents = ''.join(
            char for char in decomposed
            if not unicodedata.combining(char)
        )
        return ''.join(
            char for char in without_accents.casefold() if char.isalnum()
        )

    @api.model

    def _openlibrary_author_key(self, reference):
        """ Gestiona author key de Open Library. """
        match = re.search(
            r'(?:/authors/)?(OL\d+A)(?:\.json)?(?:/.*)?$',
            reference or '',
        )
        return match.group(1) if match else False

    @api.model

    def _fetch_open_library_author(self, author_key):
        """ Obtiene el autor en Open Library desde el servicio externo. """
        try:
            if self.env.context.get('openlibrary_bulk_refresh'):
                time.sleep(1)
            response = requests.get(
                OPEN_LIBRARY_AUTHOR_URL % author_key,
                timeout=OPEN_LIBRARY_TIMEOUT,
            )
            if not response.ok:
                _logger.warning(
                    'Open Library author lookup failed with HTTP %s: %s',
                    response.status_code,
                    author_key,
                )
                return {}
            result = response.json()
            return result if isinstance(result, dict) else {}
        except (requests.exceptions.RequestException, ValueError):
            _logger.warning(
                'Could not retrieve Open Library author %s',
                author_key,
                exc_info=True,
            )
            return {}

    @api.model

    def _fetch_open_library_author_photo(self, author_key):
        """ Obtiene la foto del autor en Open Library desde el servicio externo. """
        if not author_key:
            return False
        url = (
            'https://covers.openlibrary.org/a/olid/%s-M.jpg?default=false'
            % author_key
        )
        try:
            if self.env.context.get('openlibrary_bulk_refresh'):
                time.sleep(1)
            response = requests.get(url, timeout=OPEN_LIBRARY_TIMEOUT)
        except requests.exceptions.RequestException:
            _logger.warning(
                'Could not download Open Library author photo for %s',
                author_key,
                exc_info=True,
            )
            return False
        if not response.ok:
            return False
        content = response.content or b''
        content_type = (response.headers or {}).get('Content-Type', '')
        if (
            not content
            or len(content) > MAX_AUTHOR_PHOTO_BYTES
            or (content_type and not content_type.startswith('image/'))
        ):
            return False
        return base64.b64encode(content).decode('ascii')

    @api.model

    def _search_open_library_author_key(self, name):
        """ Gestiona search open library author key. """
        try:
            if self.env.context.get('openlibrary_bulk_refresh'):
                time.sleep(1)
            response = requests.get(
                OPEN_LIBRARY_AUTHOR_SEARCH_URL,
                params={'q': name},
                timeout=OPEN_LIBRARY_TIMEOUT,
            )
            response.raise_for_status()
            result = response.json()
        except requests.exceptions.Timeout:
            raise UserError(_('Open Library author search timed out. Try again.'))
        except (requests.exceptions.RequestException, ValueError):
            _logger.warning('Open Library author search failed', exc_info=True)
            raise UserError(_('Could not search Open Library for this author.'))
        query = self._normalize_openlibrary_name(name)
        matches = []
        for item in (result.get('docs') or []) if isinstance(result, dict) else []:
            if not isinstance(item, dict):
                continue
            alternate_names = item.get('alternate_names') or []
            if isinstance(alternate_names, str):
                alternate_names = [alternate_names]
            item_names = [item.get('name')] + alternate_names
            normalized_names = {
                self._normalize_openlibrary_name(candidate)
                for candidate in item_names
                if isinstance(candidate, str)
            }
            key = self._openlibrary_author_key(item.get('key'))
            if key and query in normalized_names:
                matches.append(key)
        matches = list(dict.fromkeys(matches))
        if not matches:
            raise UserError(_(
                "Open Library could not find an exact author match for '%s'."
            ) % name)
        if len(matches) > 1:
            raise UserError(_(
                "Open Library found multiple author matches for '%s'. "
                "Enter the correct Open Library ID on this author first."
            ) % name)
        return matches[0]

    @api.model

    def _openlibrary_date(self, value):
        """ Gestiona date de Open Library. """
        if not isinstance(value, str):
            return False
        value = value.strip()
        for date_format in (
            '%Y-%m-%d', '%d %B %Y', '%B %d, %Y', '%d %b %Y', '%b %d, %Y', '%Y',
        ):
            try:
                parsed = datetime.strptime(value, date_format).date()
                return parsed.isoformat() if parsed <= date.today() else False
            except ValueError:
                continue
        return False

    @api.model

    def _openlibrary_bio(self, value):
        """ Gestiona bio de Open Library. """
        if isinstance(value, dict):
            value = value.get('value')
        return value.strip() if isinstance(value, str) and value.strip() else False

    def _apply_openlibrary_data(
        self, author_key, author_data, fallback_name=False, source_error=False,
    ):
        """ Aplica los datos de Open Library. """
        self.ensure_one()
        author_data = author_data if isinstance(author_data, dict) else {}
        values = {}
        available = set()
        remote_name = (author_data.get('name') or fallback_name or '').strip()
        if remote_name:
            available.add('name')
            if remote_name != self.name:
                collision = self.search([
                    ('name', '=ilike', remote_name),
                    ('id', '!=', self.id),
                ], limit=1)
                if collision:
                    raise UserError(_(
                        "Open Library author '%s' conflicts with another local "
                        'author. Resolve the duplicate and retry.'
                    ) % remote_name)
                values['name'] = remote_name
        if author_key:
            available.add('openlibrary_key')
            collision = self.search([
                ('openlibrary_key', '=', author_key),
                ('id', '!=', self.id),
            ], limit=1)
            if collision:
                raise UserError(_(
                    "This Open Library author ID is already assigned to another local author."
                ))
            if self.openlibrary_key != author_key:
                values['openlibrary_key'] = author_key
        birth_date = self._openlibrary_date(author_data.get('birth_date'))
        if birth_date:
            available.add('birth_date')
            if fields.Date.to_string(self.birth_date) != birth_date:
                values['birth_date'] = birth_date
        bio = self._openlibrary_bio(author_data.get('bio'))
        if bio:
            available.add('bio')
            if (self.bio or '') != bio:
                values['bio'] = bio
        death_date = self._openlibrary_date(author_data.get('death_date'))
        if death_date:
            available.add('death_date')
            if fields.Date.to_string(self.death_date) != death_date:
                values['death_date'] = death_date
        alternate_names = author_data.get('alternate_names') or []
        if isinstance(alternate_names, str):
            alternate_names = [alternate_names]
        alternate_names = list(dict.fromkeys(
            name.strip() for name in alternate_names
            if isinstance(name, str) and name.strip()
        ))
        if alternate_names:
            aliases_text = '\n'.join(alternate_names)
            available.add('alternate_names')
            if (self.alternate_names or '') != aliases_text:
                values['alternate_names'] = aliases_text
        links = []
        for link in author_data.get('links') or []:
            if not isinstance(link, dict):
                continue
            url = (link.get('url') or '').strip()
            if not url.startswith(('https://', 'http://')):
                continue
            title = (link.get('title') or '').strip()
            links.append(f'{title}: {url}' if title else url)
        if links:
            links_text = '\n'.join(dict.fromkeys(links))
            available.add('external_links')
            if (self.external_links or '') != links_text:
                values['external_links'] = links_text
        photo = self._fetch_open_library_author_photo(author_key)
        if photo:
            available.add('photo')
            if (self.photo or '') != photo:
                values['photo'] = photo
        labels = {
            'name': _('name'),
            'openlibrary_key': _('Open Library ID'),
            'birth_date': _('birth date'),
            'death_date': _('death date'),
            'bio': _('biography'),
            'alternate_names': _('alternate names'),
            'external_links': _('external links'),
            'photo': _('photo'),
        }
        local = {
            'name': bool(self.name),
            'openlibrary_key': bool(self.openlibrary_key),
            'birth_date': bool(self.birth_date),
            'death_date': bool(self.death_date),
            'bio': bool(self.bio),
            'alternate_names': bool(self.alternate_names),
            'external_links': bool(self.external_links),
            'photo': bool(self.photo),
        }
        retained = [
            labels[field_name]
            for field_name, has_value in local.items()
            if has_value and field_name not in available
        ]
        changed = [labels[field_name] for field_name in values]
        if values:
            self.write(values)
        messages = [_('Open Library metadata check completed.')]
        if changed:
            messages.append(_('Updated fields: %s') % ', '.join(changed))
        if retained:
            messages.append(_(
                'Kept existing local values because Open Library did not provide usable data: %s'
            ) % ', '.join(retained))
        elif not changed and not source_error:
            messages.append(_('All available values already matched; no changes were needed.'))
        if source_error:
            messages.append(_('Open Library lookup failed: %s') % source_error)
        body = ''.join(
            '<p>%s</p>' % html.escape(message) for message in messages
        )
        try:
            self.message_post(body=body, subtype_xmlid='mail.mt_note')
        except UserError as error:
            _logger.warning(
                'Could not post Open Library refresh note for author %s: %s',
                self.display_name, error,
            )
        return changed, retained, ' '.join(messages)

    def action_fill_from_openlibrary(self):
        """ Ejecuta la acción rellenar desde Open Library. """
        self.ensure_one()
        if not self.env.su and not self.env.user.has_group(
            'library_manager.group_library_manager'
        ):
            raise AccessError(_('Only librarians can use author autofill.'))
        try:
            author_key = self._openlibrary_author_key(self.openlibrary_key)
            if not author_key:
                author_key = self._search_open_library_author_key(self.name)
        except UserError as error:
            if self.env.context.get('openlibrary_bulk_refresh'):
                raise
            result = self._apply_openlibrary_data(
                False, {}, source_error=str(error)
            )
            message = result[2]
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Author Autofill'),
                    'message': message,
                    'type': 'warning',
                    'sticky': True,
                },
            }
        author_data = self._fetch_open_library_author(author_key)
        source_error = (
            _('Open Library did not return usable author details.')
            if not author_data else False
        )
        changed, retained, message = self._apply_openlibrary_data(
            author_key, author_data, source_error=source_error
        )
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Author Autofill'),
                'message': message,
                'type': 'warning' if (retained or source_error) else (
                    'success' if changed else 'info'
                ),
                'sticky': False,
            },
        }

    def action_queue_openlibrary_refresh(self):
        """ Ejecuta la acción encolar la actualización de Open Library. """
        if not self:
            raise UserError(_('Select at least one author to refresh.'))
        if not self.env.su and not self.env.user.has_group(
            'library_manager.group_library_manager'
        ):
            raise AccessError(_('Only librarians can queue author refreshes.'))
        Queue = self.env['library.metadata.refresh'].sudo()
        existing_ids = set(Queue.search([
            ('state', 'in', ['queued', 'processing']),
            ('author_id', 'in', self.ids),
        ]).mapped('author_id').ids)
        to_queue = self.filtered(lambda author: author.id not in existing_ids)
        if to_queue:
            Queue.create([{'author_id': author.id} for author in to_queue])
        if not to_queue:
            message = _('The selected authors already have queued refreshes.')
        else:
            message = _(
                'Queued %s author refreshes. Check Configuration > Open Library Refreshes for progress.'
            ) % len(to_queue)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Open Library Refresh'),
                'message': message,
                'type': 'success' if to_queue else 'warning',
                'sticky': False,
            },
        }

    def action_view_author_books(self):
        """ Abre la vista de los libros del autor. """
        self.ensure_one()
        return {
            'name': _('Books'),
            'type': 'ir.actions.act_window',
            'res_model': 'library.book',
            'view_mode': 'tree,form',
            'domain': [('author_id', '=', self.id)],
            'context': {'default_author_id': self.id},
        }

    def action_print_report(self):
        """ Imprime report. """
        self.ensure_one()
        return self.env.ref('library_manager.action_report_library_author').report_action(self)

    @api.constrains('birth_date')

    def _check_birth_date(self):
        """ Valida la fecha de nacimiento. """
        today = fields.Date.today()
        for author in self:
            if author.birth_date and author.birth_date > today:
                raise ValidationError(_("The birth date cannot be in the future!"))
