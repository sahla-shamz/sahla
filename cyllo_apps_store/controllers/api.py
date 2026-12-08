# -*- coding: utf-8 -*-
"""Machine-readable endpoints used by Cyllo ERP instances to browse and
install the apps published on apps.cyllo.com."""
import ast
import re
from odoo import http
from odoo.http import request
from .main import FileDownloadController

MAX_PAGE = 500


class CylloStoreApi(http.Controller):
    """Public read-only API: published and verified apps only."""

    @staticmethod
    def _depends(value):
        try:
            res = ast.literal_eval(value or '[]')
            return list(res) if isinstance(res, (list, tuple)) else []
        except (ValueError, SyntaxError):
            return []

    @staticmethod
    def _series_ok(version, series):
        """True if the app suits the caller's Odoo series (e.g. '17.0').
        Versions that carry no series (like 'v1.0') can't be judged: shown."""
        if not series:
            return True
        match = re.match(r'^(\d+\.\d+)\.\d+', version or '')
        return not match or match.group(1) == series

    @http.route('/cyllo_store/api/apps', type='http', auth='public',
                methods=['GET'], save_session=False)
    def list_apps(self, limit=200, offset=0, series=None, **kw):
        """Return a page of published apps as JSON."""
        try:
            limit = max(1, min(int(limit), MAX_PAGE))
            offset = max(0, int(offset))
        except (TypeError, ValueError):
            limit, offset = 200, 0
        Apps = request.env['cyllo.apps'].sudo()
        domain = [('is_published', '=', True), ('verified', '=', True),
                  ('technical_name', '!=', False)]
        records = Apps.search(
            domain, order='top_apps desc, download_count desc, id'
        ).filtered(lambda a: self._series_ok(a.version, series))
        total = len(records)
        records = records[offset:offset + limit]
        apps = [{
            'id': app.id,
            'name': app.name,
            'technical_name': app.technical_name,
            'summary': app.summary or '',
            'version': app.version or '',
            'author': app.author or '',
            'category': app.category_id.complete_name or app.category or '',
            'license': app.license or '',
            'website': app.website or '',
            'live_test_url': app.live_test_url or '',
            'depends': self._depends(app.depends),
            'top_apps': bool(app.top_apps),
            'verified': bool(app.verified),
            'requirements': app._requirements(),
            'download_count': app.download_count,
            # None when the app has no icon, the client falls back to a default
            'icon_url': (
                '/web/image/cyllo.apps/%s/icon/128x128?unique=%s' % (
                    app.id, app.write_date.strftime('%Y%m%d%H%M%S'))
                if app.icon else None),
        } for app in records]
        return request.make_json_response({
            'total': total,
            'offset': offset,
            'apps': apps,
        })

    @http.route('/cyllo_store/api/download/<int:app_id>', type='http',
                auth='cyllo_download', methods=['GET'], save_session=False)
    def download(self, app_id, series=None, **kw):
        """Zip of a published, verified app. The caller must send
        `Authorization: Bearer <download token>` (issued by the Cyllo login
        when the administrator signs in); otherwise the answer is a 401."""
        app = request.env['cyllo.apps'].sudo().search(
            [('id', '=', app_id), ('is_published', '=', True),
             ('verified', '=', True)], limit=1)
        if not app or not self._series_ok(app.version, series):
            return request.not_found()
        controller = FileDownloadController()
        response = controller._zip_response(app)
        if response.status_code == 200:
            controller._record_download(app)
        return response
