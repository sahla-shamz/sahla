# -*- coding: utf-8 -*-
import subprocess
import ast
import copy
import os
from odoo import _, fields, models
from odoo.exceptions import ValidationError
from odoo.modules.module import _DEFAULT_MANIFEST, module_manifest
from odoo.tools import config


class CylloRepo(models.Model):
    """Creating Repository"""
    _name = "cyllo.repo"
    _description = "Cyllo Repositories"

    name = fields.Char(string="Repo", help="Name of repository", required=True)
    user_id = fields.Many2one("res.users", help="User associated with the repository", required=True)
    owner = fields.Char(help="Owner of the repository", required=True)
    branch = fields.Char(help="Branch of the repository", required=True)
    access = fields.Char(help="Access token for the repository", copy=False)
    app_ids = fields.One2many("cyllo.apps", 'apps_id',
                              help="Apps associated with the repository")

    def action_publish_all(self):
        """Publish all apps associated with the repository."""
        for apps in self.app_ids:
            if apps.category_id:
                apps.publish_modules()

    def action_update_module_list(self):
        """Update the list of modules for the current repository based on the
         module manifest files."""
        print("datadtadtatadt")
        apps_path = config.get("app_path") + f'/{self.owner}/{self.name}-{self.branch}'
        for folder_name in os.listdir(apps_path):
            manifest = copy.deepcopy(_DEFAULT_MANIFEST)
            manifest_file = module_manifest(os.path.join(apps_path, folder_name))
            if manifest_file:
                with open(manifest_file) as file:
                    manifest.update(ast.literal_eval(file.read()))
                manifest["technical_name"] = folder_name
                manifest["apps_path"] = apps_path
                self.env["cyllo.apps"].create_app(manifest, self.id)

    def action_sync_repo(self):
        """Sync the local repository with the remote repository and update the
         module list."""
        app_root = config.get("app_path")
        if not app_root:
            raise ValidationError(_("Set apps_path in the Odoo configuration before syncing repositories."))
        local_path = os.path.join(app_root, self.owner, f'{self.name}-{self.branch}')
        if not os.path.exists(local_path):
            os.makedirs(local_path)
            os.chdir(local_path)
            subprocess.call(['git', 'init'])
        else:
            os.chdir(local_path)
        url = f'https://github.com/{self.owner}/{self.name}.git'
        if self.access:
            print("syncccc")

            url = f'https://{self.access}:x-oauth-basic@github.com/{self.owner}/{self.name}.git'
        try:
            subprocess.call(
                ['git', '-C', local_path, 'pull', url, self.branch])
            subprocess.check_output(
                ['git', '-C', local_path, 'pull', url, self.branch],
                stderr=subprocess.STDOUT)
            self.action_update_module_list()
        except subprocess.CalledProcessError as e:
            # Check the error message and show a warning
            error_message = e.output.decode("utf-8").strip()
            raise ValidationError(_(error_message))
