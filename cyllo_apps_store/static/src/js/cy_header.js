/** @odoo-module **/
import publicWidget from "@web/legacy/js/public/public_widget";

publicWidget.registry.NavToggler = publicWidget.Widget.extend({
    selector: '#o_main_nav , #top_menu_collapse_mobile',
    events: {
        'click #bs-mobile-search': '_ShowSearchBox',
        'change #checkbox': '_Toggler',
    },
    start: function() {
        this.rpc = this.bindService("rpc");
        return this._super(...arguments);
    },

    _ShowSearchBox: function(ev) {
        var element = this.$el.find('.search-form');
        var hasClass = element[0].classList.contains('show');
        if (hasClass) {
            this.$el.find('.search-form').removeClass('show')
        } else {
            this.$el.find('.search-form').addClass('show')
        }
    },
});
