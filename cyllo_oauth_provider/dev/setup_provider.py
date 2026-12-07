# Run on the PROVIDER database (stands in for accounts.cyllo.com):
#   echo "exec(open('dev/setup_provider.py').read())" | odoo-bin shell -c <conf> -d <provider_db> --no-http
Trusted = env["cyllo.oauth.trusted.uri"]
pattern = "http://localhost:*/auth_oauth/signin"
if not Trusted.search([("pattern", "=", pattern), ("active", "in", (True, False))]):
    Trusted.create({"name": "Local test (localhost)", "pattern": pattern})
Users = env["res.users"]
user = Users.search([("login", "=", "alice@example.com")]) or Users.create({
    "name": "Alice Test", "login": "alice@example.com",
    "email": "alice@example.com", "password": "alice-pass-123",
})
env.cr.commit()
print("trusted patterns:", Trusted.search([]).mapped("pattern"))
print("test user:", user.login, "/ alice-pass-123")
