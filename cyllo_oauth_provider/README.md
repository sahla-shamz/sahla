# cyllo_oauth_provider 17.0.2 (private / custom addons, accounts.cyllo.com only)

Provider side of Odoo's `auth_oauth` login, for customers on ANY domain.

## How trust works (no per-customer client ids)

- `client_id` is accepted as-is and only logged. It is visible in the browser, so it proves nothing.
- The decision is made on the callback address (`redirect_uri`):
  - must be https (http only for localhost), path exactly `/auth_oauth/signin`, no user info/query/fragment;
  - **matches a trusted pattern** (Settings > Users & Companies > Cyllo OAuth > Trusted Login Addresses;
    `https://*.cyllo.com/auth_oauth/signin` ships by default) -> straight through;
  - **valid but unknown** -> after login the person sees "Log in to <address> with your Cyllo account?"
    (Continue / Cancel). No registration needed for self-hosted customers.
  - invalid -> plain 400, never a redirect.
- Each token is **bound to the address it was issued for**. `/oauth2/tokeninfo` must be called with the same
  `redirect_uri` (cyllo_base sends it, see `cyllo_base_patch/res_users.py`). A different or missing address
  is refused and the token is burned. Tokens are hashed, single use, 5 minutes.
- System parameter `cyllo_oauth_provider.require_redirect_binding` = `0` switches the binding off
  (only for first tests before the cyllo_base override exists). `cyllo_oauth_provider.token_lifetime` = seconds.

## Local test (does not touch accounts.cyllo.com)

**Use a NEW provider database** (the old v1 module left a table that clashes). Provider uses `odoo.conf`
(has custom_addons), client uses `conn.conf`. Use `localhost` for the client and `127.0.0.1` for the
provider so their cookies do not overwrite each other.

    cd <custom_addons>/cyllo_oauth_provider
    ODOO=/home/cybrosys/Cyllo-Live/odoo-bin

    # provider
    $ODOO -c odoo.conf -d cyllo_provider2 -i cyllo_oauth_provider --stop-after-init
    echo "exec(open('dev/setup_provider.py').read())" | $ODOO shell -c odoo.conf -d cyllo_provider2 --no-http
    $ODOO -c odoo.conf -d cyllo_provider2 --db-filter='^cyllo_provider2$' --http-port=8070

### A. Provider alone (automated)

    pip install requests
    python dev/test_flow.py http://127.0.0.1:8070

Every line must say PASS (it covers trusted pass-through, binding, burn-on-misuse, the confirmation
screen with CSRF, cancel, empty client_id, and hostile redirect_uri values).

### B. Full browser flow

1. Copy `cyllo_base_patch/res_users.py` into cyllo_base `models/`, import it in `models/__init__.py`, restart the client.
   (Or, for a first quick try only, set `cyllo_oauth_provider.require_redirect_binding` = 0 on the provider.)
2. Client db: `echo "exec(open('dev/setup_client.py').read())" | $ODOO shell -c conn.conf -d <client_db> --no-http`
   (sets client_id = database.uuid and the 127.0.0.1:8070 endpoints). `auth_oauth` and `auth_signup` must be installed there.
3. Open `http://localhost:8069/web/login` -> **Log in with Cyllo.com** -> log in as `alice@example.com` / `alice-pass-123`.
   `localhost` is trusted by the pattern created in setup_provider.py, so you go straight back, logged in.
4. Provider > Cyllo OAuth > Tokens: one token, state *Consumed*, trusted ticked.

### C. Confirmation screen

On the provider, untick Active on the localhost pattern, then repeat B3. After logging in you get
"Log in with your Cyllo account?" for `localhost:8069`. Continue -> logged in. Cancel -> nothing happens.
(Tokens list shows trusted unticked.) Re-tick Active afterwards.

### D. Unit tests

    $ODOO -c odoo.conf -d cyllo_provider2 -u cyllo_oauth_provider --test-enable --test-tags /cyllo_oauth_provider --stop-after-init

## Known limits

- The binding uses the address the client computes from its own request (`url_root`). If a customer server
  answers to any Host header with a fixed database, an attacker talking to it directly could forge that
  header. Use hostname-based db filtering or freeze `web.base.url` on such servers.
- Customers on old/modified Cyllo without the cyllo_base override get `invalid_token` (safe failure).
- A token copy stored by the customer database (`oauth_access_token`) cannot be revoked from here.
- Any logged-in Cyllo user can use Continue on the confirmation screen; it is a phishing speed bump, not
  an authorization check. Who may actually log in is decided by each customer database.
