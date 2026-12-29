import json
import uuid
from datetime import datetime, timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.float_utils import float_is_zero


class ElmisOutbox(models.Model):
    _name = "elmis.outbox"
    _description = "eLMIS Outbox Event"
    _order = "created_at desc, id desc"

    message_id = fields.Char(
        required=True,
        readonly=True,
        copy=False,
        default=lambda self: str(uuid.uuid4()),
        help="Stable idempotency key for this eLMIS transaction.",
    )
    transaction_type = fields.Selection(
        [
            ("DISPENSE", "Dispense"),
            ("ADJUSTMENT", "Adjustment"),
            ("PREPACK", "Prepack"),
            ("EMERGENCY", "Emergency"),
        ],
        required=True,
        default="DISPENSE",
        index=True,
    )
    facility_code = fields.Char(
        string="eLMIS Facility Code",
        required=True,
        index=True,
    )
    program_id = fields.Many2one(
        "elmis.program",
        string="eLMIS Program",
        required=True,
        index=True,
    )
    elmis_orderable_id = fields.Many2one(
        "product.product",
        string="eLMIS Orderable",
        required=True,
        index=True,
        domain=[("is_elmis_product", "=", True)],
    )
    lot_id = fields.Many2one(
        "stock.lot",
        string="Lot",
        index=True,
    )
    source_sale_order_line_id = fields.Many2one(
        "sale.order.line",
        string="Source Sale Order Line",
        index=True,
        copy=False,
        readonly=True,
        help="Dispensing line that produced this outbox event.",
    )
    source_stock_scrap_id = fields.Many2one(
        "stock.scrap",
        string="Source Scrap",
        index=True,
        copy=False,
        readonly=True,
        help="Move to unserviceable record that produced this outbox event.",
    )
    stock_scrap_side = fields.Selection(
        [
            ("source", "Source Debit"),
            ("destination", "Destination Credit"),
        ],
        string="Stock Scrap Side",
        index=True,
        copy=False,
        readonly=True,
        help="Side of a move to unserviceable represented by this outbox event.",
    )
    source_stock_move_id = fields.Many2one(
        "stock.move",
        string="Source Stock Move",
        index=True,
        copy=False,
        readonly=True,
        help="Inventory adjustment move that produced this outbox event.",
    )
    source_stock_move_line_id = fields.Many2one(
        "stock.move.line",
        string="Source Stock Move Line",
        index=True,
        copy=False,
        readonly=True,
        help="Internal stock movement line that produced this outbox event.",
    )
    stock_move_line_side = fields.Selection(
        [
            ("source", "Source Debit"),
            ("destination", "Destination Credit"),
        ],
        string="Stock Move Line Side",
        index=True,
        copy=False,
        readonly=True,
        help="Side of an internal stock movement represented by this outbox event.",
    )
    event_source_label = fields.Char(
        string="Event Source",
        compute="_compute_event_source_display",
        help="Human-readable workflow that produced this outbox event.",
    )
    movement_side_label = fields.Char(
        string="Movement Side",
        compute="_compute_event_source_display",
        help="Human-readable debit/credit side for movement-based events.",
    )
    consumption_mode = fields.Selection(
        [
            ("direct", "Direct"),
            ("prepack", "Prepack Conversion"),
        ],
        required=True,
        default="direct",
        readonly=True,
        copy=False,
        help="Indicates whether this outbox row came directly from bulk stock or from a prepack conversion.",
    )
    dispensed_product_id = fields.Many2one(
        "product.product",
        string="Dispensed Product",
        index=True,
        copy=False,
        readonly=True,
        help="Actual Odoo product dispensed to the patient.",
    )
    dispensed_lot_id = fields.Many2one(
        "stock.lot",
        string="Dispensed Lot",
        index=True,
        copy=False,
        readonly=True,
        help="Actual Odoo lot selected for the dispensed product.",
    )
    dispensed_quantity = fields.Float(
        string="Dispensed Quantity",
        digits=(16, 4),
        copy=False,
        readonly=True,
        help="Quantity dispensed in the original Odoo product/UoM before any prepack conversion.",
    )
    dispensed_uom_id = fields.Many2one(
        "uom.uom",
        string="Dispensed UoM",
        copy=False,
        readonly=True,
    )
    source_bulk_product_id = fields.Many2one(
        "product.product",
        string="Source Bulk Product",
        index=True,
        copy=False,
        readonly=True,
        help="Bulk Odoo product consumed to create the dispensed prepack, when applicable.",
    )
    source_bulk_lot_id = fields.Many2one(
        "stock.lot",
        string="Source Bulk Lot",
        index=True,
        copy=False,
        readonly=True,
        help="Source bulk lot consumed to create the dispensed prepack, when applicable.",
    )
    prepack_conversion_factor = fields.Float(
        string="Prepack Conversion Factor",
        digits=(16, 4),
        copy=False,
        readonly=True,
        help="Number of bulk units represented by one dispensed prepack unit.",
    )
    quantity = fields.Float(required=True, digits=(16, 4))
    uom_id = fields.Many2one("uom.uom", string="Unit of Measure", required=True)
    transaction_date = fields.Datetime(
        required=True,
        default=fields.Datetime.now,
        help="Actual event time, not delivery time.",
    )
    prescription_ref = fields.Char(index=True)
    adjustment_reason = fields.Char(
        help="eLMIS stock card line item reason name. Dispenses default to Consumed.",
    )
    status = fields.Selection(
        [
            ("PENDING", "Pending"),
            ("SENT", "Sent"),
            ("DELIVERED", "Delivered"),
            ("FAILED", "Failed"),
            ("DLQ", "Dead Letter"),
        ],
        required=True,
        default="PENDING",
        index=True,
    )
    created_at = fields.Datetime(required=True, readonly=True, default=fields.Datetime.now)
    sent_at = fields.Datetime(readonly=True)
    delivered_at = fields.Datetime(readonly=True)
    error_message = fields.Text(readonly=True)
    attempt_count = fields.Integer(default=0, readonly=True)

    _sql_constraints = [
        (
            "message_id_unique",
            "UNIQUE(message_id)",
            "Each eLMIS outbox message must have a unique message id.",
        ),
        (
            "source_sale_order_line_id_unique",
            "UNIQUE(source_sale_order_line_id)",
            "Each sale order line can create only one eLMIS outbox event.",
        ),
        (
            "source_stock_scrap_side_unique",
            "UNIQUE(source_stock_scrap_id, stock_scrap_side)",
            "Each stock scrap side can create only one eLMIS outbox event.",
        ),
        (
            "source_stock_move_id_unique",
            "UNIQUE(source_stock_move_id)",
            "Each stock move can create only one eLMIS outbox event.",
        ),
        (
            "source_stock_move_line_side_unique",
            "UNIQUE(source_stock_move_line_id, stock_move_line_side)",
            "Each stock move line side can create only one eLMIS outbox event.",
        ),
    ]

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("message_id"):
                vals["message_id"] = str(uuid.uuid4())
            if vals.get("transaction_type") == "DISPENSE" and not vals.get("adjustment_reason"):
                vals["adjustment_reason"] = "Consumed"
        return super().create(vals_list)

    @api.depends(
        "transaction_type",
        "source_sale_order_line_id",
        "source_stock_scrap_id",
        "source_stock_move_id",
        "source_stock_move_line_id",
        "stock_scrap_side",
        "stock_move_line_side",
    )
    def _compute_event_source_display(self):
        side_labels = {
            "source": _("Source Debit"),
            "destination": _("Destination Credit"),
        }
        for event in self:
            if event.source_sale_order_line_id:
                event.event_source_label = _("Dispense")
            elif event.source_stock_scrap_id:
                event.event_source_label = _("Move to Unserviceable")
            elif event.source_stock_move_line_id:
                event.event_source_label = _("Internal Transfer")
            elif event.source_stock_move_id:
                event.event_source_label = _("Inventory Adjustment")
            elif event.transaction_type == "DISPENSE":
                event.event_source_label = _("Dispense")
            elif event.transaction_type == "ADJUSTMENT":
                event.event_source_label = _("Adjustment")
            else:
                event.event_source_label = _("Other")

            side = event.stock_scrap_side or event.stock_move_line_side
            event.movement_side_label = side_labels.get(side)

    def init(self):
        self.env.cr.execute(
            """
            ALTER TABLE elmis_outbox
            DROP CONSTRAINT IF EXISTS elmis_outbox_source_stock_scrap_id_unique
            """
        )

    def unlink(self):
        raise UserError(_("eLMIS outbox records are permanent and cannot be deleted."))

    def aggregate_consumption(self, include_prescription_ref=False):
        aggregates = {}
        ordered_events = self.sorted(
            key=lambda event: (
                event.facility_code or "",
                event.program_id.id or 0,
                event.elmis_orderable_id.id or 0,
                event.lot_id.id or 0,
                event._get_public_occurred_date() or "",
                event.prescription_ref or "",
                event.id,
            )
        )

        for event in ordered_events:
            key = (
                event.facility_code,
                event.program_id.id,
                event.elmis_orderable_id.id,
                event.lot_id.id or False,
                event._get_public_occurred_date(),
                event.prescription_ref if include_prescription_ref else False,
                event.adjustment_reason or False,
            )
            aggregate = aggregates.setdefault(
                key,
                {
                    "facility_code": event.facility_code,
                    "program_id": event.program_id.id,
                    "elmis_orderable_id": event.elmis_orderable_id.id,
                    "lot_id": event.lot_id.id or False,
                    "occurred_date": event._get_public_occurred_date(),
                    "prescription_ref": event.prescription_ref
                    if include_prescription_ref
                    else False,
                    "adjustment_reason": event.adjustment_reason or False,
                    "quantity": 0.0,
                    "dispensed_quantity": 0.0,
                    "event_ids": [],
                    "message_ids": [],
                    "prepack_event_count": 0,
                },
            )
            aggregate["quantity"] += event.quantity or 0.0
            aggregate["dispensed_quantity"] += event.dispensed_quantity or event.quantity or 0.0
            aggregate["event_ids"].append(event.id)
            aggregate["message_ids"].append(event.message_id)
            if event.consumption_mode == "prepack":
                aggregate["prepack_event_count"] += 1

        return list(aggregates.values())

    @api.model
    def drain_pending_to_elmis(self, limit=50):
        events = self._get_retryable_submission_batch(limit=limit)
        result = events.submit_to_elmis()
        result["selected"] = len(events)
        return result

    @api.model
    def _get_retryable_submission_batch(self, limit=50):
        limit = max(int(limit or 50), 1)
        self.env.cr.execute(
            """
            SELECT id
              FROM elmis_outbox
             WHERE status IN ('PENDING', 'FAILED')
             ORDER BY created_at ASC, id ASC
             LIMIT %s
             FOR UPDATE SKIP LOCKED
            """,
            [limit],
        )
        return self.sudo().browse([row[0] for row in self.env.cr.fetchall()])

    @api.model
    def drain_all_retryable_to_elmis(self, batch_limit=50):
        aggregate = {
            "selected": 0,
            "processed": 0,
            "delivered": 0,
            "failed": 0,
            "skipped": 0,
        }
        batch_limit = max(int(batch_limit or 50), 1)

        while True:
            result = self.drain_pending_to_elmis(limit=batch_limit)
            for key in aggregate:
                aggregate[key] += result.get(key, 0)

            if result.get("failed"):
                break
            if result.get("selected", 0) < batch_limit:
                break

        return aggregate

    @api.model
    def _cron_drain_pending_to_elmis(self):
        limit = int(
            self.env["elmis.inventory.sync"]._get_config_param(
                "outbox_batch_limit", "50"
            )
            or 50
        )
        return self.drain_pending_to_elmis(limit=limit)

    @api.model
    def action_drain_pending_to_elmis(self):
        result = self.drain_pending_to_elmis()
        return self._get_submission_notification(result)

    def action_submit_to_elmis(self):
        result = self.submit_to_elmis()
        return self._get_submission_notification(result)

    def action_mark_dlq(self):
        candidates = self.filtered(lambda event: event.status in ("FAILED", "PENDING", "SENT"))
        candidates.write({"status": "DLQ"})
        return self._get_status_notification(
            _("Moved %(count)s eLMIS outbox event(s) to dead letter.")
            % {"count": len(candidates)}
        )

    def action_reset_to_pending(self):
        candidates = self.filtered(lambda event: event.status in ("FAILED", "DLQ", "SENT"))
        candidates.write(
            {
                "status": "PENDING",
                "error_message": False,
            }
        )
        return self._get_status_notification(
            _("Reopened %(count)s eLMIS outbox event(s) for retry.")
            % {"count": len(candidates)}
        )

    @api.model
    def get_stuck_sent_events(self, limit=None):
        cutoff = self._get_stuck_sent_cutoff()
        return self.sudo().search(
            [
                ("status", "=", "SENT"),
                "|",
                ("sent_at", "=", False),
                ("sent_at", "<=", cutoff),
            ],
            order="sent_at asc, created_at asc, id asc",
            limit=limit,
        )

    @api.model
    def _get_stuck_sent_cutoff(self):
        stale_after_minutes = int(
            self.env["elmis.inventory.sync"]._get_config_param(
                "sent_stale_after_minutes", "30"
            )
            or 30
        )
        stale_after_minutes = max(stale_after_minutes, 1)
        return fields.Datetime.now() - timedelta(minutes=stale_after_minutes)

    def submit_to_elmis(self):
        result = {
            "processed": 0,
            "delivered": 0,
            "failed": 0,
            "skipped": 0,
        }
        locked_events = self._lock_submission_records()
        locked_ids = set(locked_events.ids)
        result["skipped"] += len(self) - len(locked_events)

        for event in self.filtered(lambda item: item.id in locked_ids):
            if event.status not in ("PENDING", "FAILED"):
                result["skipped"] += 1
                continue

            result["processed"] += 1
            if event._submit_one_to_elmis():
                result["delivered"] += 1
            else:
                result["failed"] += 1
        return result

    def _lock_submission_records(self):
        if not self:
            return self
        self.env.cr.execute(
            """
            SELECT id
              FROM elmis_outbox
             WHERE id = ANY(%s)
             FOR UPDATE SKIP LOCKED
            """,
            [self.ids],
        )
        locked_ids = [row[0] for row in self.env.cr.fetchall()]
        locked_events = self.browse(locked_ids)
        locked_events.invalidate_recordset(["status", "attempt_count"])
        return locked_events

    @api.model
    def _get_submission_notification(self, result):
        message = _(
            "Processed %(processed)s eLMIS outbox event(s): %(delivered)s delivered, "
            "%(failed)s failed, %(skipped)s skipped."
        ) % result
        return self._get_status_notification(
            message,
            notification_type="success" if not result.get("failed") else "warning",
            sticky=bool(result.get("failed")),
        )

    @api.model
    def _get_status_notification(self, message, notification_type="success", sticky=False):
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("eLMIS Outbox Submission"),
                "message": message,
                "type": notification_type,
                "sticky": sticky,
            },
        }

    @api.model
    def get_health_summary(self):
        counts = {
            "pending": 0,
            "sent": 0,
            "delivered": 0,
            "failed": 0,
            "dlq": 0,
            "retryable": 0,
            "stuck_sent": 0,
        }
        for group in self.read_group([], ["status"], ["status"]):
            key = (group.get("status") or "").lower()
            if key in counts:
                counts[key] = group["status_count"]
        counts["retryable"] = counts["pending"] + counts["failed"]
        stuck_sent = self.get_stuck_sent_events(limit=1)
        if stuck_sent:
            counts["stuck_sent"] = self.search_count(
                [
                    ("status", "=", "SENT"),
                    "|",
                    ("sent_at", "=", False),
                    ("sent_at", "<=", self._get_stuck_sent_cutoff()),
                ]
            )

        oldest_retryable = self.search(
            [("status", "in", ("PENDING", "FAILED"))],
            order="created_at asc, id asc",
            limit=1,
        )
        last_delivered = self.search(
            [("status", "=", "DELIVERED"), ("delivered_at", "!=", False)],
            order="delivered_at desc, id desc",
            limit=1,
        )
        last_failed = self.search(
            [("status", "=", "FAILED")],
            order="write_date desc, id desc",
            limit=1,
        )

        oldest_created_at = oldest_retryable.created_at if oldest_retryable else False
        return {
            **counts,
            "oldest_retryable_at": self._datetime_to_iso(oldest_created_at),
            "oldest_retryable_age_seconds": self._age_seconds(oldest_created_at),
            "oldest_stuck_sent_at": self._datetime_to_iso(stuck_sent.sent_at),
            "oldest_stuck_sent_age_seconds": self._age_seconds(stuck_sent.sent_at),
            "last_delivered_at": self._datetime_to_iso(last_delivered.delivered_at),
            "last_error": last_failed.error_message if last_failed else False,
        }

    @api.model
    def _age_seconds(self, value):
        if not value:
            return False
        value = fields.Datetime.to_datetime(value)
        now = fields.Datetime.to_datetime(fields.Datetime.now())
        return max(int((now - value).total_seconds()), 0)

    @api.model
    def _datetime_to_iso(self, value):
        if not value:
            return False
        value = fields.Datetime.to_datetime(value)
        if isinstance(value, datetime):
            return value.isoformat() + "Z"
        return False

    def _submit_one_to_elmis(self):
        self.ensure_one()
        try:
            self.write(
                {
                    "status": "SENT",
                    "sent_at": fields.Datetime.now(),
                    "attempt_count": self.attempt_count + 1,
                    "error_message": False,
                }
            )
            self._post_stock_event()
        except Exception as exc:
            self.write(
                {
                    "status": "FAILED",
                    "error_message": str(exc),
                }
            )
            return False

        self.write(
            {
                "status": "DELIVERED",
                "delivered_at": fields.Datetime.now(),
                "error_message": False,
            }
        )
        return True

    def _post_stock_event(self):
        """Submit through the standard endpoint, which identifies records by UUID.

        ``public/stockEvents`` looks lots up by code alone and fails with HTTP 500
        when several eLMIS products share a lot code.
        """
        self.ensure_one()
        sync_service = self.env["elmis.inventory.sync"]
        params = sync_service._get_elmis_config()
        token = params["api_token"] or sync_service._get_elmis_access_token(params)
        facility = self._get_elmis_facility(params["base_url"], token)
        reason_id = self._get_elmis_reason_id(params["base_url"], token, facility)
        payload = json.dumps(
            self.to_stock_event_payload(facility["id"], reason_id)
        ).encode("utf-8")

        return sync_service._elmis_request_json(
            params["base_url"],
            "stockEvents",
            method="POST",
            headers={
                "Authorization": "Bearer %s" % token,
                "Content-Type": "application/json",
            },
            data=payload,
        )

    def _get_elmis_facility(self, base_url, token):
        self.ensure_one()
        sync_service = self.env["elmis.inventory.sync"]
        response = sync_service._elmis_get_json(
            base_url, "facilities/full", token, {"code": self.facility_code, "size": 100}
        )
        # The code filter may return partial matches; never post to one of those.
        matches = [
            facility
            for facility in sync_service._extract_page_content(response)
            if facility.get("code") == self.facility_code
        ]
        if len(matches) != 1:
            raise UserError(
                _("Expected one eLMIS facility with code %(code)s but found %(count)s.")
                % {"code": self.facility_code, "count": len(matches)}
            )
        return matches[0]

    def _get_elmis_reason_id(self, base_url, token, facility):
        self.ensure_one()
        sync_service = self.env["elmis.inventory.sync"]
        reason_name = self.adjustment_reason or "Consumed"
        response = sync_service._elmis_get_json(
            base_url,
            "validReasons",
            token,
            {
                "program": self._get_elmis_program_id(),
                "facilityType": (facility.get("type") or {}).get("id"),
            },
        )
        reasons = [
            assignment.get("reason") or {}
            for assignment in sync_service._extract_page_content(response)
        ]
        reason_ids = {
            reason.get("id") for reason in reasons if reason.get("name") == reason_name
        }
        if len(reason_ids) != 1:
            raise UserError(
                _(
                    "Expected one valid eLMIS reason named %(reason)s for facility "
                    "%(facility)s and program %(program)s but found %(count)s."
                )
                % {
                    "reason": reason_name,
                    "facility": self.facility_code,
                    "program": self.program_id.code,
                    "count": len(reason_ids),
                }
            )
        return reason_ids.pop()

    def _get_elmis_program_id(self):
        self.ensure_one()
        if not self.program_id.elmis_program_id:
            raise UserError(_("Outbox event is missing an eLMIS program ID."))
        return self.program_id.elmis_program_id

    def to_stock_event_payload(self, facility_id, reason_id):
        self.ensure_one()
        orderable_id = self.elmis_orderable_id.elmis_orderable_id
        if not orderable_id:
            raise UserError(_("Outbox event is missing an eLMIS orderable ID."))

        line_item = {
            "orderableId": orderable_id,
            "occurredDate": self._get_public_occurred_date(),
            "quantity": self._get_public_quantity(),
            "reasonId": reason_id,
        }
        if self.lot_id:
            if not self.lot_id.elmis_lot_id:
                raise UserError(
                    _("Lot %(lot)s is missing its eLMIS lot ID.")
                    % {"lot": self.lot_id.name}
                )
            line_item["lotId"] = self.lot_id.elmis_lot_id

        return {
            "facilityId": facility_id,
            "programId": self._get_elmis_program_id(),
            "signature": "Odoo",
            "documentNumber": self.prescription_ref or self.message_id,
            "active": True,
            "lineItems": [line_item],
        }

    def _get_public_occurred_date(self):
        self.ensure_one()
        transaction_date = fields.Datetime.to_datetime(self.transaction_date)
        return fields.Date.to_string(transaction_date.date())

    def _get_public_quantity(self):
        self.ensure_one()
        rounded_quantity = int(round(self.quantity))
        if not float_is_zero(self.quantity - rounded_quantity, precision_digits=6):
            raise UserError(_("eLMIS stock events require whole-number quantities."))
        return rounded_quantity
