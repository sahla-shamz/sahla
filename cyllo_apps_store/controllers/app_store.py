# -*- coding: utf-8 -*-
import subprocess
import ast
import os
import werkzeug
from odoo.tools import config
from odoo.http import Controller, request, route


class AppStore(Controller):
    """App store."""

    def get_app_search_domain(self, type, search):
        """Construct a domain for searching apps based on the provided type and search query."""
        domain = ['|', '|', '|', ('name', 'ilike', search),
                  ('technical_name', 'ilike', search),
                  ('category', 'ilike', search),
                  ('author', 'ilike', search),
                  ('category_id.parent_id', '=', type),
                  ('is_published', '=', True)]
        return domain

    def get_paginated_apps(self, get_app, top_apps, new_apps, most_downloaded, offset):
        """Paginate and filter the list of apps based on the specified criteria."""
        if get_app == 'top_apps':
            new_apps = most_downloaded = False
            top_apps = top_apps[offset: offset + 20]
        elif get_app == 'new_apps':
            top_apps = most_downloaded = False
            new_apps = new_apps[offset: offset + 20]
        elif get_app == 'most_download':
            top_apps = new_apps = False
            most_downloaded = most_downloaded[offset: offset + 20]
        elif get_app == 'top_categ':
            top_apps = top_apps[offset: offset + 20]
            new_apps = most_downloaded = False
        else:
            new_apps = new_apps[offset: offset + 4]
            top_apps = top_apps[offset: offset + 4]
            most_downloaded = most_downloaded[offset: offset + 4]

        return top_apps, new_apps, most_downloaded

    @route(['/apps/themes', '/apps/themes/page/<int:page>',
            '/apps/themes/show/<string:get_theme>/page/<int:page>',
            '/apps/themes/show/<string:get_theme>',
            '/apps/themes/category/<model("app.category"):category>'],
           type='http', auth='public', website=True)
    def view_app_themes(self, category=None, page=0, get_theme='', search='',
                        **post):
        """View Themes on apps store"""
        themes = request.env['cyllo.apps'].sudo().search(
            ['|', ('category_id.name', '=', 'Theme'),
             ('category_id.parent_id', '=', 'Theme'),
             ('is_published', '=', True)])
        top_themes = themes.filtered(lambda r: r.top_apps is True)
        new_apps = themes.sorted(key=lambda r: r.create_date, reverse=True)
        most_downloaded = themes.sorted(key=lambda r: r.download_count,
                                        reverse=True)
        categories = request.env['app.category'].sudo().search(
            [('parent_id', '=', "Theme")])
        search_apps = False
        total = len(themes)
        url = f'/apps/themes/show/{get_theme}'
        if search:
            url = '/apps'
            post['search'] = search
            domain = self.get_app_search_domain("Theme", search)
            search_apps = request.env['cyllo.apps'].sudo().search(domain)
            total = len(search_apps)
        if get_theme == 'top_themes':
            total = len(top_themes)  # Adjust total for top apps
        elif get_theme == 'new_themes':
            total = len(new_apps)  # Adjust total for new apps
        elif get_theme == 'most_downloaded':
            total = len(most_downloaded)
        pager = request.website.pager(url=url, total=total, page=page, step=20,
                                      scope=3, url_args=post)
        offset = pager['offset']
        themes_type = None
        theme_type_map = {'top_themes': "Top Themes", 'new_themes': "New Themes",
                          'most_downloaded': "Most Downloaded Themes"}
        themes_type = theme_type_map.get(get_theme,
                                         search if search else category.name if category else '')
        if search:
            # themes_type = search
            search_apps = search_apps[offset: offset + 20]
        if get_theme == 'top_themes':
            # themes_type = "Top Apps"
            new_apps = most_downloaded = False
            top_themes = top_themes[offset: offset + 20]
        elif get_theme == 'new_themes':
            # themes_type = "New Apps"
            top_themes = most_downloaded = False
            new_apps = new_apps[offset: offset + 20]
        elif get_theme == 'most_downloaded':
            # themes_type = "Most Downloaded Apps"
            top_themes = new_apps = False
            most_downloaded = most_downloaded[offset: offset + 20]
        else:
            new_apps = new_apps[offset: offset + 4]
            top_themes = top_themes[offset: offset + 4]
            most_downloaded = most_downloaded[offset: offset + 4]
        if category:
            # themes_type = category.name
            top_themes = themes.filtered(
                lambda rec: rec.category_id.id == category.id)
            top_themes = top_themes[offset: offset + 20]
            new_apps = most_downloaded = False
        return request.render('cyllo_apps_store.theme_list_template',
                              {'themes': top_themes, 'new_apps': new_apps,
                               'categories': categories, 'pager': pager,
                               'search_apps': search_apps, 'search': search,
                               'themes_type': themes_type,
                               'app_category': category,
                               'most_downloaded': most_downloaded})

    @route(['/apps', '/apps/page/<int:page>',
            '/apps/show/<string:get_app>/page/<int:page>',
            '/apps/show/<string:get_app>',
            '/apps/category/<model("app.category"):category>',
            '/apps/category/<model("app.category"):category>/show/<string:get_app>',
            '/apps/category/<model("app.category"):category>/show/<string:get_app>/page/<int:page>'], type='http',
           auth="public", website=True)
    def apps(self, category=None, search='', get_app=None, page=0, **post):
        """All apps"""
        apps = request.env['cyllo.apps'].sudo().search(
            [('category_id.parent_id', '=', 'Apps'),
             ('is_published', '=', True)])
        top_apps = apps.filtered(lambda a: a.top_apps is True)
        new_apps = apps.sorted(key=lambda r: r.create_date, reverse=True)
        most_downloaded = apps.sorted(key=lambda r: r.download_count,
                                      reverse=True)
        categories = request.env['app.category'].sudo().search(
            [('parent_id', '=', 'Apps')])
        search_apps = False
        total = len(apps)
        url = f'/apps/show/{get_app}'
        app_type = None
        if search:
            url = '/apps'
            post['search'] = search
            domain = self.get_app_search_domain("Apps", search)
            search_apps = request.env['cyllo.apps'].sudo().search(domain)
            total = len(search_apps)
        if category:
            top_apps = apps.filtered(
                lambda rec: rec.category_id.id == category.id)
        if get_app == 'top_apps':
            total = len(top_apps)  # Adjust total for top apps
        elif get_app == 'new_apps':
            total = len(new_apps)  # Adjust total for new apps
        elif get_app == 'most_download':
            total = len(most_downloaded)
        elif get_app == 'top_categ':
            category_slug = werkzeug.urls.url_fix(
                category.name.lower().replace(' ', '-'))
            url = f'/apps/category/apps-{category_slug}-{category.id}/show/top_categ'
            total = len(top_apps)
        pager = request.website.pager(url=url, total=total, page=page, step=20,
                                      scope=3, url_args=post)
        offset = pager['offset']
        app_type_map = {'top_apps': "Top Apps", 'new_apps': "New Apps",
                        'most_download': "Most Downloaded Apps"}
        app_type = app_type_map.get(get_app,
                                    search if search else category.name if category else '')
        if search:
            search_apps = search_apps[offset: offset + 20]
        top_apps, new_apps, most_downloaded = self.get_paginated_apps(get_app, top_apps, new_apps, most_downloaded,
                                                                      offset)

        if category:
            new_apps = most_downloaded = False
        return request.render('cyllo_apps_store.app_template',
                              {'apps': top_apps, 'new_apps': new_apps,
                               'app_category': category,
                               'most_downloaded': most_downloaded,
                               'categories': categories, 'search': search,
                               'search_apps': search_apps, 'pager': pager,
                               'app_type': app_type})

    @route('/my-repo/modules/<model("cyllo.repo"):apps>', auth='user',
           website=True)
    def view_modules(self, apps):
        """View modules in the repo"""
        modules = request.env['cyllo.apps'].sudo().search(
            [('apps_id', '=', apps.id)])
        return request.render('cyllo_apps_store.modules_view_template',
                              {'repo': apps.name, 'modules': modules})

    @route(['/create-repo'], type='json', auth="user", website=True,
           )
    def create_repositories(self, csrf_token, name='', owner='', branch='', access='', ):
        """View users repo."""
        request.env['cyllo.repo'].create({
            'name': name,
            'owner': owner,
            'branch': branch,
            'access': access,
            'user_id': request.env.user.id,
        })
        repo_data = request.env['cyllo.repo'].sudo().search(
            [('user_id', '=', request.env.user.id)])
        return {"repo_data": repo_data.read()}

    @route(['/my-repo'], type='http', auth="user", website=True)
    def my_repo(self, **kw):
        """View users repo."""
        repo_data = request.env['cyllo.repo'].sudo().search(
            [('user_id', '=', request.env.user.id)])
        return request.render('cyllo_apps_store.my_repositories',
                              {'record': repo_data})

   
    @route(['/apps/<string:app_name>',
            '/apps/themes/<string:app_name>'], auth='public',
           website=True)
    def view_app_details(self, app_name):
        """View modules in the repo"""
        print("working,,,,,,")
        app = request.env['cyllo.apps'].search(
                [('technical_name', '=', app_name)], limit=1)
        depends = ast.literal_eval(app.depends)
        result_dict = {}
        for module in depends:
            dependency = request.env['cyllo.apps'].search(
                [('technical_name', '=', module)], limit=1)
            if dependency:
                result_dict[module] = dependency.id
            else:
                result_dict[module] = None
        return request.render('cyllo_apps_store.app_details_template',
                              {'app': app, 'result_dict': result_dict,
                               'main_object': app})

    @route('/my-repo/modules/sync_modules', type='json',
           auth='user')
    def sync_modules_from_website(self, data_id):
        """Sync Modules."""
        repo = request.env['cyllo.repo'].sudo().search([('id', '=', data_id)],
                                                       limit=1)
        local_path = f'{config.get("app_path")}/{repo.owner}/{repo.name}-{repo.branch}'
        if not os.path.exists(local_path):
            os.makedirs(local_path)
            os.chdir(local_path)
            subprocess.call(['git', 'init'])
        else:
            os.chdir(local_path)
        url = f'https://github.com/{repo.owner}/{repo.name}.git'
        if repo.access:
            url = f'https://{repo.access}:x-oauth-basic@github.com/{repo.owner}/{repo.name}.git'
        subprocess.call(['git', '-C', local_path, 'pull', url, repo.branch])
        try:
            subprocess.check_output(
                ['git', '-C', local_path, 'pull', url, repo.branch],
                stderr=subprocess.STDOUT)
            repo.action_update_module_list()
        except subprocess.CalledProcessError as e:
            error_message = e.output.decode("utf-8").strip()
            if error_message is None:
                return False
            elif "fatal: Authentication failed" in error_message:
                return (
                    "Warning: Incorrect access token. Authentication failed.")
            elif "fatal: Couldn't find remote ref" in error_message:
                return (
                    f"Warning: The branch ' does not exist in the remote repository.")
            elif "fatal: repository not found" in error_message:
                return (
                    f"Warning: The repository  does not exist in the remote repository.")
            else:
                return (
                    f"Warning: An error occurred during repository synchronization. Error message: {error_message}")
