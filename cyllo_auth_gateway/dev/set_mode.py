"""Switch which local flow is testable. Run through odoo-bin shell:

    odoo-bin shell -c <conf> -d <db> --no-http <<< "mode='nextjs'; exec(open('.../set_mode.py').read())"

Only two hostnames allow plain http locally (localhost, 127.0.0.1) but the
architecture has three roles, so one config cannot serve both flows at once.
"""
mode = globals().get('mode', 'nextjs')
ICP = env['ir.config_parameter'].sudo()
base = 'cyllo_auth_gateway.'

ICP.set_param(base + 'token_secret', 'local-dev-secret-CHANGE-ME')
ICP.set_param(base + 'handoff_issuer', 'http://localhost:8071')
ICP.set_param(base + 'nextjs_callback_url', 'http://127.0.0.1:9000/auth/odoo/callback')
ICP.set_param(base + 'token_lifetime_seconds', '90')
ICP.set_param(base + 'allowed_redirect_hosts', 'localhost,127.0.0.1')

if mode == 'odoo2odoo':
    # both local hostnames count as Odoo, so /sso/odoo/* can hand off between them
    ICP.set_param(base + 'odoo_hosts', 'localhost,127.0.0.1')
else:
    # 127.0.0.1 must NOT be an Odoo host, or Odoo redirects there directly
    # instead of minting a Next.js token
    ICP.set_param(base + 'odoo_hosts', 'localhost')

env.cr.commit()
print(f"mode = {mode}  |  odoo_hosts = {ICP.get_param(base + 'odoo_hosts')}")
