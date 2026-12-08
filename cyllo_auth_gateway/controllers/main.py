# -*- coding: utf-8 -*-
#############################################################################
#
#    Cyllo Pvt. Ltd.
#
#    Copyright (C) 2026-TODAY Cyllo(<https://www.cyllo.com>)
#    Author: Cyllo(<https://www.cyllo.com>)
#
#    You can modify it under the terms of the GNU LESSER
#    GENERAL PUBLIC LICENSE (LGPL v3), Version 3.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU LESSER GENERAL PUBLIC LICENSE (LGPL v3) for more details.
#
#    You should have received a copy of the GNU LESSER GENERAL PUBLIC LICENSE
#    (LGPL v3) along with this program.
#    If not, see <http://www.gnu.org/licenses/>.
#
#############################################################################
import logging
from urllib.parse import quote_plus

import werkzeug

from odoo import _, fields, http
from odoo.addons.auth_signup.controllers.main import AuthSignupHome
from odoo.addons.auth_signup.models.res_users import SignupError
from odoo.addons.web.controllers.home import ensure_db
from ..models.res_partner import CYLLO_SIGNUP_REDIRECT
from odoo.exceptions import AccessDenied, UserError
from odoo.tools.mail import email_normalize
from odoo.http import request

_logger = logging.getLogger(__name__)


class CylloAuthGateway(AuthSignupHome):
    """Branded public auth pages plus Odoo-to-site handoff helpers."""

    def _service(self):
        return request.env["cyllo.auth.gateway.service"].sudo()

    def _render_page(self, template, qcontext):
        response = request.render(template, qcontext)
        response.headers["Cache-Control"] = "no-cache"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Content-Security-Policy"] = "frame-ancestors 'self'"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    def _secure_redirect(self, url):
        """Return a redirect with Referrer-Policy to prevent token leakage.

        local=False is required: request.redirect() defaults to local=True,
        which strips the scheme and netloc and would turn the absolute Next.js
        callback into a path resolved against this Odoo host. Cross-origin
        targets are already constrained by sanitize_return_to()/_is_allowed_host.
        """
        response = request.redirect(url, local=False)
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    def _build_context(self, extra=None):
        qcontext = self.get_auth_signup_config()
        qcontext.update({
            "login": request.params.get("login", ""),
            "name": request.params.get("name", ""),
            "return_to": request.params.get("return_to", ""),
            "return_to_query": quote_plus(request.params.get("return_to", "")),
            "message": request.params.get("message", ""),
            "error": request.params.get("error", ""),
        })
        if extra:
            qcontext.update(extra)
        return qcontext

    def _redirect_after_auth(self, user, return_to=None):
        service = self._service()
        target = service.sanitize_return_to(return_to)
        if service.should_handoff_to_nextjs(target):
            return self._secure_redirect(service.build_nextjs_callback_url(user, target))
        if service.is_odoo_target(target):
            return request.redirect(target, local=False)
        return request.redirect(service.get_default_post_login_url(), local=False)

    @http.route(
        ["/login"],
        type="http",
        auth="public",
        website=True,
        sitemap=False,
        methods=["GET", "POST"],
    )
    def login(self, return_to=None, **post):
        ensure_db()
        service = self._service()
        target = service.sanitize_return_to(return_to)
        if request.httprequest.method == "GET" and request.session.uid:
            return self._redirect_after_auth(request.env.user, target)

        values = self._build_context({"return_to": target})
        values["return_to_query"] = quote_plus(target or "")
        if request.httprequest.method == "POST":
            login = request.params.get("login", "").strip()
            password = request.params.get("password")
            values.update({
                "login": login,
                "return_to": target,
                "return_to_query": quote_plus(target or ""),
            })
            if not login or not password:
                values["error"] = _("Email and password are required.")
                return self._render_page("cyllo_auth_gateway.login_page", values)
            try:
                uid = request.session.authenticate(request.db, login, password)
                user = request.env["res.users"].sudo().browse(uid)
                return self._redirect_after_auth(user, target)
            except AccessDenied:
                values["error"] = _("Wrong login/password")
                _logger.info("Cyllo auth login failed for %s", login)
        return self._render_page("cyllo_auth_gateway.login_page", values)

    # Where the half-finished signup waits while the code is in the user's
    # inbox. Session-only: the password must not reach the database before the
    # address is proven, and the session dies on its own.
    PENDING_KEY = "cyllo_signup_pending"

    def _otp(self):
        return request.env["cyllo.signup.otp"].sudo()

    def _send_signup_otp(self, email, name):
        """Mint a code and mail it. Raises if the address cannot be mailed.

        The raise is the point: it is what keeps an address that bounces from
        ever reaching the verification step.
        """
        otp = self._otp()
        record, code = otp._issue(email, ip=request.httprequest.remote_addr)
        minutes = max(1, otp._ttl_seconds() // 60)
        body = request.env["ir.ui.view"].sudo()._render_template(
            "cyllo_auth_gateway.signup_otp_email",
            {"code": code, "name": name, "minutes": minutes},
        )
        company = request.env.company
        mail = request.env["mail.mail"].sudo().create({
            "subject": _("%s is your Cyllo verification code", code),
            "email_from": company.email_formatted or company.email,
            "email_to": email,
            "body_html": body,
            "auto_delete": True,
        })
        # force_send + raise_exception turns a dead address into an error on
        # the signup form rather than a silent dead end on the code screen.
        mail.send(raise_exception=True)
        record.write({"last_sent_at": fields.Datetime.now()})
        return record

    def _otp_page(self, qcontext, **extra):
        qcontext = dict(qcontext or {}, **extra)
        pending = request.session.get(self.PENDING_KEY) or {}
        qcontext.setdefault("pending_email", pending.get("login", ""))
        qcontext.setdefault("return_to", pending.get("return_to", ""))
        qcontext["return_to_query"] = quote_plus(qcontext.get("return_to") or "")
        qcontext["code_digits"] = 6
        return self._render_page(
            "cyllo_auth_gateway.signup_otp_page", qcontext)

    def _begin_verified_signup(self, qcontext, target):
        """Validate, mail a code, and park the signup until it comes back.

        Raises UserError if the address is unusable -- malformed, already
        taken, or unable to receive mail -- so the caller re-renders its own
        signup form and the visitor never reaches the code step.
        """
        values = self._prepare_signup_values(qcontext)
        email = email_normalize(values.get("login"))
        if not email:
            raise UserError(_("Please enter a valid email address."))
        if request.env["res.users"].sudo().search_count([("login", "=", email)]):
            raise UserError(_(
                "Another user is already registered using this email address."))

        # Nothing is written to res.users yet, so an address that never
        # receives the code never becomes an account.
        request.session[self.PENDING_KEY] = {
            "login": email,
            "name": values.get("name") or "",
            "password": values.get("password") or "",
            "return_to": target or "",
        }
        self._send_signup_otp(email, values.get("name"))
        return self._otp_page(
            {}, message=_("We sent a verification code to %s.", email))

    @http.route()
    def web_auth_signup(self, *args, **kw):
        """Put the same verification in front of Odoo's own signup route.

        The website's "Sign Up" links to /web/signup, which belongs to
        auth_signup rather than to this module's /signup, so without this the
        visitor is handed an account with no code ever sent.
        """
        if request.httprequest.method != "POST" or kw.get("token"):
            # GET, or an invitation token that already proves the address.
            return super().web_auth_signup(*args, **kw)

        qcontext = self.get_auth_signup_qcontext()
        if qcontext.get("error"):
            return super().web_auth_signup(*args, **kw)

        target = self._service().sanitize_return_to(
            kw.get("redirect") or kw.get("return_to"))
        try:
            return self._begin_verified_signup(qcontext, target)
        except UserError as exc:
            request.session.pop(self.PENDING_KEY, None)
            qcontext["error"] = exc.args[0]
        except Exception:  # noqa: BLE001 - mail transport, DNS, anything
            request.session.pop(self.PENDING_KEY, None)
            _logger.exception("Signup verification could not be sent")
            qcontext["error"] = _(
                "We could not send a verification email to that address. "
                "Please check it and try again.")
        # Re-render Odoo's own signup page carrying the error.
        response = request.render("auth_signup.signup", qcontext)
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Content-Security-Policy"] = "frame-ancestors 'self'"
        return response

    @http.route(
        ["/signup"],
        type="http",
        auth="public",
        website=True,
        sitemap=False,
        methods=["GET", "POST"],
    )
    def signup(self, return_to=None, **post):
        ensure_db()
        qcontext = self.get_auth_signup_qcontext()
        target = self._service().sanitize_return_to(return_to)
        qcontext.update({
            "return_to": target,
            "return_to_query": quote_plus(target or ""),
        })

        # Restored: without this, /signup renders a form that can never succeed
        # while public signup is switched off.
        if not qcontext.get("token") and not qcontext.get("signup_enabled"):
            raise werkzeug.exceptions.NotFound()

        if request.httprequest.method == "GET" and request.session.uid:
            return self._redirect_after_auth(request.env.user, target)

        if "error" not in qcontext and request.httprequest.method == "POST":
            try:
                # An invitation token already proves the address belongs to the
                # signer, so it skips the emailed code entirely.
                if qcontext.get("token"):
                    self.do_signup(qcontext)
                    return self._redirect_after_auth(request.env.user, target)

                return self._begin_verified_signup(qcontext, target)
            except UserError as exc:
                request.session.pop(self.PENDING_KEY, None)
                qcontext["error"] = exc.args[0]
            except Exception:  # noqa: BLE001 - mail transport, DNS, anything
                request.session.pop(self.PENDING_KEY, None)
                _logger.exception("Signup verification could not be sent")
                qcontext["error"] = _(
                    "We could not send a verification email to that address. "
                    "Please check it and try again.")

        return self._render_page("cyllo_auth_gateway.signup_page", qcontext)

    @http.route(
        ["/signup/verify"],
        type="http",
        auth="public",
        website=True,
        sitemap=False,
        methods=["GET", "POST"],
    )
    def signup_verify(self, otp_code=None, **post):
        ensure_db()
        pending = request.session.get(self.PENDING_KEY)
        if not pending:
            return request.redirect("/signup")

        target = self._service().sanitize_return_to(pending.get("return_to"))
        if request.httprequest.method != "POST":
            return self._otp_page({})

        try:
            self._otp()._verify(pending["login"], otp_code)
        except UserError as exc:
            return self._otp_page({}, error=exc.args[0])

        # Verified: only now does the account come into existence.
        qcontext = {
            "login": pending["login"],
            "name": pending.get("name") or pending["login"],
            "password": pending.get("password") or "",
        }
        qcontext["confirm_password"] = qcontext["password"]
        try:
            self.do_signup(qcontext)
        except (SignupError, AssertionError, UserError) as exc:
            _logger.warning("Signup after verification failed: %s", exc)
            request.session.pop(self.PENDING_KEY, None)
            return self._render_page(
                "cyllo_auth_gateway.signup_page",
                dict(self.get_auth_signup_qcontext(),
                     error=_("Could not create a new account.")))

        request.session.pop(self.PENDING_KEY, None)
        return self._redirect_after_auth(request.env.user, target)

    @http.route(
        ["/signup/resend"],
        type="http",
        auth="public",
        website=True,
        sitemap=False,
        methods=["POST"],
    )
    def signup_resend(self, **post):
        ensure_db()
        pending = request.session.get(self.PENDING_KEY)
        if not pending:
            return request.redirect("/signup")

        otp = self._otp()
        latest = otp.search(
            [("email", "=", pending["login"]), ("state", "=", "pending")],
            order="create_date desc", limit=1)
        if latest and not latest._can_resend():
            return self._otp_page({}, error=_(
                "Please wait a moment before requesting another code."))
        try:
            self._send_signup_otp(pending["login"], pending.get("name"))
        except UserError as exc:
            return self._otp_page({}, error=exc.args[0])
        except Exception:  # noqa: BLE001
            _logger.exception("Signup verification could not be resent")
            return self._otp_page({}, error=_(
                "We could not send a new code. Please try again shortly."))
        return self._otp_page({}, message=_("A new code is on its way."))

    @http.route()
    def web_auth_reset_password(self, *args, **kw):
        """Carry the destination into the mail for Odoo's own reset route.

        The website's "Forgot password?" links to /web/reset_password, which
        belongs to auth_signup rather than to this module's /reset-password, so
        it needs the same treatment or the mailed link goes out with no
        destination and the user is dumped on the default page afterwards.

        Only the "email me instructions" step mails a link -- the token step
        just sets the new password -- so the context is set only there, to
        avoid attaching a redirect to any unrelated invitation mail that the
        same request might happen to generate.
        """
        is_request_step = (
            request.httprequest.method == "POST" and not kw.get("token")
        )
        if is_request_step:
            target = self._service().sanitize_mailed_redirect(
                kw.get("redirect") or kw.get("return_to")
            )
            if target:
                request.update_context(**{CYLLO_SIGNUP_REDIRECT: target})
        return super().web_auth_reset_password(*args, **kw)

    @http.route(
        ["/reset-password"],
        type="http",
        auth="public",
        website=True,
        sitemap=False,
        methods=["GET", "POST"],
    )
    def reset_password(self, return_to=None, **post):
        ensure_db()
        qcontext = self.get_auth_signup_qcontext()
        target = self._service().sanitize_return_to(return_to)
        qcontext.update({
            "return_to": target,
            "return_to_query": quote_plus(target or ""),
        })

        if not qcontext.get("token") and not qcontext.get("reset_password_enabled"):
            raise werkzeug.exceptions.NotFound()

        if "error" not in qcontext and request.httprequest.method == "POST":
            try:
                if qcontext.get("token"):
                    # do_signup() authenticates the user, so send them on to
                    # where they started instead of dead-ending on a message.
                    self.do_signup(qcontext)
                    return self._redirect_after_auth(request.env.user, target)
                else:
                    login = qcontext.get("login")
                    if not login:
                        raise UserError(_("No login provided."))
                    # The reset round-trips through an email, so the target
                    # has to ride along in the link or it is lost for good.
                    mailed_target = self._service().sanitize_mailed_redirect(target)
                    request.env["res.users"].sudo().with_context(
                        **{CYLLO_SIGNUP_REDIRECT: mailed_target or None}
                    ).reset_password(login)
                    qcontext["message"] = _(
                        "Password reset instructions sent to your email."
                    )
            except UserError as exc:
                qcontext["error"] = exc.args[0]
            except SignupError:
                qcontext["error"] = _("Could not reset your password.")
                _logger.exception("Password reset failed")

        return self._render_page("cyllo_auth_gateway.reset_password_page", qcontext)

    @http.route(
        ["/logout"],
        type="http",
        auth="public",
        website=True,
        sitemap=False,
        methods=["GET"],
    )
    def logout(self, return_to=None, **kwargs):
        ensure_db()
        target = self._service().sanitize_return_to(return_to)
        request.session.logout(keep_db=True)
        return request.redirect(
            target or self._service().get_default_post_login_url(), local=False
        )

    @http.route(
        ["/sso/nextjs/start"],
        type="http",
        auth="user",
        website=True,
        sitemap=False,
        methods=["GET"],
    )
    def sso_nextjs_start(self, return_to=None, **kwargs):
        service = self._service()
        return self._secure_redirect(
            service.build_nextjs_callback_url(request.env.user, return_to)
        )

    @http.route(
        ["/sso/odoo/start"],
        type="http",
        auth="user",
        website=True,
        sitemap=False,
        methods=["GET"],
    )
    def sso_odoo_start(self, target=None, **kwargs):
        service = self._service()
        target_url = service.sanitize_return_to(target)
        if not service.is_odoo_target(target_url, strict=True):
            raise werkzeug.exceptions.Forbidden()
        return self._secure_redirect(
            service.build_odoo_handoff_url(request.env.user, target_url)
        )

    @http.route(
        ["/sso/odoo/consume"],
        type="http",
        auth="public",
        website=True,
        sitemap=False,
        methods=["GET"],
    )
    def sso_odoo_consume(self, token=None, **kwargs):
        ensure_db()
        if not token:
            raise werkzeug.exceptions.BadRequest(_("Missing token."))
        payload = self._service().verify_handoff_token(token, "odoo", consume=True)
        user = request.env["res.users"].sudo().browse(int(payload["sub"])).exists()
        if not user or not user.active:
            raise werkzeug.exceptions.Forbidden()
        self._service().establish_user_session(user)
        target = self._service().sanitize_return_to(payload.get("return_to"))
        return request.redirect(target or "/web", local=False)
