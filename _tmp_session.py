from odoo.http import root

session = root.session_store.new()
session.uid = env.ref('base.user_admin').id
session.db = env.cr.dbname
session.login = 'admin'
session.context = {}
root.session_store.save(session)
print('SID:', session.sid)
