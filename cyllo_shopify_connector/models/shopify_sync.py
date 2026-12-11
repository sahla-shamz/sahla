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
import uuid
from psycopg2 import OperationalError
from odoo import models, fields, _
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


def _normalize_shopify_id(value):
    """Normalize a Shopify ID or GID to a numeric string representation."""
    if not value:
        return ''
    value_string = str(value).strip()
    if '/' in value_string:
        return value_string.split('/')[-1]
    return value_string


def _resolve_instance(record):
    """Return the shopify.configuration for the record, falling back to the default or first available instance."""
    instance = record.shopify_instance_id
    if not instance:
        raw_instance_id = record.env['ir.config_parameter'].sudo().get_param(
            'cyllo_shopify_connector.shopify_instance_id')
        if raw_instance_id:
            try:
                instance = record.env['shopify.configuration'].browse(
                    int(raw_instance_id))
            except Exception:
                pass
    if not instance or not instance.exists():
        instance = record.env['shopify.configuration'].search([], limit=1)
    if not instance:
        raise ValidationError(
            _("No Shopify instance found. Please configure one in "
              "Shopify → Configuration → Settings first."))
    if instance.state != 'connected':
        raise ValidationError(
            _("The Shopify instance \"%s\" is not connected. "
              "Please connect it first.") % instance.name)
    return instance


class ProductTemplate(models.Model):
    """Extends product.template with Shopify sync capabilities."""
    _inherit = 'product.template'

    shopify_instance_id = fields.Many2one(
        'shopify.configuration', string='Shopify Instance', copy=False,
        index=True,
    )
    shopify_id = fields.Char(
        string='Shopify ID', copy=False, index=True,
    )
    publish_to_shopify = fields.Boolean(
        string='Publish to Shopify',
        default=False,
        help='If checked, the product will be automatically published to the Shopify Online Store channel after successful creation or update.',
    )

    PRODUCT_CREATE_MUTATION = """
    mutation productCreate($input: ProductInput!) {
      productCreate(input: $input) {
        product {
          id title descriptionHtml vendor productType status
          options { id name optionValues { id name } }
          variants(first: 100) {
            edges {
              node {
                id sku price inventoryPolicy
                inventoryItem { id }
                selectedOptions { name value }
              }
            }
          }
        }
        userErrors { field message }
      }
    }
    """
    PRODUCT_UPDATE_MUTATION = """
    mutation productUpdate($input: ProductInput!) {
      productUpdate(input: $input) {
        product {
          id title descriptionHtml vendor productType status
          options { id name optionValues { id name } }
          variants(first: 100) {
            edges {
              node {
                id sku price inventoryPolicy
                inventoryItem { id }
                selectedOptions { name value }
              }
            }
          }
        }
        userErrors { field message }
      }
    }
    """

    PRODUCT_OPTIONS_CREATE_MUTATION = """
    mutation productOptionsCreate($productId: ID!, $options: [OptionCreateInput!]!, $variantStrategy: ProductOptionCreateVariantStrategy) {
      productOptionsCreate(productId: $productId, options: $options, variantStrategy: $variantStrategy) {
        product {
          id
          options { id name optionValues { id name } }
          variants(first: 100) {
            edges {
              node {
                id sku price inventoryPolicy
                inventoryItem { id }
                selectedOptions { name value }
              }
            }
          }
        }
        userErrors { field message }
      }
    }
    """
    PRODUCT_OPTION_UPDATE_MUTATION = """
    mutation productOptionUpdate($productId: ID!, $option: OptionUpdateInput!, $optionValuesToAdd: [OptionValueCreateInput!], $variantStrategy: ProductOptionUpdateVariantStrategy) {
      productOptionUpdate(productId: $productId, option: $option, optionValuesToAdd: $optionValuesToAdd, variantStrategy: $variantStrategy) {
        product {
          id
          options { id name optionValues { id name } }
          variants(first: 100) {
            edges {
              node {
                id sku price inventoryPolicy
                inventoryItem { id }
                selectedOptions { name value }
              }
            }
          }
        }
        userErrors { field message code }
      }
    }
    """
    PRODUCT_VARIANTS_BULK_CREATE_MUTATION = """
    mutation productVariantsBulkCreate($productId: ID!, $variants: [ProductVariantsBulkInput!]!, $strategy: ProductVariantsBulkCreateStrategy) {
      productVariantsBulkCreate(productId: $productId, variants: $variants, strategy: $strategy) {
        productVariants {
          id sku price
          inventoryItem { id }
          selectedOptions { name value }
        }
        userErrors { field message }
      }
    }
    """
    PRODUCT_VARIANTS_BULK_UPDATE_MUTATION = """
    mutation productVariantsBulkUpdate($productId: ID!, $variants: [ProductVariantsBulkInput!]!) {
      productVariantsBulkUpdate(productId: $productId, variants: $variants) {
        productVariants {
          id price
          inventoryItem { id sku }
          selectedOptions { name value }
        }
        userErrors { field message }
      }
    }
    """
    PRODUCT_CREATE_MEDIA_MUTATION = """
    mutation productCreateMedia($productId: ID!, $media: [CreateMediaInput!]!) {
      productCreateMedia(productId: $productId, media: $media) {
        media { ... on MediaImage { id } }
        userErrors { field message }
      }
    }
    """
    PRODUCT_MEDIA_QUERY = """
    query getProductMedia($id: ID!) {
      product(id: $id) {
        media(first: 50) { edges { node { id } } }
      }
    }
    """
    PRODUCT_DELETE_MEDIA_MUTATION = """
    mutation productDeleteMedia($productId: ID!, $mediaIds: [ID!]!) {
      productDeleteMedia(productId: $productId, mediaIds: $mediaIds) {
        deletedMediaIds
        userErrors { field message }
      }
    }
    """
    INVENTORY_ITEM_UPDATE_MUTATION = """
    mutation inventoryItemUpdate($id: ID!, $input: InventoryItemInput!) {
      inventoryItemUpdate(id: $id, input: $input) {
        inventoryItem { id tracked }
        userErrors { field message }
      }
    }
    """
    INVENTORY_SET_MUTATION = """
    mutation inventorySetOnHandQuantities($input: InventorySetOnHandQuantitiesInput!, $idempotencyKey: String!) {
      inventorySetOnHandQuantities(input: $input) @idempotent(key: $idempotencyKey) {
        userErrors { field message code }
      }
    }
    """

    PUBLISHABLE_PUBLISH_MUTATION = """
    mutation publishablePublish($id: ID!, $input: [PublicationInput!]!) {
      publishablePublish(id: $id, input: $input) {
        userErrors { field message }
      }
    }
    """

    PUBLISHABLE_UNPUBLISH_MUTATION = """
    mutation publishableUnpublish($id: ID!, $input: [PublicationInput!]!) {
      publishableUnpublish(id: $id, input: $input) {
        userErrors { field message }
      }
    }
    """

    def _build_product_options(self):
        """Return Shopify productOptions input from variant-defining attribute lines (create_variant='always')."""

        options = []
        for line in self.attribute_line_ids:
            if line.attribute_id.create_variant != 'always':
                continue
            if not line.value_ids:
                continue
            options.append({
                "name": line.attribute_id.name,
                "values": [{"name": attribute_value.name} for attribute_value in
                           line.value_ids],
            })
        return options

    def _variant_option_values(self, variant):
        """Return a list of option name/value dicts describing the variant's position in the variant matrix."""
        result = []
        for product_template_attribute_value in variant.product_template_attribute_value_ids:
            if product_template_attribute_value.attribute_id.create_variant != 'always':
                continue
            result.append({
                "name": product_template_attribute_value.product_attribute_value_id.name,
                "optionName": product_template_attribute_value.attribute_id.name,
            })
        return result

    def _build_product_input(self, is_update=False, extra=None):
        """Assemble the ProductInput dict from this product.template record."""

        description = self.description_sale or self.description or ""

        tags = []
        if self.product_tag_ids:
            tags.extend(self.product_tag_ids.mapped("name"))

        category = self.categ_id
        seen_category_ids = set()
        while category and category.id not in seen_category_ids:
            seen_category_ids.add(category.id)
            tags.append(category.name)
            category = category.parent_id

        tags = list(dict.fromkeys(tag for tag in tags if tag))

        type_mapping = {'consu': 'Consumable', 'service': 'Services', 'product': 'Storable Product'}
        product_type_label = type_mapping.get(getattr(self, 'detailed_type', False) or self.type, 'Storable Product')

        product_input = {
            "title": self.name,
            "descriptionHtml": description,
            "vendor": self.company_id.name or "",
            "productType": product_type_label,
            "tags": tags,
            "status": "ACTIVE",
        }

        if not is_update:
            options = self._build_product_options()
            if options:
                product_input["productOptions"] = options

        if extra:
            product_input.update(extra)
        return product_input

    def _push_variants(self, instance, shopify_gid, current_options,
                       current_variants,
                       variant_media_map=None):
        """Ensure every Cyllo variant has a matching Shopify variant, creating missing options/values as needed."""
        variant_media_map = variant_media_map or {}
        desired_options = self._build_product_options()
        cyllo_variants = self.product_variant_ids

        existing_by_name = {option["name"]: option for option in
                            current_options}

        def _apply_option_result(result):
            """Update current_options and current_variants from a GraphQL mutation result node."""
            nonlocal current_options, current_variants, existing_by_name
            product_node = result.get("product") or {}
            if product_node.get("options"):
                current_options = product_node["options"]
            if product_node.get("variants"):
                current_variants = product_node["variants"].get("edges", [])
            existing_by_name = {option["name"]: option for option in
                                current_options}

        missing_options = [option for option in desired_options if
                           option["name"] not in existing_by_name]
        if missing_options:
            data = instance._execute_graphql(
                self.PRODUCT_OPTIONS_CREATE_MUTATION, variables={
                    "productId": shopify_gid,
                    "options": missing_options,
                    "variantStrategy": "CREATE",
                })
            result = data.get("productOptionsCreate") or {}
            user_errors = result.get("userErrors", [])
            if user_errors:
                raise ValidationError(_("Shopify option creation failed: %s")
                                      % "; ".join(
                    error["message"] for error in user_errors))
            _apply_option_result(result)

        for option in desired_options:
            existing = existing_by_name.get(option["name"])
            if not existing:
                continue
            have_values = {val["name"] for val in
                           (existing.get("optionValues") or [])}
            missing_values = [val for val in option["values"] if
                              val["name"] not in have_values]
            if not missing_values:
                continue
            data = instance._execute_graphql(
                self.PRODUCT_OPTION_UPDATE_MUTATION, variables={
                    "productId": shopify_gid,
                    "option": {"id": existing["id"]},
                    "optionValuesToAdd": missing_values,
                    "variantStrategy": "CREATE",
                })
            result = data.get("productOptionUpdate") or {}
            user_errors = result.get("userErrors", [])
            if user_errors:
                raise ValidationError(
                    _("Shopify option value update failed: %s")
                    % "; ".join(error["message"] for error in user_errors))
            _apply_option_result(result)

        def _shopify_combo(node):
            """Return a frozenset of (option_name, value) pairs for a Shopify variant node."""
            return frozenset((selected_option["name"], selected_option["value"])
                             for selected_option in
                             (node.get("selectedOptions") or []))

        def _cyllo_combo(option_values):
            """Return a frozenset of (optionName, name) pairs from a list of option value dicts."""
            return frozenset(
                (option_value["optionName"], option_value["name"]) for
                option_value in option_values)

        existing_by_combo = {_shopify_combo(edge["node"]): edge["node"] for edge
                             in current_variants}

        def _entry_for(variant):
            """Build the Shopify variant input dict and its combo key for a given product.product."""
            option_values = self._variant_option_values(variant)
            price = str(variant.lst_price or self.list_price or 0.0)
            sku = variant.default_code or ""
            entry = {"price": price, "optionValues": option_values}
            if sku:
                entry["inventoryItem"] = {"sku": sku}
            media_gid = variant_media_map.get(variant.id)
            if media_gid:
                entry["mediaId"] = media_gid
            combo = _cyllo_combo(option_values) if option_values else None
            return entry, combo

        standalone_state = len(current_variants) == 1 and len(
            cyllo_variants) > 1

        to_update = []
        inventory_map = {}
        to_create = []

        if standalone_state:
            for variant in cyllo_variants:
                entry, combo = _entry_for(variant)
                to_create.append((variant, entry, combo))
            strategy = "REMOVE_STANDALONE_VARIANT"
        else:
            for variant in cyllo_variants:
                option_values = self._variant_option_values(variant)
                price = str(variant.lst_price or self.list_price or 0.0)
                sku = variant.default_code or ""
                media_gid = variant_media_map.get(variant.id)

                if option_values:
                    combo = _cyllo_combo(option_values)
                    existing_node = existing_by_combo.get(combo)
                else:
                    combo = None
                    existing_node = current_variants[0][
                        "node"] if current_variants else None

                if existing_node:
                    entry = {"id": existing_node["id"], "price": price}
                    if sku:
                        entry["inventoryItem"] = {"sku": sku}
                    if media_gid:
                        entry["mediaId"] = media_gid
                    to_update.append(entry)
                    inventory_item_gid = (
                                existing_node.get("inventoryItem") or {}).get(
                        "id")
                    if inventory_item_gid:
                        inventory_map[inventory_item_gid] = variant
                else:
                    entry = {"price": price, "optionValues": option_values}
                    if sku:
                        entry["inventoryItem"] = {"sku": sku}
                    if media_gid:
                        entry["mediaId"] = media_gid
                    to_create.append((variant, entry, combo))
            strategy = None

        if to_update:
            data = instance._execute_graphql(
                self.PRODUCT_VARIANTS_BULK_UPDATE_MUTATION,
                variables={"productId": shopify_gid, "variants": to_update})
            result = data.get("productVariantsBulkUpdate") or {}
            user_errors = result.get("userErrors", [])
            if user_errors:
                raise ValidationError(_("Shopify variant update failed: %s")
                                      % "; ".join(
                    error["message"] for error in user_errors))

        if to_create:
            variables = {
                "productId": shopify_gid,
                "variants": [entry for (_variant, entry, _combo) in to_create],
            }
            if strategy:
                variables["strategy"] = strategy
            data = instance._execute_graphql(
                self.PRODUCT_VARIANTS_BULK_CREATE_MUTATION, variables=variables)
            result = data.get("productVariantsBulkCreate") or {}
            user_errors = result.get("userErrors", [])
            if user_errors:
                raise ValidationError(_("Shopify variant creation failed: %s")
                                      % "; ".join(
                    error["message"] for error in user_errors))
            created_nodes = result.get("productVariants") or []
            created_by_combo = {_shopify_combo(node): node for node in
                                created_nodes}
            for variant, _entry, combo in to_create:
                node = (created_by_combo.get(combo) if combo
                        else (created_nodes[0] if created_nodes else None))
                inventory_item_gid = (node or {}).get("inventoryItem", {}).get(
                    "id")
                if inventory_item_gid:
                    inventory_map[inventory_item_gid] = variant

        return inventory_map

    STAGED_UPLOADS_MUTATION = """
    mutation stagedUploadsCreate($input: [StagedUploadInput!]!) {
      stagedUploadsCreate(input: $input) {
        stagedTargets {
          url
          resourceUrl
          parameters { name value }
        }
        userErrors { field message }
      }
    }
    """

    def _staged_upload_image(self, instance, image_bytes, filename,
                             mime_type="image/jpeg"):
        """Upload image bytes to Shopify via Staged Uploads API. Returns the resourceUrl or None on failure."""
        import requests

        try:
            data = instance._execute_graphql(self.STAGED_UPLOADS_MUTATION,
                                             variables={
                                                 "input": [{
                                                     "filename": filename,
                                                     "mimeType": mime_type,
                                                     "resource": "IMAGE",
                                                     "fileSize": str(
                                                         len(image_bytes)),
                                                     "httpMethod": "POST",
                                                 }]
                                             })
        except Exception as error:
            _logger.warning("stagedUploadsCreate failed: %s", error)
            return None

        targets = (data.get("stagedUploadsCreate") or {}).get("stagedTargets",
                                                              [])
        user_errors = (data.get("stagedUploadsCreate") or {}).get("userErrors",
                                                                  [])
        if user_errors or not targets:
            _logger.warning("stagedUploadsCreate errors: %s", user_errors)
            return None

        target = targets[0]
        upload_url = target["url"]
        resource_url = target["resourceUrl"]
        params = {param["name"]: param["value"] for param in
                  target.get("parameters", [])}

        try:
            files = {"file": (filename, image_bytes, mime_type)}
            response = requests.post(upload_url, data=params, files=files,
                                     timeout=60)
            if response.status_code not in (200, 201, 204):
                _logger.warning("Staged upload HTTP %s: %s",
                                response.status_code, response.text[:300])
                return None
        except Exception as error:
            _logger.warning("Staged upload POST failed: %s", error)
            return None

        return resource_url

    def _delete_existing_media(self, instance, shopify_product_gid):
        """Delete all existing media from a Shopify product before re-uploading."""
        try:
            data = instance._execute_graphql(self.PRODUCT_MEDIA_QUERY,
                                             variables={
                                                 "id": shopify_product_gid})
            edges = (data.get("product") or {}).get("media", {}).get(
                "edges") or []
            media_ids = [edge["node"]["id"] for edge in edges if
                         (edge.get("node") or {}).get("id")]
            if not media_ids:
                return
            instance._execute_graphql(self.PRODUCT_DELETE_MEDIA_MUTATION,
                                      variables={
                                          "productId": shopify_product_gid,
                                          "mediaIds": media_ids})
            _logger.info("Deleted %d media item(s) from Shopify product %s.",
                         len(media_ids), shopify_product_gid)
        except Exception as error:
            _logger.warning("Could not delete existing media: %s", error)

    def _push_images(self, instance, shopify_product_gid, is_update=False):
        """Upload product and variant images via Staged Uploads API, deleting existing media first on updates."""
        import base64

        if is_update:
            self._delete_existing_media(instance, shopify_product_gid)

        images_to_upload = []
        variant_uploads = []

        for image_record in self.env['product.image'].search(
                [('product_tmpl_id', '=', self.id)]):
            if image_record.image_1920:
                decoded_image_data = base64.b64decode(image_record.image_1920)
                images_to_upload.append(
                    (decoded_image_data,
                     f"product_{self.id}_gallery_{image_record.id}.jpg",
                     image_record.name or self.name))

        if not images_to_upload and self.image_1920:
            decoded_image_data = base64.b64decode(self.image_1920)
            images_to_upload.append(
                (decoded_image_data, f"product_{self.id}_main.jpg", self.name))

        for variant in self.product_variant_ids:
            if not variant.image_variant_1920:
                continue
            decoded_image_data = base64.b64decode(variant.image_variant_1920)
            variant_uploads.append(
                (variant, decoded_image_data,
                 f"product_{self.id}_variant_{variant.id}.jpg",
                 variant.display_name))

        if not images_to_upload and not variant_uploads:
            _logger.info("No images to upload for product '%s'.", self.name)
            return {}

        media_list = []
        failed = []
        for img_bytes, filename, alt in images_to_upload:
            resource_url = self._staged_upload_image(instance, img_bytes,
                                                     filename)
            if resource_url:
                media_list.append({"originalSource": resource_url,
                                   "alt": alt, "mediaContentType": "IMAGE"})
            else:
                failed.append(filename)

        variant_media_indexes = {}
        for variant, img_bytes, filename, alt in variant_uploads:
            resource_url = self._staged_upload_image(instance, img_bytes,
                                                     filename)
            if resource_url:
                variant_media_indexes[len(media_list)] = variant.id
                media_list.append({"originalSource": resource_url,
                                   "alt": alt, "mediaContentType": "IMAGE"})
            else:
                failed.append(filename)

        variant_media_map = {}

        if media_list:
            try:
                data = instance._execute_graphql(
                    self.PRODUCT_CREATE_MEDIA_MUTATION,
                    variables={"productId": shopify_product_gid,
                               "media": media_list})
                user_errors = (data.get("productCreateMedia") or {}).get(
                    "userErrors", [])
                if user_errors:
                    message = "; ".join(
                        error["message"] for error in user_errors)
                    raise ValidationError(
                        _("Shopify image upload failed: %s") % message)
                created_media = (data.get("productCreateMedia") or {}).get(
                    "media") or []
                for index, node in enumerate(created_media):
                    cyllo_variant_id = variant_media_indexes.get(index)
                    media_gid = node.get("id")
                    if cyllo_variant_id and media_gid:
                        variant_media_map[cyllo_variant_id] = media_gid
                _logger.info("Uploaded %d image(s) for product '%s'.",
                             len(media_list), self.name)
            except ValidationError:
                raise
            except Exception as error:
                raise ValidationError(
                    _("Shopify image upload failed: %s") % error)
        elif images_to_upload or variant_uploads:
            raise ValidationError(
                _("Image sync failed: could not stage any images for upload "
                  "to Shopify (%s).") % ", ".join(failed))

        if failed:
            raise ValidationError(
                _("Some images could not be staged for upload: %s") % ", ".join(
                    failed))

        return variant_media_map

    INVENTORY_ACTIVATE_MUTATION = """
    mutation inventoryActivate($inventoryItemId: ID!, $locationId: ID!, $available: Int) {
      inventoryActivate(inventoryItemId: $inventoryItemId, locationId: $locationId, available: $available) {
        inventoryLevel { id }
        userErrors { field message }
      }
    }
    """

    def _get_shopify_location_id(self, instance):
        """Return mapped shopify.location records for the given Shopify instance."""
        return self.env['shopify.location'].sudo().search([
            ('shopify_instance_id', '=', instance.id),
            ('cyllo_location_id', '!=', False),
        ])


    def _push_inventory(self, instance, inventory_map):
        """Enable inventory tracking and push location-specific quantities to Shopify for every variant in inventory_map."""
        if not inventory_map:
            return

        shopify_locations = self._get_shopify_location_id(instance)
        if not shopify_locations:
            raise ValidationError(
                _("Could not sync quantity on hand: no mapped Shopify locations "
                  "found for instance '%s'. Please map Cyllo stock locations in "
                  "the Shopify Instance form → Locations tab.") % instance.name)

        errors = []
        for inventory_item_gid, cyllo_product_variant in inventory_map.items():
            try:
                data = instance._execute_graphql(
                    self.INVENTORY_ITEM_UPDATE_MUTATION,
                    variables={"id": inventory_item_gid,
                               "input": {"tracked": True}})
                user_errors = (data.get("inventoryItemUpdate") or {}).get(
                    "userErrors", [])
                if user_errors:
                    errors.append("; ".join(
                        user_error["message"] for user_error in user_errors))
                    continue
            except Exception as exception:
                errors.append(str(exception))
                continue

            for shopify_location in shopify_locations:
                location_gid = shopify_location.shopify_location_gid or f"gid://shopify/Location/{shopify_location.shopify_location_id}"
                cyllo_location = shopify_location.cyllo_location_id

                quantity = int(cyllo_product_variant.with_context(location=cyllo_location.id).qty_available or 0)

                self._set_shopify_inventory_quantity(instance, inventory_item_gid, location_gid, quantity, cyllo_product_variant, shopify_location.name, errors)

        if errors:
            raise ValidationError(
                _("Quantity on hand sync failed for one or more variants: %s")
                % "; ".join(errors))

    def _set_shopify_inventory_quantity(self, instance, inventory_item_gid, location_gid, quantity, cyllo_product_variant, location_name, errors):
        """Set Shopify inventory directly to the authoritative Cyllo quantity."""
        def _set_quantity():
            return instance._execute_graphql(
                self.INVENTORY_SET_MUTATION,
                variables={
                    "input": {
                        "reason": "correction",
                        "setQuantities": [{
                            "inventoryItemId": inventory_item_gid,
                            "locationId": location_gid,
                            "quantity": quantity,
                            "changeFromQuantity": None,
                        }]
                    },
                    "idempotencyKey": str(uuid.uuid4()),
                })

        try:
            data = _set_quantity()
            user_errors = (data.get("inventorySetOnHandQuantities") or {}).get("userErrors", [])

            if user_errors:
                error_codes = {
                    user_error.get("extensions", {}).get("code") or user_error.get("code")
                    for user_error in user_errors
                }
                error_messages = [user_error.get("message", "") for user_error in user_errors]

                if "NOT_STOCKED_AT_LOCATION" in error_codes or any(
                    "not stocked" in message.lower() for message in error_messages
                ):
                    try:
                        activation_data = instance._execute_graphql(
                            self.INVENTORY_ACTIVATE_MUTATION,
                            variables={
                                "inventoryItemId": inventory_item_gid,
                                "locationId": location_gid,
                                "available": quantity,
                            })
                        activation_errors = (activation_data.get("inventoryActivate") or {}).get("userErrors", [])
                        if activation_errors:
                            errors.append("; ".join(error.get("message", "") for error in activation_errors))
                            return
                    except Exception as activation_error:
                        errors.append(str(activation_error))
                        return

                    data = _set_quantity()
                    user_errors = (data.get("inventorySetOnHandQuantities") or {}).get("userErrors", [])

            if user_errors:
                errors.append("; ".join(user_error.get("message", "") for user_error in user_errors))
            else:
                _logger.info(
                    "Inventory set for '%s' (%s) at location '%s': quantity=%d.",
                    self.name, cyllo_product_variant.display_name, location_name, quantity)
        except Exception as exception:
            errors.append(str(exception))

    PRODUCT_EXISTS_QUERY = """
    query productExists($id: ID!) {
      product(id: $id) { id }
    }
    """

    def _shopify_product_exists(self, instance, shopify_id):
        """Return True if the product still exists in Shopify, False otherwise."""
        graphql_id = f"gid://shopify/Product/{shopify_id}"
        try:
            data = instance._execute_graphql(self.PRODUCT_EXISTS_QUERY,
                                             variables={"id": graphql_id})
            return bool((data.get("product") or {}).get("id"))
        except Exception as error:
            _logger.warning(
                "Could not verify Shopify product %s existence: %s. Assuming it exists.",
                shopify_id, error)
            return True

    def _sync_publish_status(self, instance, shopify_product_gid):
        """Publish or unpublish the product on Shopify Online Store based on the publish_to_shopify field."""
        publication_id = instance._get_online_store_publication_id()
        if not publication_id:
            _logger.warning(
                "Could not resolve Shopify Online Store publication ID.")
            return

        if self.publish_to_shopify:
            data = instance._execute_graphql(self.PUBLISHABLE_PUBLISH_MUTATION,
                                             variables={
                                                 "id": shopify_product_gid,
                                                 "input": [{
                                                               "publicationId": publication_id}]
                                             })
            result = data.get("publishablePublish") or {}
        else:
            data = instance._execute_graphql(
                self.PUBLISHABLE_UNPUBLISH_MUTATION, variables={
                    "id": shopify_product_gid,
                    "input": [{"publicationId": publication_id}]
                })
            result = data.get("publishableUnpublish") or {}

        user_errors = result.get("userErrors", [])
        if user_errors:
            message = "; ".join(error["message"] for error in user_errors)
            raise ValidationError(
                _("Shopify publish/unpublish error: %s") % message)

    def action_shopify_sync(self):
        """Sync this product template to Shopify, creating or updating as appropriate."""
        self.ensure_one()
        instance = _resolve_instance(self)

        try:
            is_update = False
            if self.shopify_id:
                if self._shopify_product_exists(instance, self.shopify_id):
                    is_update = True
                    product_input = self._build_product_input(is_update=True)
                    graphql_id = f"gid://shopify/Product/{self.shopify_id}"
                    product_input["id"] = graphql_id
                    data = instance._execute_graphql(
                        self.PRODUCT_UPDATE_MUTATION,
                        variables={"input": product_input})
                    result = data.get("productUpdate", {})
                    _logger.info("Product '%s' (ID %s) exists – updating.",
                                 self.name, self.shopify_id)
                else:
                    _logger.warning(
                        "Product '%s' (ID %s) missing on Shopify – creating new.",
                        self.name, self.shopify_id)
                    self.write({"shopify_id": False})
                    product_input = self._build_product_input(is_update=False)
                    data = instance._execute_graphql(
                        self.PRODUCT_CREATE_MUTATION,
                        variables={"input": product_input})
                    result = data.get("productCreate", {})
            else:
                product_input = self._build_product_input(is_update=False)
                data = instance._execute_graphql(self.PRODUCT_CREATE_MUTATION,
                                                 variables={
                                                     "input": product_input})
                result = data.get("productCreate", {})

            user_errors = result.get("userErrors", [])
            if user_errors:
                message = "; ".join(error["message"] for error in user_errors)
                raise ValidationError(_("Shopify error: %s") % message)

            shopify_product_node = result.get("product") or {}
            shopify_gid = shopify_product_node.get("id", "")
            shopify_id = shopify_gid.split("/")[-1]

            if shopify_id:
                self.write({"shopify_id": shopify_id,
                            "shopify_instance_id": instance.id})

                sub_errors = []
                inventory_map = {}
                variant_media_map = {}
                try:
                    variant_media_map = self._push_images(
                        instance, shopify_gid, is_update=is_update) or {}
                except Exception as error:
                    sub_errors.append(_("Images: %s") % error)

                try:
                    current_options = shopify_product_node.get("options",
                                                               []) or []
                    current_variants = (shopify_product_node.get("variants", {})
                                        .get("edges", [])) or []
                    inventory_map = self._push_variants(
                        instance, shopify_gid, current_options,
                        current_variants,
                        variant_media_map=variant_media_map)
                except Exception as error:
                    sub_errors.append(_("Variants/Price/SKU: %s") % error)

                try:
                    self._push_inventory(instance, inventory_map)
                except Exception as error:
                    sub_errors.append(_("Quantity on hand: %s") % error)

                try:
                    self._sync_publish_status(instance, shopify_gid)
                except Exception as error:
                    sub_errors.append(_("Publish status: %s") % error)

                if sub_errors:
                    combined = " | ".join(sub_errors)
                    self.env['log.message']._log(
                        self.env, 'Export Product', 'error',
                        instance=instance,
                        model_name='product.template',
                        record_id=self.id,
                        shopify_id=shopify_id,
                        message=_('Product "%s" partially synced. Failures: %s')
                                % (self.name, combined)
                    )
                    validation_error = ValidationError(
                        _('Product "%s" was created/updated on Shopify, but '
                          'the following did not sync: %s')
                        % (self.name, combined))
                    validation_error._already_logged = True
                    raise validation_error

                _logger.info("Product '%s' synced to Shopify ID %s", self.name,
                             shopify_id)
                self.env['log.message'].sudo()._log(
                    self.env, 'Export Product', 'success',
                    instance=instance,
                    model_name='product.template',
                    record_id=self.id,
                    shopify_id=shopify_id,
                    message=_(
                        'Successfully synced product "%s" to Shopify.') % self.name
                )
        except Exception as error:
            if not getattr(error, '_already_logged', False):
                self.env['log.message']._log(
                    self.env, 'Export Product', 'error',
                    instance=instance,
                    model_name='product.template',
                    record_id=self.id,
                    message=str(error)
                )
            raise

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Sync Successful'),
                'message': _(
                    'Product "%s" has been successfully synchronized to Shopify.') % self.name,
                'type': 'success',
                'sticky': False,
            },
        }


class ProductProduct(models.Model):
    """Extends product.product with Shopify variant sync fields."""
    _inherit = 'product.product'

    shopify_variant_id = fields.Char(
        string='Shopify Variant ID', copy=False, index=True,
        help='Numeric Shopify variant ID used to match this variant on '
             'incoming REST webhook payloads (product/create, product/update).',
    )


class ResPartner(models.Model):
    """Extends res.partner with Shopify customer sync capabilities."""
    _inherit = 'res.partner'

    shopify_instance_id = fields.Many2one(
        'shopify.configuration', string='Shopify Instance', copy=False,
        index=True,
    )
    shopify_id = fields.Char(
        string='Shopify ID', copy=False, index=True,
    )
    shopify_address_id = fields.Char(
        string='Shopify Address ID', copy=False, index=True,
    )

    CUSTOMER_CREATE_MUTATION = """
    mutation customerCreate($input: CustomerInput!) {
      customerCreate(input: $input) {
        customer { id email }
        userErrors { field message }
      }
    }
    """
    CUSTOMER_UPDATE_MUTATION = """
    mutation customerUpdate($input: CustomerInput!) {
      customerUpdate(input: $input) {
        customer { id email }
        userErrors { field message }
      }
    }
    """
    CUSTOMER_ADDRESS_CREATE_MUTATION = """
    mutation customerAddressCreate($customerId: ID!, $address: MailingAddressInput!, $setAsDefault: Boolean) {
      customerAddressCreate(customerId: $customerId, address: $address, setAsDefault: $setAsDefault) {
        address { id }
        userErrors { field message }
      }
    }
    """
    CUSTOMER_ADDRESS_UPDATE_MUTATION = """
    mutation customerAddressUpdate($customerId: ID!, $addressId: ID!, $address: MailingAddressInput!, $setAsDefault: Boolean) {
      customerAddressUpdate(customerId: $customerId, addressId: $addressId, address: $address, setAsDefault: $setAsDefault) {
        address { id }
        userErrors { field message }
      }
    }
    """
    CUSTOMER_ADDRESS_EXISTS_QUERY = """
    query customerAddressExists($customerId: ID!) {
      customer(id: $customerId) {
        addressesV2(first: 50) { edges { node { id } } }
      }
    }
    """

    def _build_address_input(self):
        """Build a Shopify MailingAddressInput dict from this partner's address fields. Returns None if no address."""
        self.ensure_one()
        if not (self.street or self.street2 or self.city or self.zip):
            return None

        name = self.name or ""
        parts = name.split()
        first = parts[0] if parts else ""
        last = " ".join(parts[1:]) if len(parts) > 1 else ""

        address = {
            "address1": self.street or "",
            "address2": self.street2 or "",
            "city": self.city or "",
            "zip": self.zip or "",
            "firstName": first,
            "lastName": last,
            "phone": self.phone or self.mobile or "",
        }
        if self.commercial_company_name or self.parent_id:
            address["company"] = self.commercial_company_name or (
                        self.parent_id.name or "")
        if self.country_id and self.country_id.code:
            address["countryCode"] = self.country_id.code
        if self.state_id and self.state_id.code:
            address["provinceCode"] = self.state_id.code
        return address

    def _collect_address_records(self):
        """Return self plus relevant child address contacts (delivery/invoice/other) that represent distinct Shopify addresses."""
        self.ensure_one()
        records = self.browse()
        if self._build_address_input():
            records |= self
        address_children = self.child_ids.filtered(
            lambda child: child.type in ('invoice', 'delivery',
                                         'other') and child.active)
        records |= address_children
        return records

    def _sync_shopify_addresses(self, instance, addresses,
                                default_address_id=None):
        """Synchronize child res.partner delivery contacts using a Shopify address list (GQL or REST format)."""
        self.ensure_one()

        def normalize_gid(raw_id):
            """Normalise a raw Shopify address ID to GID format."""
            if not raw_id:
                return False
            raw_str = str(raw_id).strip()
            if raw_str.startswith("gid://shopify/MailingAddress/"):
                return raw_str
            num_id = raw_str.split("/")[-1]
            if num_id.isdigit():
                return f"gid://shopify/MailingAddress/{num_id}"
            return raw_str

        default_address_gid = normalize_gid(default_address_id)

        normalized_addresses = []
        for raw_address in addresses:
            address_data = raw_address.get('node') if isinstance(raw_address,
                                                                 dict) and 'node' in raw_address else raw_address
            if not address_data or not isinstance(address_data, dict):
                continue

            address_id = normalize_gid(address_data.get('id'))
            if not address_id:
                continue

            if default_address_gid and address_id == default_address_gid:
                continue

            if not (address_data.get("address1") or address_data.get("city")):
                continue

            country_code = address_data.get("countryCode") or address_data.get(
                "country_code") or ""
            province_code = address_data.get(
                "provinceCode") or address_data.get("province_code") or ""

            country = False
            if country_code:
                country = self.env['res.country'].sudo().search(
                    [('code', '=', country_code)], limit=1)
            state = False
            if country and province_code:
                state = self.env['res.country.state'].sudo().search(
                    [('country_id', '=', country.id),
                     ('code', '=', province_code)], limit=1)

            first_name = address_data.get("firstName") or address_data.get(
                "first_name") or ""
            last_name = address_data.get("lastName") or address_data.get(
                "last_name") or ""
            addr_name = " ".join(
                filter(None, [first_name, last_name])).strip() or self.name

            child_values = {
                "name": addr_name,
                "parent_id": self.id,
                "type": "delivery",
                "street": address_data.get("address1", ""),
                "street2": address_data.get("address2", ""),
                "city": address_data.get("city", ""),
                "zip": address_data.get("zip", ""),
                "phone": address_data.get("phone", ""),
                "country_id": country.id if country else False,
                "state_id": state.id if state else False,
                "shopify_id": self.shopify_id,
                "shopify_instance_id": instance.id,
                "shopify_address_id": address_id,
            }
            if address_data.get("company"):
                child_values["company_name"] = address_data["company"]

            normalized_addresses.append((address_id, child_values))

        all_delivery_children = self.child_ids.filtered(
            lambda child: child.type == 'delivery')

        seen_street_city = {}
        to_unlink_dupes = self.env['res.partner']
        for child in all_delivery_children:
            key = (
                (child.street or "").strip().lower(),
                (child.city or "").strip().lower(),
            )
            if key in seen_street_city:
                existing = seen_street_city[key]
                if child.shopify_address_id:
                    to_unlink_dupes |= existing
                    seen_street_city[key] = child
                else:
                    to_unlink_dupes |= child
            else:
                seen_street_city[key] = child
        if to_unlink_dupes:
            to_unlink_dupes.sudo().unlink()

        all_delivery_children = self.child_ids.filtered(
            lambda child: child.type == 'delivery')

        by_address_id = {}
        by_street_city = {}
        for child in all_delivery_children:
            if child.shopify_address_id:
                by_address_id[child.shopify_address_id] = child
            key = (
                (child.street or "").strip().lower(),
                (child.city or "").strip().lower(),
            )
            by_street_city[key] = child

        processed_address_ids = set()
        for address_id, child_values in normalized_addresses:
            child = by_address_id.get(address_id)

            if not child:
                fallback_key = (
                    (child_values.get("street") or "").strip().lower(),
                    (child_values.get("city") or "").strip().lower(),
                )
                child = by_street_city.get(fallback_key)

            if child:
                child.sudo().write(child_values)
                by_address_id[address_id] = child
            else:
                new_child = self.env['res.partner'].sudo().create(child_values)
                by_address_id[address_id] = new_child

            processed_address_ids.add(address_id)

        for child in all_delivery_children:
            if child.shopify_address_id and child.shopify_address_id not in processed_address_ids:
                child.sudo().unlink()

    def _push_addresses(self, instance, shopify_customer_gid):
        """Create or update a Shopify MailingAddress for each Cyllo address tied to this customer."""
        self.ensure_one()
        address_records = self._collect_address_records()
        if not address_records:
            return

        existing_gids = set()
        try:
            data = instance._execute_graphql(self.CUSTOMER_ADDRESS_EXISTS_QUERY,
                                             variables={
                                                 "customerId": shopify_customer_gid})
            edges = (data.get("customer") or {}).get("addressesV2", {}).get(
                "edges") or []
            existing_gids = {edge["node"]["id"] for edge in edges if
                             (edge.get("node") or {}).get("id")}
        except Exception as error:
            _logger.warning("Could not list existing Shopify addresses: %s",
                            error)

        address_errors = []
        for record_index, address_record in enumerate(address_records):
            address_input = address_record._build_address_input()
            if not address_input:
                continue
            is_default = (record_index == 0)

            try:
                address_graphql_id = address_record.shopify_address_id
                if address_graphql_id and address_graphql_id in existing_gids:
                    data = instance._execute_graphql(
                        self.CUSTOMER_ADDRESS_UPDATE_MUTATION, variables={
                            "customerId": shopify_customer_gid,
                            "addressId": address_graphql_id,
                            "address": address_input,
                            "setAsDefault": is_default,
                        })
                    result = data.get("customerAddressUpdate") or {}
                else:
                    data = instance._execute_graphql(
                        self.CUSTOMER_ADDRESS_CREATE_MUTATION, variables={
                            "customerId": shopify_customer_gid,
                            "address": address_input,
                            "setAsDefault": is_default,
                        })
                    result = data.get("customerAddressCreate") or {}

                user_errors = result.get("userErrors", [])
                if user_errors:
                    address_errors.append(
                        "; ".join(error["message"] for error in user_errors))
                    continue

                new_graphql_id = (result.get("address") or {}).get("id")
                if new_graphql_id:
                    address_record.write({"shopify_address_id": new_graphql_id})
            except Exception as error:
                address_errors.append(str(error))

        if address_errors:
            raise ValidationError(
                _("Address sync failed for one or more addresses: %s")
                % "; ".join(address_errors))

    def action_shopify_sync(self):
        """Sync this customer to Shopify, creating or updating as appropriate."""
        self.ensure_one()
        instance = _resolve_instance(self)

        first_name = self.name.split()[0] if self.name else ""
        last_name = " ".join(self.name.split()[1:]) if self.name else ""

        customer_input = {
            "firstName": first_name,
            "lastName": last_name,
            "phone": self.phone or self.mobile or "",
        }
        if self.email:
            customer_input["email"] = self.email.strip()

        if self.category_id:
            customer_input["tags"] = self.category_id.mapped("name")

        try:
            if self.shopify_id:
                graphql_id = f"gid://shopify/Customer/{self.shopify_id}"
                customer_input["id"] = graphql_id
                data = instance._execute_graphql(self.CUSTOMER_UPDATE_MUTATION,
                                                 variables={
                                                     "input": customer_input})
                result = data.get("customerUpdate", {})
            else:
                data = instance._execute_graphql(self.CUSTOMER_CREATE_MUTATION,
                                                 variables={
                                                     "input": customer_input})
                result = data.get("customerCreate", {})

            user_errors = result.get("userErrors", [])
            if user_errors:
                message = "; ".join(error["message"] for error in user_errors)
                raise ValidationError(_("Shopify error: %s") % message)

            shopify_customer = result.get("customer") or {}
            shopify_gid = shopify_customer.get("id", "")
            shopify_id = shopify_gid.split("/")[-1]
            if shopify_id:
                self.write({
                    "shopify_id": shopify_id,
                    "shopify_instance_id": instance.id,
                })

                address_error = None
                try:
                    self._push_addresses(instance, shopify_gid)
                except Exception as error:
                    address_error = str(error)

                _logger.info("Partner '%s' synced to Shopify ID %s", self.name,
                             shopify_id)

                if address_error:
                    self.env['log.message']._log(
                        self.env, 'Export Customer', 'error',
                        instance=instance,
                        model_name='res.partner',
                        record_id=self.id,
                        shopify_id=shopify_id,
                        message=_(
                            'Customer "%s" partially synced. Address sync failed: %s')
                                % (self.name, address_error)
                    )
                    validation_error = ValidationError(
                        _('Customer "%s" was created/updated on Shopify, but '
                          'address sync failed: %s') % (self.name,
                                                        address_error))
                    validation_error._already_logged = True
                    raise validation_error

                self.env['log.message']._log(
                    self.env, 'Export Customer', 'success',
                    instance=instance,
                    model_name='res.partner',
                    record_id=self.id,
                    shopify_id=shopify_id,
                    message=_(
                        'Successfully synced customer "%s" to Shopify.') % self.name
                )
        except Exception as error:
            if not getattr(error, '_already_logged', False):
                self.env['log.message']._log(
                    self.env, 'Export Customer', 'error',
                    instance=instance,
                    model_name='res.partner',
                    record_id=self.id,
                    message=str(error)
                )
            raise

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Sync Successful'),
                'message': _(
                    'Customer "%s" has been successfully synchronized to Shopify.') % self.name,
                'type': 'success',
                'sticky': False,
            },
        }


class SaleOrder(models.Model):
    """Extends sale.order with Shopify order sync and cancellation capabilities."""
    _inherit = 'sale.order'

    shopify_instance_id = fields.Many2one(
        'shopify.configuration', string='Shopify Instance', copy=False,
        index=True,
    )
    shopify_id = fields.Char(
        string='Shopify ID', copy=False, index=True,
    )
    payment_status = fields.Selection([
        ('pending', 'Pending'),
        ('authorized', 'Authorized'),
        ('paid', 'Paid'),
        ('partially_paid', 'Partially Paid'),
        ('refunded', 'Refunded'),
        ('partially_refunded', 'Partially Refunded'),
        ('voided', 'Voided'),
    ], string='Payment Status', copy=False,
        help="Mapped payment status from Shopify.")
    shopify_return_status = fields.Selection([
        ('requested', 'Requested'),
        ('approved', 'Approved'),
        ('processing', 'Processing'),
        ('closed', 'Closed'),
        ('declined', 'Declined'),
        ('cancelled', 'Cancelled'),
        ('reopened', 'Reopened'),
        ('updated', 'Updated'),
    ], string='Return Status', copy=False,
        help="Mapped return status from Shopify.")
    shopify_return_ids = fields.One2many(
        'shopify.return', 'order_id', string='Shopify Returns', copy=False
    )

    def action_shopify_cancel(self):
        """Cancel the Shopify order in Cyllo gracefully."""
        self.ensure_one()
        _logger.info("Starting Shopify cancellation for Sale Order %s",
                     self.name)

        for picking in self.picking_ids:
            if picking.state not in ('done', 'cancel'):
                try:
                    picking.action_cancel()
                    _logger.info("Cancelled picking %s for order %s",
                                 picking.name, self.name)
                except Exception as error:
                    _logger.warning("Failed to cancel picking %s: %s",
                                    picking.name, error)

        for invoice in self.invoice_ids:
            if invoice.state == 'cancel':
                continue
            try:
                if invoice.state == 'posted':
                    was_paid = invoice.payment_state in ('paid', 'in_payment')

                    invoice_recv_lines = invoice.line_ids.filtered(
                        lambda l: l.account_id.account_type in (
                            'asset_receivable', 'liability_payable'))

                    if was_paid and invoice_recv_lines:
                        payment_recv_lines = (
                                invoice_recv_lines.mapped(
                                    'matched_credit_ids.credit_move_id')
                                | invoice_recv_lines.mapped(
                            'matched_debit_ids.debit_move_id')
                        ).filtered(
                            lambda l: l.account_id.account_type in (
                                'asset_receivable', 'liability_payable'))
                        if payment_recv_lines:
                            (invoice_recv_lines | payment_recv_lines
                             ).remove_move_reconcile()
                            invoice.invalidate_recordset()

                    move_reversal = self.env[
                        'account.move.reversal'].with_context(
                        active_model='account.move',
                        active_ids=invoice.ids,
                    ).create({
                        'reason': _('Cancelled via Shopify webhook'),
                        'journal_id': invoice.journal_id.id,
                    })
                    reversal_result = move_reversal.reverse_moves()
                    credit_note_id = reversal_result.get('res_id')
                    if not credit_note_id:
                        domain = reversal_result.get('domain', [])
                        credit_note = self.env['account.move'].sudo().search(
                            domain, limit=1) if domain else self.env[
                            'account.move']
                    else:
                        credit_note = self.env['account.move'].browse(
                            credit_note_id)

                    if not credit_note:
                        _logger.warning(
                            "Could not locate credit note for invoice %s",
                            invoice.name)
                        continue

                    if credit_note.state == 'draft':
                        credit_note.action_post()

                    invoice.invalidate_recordset()
                    credit_note.invalidate_recordset()

                    inv_recv = invoice.line_ids.filtered(
                        lambda l: l.account_id.account_type in (
                            'asset_receivable', 'liability_payable')
                                  and not l.reconciled)
                    cn_recv = credit_note.line_ids.filtered(
                        lambda l: l.account_id.account_type in (
                            'asset_receivable', 'liability_payable')
                                  and not l.reconciled)

                    if inv_recv and cn_recv:
                        (inv_recv + cn_recv).reconcile()
                        invoice.invalidate_recordset()
                        credit_note.invalidate_recordset()

                    _logger.info(
                        "Reversed invoice %s (was_paid=%s) → payment_state=%s, "
                        "credit note %s → payment_state=%s for order %s",
                        invoice.name, was_paid, invoice.payment_state,
                        credit_note.name, credit_note.payment_state, self.name)
                elif invoice.state == 'draft':
                    invoice.button_cancel()
                    _logger.info(
                        "Cancelled draft invoice %s for order %s",
                        invoice.name, self.name)
            except Exception as error:
                _logger.warning(
                    "Failed to handle invoice %s for order %s: %s",
                    invoice.name, self.name, error)

        try:
            self._action_cancel()
            _logger.info("_action_cancel completed for %s", self.name)
        except Exception as error:
            _logger.warning(
                "_action_cancel failed for %s, forcing state. Error: %s",
                self.name, error)

            for picking in self.picking_ids:
                if picking.state not in ('done', 'cancel'):
                    try:
                        picking.action_cancel()
                    except Exception:
                        for move in picking.move_ids:
                            if move.state not in ('done', 'cancel'):
                                try:
                                    move._action_cancel()
                                except Exception as move_error:
                                    _logger.warning(
                                        "Failed to cancel move %s: %s",
                                        move.name, move_error)
                        picking.write({'state': 'cancel'})

            try:
                self.write({'state': 'cancel'})
            except Exception as final_error:
                _logger.error(
                    "Final forced cancel write failed for %s: %s",
                    self.name, final_error)
                raise

            self.message_post(body=_(
                "Order cancellation forced due to Cyllo workflow constraints. "
                "Associated uncompleted stock operations and invoices were handled."
            ))

        self.invalidate_recordset()
        if self.state != 'cancel':
            raise ValidationError(_(
                "Failed to cancel order %s. Current state: %s. "
                "Check invoices and pickings manually."
            ) % (self.name, self.state))

    def _map_shopify_statuses(self, financial_status='_UNSET_',
                              fulfillment_status='_UNSET_'):
        """Map Shopify financial and fulfillment statuses to Cyllo sale.order fields. Returns a write-ready dict."""
        mapped_status_values = {}
        if financial_status != '_UNSET_':
            if financial_status:
                financial_status_str = str(financial_status).strip().lower()
                payment_status_map = {
                    'paid': 'paid',
                    'pending': 'pending',
                    'partially_paid': 'partially_paid',
                    'voided': 'voided',
                    'refunded': 'refunded',
                    'partially_refunded': 'partially_refunded',
                    'authorized': 'authorized',
                }
                if financial_status_str in payment_status_map:
                    mapped_status_values['payment_status'] = payment_status_map[
                        financial_status_str]
            else:
                mapped_status_values['payment_status'] = 'pending'

        if fulfillment_status != '_UNSET_':
            fulfillment_status_str = str(
                fulfillment_status).strip().lower() if fulfillment_status else 'unfulfilled'
            delivery_status_map = {
                'fulfilled': 'full',
                'partial': 'partial',
                'partially_fulfilled': 'partial',
                'in_progress': 'started',
                'restocked': 'pending',
                'unfulfilled': 'pending',
                'on_hold': 'pending',
                'open': 'pending',
                'pending_fulfillment': 'pending',
                'request_declined': 'pending',
                'scheduled': 'pending',
            }
            if fulfillment_status_str in delivery_status_map:
                mapped_status_values['delivery_status'] = delivery_status_map[
                    fulfillment_status_str]
            else:
                mapped_status_values['delivery_status'] = 'pending'
        return mapped_status_values

    def action_shopify_validate_deliveries(self):
        """Automatically validate any stock pickings for this order."""
        self.ensure_one()
        pickings = self.picking_ids.filtered(
            lambda picking: picking.state not in ('done', 'cancel'))
        for picking in pickings:
            if picking.state == 'draft':
                try:
                    picking.action_confirm()
                except Exception as error:
                    _logger.warning("Failed to confirm picking %s: %s",
                                    picking.name, error)
                    continue
            if picking.state == 'confirmed':
                try:
                    picking.action_assign()
                except Exception as error:
                    _logger.warning("Failed to assign picking %s: %s",
                                    picking.name, error)

            for move in picking.move_ids:
                if move.state not in ('done', 'cancel'):
                    move.quantity = move.product_uom_qty

            try:
                with self.env.cr.savepoint():
                    picking.button_validate()
            except Exception as error:
                _logger.warning("Failed to validate picking %s: %s",
                                picking.name, error)
        try:
            self.action_shopify_sync_returns()
        except Exception as error:
            _logger.warning(
                "Failed to sync returns after delivery validation for %s: %s",
                self.name, error)

    def action_shopify_create_and_pay_invoice(self):
        """Automatically create, post, and register payment for the order's invoice."""
        self.ensure_one()
        invoices = self.invoice_ids.filtered(
            lambda invoice: invoice.state != 'cancel')
        if not invoices and self.invoice_status == 'to invoice':
            try:
                invoices = self._create_invoices(final=True)
            except Exception as error:
                _logger.warning(
                    "Failed to create invoice for Shopify order %s: %s",
                    self.name, error)
                return

        for invoice in invoices:
            if invoice.state == 'draft':
                try:
                    invoice.action_post()
                except Exception as error:
                    _logger.warning("Failed to post invoice %s: %s",
                                    invoice.name, error)
                    continue

            if invoice.payment_state not in ('paid', 'in_payment'):
                journal = self.env['account.journal'].search([
                    ('type', 'in', ('bank', 'cash')),
                    ('company_id', '=', self.company_id.id)
                ], limit=1)
                if not journal:
                    journal = self.env['account.journal'].search([
                        ('type', 'in', ('bank', 'cash'))
                    ], limit=1)

                if journal:
                    try:
                        self.env['account.payment.register'].with_context(
                            active_model='account.move',
                            active_ids=invoice.ids
                        ).create({
                            'journal_id': journal.id,
                            'amount': invoice.amount_total,
                            'partner_id': invoice.partner_id.id,
                            'payment_type': 'inbound',
                            'partner_type': 'customer',
                        })._create_payments()
                    except Exception as error:
                        _logger.warning(
                            "Failed to register payment for invoice %s: %s",
                            invoice.name, error)

    def action_shopify_post_sync_process(self, financial_status='_UNSET_',
                                         fulfillment_status='_UNSET_'):
        """Perform post-sync processes: confirm, validate deliveries, and invoice based on Shopify status."""
        for order in self:
            if order.state in ('draft', 'sent'):
                try:
                    order.action_confirm()
                except Exception as error:
                    _logger.warning(
                        "Failed to auto-confirm Shopify order %s: %s",
                        order.name, error)

            if order.state == 'sale':
                is_fulfilled = (
                        fulfillment_status in ('fulfilled', 'partial',
                                               'partially_fulfilled') or
                        order.delivery_status in ('full', 'partial')
                )
                if is_fulfilled:
                    order.action_shopify_validate_deliveries()

                is_paid = (
                        financial_status in ('paid', 'partially_paid') or
                        order.payment_status in ('paid', 'partially_paid')
                )
                if is_paid:
                    order.action_shopify_create_and_pay_invoice()

    def action_shopify_refund_create(self, payload):
        """Handle Shopify refund webhook by reversing the posted invoice.
        """
        self.ensure_one()
        refund_id = payload.get('id')
        note = payload.get('note') or ''
        transactions = payload.get('transactions') or []
        refund_amount = sum(
            float(transaction.get('amount') or 0.0) for transaction in transactions)
        currency = payload.get('currency') or self.currency_id.name

        status = 'refunded'
        if refund_amount > 0 and refund_amount < self.amount_total:
            status = 'partially_refunded'
        self.write({'payment_status': status})

        refund_move = self.env['account.move'].sudo().search([
            ('shopify_refund_id', '=', str(refund_id)),
            ('move_type', '=', 'out_refund'),
        ], limit=1)

        if not refund_move:
            refund_move = self.env['account.move'].sudo().search([
                ('ref', '=', f'Shopify Refund {refund_id}'),
                ('move_type', '=', 'out_refund'),
                ('partner_id', '=', self.partner_id.id),
            ], limit=1)
            if refund_move:
                refund_move.sudo().write({'shopify_refund_id': str(refund_id)})

        if refund_move:
            _logger.info(
                "Shopify credit note for refund %s already exists: %s",
                refund_id, refund_move.name)
            if refund_move.state == 'draft':
                try:
                    refund_move.action_post()
                except OperationalError:
                    raise
                except Exception as error:
                    _logger.warning(
                        "Could not auto-post existing Shopify credit note %s: %s",
                        refund_move.name, error)
            return refund_move


        invoice = self.invoice_ids.filtered(
            lambda inv: inv.move_type == 'out_invoice' and inv.state == 'posted'
        )[:1]

        if invoice:
            reason = f'Shopify Refund {refund_id}'
            if note:
                reason += f' – {note}'
            try:
                move_reversal = self.env['account.move.reversal'].with_context(
                    active_model='account.move',
                    active_ids=invoice.ids,
                ).sudo().create({
                    'reason': reason,
                    'journal_id': invoice.journal_id.id,
                })
                reversal_result = move_reversal.reverse_moves()
                credit_note_id = reversal_result.get('res_id')
                if credit_note_id:
                    refund_move = self.env['account.move'].sudo().browse(credit_note_id)
                else:
                    domain = reversal_result.get('domain') or []
                    refund_move = (
                        self.env['account.move'].sudo().search(domain, limit=1)
                        if domain else self.env['account.move']
                    )

                if refund_move:
                    refund_move.sudo().write({
                        'shopify_refund_id': str(refund_id),
                        'ref': f'Shopify Refund {refund_id}',
                    })

                    refund_line_items = payload.get('refund_line_items') or []
                    if refund_line_items and refund_move.invoice_line_ids:
                        lines_to_remove = self.env['account.move.line'].sudo()
                        for inv_line in refund_move.invoice_line_ids:
                            matched_item = None
                            for refund_item in refund_line_items:
                                line_item = refund_item.get('line_item') or {}
                                line_item_id = _normalize_shopify_id(
                                    refund_item.get('line_item_id') or line_item.get('id')
                                )
                                variant_id = _normalize_shopify_id(line_item.get('variant_id'))
                                product_id = _normalize_shopify_id(line_item.get('product_id'))
                                sku = line_item.get('sku') or ''


                                if line_item_id and inv_line.sale_line_ids:
                                    if any(
                                        _normalize_shopify_id(sol.shopify_line_item_id) == line_item_id
                                        for sol in inv_line.sale_line_ids
                                    ):
                                        matched_item = refund_item
                                        break


                                if inv_line.product_id:
                                    prod = inv_line.product_id
                                    if (
                                        (variant_id and _normalize_shopify_id(prod.shopify_variant_id) == variant_id) or
                                        (product_id and _normalize_shopify_id(prod.product_tmpl_id.shopify_id) == product_id) or
                                        (sku and prod.default_code == sku)
                                    ):
                                        matched_item = refund_item
                                        break

                            if matched_item:
                                qty = float(matched_item.get('quantity') or 0.0)
                                if qty > 0:
                                    inv_line.write({'quantity': qty})
                                else:
                                    lines_to_remove |= inv_line
                            else:
                                lines_to_remove |= inv_line

                        if lines_to_remove:
                            lines_to_remove.unlink()

                    if refund_move.state == 'draft':
                        refund_move.sudo().action_post()
                    _logger.info(
                        "Shopify refund %s: reversed invoice %s → credit note %s",
                        refund_id, invoice.name, refund_move.name)
                else:
                    _logger.warning(
                        "Shopify refund %s: reversal wizard ran but no credit note found.",
                        refund_id)
                    return False

            except OperationalError:
                raise
            except Exception as error:
                _logger.warning(
                    "Shopify refund %s: reversal wizard failed (%s). "
                    "No credit note was created.", refund_id, error)
                return False
        else:
            _logger.warning(
                "Shopify refund %s: no posted invoice found for order %s. "
                "Cannot create credit note.", refund_id, self.name)
            return False

        refund_line_items = payload.get('refund_line_items') or []
        message_body = _(
            "<h3>Shopify Refund Created</h3>"
            "<b>Refund ID:</b> %s<br/>"
            "<b>Refunded Amount:</b> %s %s<br/>"
            "<b>Note:</b> %s<br/>"
        ) % (refund_id, refund_amount, currency, note)

        if refund_line_items:
            message_body += "<b>Refunded Items:</b><ul>"
            for refund_item in refund_line_items:
                line_item = refund_item.get('line_item') or {}
                product_name = line_item.get('title') or 'Unknown Product'
                quantity = refund_item.get('quantity') or 0
                message_body += f"<li>{product_name} (Qty: {quantity})</li>"
            message_body += "</ul>"

        self.message_post(body=message_body)
        return refund_move

    def action_shopify_return_event(self, event_type, payload):
        """Handle Shopify RETURNS_* webhook events on this order."""
        self.ensure_one()
        return_id = payload.get('id')
        status_map = {
            'RETURNS_APPROVE': 'approved',
            'RETURNS_CANCEL': 'cancelled',
            'RETURNS_CLOSE': 'closed',
            'RETURNS_DECLINE': 'declined',
            'RETURNS_PROCESS': 'processing',
            'RETURNS_REOPEN': 'reopened',
            'RETURNS_REQUEST': 'requested',
            'RETURNS_UPDATE': 'updated',
        }
        status = status_map.get(event_type, 'updated')
        self.write({'shopify_return_status': status})

        return_record = self.env['shopify.return'].sudo().search([
            ('shopify_return_id', '=', str(return_id)),
        ], limit=1)
        existing_lines_by_rli = {
            line.shopify_return_line_item_id: line
            for line in return_record.line_ids
            if line.shopify_return_line_item_id
        } if return_record else {}

        return_gid = str(return_id) if str(return_id).startswith(
            'gid://') else f"gid://shopify/Return/{return_id}"
        query = """
        query getReturn($id: ID!) {
          return(id: $id) {
            id
            status
            returnLineItems(first: 50) {
              edges {
                node {
                  id
                  quantity
                  ... on ReturnLineItem {
                    fulfillmentLineItem {
                      lineItem {
                        sku
                        title
                        product {
                          id
                        }
                      }
                    }
                  }
                }
              }
            }
          }
        }
        """
        parsed_items = []
        try:
            graphql_data = self.shopify_instance_id._execute_graphql(query,
                                                                     variables={
                                                                         'id': return_gid})
            return_node = graphql_data.get('return') or {}
            edges = return_node.get('returnLineItems', {}).get('edges', [])
            for edge in edges:
                node = edge.get('node', {})
                quantity = node.get('quantity') or 0.0
                return_line_item_id = _normalize_shopify_id(node.get('id', ''))
                fulfillment_line_item = node.get('fulfillmentLineItem') or {}
                line_item = fulfillment_line_item.get('lineItem') or {}
                sku = line_item.get('sku') or ''
                title = line_item.get('title') or ''
                product_node = line_item.get('product') or {}
                product_shopify_id = product_node.get('id', '').split('/')[
                    -1] if product_node.get('id') else ''
                parsed_items.append({
                    'quantity': quantity,
                    'sku': sku,
                    'title': title,
                    'product_id': product_shopify_id,
                    'return_line_item_id': return_line_item_id,
                })
        except Exception as error:
            _logger.warning(
                "Failed to fetch Shopify Return line items via GraphQL: %s",
                error)

        if not parsed_items:
            payload_items = payload.get('return_line_items') or []
            for item in payload_items:
                return_line_item_id = _normalize_shopify_id(str(item.get('id') or ''))
                quantity = item.get('quantity')
                if quantity is None:
                    quantity = item.get('processed_quantity') or 0.0

                fulfillment_line_item = item.get('fulfillment_line_item') or {}
                line_item = fulfillment_line_item.get('line_item') or {}
                shopify_line_item_id = _normalize_shopify_id(
                    str(line_item.get('id') or ''))

                product_id = ''
                sku = item.get('sku') or ''
                title = item.get('title') or item.get('name') or ''

                if shopify_line_item_id:
                    order_line = self.order_line.filtered(
                        lambda l: l.shopify_line_item_id == shopify_line_item_id)
                    if order_line:
                        title = title or order_line[0].name

                parsed_items.append({
                    'quantity': quantity,
                    'sku': sku,
                    'title': title,
                    'product_id': product_id,
                    'shopify_line_item_id': shopify_line_item_id,
                    'return_line_item_id': return_line_item_id,
                })

        return_lines_values = []
        for item in parsed_items:
            return_line_item_id = item.get('return_line_item_id') or ''
            quantity = item.get('quantity') or 0.0
            existing_line = existing_lines_by_rli.get(return_line_item_id)

            product = False
            if existing_line:
                product = existing_line.product_id
                existing_line.sudo().write({'quantity': quantity})
                item['title'] = item.get('title') or product.display_name
                continue

            prod_shopify_id = str(item.get('product_id', '') or '')
            if prod_shopify_id:
                product_template = self.env['product.template'].sudo().search([
                    ('shopify_id', '=', prod_shopify_id)
                ], limit=1)
                if product_template and product_template.product_variant_id:
                    product = product_template.product_variant_id
            if not product and item.get('sku'):
                product = self.env['product.product'].sudo().search([
                    ('default_code', '=', item['sku'])
                ], limit=1)
            if not product and item.get('shopify_line_item_id'):
                order_line = self.order_line.filtered(
                    lambda l: l.shopify_line_item_id == item['shopify_line_item_id'])
                if order_line:
                    product = order_line[0].product_id

            if product:
                item['title'] = item.get('title') or product.display_name
                return_lines_values.append((0, 0, {
                    'product_id': product.id,
                    'quantity': quantity,
                    'shopify_return_line_item_id': return_line_item_id,
                }))
            else:
                _logger.warning(
                    "Could not resolve a product for Shopify return %s "
                    "line item %s - line skipped.",
                    return_id, return_line_item_id)

        return_values = {
            'name': f"Return {return_id}",
            'shopify_return_id': str(return_id),
            'order_id': self.id,
            'shopify_instance_id': self.shopify_instance_id.id,
            'status': status,
        }

        if return_record:
            return_record.sudo().write({'status': status})
            if return_lines_values:
                return_record.sudo().write({'line_ids': return_lines_values})
        else:
            if return_lines_values:
                return_values['line_ids'] = return_lines_values
            return_record = self.env['shopify.return'].sudo().create(
                return_values)

        if status in ('declined', 'cancelled'):
            self._cancel_return_picking_if_needed(return_record.shopify_return_id)
        elif event_type == 'RETURNS_APPROVE':
            return_line_items_for_picking = []
            for item in parsed_items:
                return_line_items_for_picking.append({
                    'quantity': item.get('quantity', 0.0),
                    'product_id': item.get('product_id', ''),
                    'sku': item.get('sku', ''),
                    'variant_id': item.get('variant_id', ''),
                    'shopify_line_item_id': item.get('shopify_line_item_id', ''),
                })
            approve_payload = dict(payload)
            approve_payload['return_line_items'] = (
                return_line_items_for_picking
                or payload.get('return_line_items')
                or [])
            picking = self._create_cyllo_return_picking_if_needed(
                return_record.shopify_return_id, approve_payload)
            if picking and not return_record.picking_id:
                return_record.sudo().write({'picking_id': picking.id})
        else:
            self.action_shopify_sync_returns()

        status_label = dict(
            self._fields['shopify_return_status'].selection).get(status, status)

        message_body = _(
            "<h3>Shopify Return %s</h3>"
            "<b>Return ID:</b> %s<br/>"
            "<b>Status:</b> %s<br/>"
        ) % (event_type.split('_')[-1].title(), return_id, status_label)

        if parsed_items:
            message_body += "<b>Return Line Items:</b><ul>"
            for item in parsed_items:
                quantity = item.get('quantity') or 0
                title = item.get('title') or 'Product'
                message_body += f"<li>{title} (Qty: {quantity})</li>"
            message_body += "</ul>"



    def action_shopify_sync_returns(self):
        """Ensure a stock return picking exists for each non-cancelled Shopify return."""
        self.ensure_one()
        for shopify_return in self.shopify_return_ids:
            if shopify_return.status in ('declined', 'cancelled'):
                continue
            return_items = []
            for line in shopify_return.line_ids:
                return_items.append({
                    'quantity': line.quantity,
                    'product_id': line.product_id.product_tmpl_id.shopify_id,
                    'sku': line.product_id.default_code,
                    'variant_id': line.product_id.shopify_variant_id or '',
                })
            payload = {
                'id': shopify_return.shopify_return_id,
                'return_line_items': return_items,
            }
            picking = self._create_cyllo_return_picking_if_needed(
                shopify_return.shopify_return_id, payload)
            if picking and not shopify_return.picking_id:
                shopify_return.sudo().write({'picking_id': picking.id})
            if picking and shopify_return.status in ('processing', 'closed'):
                self._validate_return_picking(shopify_return.shopify_return_id)

    def _create_cyllo_return_picking_if_needed(self, return_id, payload):
        """Return the existing return picking for this Shopify return ID, or create one if absent."""
        self.ensure_one()
        existing_picking = self.env['stock.picking'].sudo().search([
            ('shopify_return_id', '=', str(return_id)),
        ], limit=1)
        if existing_picking:
            return existing_picking

        out_pickings = self.picking_ids.filtered(
            lambda picking: picking.picking_type_code == 'outgoing')
        for out_picking in out_pickings:
            existing_picking = self.env['stock.picking'].sudo().search([
                ('sale_id', '=', self.id),
                ('picking_type_code', '=', 'incoming'),
                ('origin', '=', f"Return of {out_picking.name}"),
            ], limit=1)
            if existing_picking:
                if not existing_picking.shopify_return_id:
                    existing_picking.sudo().write(
                        {'shopify_return_id': str(return_id)})
                return existing_picking

        return self._create_cyllo_return_picking(return_id, payload)

    def _create_cyllo_return_picking(self, return_id, payload):
        """Create a stock return picking for the given Shopify return by building move lines directly from the done picking."""
        self.ensure_one()
        done_pickings = self.picking_ids.filtered(
            lambda picking: picking.state == 'done' and picking.picking_type_code == 'outgoing')
        if not done_pickings:
            _logger.info(
                "No validated outgoing pickings found to return for Sale Order %s",
                self.name)
            return False

        return_line_items = payload.get('return_line_items') or []
        product_qty_map = {}
        for item in return_line_items:
            quantity = float(item.get('quantity') or 0.0)
            if quantity <= 0:
                continue

            product = False
            prod_shopify_id = str(item.get('product_id', '') or '')
            variant_shopify_id = str(item.get('variant_id', '') or '')

            if variant_shopify_id:
                product = self.env['product.product'].sudo().search([
                    ('shopify_variant_id', '=', variant_shopify_id)
                ], limit=1)

            if not product and prod_shopify_id:
                tmpl = self.env['product.template'].sudo().search([
                    ('shopify_id', '=', prod_shopify_id)
                ], limit=1)
                if tmpl and tmpl.product_variant_id:
                    product = tmpl.product_variant_id

            if not product and item.get('sku'):
                product = self.env['product.product'].sudo().search([
                    ('default_code', '=', item['sku'])
                ], limit=1)

            if not product:
                line_item_id = _normalize_shopify_id(str(
                    item.get('shopify_line_item_id', '') or
                    item.get('line_item_id', '') or ''
                ))
                if line_item_id:
                    order_line = self.order_line.filtered(
                        lambda l: _normalize_shopify_id(
                            l.shopify_line_item_id or '') == line_item_id)
                    if order_line:
                        product = order_line[0].product_id

            if product:
                product_qty_map[product.id] = (
                    product_qty_map.get(product.id, 0.0) + quantity)
            else:
                _logger.warning(
                    "Could not resolve product for return item on Sale Order %s: "
                    "product_id=%r variant_id=%r sku=%r line_item_id=%r",
                    self.name, prod_shopify_id, variant_shopify_id,
                    item.get('sku'), item.get('shopify_line_item_id'))

        picking_to_return = done_pickings[0]
        for picking in done_pickings:
            if any(pid in picking.move_ids.mapped('product_id.id')
                   for pid in product_qty_map):
                picking_to_return = picking
                break

        done_moves = picking_to_return.move_ids.filtered(
            lambda m: m.state == 'done' and not getattr(m, 'scrapped', False))

        if not done_moves:
            _logger.warning(
                "Picking %s has no done moves to return for Sale Order %s.",
                picking_to_return.name, self.name)
            return False

        return_line_vals = []
        allocated = {}
        for move in done_moves:
            pid = move.product_id.id
            if product_qty_map and pid not in product_qty_map:
                continue
            available = getattr(move, 'quantity', None)
            if available is None:
                available = getattr(move, 'quantity_done', 0.0)
            requested = product_qty_map.get(pid, available)
            already = allocated.get(pid, 0.0)
            qty = min(requested - already, available)
            if qty <= 0:
                continue
            allocated[pid] = already + qty
            return_line_vals.append((0, 0, {
                'product_id': pid,
                'quantity': qty,
                'move_id': move.id,
                'to_refund': True,
            }))

        if not return_line_vals:
            if product_qty_map:
                _logger.info(
                    "No returnable quantity remaining on picking %s for "
                    "Sale Order %s (already returned or qty mismatch).",
                    picking_to_return.name, self.name)
                return False
            for move in done_moves:
                available = getattr(move, 'quantity', None)
                if available is None:
                    available = getattr(move, 'quantity_done', 0.0)
                return_line_vals.append((0, 0, {
                    'product_id': move.product_id.id,
                    'quantity': available,
                    'move_id': move.id,
                    'to_refund': True,
                }))

        if not return_line_vals:
            _logger.warning(
                "No return lines could be built for picking %s, Sale Order %s.",
                picking_to_return.name, self.name)
            return False

        wizard_ctx = {
            'active_id': picking_to_return.id,
            'active_ids': [picking_to_return.id],
            'active_model': 'stock.picking',
        }
        wizard_values = {
            'picking_id': picking_to_return.id,
            'product_return_moves': return_line_vals,
        }

        try:
            wizard = self.env['stock.return.picking'].sudo().with_context(
                **wizard_ctx).create(wizard_values)
            wizard_result = wizard._create_returns()
            return_picking_id = False
            if isinstance(wizard_result, tuple):
                return_picking_id = wizard_result[0]
            elif isinstance(wizard_result, dict):
                return_picking_id = wizard_result.get('res_id')
            if return_picking_id:
                return_picking = self.env['stock.picking'].sudo().browse(
                    return_picking_id)
                picking_type = return_picking.picking_type_id
                return_picking.write({
                    'shopify_return_id': str(return_id),
                    'origin': f"Return of {picking_to_return.name}",
                    'location_id': picking_type.default_location_src_id.id
                                   or picking_to_return.location_dest_id.id,
                    'location_dest_id': picking_type.default_location_dest_id.id
                                        or picking_to_return.location_id.id,
                })
                _logger.info(
                    "Created return picking %s for Shopify return %s on Sale Order %s",
                    return_picking.name, return_id, self.name)
                return return_picking
        except OperationalError:
            raise
        except Exception as error:
            _logger.exception(
                "Failed to create stock return picking for Shopify return %s "
                "on Sale Order %s: %s", return_id, self.name, error)
        return False

    def _validate_return_picking(self, return_id):
        """Find and validate return pickings linked to this Shopify return ID."""
        self.ensure_one()
        pickings = self.env['stock.picking'].sudo().search([
            ('shopify_return_id', '=', str(return_id)),
            ('state', 'not in', ('done', 'cancel')),
        ])
        if not pickings:
            pickings = self.env['stock.picking'].sudo().search([
                ('sale_id', '=', self.id),
                ('state', 'not in', ('done', 'cancel')),
                ('origin', 'like', f"Return of"),
                ('origin', 'like', str(return_id)),
            ])
        for picking in pickings:
            try:
                for move in picking.move_ids:
                    if move.state not in ('done', 'cancel'):
                        if hasattr(move, 'quantity_done'):
                            move.quantity_done = move.product_uom_qty
                        elif hasattr(move, 'quantity'):
                            move.quantity = move.product_uom_qty
                for move_line in picking.move_line_ids:
                    if hasattr(move_line, 'qty_done'):
                        move_line.qty_done = move_line.reserved_uom_qty or move_line.product_uom_qty
                    elif hasattr(move_line, 'quantity'):
                        move_line.quantity = (
                                move_line.reserved_uom_qty
                                or move_line.move_id.product_uom_qty
                        )
                picking.button_validate()
            except OperationalError:
                raise
            except Exception as error:
                _logger.warning(
                    "Could not automatically validate return picking %s: %s",
                    picking.name, error)

    def _cancel_return_picking_if_needed(self, return_id):
        """Cancel any pending return picking for a declined or cancelled Shopify return."""
        self.ensure_one()
        pickings = self.env['stock.picking'].sudo().search([
            ('shopify_return_id', '=', str(return_id)),
            ('state', 'not in', ('done', 'cancel')),
        ])
        if not pickings:
            pickings = self.env['stock.picking'].sudo().search([
                ('sale_id', '=', self.id),
                ('state', 'not in', ('done', 'cancel')),
                ('origin', 'like', f"Return of"),
                ('origin', 'like', str(return_id)),
            ])
        for picking in pickings:
            try:
                picking.action_cancel()
                _logger.info(
                    "Cancelled return picking %s for declined/cancelled "
                    "Shopify return %s", picking.name, return_id)
            except OperationalError:
                raise
            except Exception as error:
                _logger.warning(
                    "Failed to cancel return picking %s for Shopify "
                    "return %s: %s", picking.name, return_id, error)


class AccountMove(models.Model):
    """Extends account.move with Shopify refund tracking."""
    _inherit = 'account.move'

    shopify_refund_id = fields.Char(string='Shopify Refund ID', copy=False,
                                    index=True)


class ShopifyReturn(models.Model):
    """Stores Shopify return records linked to sale orders."""
    _name = 'shopify.return'
    _description = 'Shopify Return'
    _order = 'id desc'

    name = fields.Char(string='Reference', required=True)
    shopify_return_id = fields.Char(string='Shopify Return ID', copy=False,
                                    index=True, required=True)
    order_id = fields.Many2one('sale.order', string='Sale Order', required=True,
                               ondelete='cascade')
    shopify_instance_id = fields.Many2one('shopify.configuration',
                                          string='Shopify Instance',
                                          required=True)
    status = fields.Selection([
        ('requested', 'Requested'),
        ('approved', 'Approved'),
        ('processing', 'Processing'),
        ('closed', 'Closed'),
        ('declined', 'Declined'),
        ('cancelled', 'Cancelled'),
        ('reopened', 'Reopened'),
        ('updated', 'Updated'),
    ], string='Status', default='requested', required=True)
    picking_id = fields.Many2one(
        'stock.picking', string='Return Picking', copy=False, readonly=True,
        help="The stock return picking created in Cyllo for this Shopify return."
    )
    line_ids = fields.One2many('shopify.return.line', 'return_id',
                               string='Return Lines')


class ShopifyReturnLine(models.Model):
    """Stores individual product lines within a Shopify return."""
    _name = 'shopify.return.line'
    _description = 'Shopify Return Line'

    return_id = fields.Many2one('shopify.return', string='Return',
                                required=True, ondelete='cascade')
    product_id = fields.Many2one('product.product', string='Product',
                                 required=True)
    quantity = fields.Float(string='Quantity', default=1.0, required=True)
    shopify_return_line_item_id = fields.Char(
        string='Shopify Return Line Item ID', copy=False, index=True,
        help="Shopify's ReturnLineItem ID. Stable across Approve/Process/"
             "Close events for the same line, even though later events "
             "(e.g. Process) don't carry product/SKU info of their own.")


class StockPicking(models.Model):
    """Extends stock.picking with Shopify return tracking and post-validation sync."""
    _inherit = 'stock.picking'

    shopify_return_id = fields.Char(
        string='Shopify Return ID', copy=False, index=True,
        help="Shopify Return ID that generated this return picking. Used to prevent duplicate pickings."
    )

    def button_validate(self):
        """Validate the picking and trigger Shopify return sync for completed outgoing Shopify deliveries."""
        validate_result = super(StockPicking, self).button_validate()
        for picking in self:
            if (picking.state == 'done'
                    and picking.picking_type_code == 'outgoing'
                    and picking.sale_id
                    and picking.sale_id.shopify_instance_id):
                try:
                    picking.sale_id.action_shopify_sync_returns()
                except Exception as error:
                    _logger.warning(
                        "Failed to auto-process returns for sale order %s after picking validation: %s",
                        picking.sale_id.name, error)
        return validate_result

class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    shopify_line_item_id = fields.Char(string='Shopify Line Item ID', copy=False)