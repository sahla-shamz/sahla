# Run on the CLIENT database (a stand-in customer db that has auth_oauth + auth_signup installed):
#   echo "exec(open('dev/setup_client.py').read())" | odoo-bin shell -c <conf> -d <client_db> --no-http
# For the real thing this is what the cyllo_base hook does (see cyllo_base_patch/).
BASE = "http://127.0.0.1:8070"      # the local provider, NOT accounts.cyllo.com
provider = env.ref("auth_oauth.provider_openerp")
provider.write({
    "name": "Cyllo.com Accounts (local test)",
    "client_id": env["ir.config_parameter"].sudo().get_param("database.uuid"),
    "auth_endpoint": BASE + "/oauth2/auth",
    "validation_endpoint": BASE + "/oauth2/tokeninfo",
    "scope": "userinfo",
    "body": "Log in with Cyllo.com",
    "enabled": True,
})
env["ir.config_parameter"].set_param("auth_signup.invitation_scope", "b2c")
env.cr.commit()
print("provider:", provider.name, provider.auth_endpoint, "client_id:", provider.client_id)
