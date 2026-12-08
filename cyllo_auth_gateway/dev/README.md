# Local test harness

Nothing here is loaded by Odoo (not referenced in `__manifest__.py`). It exists
to exercise the handoff flows, which the unit tests in `../tests/` cannot cover
because they need two hostnames and a receiving site.

## Why localhost and 127.0.0.1

`_is_allowed_scheme()` only permits plain `http` for `localhost` and
`127.0.0.1`. Everything else must be `https`. Those two names are distinct
hosts to a browser and to `website.domain` matching, so locally:

| Local | Stands in for |
|---|---|
| `http://localhost:8071`  | `login.cyllo.com` (Odoo) |
| `http://127.0.0.1:8071`  | `apps.cyllo.com` (the other Odoo host) |
| `http://127.0.0.1:9000`  | `cyllo.com` (the Next.js site) |

No `/etc/hosts` entry and no reverse proxy needed.

## Required settings

Settings > General Settings, or `ir.config_parameter`:

    cyllo_auth_gateway.token_secret            = <any dev string>
    cyllo_auth_gateway.handoff_issuer          = http://localhost:8071
    cyllo_auth_gateway.nextjs_callback_url     = http://127.0.0.1:9000/auth/odoo/callback
    cyllo_auth_gateway.allowed_redirect_hosts  = localhost,127.0.0.1
    cyllo_auth_gateway.odoo_hosts              = localhost

`handoff_issuer` MUST be set. It has no default, and the fallback derives the
issuer from the request Host, so a token minted on one host fails verification
on another with "Unexpected handoff token issuer". Clearing it is the fastest
way to reproduce that.

For the Odoo-to-Odoo test set `odoo_hosts = localhost,127.0.0.1` instead, so
both hosts count as Odoo targets.

## Switching flows

Only `localhost` and `127.0.0.1` allow plain http locally, but the architecture
has three roles, so one config cannot serve both flows. Flip with (no restart
needed - `set_param` invalidates the cache across workers):

    echo "mode='odoo2odoo'; exec(open('dev/set_mode.py').read())" \
      | odoo-bin shell -c <conf> -d <db> --no-http

`mode='nextjs'` (default) puts only `localhost` in `odoo_hosts`.
`mode='odoo2odoo'` puts both in, so `/sso/odoo/*` can hand off between them.

## Running

    ./dev/local_up.sh <odoo_root> <conf> <db> [nextjs|odoo2odoo]

which starts both servers and applies the mode. Or by hand:

    # terminal 1 - the receiving site
    python dev/mock_nextjs_callback.py <token_secret> http://localhost:8071 9000

    # terminal 2 - Odoo
    odoo-bin -c <conf> -d <db> --http-port=8071

    # terminal 3
    python dev/test_flow_nextjs.py          # login -> signed token -> site session
    python dev/test_flow_odoo_to_odoo.py    # one-time token between Odoo hosts

The unit tests need no servers:

    odoo-bin -c <conf> -d <db> -u cyllo_auth_gateway \
      --test-enable --test-tags /cyllo_auth_gateway --stop-after-init

## What the mock is for

`mock_nextjs_callback.py` performs the verification the real Next.js callback
owes: HS256 signature via constant-time compare, `alg` pinning, and `iss`,
`aud`, `exp` and `jti` checks. Treat it as the reference for that side.

It keeps its own set of seen `jti` values, because Odoo exposes no
`/sso/nextjs/consume`. A `nextjs` token's `cyllo.auth.handoff` row is created
as `issued` and never consumed, so one-time use is only enforced if the
receiving site tracks it. The Odoo-to-Odoo path does not have this gap.
