from odoo.tests.common import TransactionCase


class TestMailRecipientColumn(TransactionCase):

    def test_emails_list_includes_the_recipient_column(self):
        view = self.env.ref('library_manager.view_mail_tree_recipient')
        self.assertEqual(view.model, 'mail.mail')
        self.assertEqual(view.inherit_id, self.env.ref('mail.view_mail_tree'))
        self.assertIn('email_to', view.arch_db)
