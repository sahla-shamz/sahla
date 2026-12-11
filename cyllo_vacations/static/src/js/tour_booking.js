/** @odoo-module **/

import publicWidget from "@web/legacy/js/public/public_widget";
import { jsonrpc } from "@web/core/network/rpc_service";

// ─── Option Type Icons ───────────────────────────────────────────────────────
const OPTION_ICONS = {
    hotel: 'fa-bed',
    room: 'fa-door-open',
    transportation: 'fa-bus',
    meal: 'fa-cutlery',
    attraction: 'fa-camera',
    other: 'fa-star',
};

const BADGE_CLASSES = {
    primary: 'btn-primary',
    success: 'btn-success',
    warning: 'btn-warning',
    danger: 'btn-danger',
    info: 'btn-info',
    dark: 'btn-dark',
};

// ─── Main Widget ─────────────────────────────────────────────────────────────
publicWidget.registry.TourBookingWizard = publicWidget.Widget.extend({
    selector: '.js_tour_booking_wizard',

    events: {
        'click .js_wizard_next':        '_onNext',
        'click .js_wizard_prev':        '_onPrev',
        'change .js_num_passengers':    '_onPassengerChange',
        'input  .js_num_passengers':    '_onPassengerChange',
        'click  .tour-counter-btn':     '_onCounterBtn',
    },

    start: function () {
        this._super.apply(this, arguments);

        this.packageId   = parseInt(this.$el.data('package-id'));
        this.priceType   = this.$el.data('price-type');
        this.adultPrice  = parseFloat(this.$el.data('adult-price')) || 0;
        this.childPrice  = parseFloat(this.$el.data('child-price')) || 0;
        this.infantPrice = parseFloat(this.$el.data('infant-price')) || 0;
        this.basePrice   = parseFloat(this.$el.data('base-price')) || 0;
        this.currency    = this.$el.data('currency') || '';

        this.currentStep = 1;
        this.totalSteps  = 4;

        // Customization data loaded from server
        this._options  = [];   // Array of option objects with lines
        this._presets  = [];   // Array of preset objects
        this._selected = {};   // { option_id: line_id } – currently selected choices

        this._updateStepUI();
        this._updatePrice();
        this._loadCustomizationData();
    },

    // ── Step Navigation ──────────────────────────────────────────────────────
    _onNext: function () {
        if (!this._validateCurrentStep()) return;
        if (this.currentStep < this.totalSteps) {
            this.currentStep++;
            this._updateStepUI();
            if (this.currentStep === 4) this._renderReview();
        }
    },

    _onPrev: function () {
        if (this.currentStep > 1) {
            this.currentStep--;
            this._updateStepUI();
        }
    },

    _updateStepUI: function () {
        // Switch visible pane
        this.$('.tour-wizard-pane').removeClass('active');
        this.$('.tour-wizard-pane[data-pane="' + this.currentStep + '"]').addClass('active');

        // Update progress bubbles
        this.$('.tour-wizard-step').each((i, el) => {
            const step = parseInt(el.dataset.step);
            el.classList.toggle('completed', step < this.currentStep);
            el.classList.toggle('active', step === this.currentStep);
        });

        window.scrollTo({ top: 0, behavior: 'smooth' });
    },

    // ── Validation ───────────────────────────────────────────────────────────
    _validateCurrentStep: function () {
        if (this.currentStep === 1) {
            const date = this.$('#travel_start_date').val();
            if (!date) {
                this._showError('Please select a travel start date.');
                return false;
            }
            const adults = parseInt(this.$('#num_adults').val()) || 0;
            if (adults < 1) {
                this._showError('At least 1 adult is required.');
                return false;
            }
        }
        if (this.currentStep === 2) {
            // Check required options
            for (const opt of this._options) {
                if (opt.is_required && !this._selected[opt.id]) {
                    this._showError(`Please select an option for "${opt.name}".`);
                    return false;
                }
            }
            // Check dependency rules
            for (const [optId, lineId] of Object.entries(this._selected)) {
                if (!lineId) continue;
                const line = this._findLine(parseInt(lineId));
                if (!line) continue;
                for (const depId of (line.dependency_ids || [])) {
                    const depLine = this._findLine(depId);
                    if (!depLine) continue;
                    const depOpt = this._options.find(o => o.lines.some(l => l.id === depId));
                    const currentDepSelection = this._selected[depOpt && depOpt.id];
                    if (!currentDepSelection || parseInt(currentDepSelection) !== depId) {
                        const depOptName = depOpt ? depOpt.name : 'another option';
                        this._showError(
                            `"${line.name}" requires you to also select "${depLine.name}" in "${depOptName}".`
                        );
                        return false;
                    }
                }
            }
        }
        return true;
    },

    _showError: function (msg) {
        let el = this.$('.js_wizard_error');
        if (!el.length) {
            el = $('<div class="alert alert-danger rounded-3 mt-3 js_wizard_error"/>');
            this.$('.tour-wizard-pane.active').append(el);
        }
        el.html('<i class="fa fa-exclamation-triangle me-2"/>' + msg).show();
        setTimeout(() => el.fadeOut(), 4000);
    },

    // ── Customization Data ────────────────────────────────────────────────────
    async _loadCustomizationData() {
        try {
            const data = await jsonrpc('/tour/customization-data/' + this.packageId, {});
            if (data && data.success) {
                this._options = data.options || [];
                this._presets = data.presets || [];
                this._renderOptionsAccordion();
                this._renderPresetButtons();
                // Set default selections
                for (const opt of this._options) {
                    if (opt.default_line_id) {
                        this._selected[opt.id] = opt.default_line_id;
                    }
                    if (opt.is_required && !this._selected[opt.id] && opt.lines.length) {
                        this._selected[opt.id] = opt.lines[0].id;
                    }
                }
                this._syncHiddenInputs();
                this._updatePrice();
            }
        } catch (e) {
            console.error('Failed to load customization data', e);
        } finally {
            this.$('.js_options_loading').hide();
        }
    },

    // ── Option Accordion ─────────────────────────────────────────────────────
    _renderOptionsAccordion: function () {
        const $container = this.$('#tourOptionsAccordion');
        $container.find('.tour-option-group').remove();

        if (!this._options.length) {
            $container.append(
                '<div class="alert alert-info rounded-3">This package has no customization options.</div>'
            );
            return;
        }

        for (const opt of this._options) {
            const icon = OPTION_ICONS[opt.option_type] || 'fa-cog';

            // Build header manually to avoid Bootstrap data-bs-toggle side-effects
            const $header = $('<div class="tour-ogh"></div>');
            $header.append(
                $('<div class="tour-ogh-icon"><i class="fa ' + icon + '"></i></div>'),
                $('<div class="tour-ogh-title">')
                    .append('<span class="tour-ogh-name">' + this._esc(opt.name) + (opt.is_required ? ' <span class="text-danger">*</span>' : '') + '</span>')
                    .append(opt.description ? '<span class="tour-ogh-desc">' + this._esc(opt.description) + '</span>' : ''),
                $('<div class="tour-ogh-right">')
                    .append('<span class="tour-ogh-badge js_opt_badge_' + opt.id + '"></span>')
                    .append('<i class="fa fa-chevron-down tour-option-chevron"></i>')
            );

            const $cardsRow = $('<div class="row g-3 js_option_cards" data-option-id="' + opt.id + '"></div>');
            const $body = $('<div class="tour-option-group-body"></div>').append($cardsRow);

            // Custom toggle — no Bootstrap collapse dependency
            $header.on('click', function () {
                $body.slideToggle(200);
                $header.find('.tour-option-chevron').toggleClass('rotated');
            });

            const $group = $('<div class="tour-option-group mb-3" data-option-id="' + opt.id + '"></div>')
                .append($header)
                .append($body);

            // "No Change" card for optional options
            if (!opt.is_required) {
                const $noChange = this._buildChoiceCard(opt, {
                    id: '', name: 'No Change',
                    description: 'Keep the standard package inclusion.',
                    price_extra: 0, price_application: 'per_booking',
                    exclusion_ids: [], dependency_ids: [],
                }, !this._selected[opt.id]);
                $cardsRow.append($('<div class="col-sm-6 col-lg-4"></div>').append($noChange));
            }

            for (const line of opt.lines) {
                const isSelected = this._selected[opt.id] === line.id ||
                    (!this._selected[opt.id] && opt.is_required && line.id === opt.default_line_id);
                const $col = $('<div class="col-sm-6 col-lg-4"></div>');
                $col.append(this._buildChoiceCard(opt, line, isSelected));
                $cardsRow.append($col);
            }

            $container.append($group);
        }
    },

    _buildChoiceCard: function (opt, line, isChecked) {
        const priceText = line.price_extra
            ? '+' + this.currency + parseFloat(line.price_extra).toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2})
            : 'Included';
        const priceNote = line.price_extra
            ? ' <span class="tour-choice-price-note">(' + (line.price_application || 'per_booking').replace(/_/g, ' ') + ')</span>'
            : '';

        const $card = $('<div class="tour-choice-card' + (isChecked ? ' selected' : '') + '"></div>')
            .attr({
                'data-line-id': line.id,
                'data-option-id': opt.id,
                'data-price-extra': line.price_extra || 0,
                'data-price-application': line.price_application || 'per_booking',
                'data-exclusion-ids': (line.exclusion_ids || []).join(','),
                'data-dependency-ids': (line.dependency_ids || []).join(','),
            });

        $card.html(
            '<input type="radio" name="custom_option_' + opt.id + '" value="' + line.id + '"'
            + ' class="js_customization_option visually-hidden"'
            + (isChecked ? ' checked' : '') + (opt.is_required ? ' required' : '') + '>'
            + '<div class="tour-choice-ring"></div>'
            + '<div class="tour-choice-body">'
            + '<div class="tour-choice-name">' + this._esc(line.name) + '</div>'
            + (line.description ? '<div class="tour-choice-desc">' + this._esc(line.description) + '</div>' : '')
            + '<div class="tour-choice-price' + (line.price_extra ? '' : ' tour-choice-price--free') + '">' + priceText + priceNote + '</div>'
            + '</div>'
        );

        $card.on('click', () => this._selectChoice(opt, line, $card));
        return $card;
    },

    _selectChoice: function (opt, line, $clickedCard) {
        const $group = this.$('.js_option_cards[data-option-id="' + opt.id + '"]');
        $group.find('.tour-choice-card').removeClass('selected excluded');
        $group.find('.tour-choice-card').each(function () {
            $(this).find('input[type=radio]').prop('checked', false);
        });

        $clickedCard.addClass('selected');
        $clickedCard.find('input[type=radio]').prop('checked', true);
        this._selected[opt.id] = line.id || null;

        // Apply exclusion rules
        const exclusionIds = (line.exclusion_ids || []).map(Number);
        if (exclusionIds.length) {
            this.$('.tour-choice-card').each(function () {
                const lineId = parseInt($(this).data('line-id'));
                if (exclusionIds.includes(lineId)) {
                    $(this).addClass('excluded');
                    $(this).find('input[type=radio]').prop('disabled', true);
                } else {
                    $(this).find('input[type=radio]').prop('disabled', false);
                }
            });
        } else {
            // Remove any previous exclusions from all non-selected cards
            this.$('.tour-choice-card:not(.selected)').removeClass('excluded');
            this.$('.tour-choice-card input[type=radio]').prop('disabled', false);
        }

        // Re-apply exclusions from ALL currently selected choices
        this._reapplyAllExclusions();

        // Update selected badge in header
        const $badge = this.$('.js_opt_badge_' + opt.id);
        if (line.id) {
            $badge.text(line.name).addClass('visible');
        } else {
            $badge.text('').removeClass('visible');
        }

        this._syncHiddenInputs();
        this._updatePrice();
        this._updateSummarySidebar();
    },

    _reapplyAllExclusions: function () {
        // Start fresh
        this.$('.tour-choice-card:not(.selected)').removeClass('excluded');
        this.$('.tour-choice-card:not(.selected) input[type=radio]').prop('disabled', false);

        for (const [optId, lineId] of Object.entries(this._selected)) {
            if (!lineId) continue;
            const line = this._findLine(parseInt(lineId));
            if (!line) continue;
            const exclusionIds = (line.exclusion_ids || []).map(Number);
            exclusionIds.forEach(exId => {
                const $exCard = this.$('.tour-choice-card[data-line-id="' + exId + '"]');
                $exCard.addClass('excluded');
                $exCard.find('input[type=radio]').prop('disabled', true);
            });
        }
    },

    // ── Preset Buttons ───────────────────────────────────────────────────────
    _renderPresetButtons: function () {
        const $container = this.$('.js_preset_buttons');
        if (!$container.length || !this._presets.length) return;

        $container.closest('.mb-4').show();
        $container.empty();

        for (const preset of this._presets) {
            const btnClass = BADGE_CLASSES[preset.badge_color] || 'btn-primary';
            const $btn = $(`
                <button type="button" class="btn ${btnClass} btn-sm rounded-pill px-3 py-2 tour-preset-btn"
                        data-preset-id="${preset.id}">
                    <i class="fa fa-magic me-1"/>
                    ${this._esc(preset.name)}
                    ${preset.extra_price > 0
                        ? `<span class="badge bg-white text-dark ms-2">+${this.currency}${parseFloat(preset.extra_price).toFixed(0)}</span>`
                        : ''}
                </button>
            `);
            if (preset.description) {
                $btn.attr('title', preset.description);
            }
            $btn.on('click', () => this._applyPreset(preset));
            $container.append($btn);
        }

        // Clear all button
        const $clear = $(`
            <button type="button" class="btn btn-outline-secondary btn-sm rounded-pill px-3 py-2">
                <i class="fa fa-times me-1"/>Clear All
            </button>
        `);
        $clear.on('click', () => this._clearSelections());
        $container.append($clear);
    },

    _applyPreset: function (preset) {
        // Clear current selections first
        this._clearSelections(true);

        // Select each line in the preset
        for (const lineId of preset.line_ids) {
            const line = this._findLine(lineId);
            if (!line) continue;
            const opt = this._options.find(o => o.lines.some(l => l.id === lineId));
            if (!opt) continue;
            const $card = this.$('.tour-choice-card[data-line-id="' + lineId + '"]');
            if ($card.length) this._selectChoice(opt, line, $card);
        }

        // Visual feedback
        this.$('.tour-preset-btn').removeClass('tour-preset-active');
        this.$('.tour-preset-btn[data-preset-id="' + preset.id + '"]').addClass('tour-preset-active');
    },

    _clearSelections: function (silent = false) {
        this._selected = {};
        this.$('.tour-choice-card').removeClass('selected excluded');
        this.$('.tour-choice-card input[type=radio]').prop({ checked: false, disabled: false });
        this.$('.tour-wizard-step .js_opt_badge_').hide();
        this.$('[class^="js_opt_badge_"]').hide();
        this.$('.tour-preset-btn').removeClass('tour-preset-active');
        this._syncHiddenInputs();
        if (!silent) {
            this._updatePrice();
            this._updateSummarySidebar();
        }
    },

    // ── Price Calculation ─────────────────────────────────────────────────────
    _getPassengerCounts: function () {
        return {
            adults:   parseInt(this.$('#num_adults').val())   || 1,
            children: parseInt(this.$('#num_children').val()) || 0,
            infants:  parseInt(this.$('#num_infants').val())  || 0,
        };
    },

    _onPassengerChange: function () {
        this._updatePrice();
    },

    _onCounterBtn: function (ev) {
        const $btn = $(ev.currentTarget);
        const targetId = $btn.data('target');
        const $input = this.$('#' + targetId);
        let val = parseInt($input.val()) || 0;
        const min = parseInt($input.attr('min')) || 0;
        if ($btn.hasClass('js_inc')) val += 1;
        else val = Math.max(min, val - 1);
        $input.val(val).trigger('change');
    },

    _calculatePrice: function () {
        const counts = this._getPassengerCounts();
        let base = 0;
        if (this.priceType === 'per_person') {
            base += counts.adults   * this.adultPrice;
            base += counts.children * this.childPrice;
            base += counts.infants  * this.infantPrice;
        } else {
            base = this.basePrice;
        }

        let customTotal = 0;
        const customLines = [];
        for (const [optId, lineId] of Object.entries(this._selected)) {
            if (!lineId) continue;
            const line = this._findLine(parseInt(lineId));
            if (!line || !line.price_extra) continue;
            const qty = this._getQuantity(line.price_application, counts);
            const amount = line.price_extra * qty;
            customTotal += amount;
            customLines.push({ name: line.name, amount, qty, application: line.price_application });
        }

        return { base, customTotal, total: base + customTotal, lines: customLines, counts };
    },

    _getQuantity: function (application, counts) {
        if (application === 'per_person')  return counts.adults + counts.children + counts.infants;
        if (application === 'per_adult')   return counts.adults;
        if (application === 'per_child')   return counts.children;
        if (application === 'per_infant')  return counts.infants;
        return 1; // per_booking
    },

    _formatPrice: function (amount) {
        return this.currency + ' ' + parseFloat(amount).toLocaleString('en-US', {
            minimumFractionDigits: 2, maximumFractionDigits: 2,
        });
    },

    _updatePrice: function () {
        const { total, counts } = this._calculatePrice();
        const display = this._formatPrice(total);
        this.$('.js_total_price').text(display);

        const note = this.priceType === 'per_person'
            ? `${counts.adults}A${counts.children ? ', ' + counts.children + 'C' : ''}${counts.infants ? ', ' + counts.infants + 'I' : ''}`
            : '';
        this.$('.js_price_note').text(note);
        this._updateSummarySidebar();
    },

    _updateSummarySidebar: function () {
        const { base, lines, total } = this._calculatePrice();
        const $summary = this.$('.js_customization_summary_lines');
        $summary.empty();

        this.$('.js_base_price_display').text(this._formatPrice(base));

        for (const l of lines) {
            $summary.append(`
                <div class="d-flex justify-content-between small text-muted">
                    <span class="text-truncate me-2">${this._esc(l.name)}</span>
                    <span class="fw-semibold text-dark flex-shrink-0">+${this._formatPrice(l.amount)}</span>
                </div>
            `);
        }

        this.$('.js_total_price').text(this._formatPrice(total));
    },

    // ── Review Step ───────────────────────────────────────────────────────────
    _renderReview: function () {
        const { base, lines, total, counts } = this._calculatePrice();
        const date = this.$('#travel_start_date').val();
        const notes = this.$('#customer_notes').val();
        const special = this.$('#special_requirements').val();

        const customRows = lines.map(l =>
            `<tr><td class="text-muted">${this._esc(l.name)}</td><td class="text-end fw-semibold">+${this._formatPrice(l.amount)}</td></tr>`
        ).join('');

        this.$('.js_booking_review').html(`
            <table class="table table-borderless mb-0">
                <tbody>
                    <tr><td class="text-muted">Travel Date</td><td class="fw-semibold">${date}</td></tr>
                    <tr>
                        <td class="text-muted">Travellers</td>
                        <td class="fw-semibold">
                            ${counts.adults} Adult${counts.adults !== 1 ? 's' : ''}
                            ${counts.children ? `, ${counts.children} Child${counts.children !== 1 ? 'ren' : ''}` : ''}
                            ${counts.infants ? `, ${counts.infants} Infant${counts.infants !== 1 ? 's' : ''}` : ''}
                        </td>
                    </tr>
                    <tr><td class="text-muted">Base Price</td><td class="fw-semibold">${this._formatPrice(base)}</td></tr>
                    ${customRows}
                    <tr class="border-top"><td class="fw-bold">Total</td><td class="fw-bold text-primary text-end h5 mb-0">${this._formatPrice(total)}</td></tr>
                    ${notes ? `<tr><td class="text-muted">Notes</td><td class="small">${this._esc(notes)}</td></tr>` : ''}
                    ${special ? `<tr><td class="text-muted">Special Requirements</td><td class="small">${this._esc(special)}</td></tr>` : ''}
                </tbody>
            </table>
        `);
    },

    // ── Hidden Inputs ─────────────────────────────────────────────────────────
    _syncHiddenInputs: function () {
        // Remove old hidden option inputs
        this.$('input[name^="custom_option_"].js_customization_hidden').remove();
        // Re-inject from this._selected (radio inputs inside cards already carry the values;
        // this extra step ensures they are present even when JS cards are used)
        for (const [optId, lineId] of Object.entries(this._selected)) {
            if (!lineId) continue;
            this.$('#tour_booking_form').append(
                $('<input/>').attr({
                    type: 'hidden',
                    name: 'custom_option_' + optId,
                    value: lineId,
                    class: 'js_customization_hidden',
                })
            );
        }
    },

    // ── Helpers ───────────────────────────────────────────────────────────────
    _findLine: function (lineId) {
        for (const opt of this._options) {
            const found = opt.lines.find(l => l.id === lineId);
            if (found) return found;
        }
        return null;
    },

    _esc: function (str) {
        if (!str) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    },
});

export default publicWidget.registry.TourBookingWizard;
