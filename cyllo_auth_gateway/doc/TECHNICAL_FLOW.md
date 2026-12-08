# Cyllo Auth Gateway

## Purpose

This addon implements the Odoo side of the phase-1 Cyllo authentication plan agreed on August 28, 2026.

- Odoo is the only password authority.
- `login.cyllo.com` is served by Odoo and owns login, signup, and reset-password pages.
- `apps.cyllo.com` and `forum.cyllo.com` are Odoo websites on the same instance and database.
- `cyllo.com` is the separate Next.js website and receives identity from Odoo through a short-lived signed token.

## What This Module Provides

- Public Odoo routes for `/login`, `/signup`, `/reset-password`, and `/logout`
- A signed browser handoff route for `cyllo.com`: `/sso/nextjs/start`
- A fallback Odoo-to-Odoo handoff flow:
  - `/sso/odoo/start`
  - `/sso/odoo/consume`
- Admin settings for callback URL, signing secret, token lifetime, and redirect allowlists
- Replay-state storage through `cyllo.auth.handoff`

## Main Flow

1. User clicks login or signup on `cyllo.com`.
2. The website redirects the browser to `https://login.cyllo.com/login` or `https://login.cyllo.com/signup`.
3. Odoo authenticates or creates the user.
4. Odoo creates its own session.
5. Odoo signs a short-lived token and redirects the browser to the Next.js callback.
6. Next.js verifies the token, creates the website session, and redirects the user back to the requested page.

## Odoo-Only Flow

If the user wants `apps.cyllo.com` or `forum.cyllo.com`, the preferred behavior is simple shared Odoo session reuse across those subdomains.

If cookie behavior is not reliable, this module already includes a fallback one-time token handoff between Odoo subdomains.

## Current Scope

Implemented now:

- custom auth pages
- token issuing and verification
- redirect validation
- one-time handoff record tracking

Not implemented in this addon:

- Next.js callback verification logic
- WordPress shadow-user provisioning
- logout synchronization with `cyllo.com`
- subdomain cookie-domain proxy configuration

## Next.js Contract

The website callback should expect a token on:

- `GET /auth/odoo/callback?token=...`

The callback should verify:

- signature
- expiry
- audience
- replay id (`jti`)
- issuer

Then it should:

- create the website session
- redirect to the `return_to` value embedded in the token
