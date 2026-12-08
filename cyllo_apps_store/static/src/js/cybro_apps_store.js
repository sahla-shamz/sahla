/** @odoo-module **/
import publicWidget from "@web/legacy/js/public/public_widget";
//import { EventBus } from "@odoo/owl";


publicWidget.registry.CreateRepository = publicWidget.Widget.extend({
    selector: '.create_user_repo',
    events: {
        'click .btn_create_repo': '_CreateNewRepo',
    },
    init() {
        this._super(...arguments);
        this.orm = this.bindService("orm");
        this.rpc = this.bindService("rpc");
//        this.bus = new EventBus()
    },

    _CreateNewRepo: function(ev) {
        var form = $('.o_mark_required');
        var requiredFields = form.find('[data-mark="*"]');
        var isValid = true;
        if (isValid) {
            form.submit();
        }
        var name = this.$el.find('#name').val()
        var owner = this.$el.find('#owner').val()
        var branch = this.$el.find('#branch').val()

        if (name && owner && branch) {
            const repo_creation = this.rpc("/create-repo", {
                'csrf_token': this.$el.find('#repo_csrf_token').val(),
                'name': name,
                'owner': owner,
                'branch': branch,
                'access': this.$el.find('#access').val(),
            }).then((result) => {
                location.reload();
            });
        }
    },
});

publicWidget.registry.yourRepository = publicWidget.Widget.extend({
    selector: '.container_my_repository',
    events: {
        'click button.sync_modules': '_syncModules',
        'change input.publish_cyllo_apps': '_publishCylloApps',
    },
    /**
     * This function will sync modules in repositories
     */
    custom_events: {
        'updateRepo': '_UpdateRepo',
    },
    init() {
        this._super(...arguments);
        this.orm = this.bindService("orm");
        this.rpc = this.bindService("rpc");
//        this.bus = new EventBus()

    },
    start: function() {
        return this._super(...arguments);
    },
    _syncModules: function(ev) {
        var self = this;
        this.$el.find('#overlay').css('display', 'flex');
        this.$el.find('.my-repo-card').css('pointer-events', 'none');
        var data_string = ev.target.lastChild.data
        const repo = this.rpc("/my-repo/modules/sync_modules", {
            data_id: ev.target.id,
            data_string: ev.target.innerText,
        }).then((result) => {
            self.$el.find('#overlay').css('display', 'none');
            self.$el.find('.my-repo-card').css('pointer-events', 'all');

            if (result != false) {
                self.$el.find("#repo_alert").show()
                self.$el.find("#repo_alert").text(result)
            } else {
                self.$el.find("#repo_alert").hide()
            }
        });
    },
    _publishCylloApps: function(ev) {
        var app_id = parseInt($(ev.currentTarget).prop('id'))
        var published = $(ev.currentTarget).prop('checked')
        this.orm.write('cyllo.apps', [app_id], {
            is_published: published
        });
    },

//    _UpdateRepo: function(event) {},
});

publicWidget.registry.appsLoadMore = publicWidget.Widget.extend({
    selector: '.cyllo_apps',
    events: {
        'click a.cy-download-app': '_get_download_count',
    },
    /**
     * This function will sync modules in repositories
     */
    init: function() {
        this._super(...arguments);
        this.orm = this.bindService("orm");
        this.rpc = this.bindService("rpc");

    },
    start: function() {
        var category = this.$target[0].id
        var currentUrl = window.location.href;
        var patternsToCheck = [
            'apps/show/top_apps', 'apps/show/most_download',
            'apps/show/new_apps', 'apps/themes/show/most_downloaded',
            '/apps/themes/show/top_themes', '/apps?search=', '/apps/page/',
            '/apps/themes/show/new_themes'
        ];
        var matchesAnyPattern = patternsToCheck.some(pattern => currentUrl.includes(pattern)) ||
            // Regex to check for the dynamic category pattern
            /\/apps\/category\/[^\/]+\/show\/top_categ/.test(currentUrl);
        if ((matchesAnyPattern) && !currentUrl.includes('apps?search=False')) {
            // Show bs-pagination-container
            $('.bs-pagination-container').show();
            $('#featured_section_carousal').hide();
            // Hide viewAllTop link
            $('.view_all_app').hide();
        } else {
            $('#featured_section_carousal').show();
        }
        if (category === 'Apps') {
            $('.app_category').addClass('active');
            $('.theme_category').removeClass('active');
        } else if (category === 'Themes') {
            $('.app_category').removeClass('active');
            $('.theme_category').addClass('active');
        } else {
            return
        }
    },
    _get_download_count: function(e) {
        var self = this;
        var app_id = parseInt(e.target.id)
        const ip = this.rpc("/web/dataset/call_kw/get_user_ip", {
            app_id: app_id,
        }).then((ipAddress) => {});
    },

    _pagination: function(e) {
        this.topCards.hide();
        var currentPage = parseInt(e.target.innerText);
        var startIndex = (currentPage - 1) * this.itemsPerPage;
        var endIndex = startIndex + this.itemsPerPage;
        // Hide all card items
        // Show the card items for the selected page
        this.topCards.slice(startIndex, endIndex).show();
        // Update active state for pagination links
        this.$paginationLinks.removeClass('active');
        $(this).addClass('active');
    },
});
