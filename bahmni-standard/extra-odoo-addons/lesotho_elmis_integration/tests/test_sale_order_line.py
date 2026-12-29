from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestSaleOrderLineElmisSelection(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.unit_uom = cls.env.ref("uom.product_uom_unit")
        cls.partner = cls.env["res.partner"].create({"name": "Test Patient"})
        cls.stock_location = cls.env.ref("stock.stock_location_stock")
        cls.mirror_location = cls.env["stock.location"].create(
            {
                "name": "eLMIS Test Pharmacy",
                "usage": "internal",
                "location_id": cls.stock_location.id,
                "elmis_facility_code": "A2681-cp",
            }
        )
        cls.env["ir.config_parameter"].sudo().set_param(
            "lesotho_elmis_integration.mirror_location_id",
            cls.mirror_location.id,
        )
        # A second configured facility, listed after the first one.
        cls.fast_track_location = cls.env["stock.location"].create(
            {
                "name": "eLMIS Test Fast Track",
                "usage": "internal",
                "location_id": cls.stock_location.id,
                "elmis_facility_code": "A2681-ft",
            }
        )
        cls.env["ir.config_parameter"].sudo().set_param(
            "lesotho_elmis_integration.mirror_location_ids",
            "%s,%s" % (cls.mirror_location.id, cls.fast_track_location.id),
        )
        warehouse = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.env.company.id)], limit=1
        )
        shop_template = cls.env["sale.shop"].search([], limit=1)
        cls.shop = shop_template.copy(
            {
                "name": "eLMIS Test Shop",
                "warehouse_id": warehouse.id,
                "location_id": cls.mirror_location.id,
            }
        )
        cls.fast_track_shop = shop_template.copy(
            {
                "name": "eLMIS Test Fast Track Shop",
                "warehouse_id": warehouse.id,
                "location_id": cls.fast_track_location.id,
            }
        )
        cls.program_art = cls.env.ref("lesotho_elmis_integration.elmis_program_art")
        cls.program_em = cls.env.ref("lesotho_elmis_integration.elmis_program_em")
        cls.prescribed_product = cls._create_product("Paracetamol 500mg")
        cls.elmis_product = cls._create_product(
            "Paracetamol 500Mg Tablets 1000",
            is_elmis_product=True,
            orderable_id="77777777-7777-7777-7777-777777777777",
            product_code="DON-PAR004-TAB001-1000",
            program=cls.program_art,
        )
        cls.other_elmis_product = cls._create_product(
            "Amoxicillin 250Mg Capsules 100",
            is_elmis_product=True,
            orderable_id="88888888-8888-8888-8888-888888888888",
            product_code="DON-AMX250-CAP001-100",
            program=cls.program_em,
        )
        cls.elmis_lot = cls._create_lot(
            "LOT-PAR-001",
            cls.elmis_product,
            "99999999-9999-9999-9999-999999999999",
        )
        cls.other_lot = cls._create_lot(
            "LOT-AMX-001",
            cls.other_elmis_product,
            "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        )
        cls.prepack_template = cls.env["product.template"].create(
            {
                "name": "Paracetamol 500mg Pack of 30",
                "detailed_type": "product",
                "uom_id": cls.unit_uom.id,
                "uom_po_id": cls.unit_uom.id,
                "list_price": 30.0,
                "is_prepack": True,
                "bulk_product_id": cls.elmis_product.id,
                "is_dispensing_pack": True,
                "dispensing_pack_enabled": True,
                "dispensing_base_product_id": cls.prescribed_product.id,
                "pack_unit_qty": 30.0,
            }
        )
        cls.prepack_product = cls.prepack_template.product_variant_id
        cls.prepack_product.write(
            {"prepack_parent_elmis_product_id": cls.elmis_product.id}
        )
        cls.prepack_lot = cls.env["stock.lot"].create(
            {
                "name": "PACK-LOT-PAR-001",
                "product_id": cls.prepack_product.id,
                "company_id": cls.env.company.id,
                "prepack_source_lot_id": cls.elmis_lot.id,
            }
        )
        cls.legacy_prepack_template = cls.env["product.template"].create(
            {
                "name": "Legacy Paracetamol 500mg Pack of 15",
                "detailed_type": "product",
                "uom_id": cls.unit_uom.id,
                "uom_po_id": cls.unit_uom.id,
                "list_price": 15.0,
                "is_prepack": True,
                "bulk_product_id": cls.elmis_product.id,
                "is_dispensing_pack": True,
                "dispensing_pack_enabled": True,
                "dispensing_base_product_id": cls.prescribed_product.id,
                "pack_unit_qty": 15.0,
            }
        )
        cls.legacy_prepack_product = cls.legacy_prepack_template.product_variant_id
        cls.legacy_prepack_lot = cls.env["stock.lot"].create(
            {
                "name": "PACK-LOT-PAR-LEGACY",
                "product_id": cls.legacy_prepack_product.id,
                "company_id": cls.env.company.id,
                "prepack_source_lot_id": cls.elmis_lot.id,
            }
        )
        cls.unmapped_prepack_template = cls.env["product.template"].create(
            {
                "name": "Unmapped Local Pack of 10",
                "detailed_type": "product",
                "uom_id": cls.unit_uom.id,
                "uom_po_id": cls.unit_uom.id,
                "list_price": 10.0,
                "is_prepack": True,
                "bulk_product_id": cls.prescribed_product.id,
                "is_dispensing_pack": True,
                "dispensing_pack_enabled": True,
                "dispensing_base_product_id": cls.prescribed_product.id,
                "pack_unit_qty": 10.0,
            }
        )
        cls.unmapped_prepack_product = cls.unmapped_prepack_template.product_variant_id
        cls.unmapped_prepack_lot = cls.env["stock.lot"].create(
            {
                "name": "PACK-LOT-LOCAL-001",
                "product_id": cls.unmapped_prepack_product.id,
                "company_id": cls.env.company.id,
                "prepack_source_lot_id": cls.elmis_lot.id,
            }
        )

    @classmethod
    def _create_product(
        cls,
        name,
        is_elmis_product=False,
        orderable_id=False,
        product_code=False,
        program=False,
    ):
        template = cls.env["product.template"].create(
            {
                "name": name,
                "detailed_type": "product",
                "uom_id": cls.unit_uom.id,
                "uom_po_id": cls.unit_uom.id,
                "list_price": 1.0,
            }
        )
        product = template.product_variant_id
        if is_elmis_product:
            product.write(
                {
                    "is_elmis_product": True,
                    "elmis_orderable_id": orderable_id,
                    "elmis_product_code": product_code,
                    "elmis_program_ids": [(4, program.id)],
                }
            )
        return product

    @classmethod
    def _create_lot(cls, name, product, lot_id):
        return cls.env["stock.lot"].create(
            {
                "name": name,
                "product_id": product.id,
                "company_id": cls.env.company.id,
                "elmis_lot_id": lot_id,
                "elmis_lot_number": name,
            }
        )

    def _create_line(self, **overrides):
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "shop_id": self.shop.id,
            }
        )
        vals = {
            "order_id": order.id,
            "product_id": self.prescribed_product.id,
            "product_uom_qty": 1,
            "product_uom": self.unit_uom.id,
            "price_unit": 0.0,
        }
        vals.update(overrides)
        return self.env["sale.order.line"].create(vals)

    def test_non_elmis_line_is_unchanged(self):
        line = self._create_line()

        self.assertFalse(line.elmis_product_id)
        self.assertFalse(line.elmis_lot_id)
        self.assertFalse(line.elmis_program_id)

    def test_line_can_store_elmis_product_lot_and_program_selection(self):
        line = self._create_line(
            elmis_product_id=self.elmis_product.id,
            elmis_lot_id=self.elmis_lot.id,
            elmis_program_id=self.program_art.id,
        )

        self.assertEqual(line.elmis_product_id, self.elmis_product)
        self.assertEqual(line.elmis_lot_id, self.elmis_lot)
        self.assertEqual(line.elmis_program_id, self.program_art)
        self.assertEqual(line.product_id, self.prescribed_product)

    def test_elmis_product_selection_requires_elmis_product(self):
        with self.assertRaises(ValidationError):
            self._create_line(elmis_product_id=self.prescribed_product.id)

    def test_elmis_lot_must_belong_to_selected_elmis_product(self):
        with self.assertRaises(ValidationError):
            self._create_line(
                elmis_product_id=self.elmis_product.id,
                elmis_lot_id=self.other_lot.id,
            )

    def test_elmis_lot_requires_elmis_product(self):
        with self.assertRaises(ValidationError):
            self._create_line(elmis_lot_id=self.elmis_lot.id)

    def test_elmis_program_must_belong_to_selected_elmis_product(self):
        with self.assertRaises(ValidationError):
            self._create_line(
                elmis_product_id=self.elmis_product.id,
                elmis_program_id=self.program_em.id,
            )

    def test_marking_non_elmis_line_dispensed_does_not_create_outbox(self):
        line = self._create_line()

        line.write({"dispensed": True})

        self.assertFalse(
            self.env["elmis.outbox"].search(
                [("source_sale_order_line_id", "=", line.id)]
            )
        )

    def test_marking_elmis_line_dispensed_creates_consumed_outbox(self):
        line = self._create_line(
            elmis_product_id=self.elmis_product.id,
            elmis_lot_id=self.elmis_lot.id,
            elmis_program_id=self.program_art.id,
            product_uom_qty=30,
            external_order_uuid="RX-ORDER-001",
        )

        line.write({"dispensed": True})

        outbox = self.env["elmis.outbox"].search(
            [("source_sale_order_line_id", "=", line.id)]
        )
        self.assertEqual(len(outbox), 1)
        self.assertEqual(outbox.transaction_type, "DISPENSE")
        self.assertEqual(outbox.status, "PENDING")
        self.assertEqual(outbox.adjustment_reason, "Consumed")
        self.assertEqual(outbox.facility_code, "A2681-cp")
        self.assertEqual(outbox.program_id, self.program_art)
        self.assertEqual(outbox.elmis_orderable_id, self.elmis_product)
        self.assertEqual(outbox.lot_id, self.elmis_lot)
        self.assertEqual(outbox.quantity, 30)
        self.assertEqual(outbox.uom_id, self.unit_uom)
        self.assertEqual(outbox.prescription_ref, "RX-ORDER-001")

    def test_marking_elmis_line_dispensed_twice_does_not_duplicate_outbox(self):
        line = self._create_line(
            elmis_product_id=self.elmis_product.id,
            elmis_lot_id=self.elmis_lot.id,
            elmis_program_id=self.program_art.id,
        )

        line.write({"dispensed": True})
        line.write({"dispensed": True})

        self.assertEqual(
            self.env["elmis.outbox"].search_count(
                [("source_sale_order_line_id", "=", line.id)]
            ),
            1,
        )

    def test_marking_dispensed_with_elmis_selection_in_same_write_creates_outbox(self):
        line = self._create_line(product_uom_qty=5)

        line.write(
            {
                "elmis_product_id": self.elmis_product.id,
                "elmis_lot_id": self.elmis_lot.id,
                "elmis_program_id": self.program_art.id,
                "dispensed": True,
            }
        )

        outbox = self.env["elmis.outbox"].search(
            [("source_sale_order_line_id", "=", line.id)]
        )
        self.assertEqual(len(outbox), 1)
        self.assertEqual(outbox.quantity, 5)

    def test_marking_prepack_line_dispensed_resolves_parent_elmis_product_and_lot(self):
        line = self._create_line(
            product_id=self.prepack_product.id,
            product_uom=self.prepack_product.uom_id.id,
            product_uom_qty=2,
            dispensing_batch_number=self.prepack_lot.name,
        )

        line.write({"dispensed": True})

        outbox = self.env["elmis.outbox"].search(
            [("source_sale_order_line_id", "=", line.id)]
        )
        self.assertEqual(len(outbox), 1)
        self.assertEqual(outbox.elmis_orderable_id, self.elmis_product)
        self.assertEqual(outbox.lot_id, self.elmis_lot)
        self.assertEqual(outbox.quantity, 60)
        self.assertEqual(outbox.uom_id, self.elmis_product.uom_id)
        self.assertEqual(outbox.consumption_mode, "prepack")
        self.assertEqual(outbox.dispensed_product_id, self.prepack_product)
        self.assertEqual(outbox.dispensed_lot_id, self.prepack_lot)
        self.assertEqual(outbox.dispensed_quantity, 2)
        self.assertEqual(outbox.dispensed_uom_id, self.prepack_product.uom_id)
        self.assertEqual(outbox.source_bulk_product_id, self.elmis_product)
        self.assertEqual(outbox.source_bulk_lot_id, self.elmis_lot)
        self.assertEqual(outbox.prepack_conversion_factor, 30)

    def test_marking_prepack_line_without_source_lot_raises(self):
        untraced_lot = self.env["stock.lot"].create(
            {
                "name": "PACK-LOT-PAR-002",
                "product_id": self.prepack_product.id,
                "company_id": self.env.company.id,
            }
        )
        line = self._create_line(
            product_id=self.prepack_product.id,
            product_uom=self.prepack_product.uom_id.id,
            product_uom_qty=1,
            dispensing_batch_number=untraced_lot.name,
        )

        with self.assertRaises(UserError):
            line.write({"dispensed": True})

    def test_marking_legacy_prepack_line_uses_bulk_product_fallback(self):
        line = self._create_line(
            product_id=self.legacy_prepack_product.id,
            product_uom=self.legacy_prepack_product.uom_id.id,
            product_uom_qty=2,
            dispensing_batch_number=self.legacy_prepack_lot.name,
        )

        line.write({"dispensed": True})

        outbox = self.env["elmis.outbox"].search(
            [("source_sale_order_line_id", "=", line.id)]
        )
        self.assertEqual(len(outbox), 1)
        self.assertEqual(outbox.elmis_orderable_id, self.elmis_product)
        self.assertEqual(outbox.quantity, 30)
        self.assertEqual(outbox.source_bulk_product_id, self.elmis_product)
        self.assertEqual(outbox.source_bulk_lot_id, self.elmis_lot)

    def test_marking_prepack_line_without_parent_elmis_mapping_raises(self):
        line = self._create_line(
            product_id=self.unmapped_prepack_product.id,
            product_uom=self.unmapped_prepack_product.uom_id.id,
            product_uom_qty=1,
            dispensing_batch_number=self.unmapped_prepack_lot.name,
        )

        with self.assertRaises(UserError):
            line.write({"dispensed": True})

    def _create_elmis_line(self, shop, quantity=5):
        line = self._create_line(
            product_id=self.elmis_product.id,
            elmis_product_id=self.elmis_product.id,
            elmis_lot_id=self.elmis_lot.id,
            elmis_program_id=self.program_art.id,
            product_uom_qty=quantity,
        )
        line.order_id.shop_id = shop
        return line

    def _deliver_line(self, line, location):
        """Record a completed delivery for the line from the given location."""
        customer_location = self.env.ref("stock.stock_location_customers")
        self.env["stock.quant"]._update_available_quantity(
            self.elmis_product, location, line.product_uom_qty, lot_id=self.elmis_lot
        )
        move = self.env["stock.move"].create(
            {
                "name": line.name,
                "product_id": self.elmis_product.id,
                "product_uom_qty": line.product_uom_qty,
                "product_uom": self.unit_uom.id,
                "location_id": location.id,
                "location_dest_id": customer_location.id,
                "sale_line_id": line.id,
                "move_line_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.elmis_product.id,
                            "product_uom_id": self.unit_uom.id,
                            "lot_id": self.elmis_lot.id,
                            "qty_done": line.product_uom_qty,
                            "location_id": location.id,
                            "location_dest_id": customer_location.id,
                        },
                    )
                ],
            }
        )
        move._action_confirm(merge=False)
        move._action_done()
        self.assertEqual(move.state, "done")

    def _get_outbox(self, line):
        return self.env["elmis.outbox"].search(
            [("source_sale_order_line_id", "=", line.id)]
        )

    def test_dispense_reports_the_facility_stock_was_delivered_from(self):
        # The shop deliberately disagrees: the completed delivery must win.
        line = self._create_elmis_line(self.shop)
        self._deliver_line(line, self.fast_track_location)

        line.write({"dispensed": True})

        self.assertEqual(self._get_outbox(line).facility_code, "A2681-ft")

    def test_each_facility_reports_its_own_dispenses(self):
        for shop, location, code in (
            (self.shop, self.mirror_location, "A2681-cp"),
            (self.fast_track_shop, self.fast_track_location, "A2681-ft"),
        ):
            line = self._create_elmis_line(shop)
            self._deliver_line(line, location)
            line.write({"dispensed": True})
            self.assertEqual(self._get_outbox(line).facility_code, code)

    def test_dispense_from_shelf_reports_parent_facility(self):
        shelf = self.env["stock.location"].create(
            {
                "name": "Shelf 1",
                "usage": "internal",
                "location_id": self.fast_track_location.id,
            }
        )
        line = self._create_elmis_line(self.shop)
        self._deliver_line(line, shelf)

        line.write({"dispensed": True})

        self.assertEqual(self._get_outbox(line).facility_code, "A2681-ft")

    def test_dispense_without_delivery_reports_shop_facility(self):
        line = self._create_elmis_line(self.fast_track_shop)

        line.write({"dispensed": True})

        self.assertEqual(self._get_outbox(line).facility_code, "A2681-ft")

    def test_unknown_facility_is_never_guessed_between_several(self):
        self.stock_location.elmis_facility_code = False
        unmapped = self.env["stock.location"].create(
            {
                "name": "Unmapped",
                "usage": "internal",
                "location_id": self.stock_location.id,
            }
        )
        self.shop.location_id = unmapped
        line = self._create_elmis_line(self.shop)

        with self.assertRaises(UserError):
            line.write({"dispensed": True})
