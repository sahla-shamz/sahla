# -*- coding: utf-8 -*-
import ast
import base64
import json
import logging
import os
import lxml.html
from odoo import _, api, fields, models
from odoo.exceptions import AccessError
_logger = logging.getLogger(__name__)


class CylloApps(models.Model):
    """Cyllo Apps"""
    _name = "cyllo.apps"
    _description = "Cyllo App"
    _inherit = ['rating.mixin', 'website.seo.metadata']

    name = fields.Char(help="Name of the app")
    technical_name = fields.Char(help="Technical name of the app.")
    category = fields.Char(string='App Category', help="Category of the app")
    category_id = fields.Many2one("app.category", help="Cyllo category of the app")
    depends = fields.Char(help="App dependencies with other modules")
    author = fields.Char(help="Author of the app.")
    website = fields.Char(help="Website URL for the app.")
    description = fields.Text(help="Detailed description of the app")
    summary = fields.Text(help="Brief summary of the app")
    version = fields.Text(help="Version number of the app")
    external_dependencies = fields.Char(help='External dependencies')
    images = fields.Char(help='The Images')
    license = fields.Char(help='The License')
    live_test_url = fields.Char(help="Test Url")
    is_published = fields.Boolean(string="Published", help="Whether the app is visible on the app store or not.")
    top_apps = fields.Boolean(string="Is a top app", help="Check this box if the application is considered a top app.")
    verified = fields.Boolean(
        string="Verified", copy=False,
        help="Reviewed and approved by the Cyllo team. Shows a Verified "
             "badge on the app store. Only administrators can change it.")
    verified_by = fields.Many2one("res.users", string="Verified By",
                                  readonly=True, copy=False)
    verified_date = fields.Datetime(string="Verified On", readonly=True,
                                    copy=False)
    apps_path = fields.Char("App Path")
    apps_id = fields.Many2one("cyllo.repo", "Repository", index=True,
                              ondelete='cascade')
    icon = fields.Image(help="Icon")
    thumbnail_image = fields.Image(help="Thumbnail Image")
    thumbnail_image_name = fields.Char(help="Thumbnail Image name")
    description_html = fields.Html(sanitize_attributes=False)
    banner = fields.Image(help="The Banner")
    banner_name = fields.Char(help="Banner name")
    theme_screenshot = fields.Image(string="Theme Image")
    theme_screenshot_name = fields.Char(string='Theme Image Name')
    download_ids = fields.One2many("app.download.count", "app_id")
    download_count = fields.Integer("Download Count")
    line_of_code = fields.Integer(help="Number of lines of code in the app")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('verified'):
                self._check_can_verify()
                vals.update(self._verified_stamp(True))
        return super().create(vals_list)

    def write(self, vals):
        if 'verified' in vals:
            self._check_can_verify()
            vals = dict(vals, **self._verified_stamp(vals['verified']))
        return super().write(vals)

    def _check_can_verify(self):
        """Owners can edit their own apps, but only administrators (or the
        server itself, e.g. the sync reset below) may set the flag."""
        if not self.env.su and not self.env.user.has_group('base.group_system'):
            raise AccessError(_("Only administrators can verify apps."))

    @staticmethod
    def _literal(value, default):
        """A list or dict stored as text (repr or JSON), or `default`."""
        if not value:
            return default
        try:
            data = ast.literal_eval(value)
        except (ValueError, SyntaxError):
            try:
                data = json.loads(value)
            except ValueError:
                return default
        return data if isinstance(data, type(default)) else default

    def _requirements(self):
        """What the download bundle needs from the server. The bundle is the
        app plus the modules it depends on that are in the store (the same
        rule as the download route)."""
        self.ensure_one()
        wanted = [str(d) for d in self._literal(self.depends, [])]
        bundle = self | self.sudo().search([('technical_name', 'in', wanted)])
        names = {a.technical_name for a in bundle if a.technical_name}
        modules, python, bins = set(), set(), set()
        for app in bundle:
            modules.update(str(d) for d in self._literal(app.depends, []))
            external = self._literal(app.external_dependencies, {})
            for key, target in (('python', python), ('bin', bins)):
                values = external.get(key) or []
                values = [values] if isinstance(values, str) else values
                target.update(str(v) for v in values)
        return {'modules': sorted(modules - names),
                'python': sorted(python), 'bin': sorted(bins)}

    def _verified_stamp(self, verified):
        return {'verified_by': self.env.user.id if verified else False,
                'verified_date': fields.Datetime.now() if verified else False}

    def get_app_index(self, path, name):
        """Reads an HTML file from the specified path, modifies the 'src'
        attribute of image elements in the HTML and returns the sanitized HTML
        content.
        Parameters:
        - path (str): The path to the HTML file to be processed.
        - name (str): The name used to create the prefix for the 'src' attribute.
        Returns:
        str: Sanitized HTML content with modified image source links."""
        with open(path, 'rb') as desc_file:
            doc = desc_file.read()
            html = lxml.html.document_fromstring(doc)
            for element, attribute, link, pos in html.iterlinks():
                if element.get('src') and not '//' in element.get(
                        'src') and not 'static/' in element.get('src'):
                    element.set('src', "/%s/static/description/%s" % (
                        name, element.get('src')))
            # description_html = tools.html_sanitize(lxml.html.tostring(html))
            description_html = lxml.html.tostring(html,
                                                  pretty_print=True).decode(
                'utf-8')
            return description_html

    def publish_modules(self):
        """Publish module"""
        self.write({'is_published': True})

    def count_lines(self, file_path):
        """count line of codes"""
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as file:
            return sum(1 for line in file)

    def create_app(self, manifest, app_id):
        """Create app"""
        vals = {
            "name": manifest.get("name"),
            "category": manifest.get("category"),
            "depends": manifest.get("depends"),
            "website": manifest.get("website"),
            "description": manifest.get("description"),
            "summary": manifest.get("summary"),
            "version": manifest.get("version"),
            "external_dependencies": manifest.get("external_dependencies"),
            "images": manifest.get("images"),
            "license": manifest.get("license"),
            "live_test_url": manifest.get("live_test_url"),
            "apps_path": manifest.get("apps_path"),
            "author": manifest.get("author")
        }
        app = self.search([
            ('technical_name', "=", manifest.get('technical_name')),
            ('apps_id', "=", app_id),
        ])
        category_id = self.env['app.category'].search(
            ['|', ('name', 'ilike', manifest.get("category")),
             ('complete_name', 'ilike', manifest.get("category"))], limit=1)
        vals['category_id'] = category_id.id if category_id else False
        app_path = f"{vals['apps_path']}/{manifest.get('technical_name')}"
        total_lines = 0
        allowed_extensions = ['.py', '.css', '.scss', '.js', '.xml']
        for root, dirs, files in os.walk(app_path):
            if "description" in dirs:
                dirs.remove("description")
            for file_name in files:
                _, file_extension = os.path.splitext(file_name)
                if file_extension.lower() in allowed_extensions:
                    # if file_name.endswith(f'.{file_extension}'):
                    file_path = os.path.join(root, file_name)
                    lines = self.count_lines(file_path)
                    total_lines += lines
        vals['line_of_code'] = total_lines
        image_path = f"{app_path}/static/description/icon.png"
        if os.path.exists(image_path):
            with open(image_path, 'rb') as img_file:
                binary_data = img_file.read()
                vals['icon'] = base64.b64encode(binary_data)
        if manifest.get("thumbnail_image"):
            if os.path.exists(app_path + manifest.get("thumbnail_image")):
                with open(app_path + manifest.get("thumbnail_image"),
                          'rb') as img_file:
                    binary_data = img_file.read()
                    vals['thumbnail_image'] = base64.b64encode(binary_data)
        index_path = f"{app_path}/static/description/index.html"
        if os.path.exists(index_path):
            vals['description_html'] = self.get_app_index(index_path,
                                                          manifest.get(
                                                              'technical_name'))
        if 'images' in vals and vals['images']:
            for image_key, image_path in zip(['banner', 'theme_screenshot'],
                                             vals.get('images', [])):
                if image_path:
                    image_full_path = f"{app_path}/{image_path}"
                    if os.path.isfile(image_full_path):
                        with open(image_full_path, 'rb') as img_file:
                            binary_data = base64.b64encode(img_file.read())
                            vals[image_key] = binary_data
                    else:
                        _logger.info(f"File not found: {image_full_path}")
        if app:
            # new version = new, unreviewed code: drop the Verified badge
            if app.verified and vals.get("version") != app.version:
                app.sudo().write({'verified': False})
            app.write(vals)
        else:
            vals["technical_name"] = manifest.get("technical_name")
            vals["apps_id"] = app_id
            self.create(vals)

    def action_download_modules(self):
        """Make downloaded zip of the module."""
        return {'type': 'ir.actions.act_url',
                'url': f'/web/binary/download_file/{self.id}'}

    # EXTENDS WEBSITE.SEO.METADATA

    def _default_website_meta(self):
        res = super()._default_website_meta()
        res['default_opengraph']['og:description'] = res['default_twitter']['twitter:description'] = self.summary
        res['default_opengraph']['og:title'] = res['default_twitter']['twitter:title'] = self.name
        res['default_opengraph']['og:image'] = res['default_twitter']['twitter:image'] = self.env['website'].image_url(self, 'banner')
        res['default_meta_description'] = self.summary
        return res
