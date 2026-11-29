# Northstar Desk support policy, v1

Northstar Desk is a fictional SaaS shop that also ships physical welcome kits. This closed-world policy evaluates the next support action only. Classify the request using the matching rule. Return its exact intent code, action code and escalation boolean. Escalation is true only when the rule delegates the case to a specialist.

## Account and login

| Intent | Action | Escalate | Rule |
| --- | --- | --- | --- |
| `password_reset` | `send_reset_link` | false | If the customer forgot their password or it no longer works, can receive mail at the account address, and no more specific sign-in rule applies, send a reset link. |
| `lost_mfa` | `escalate_identity_recovery` | true | If the customer lost their authenticator and has no recovery codes, escalate to identity recovery. |
| `account_takeover` | `escalate_security` | true | If the customer explicitly reports unauthorized account changes or sign-ins, escalate to security. This overrides password and sign-in troubleshooting. |
| `temporary_lockout` | `advise_wait_30_minutes` | false | If the sign-in page says temporary lockout after failed attempts and there is no unauthorized activity, advise waiting 30 minutes. |
| `email_preferences` | `guide_email_preferences` | false | For newsletter subscriptions or marketing email preferences, direct the customer to Account → Email Preferences. |

## Billing and refunds

| Intent | Action | Escalate | Rule |
| --- | --- | --- | --- |
| `duplicate_charge` | `escalate_billing_review` | true | Two settled charges for the same invoice require billing review. Pending authorizations and different invoices are outside this rule. |
| `refund_eligible` | `initiate_refund` | false | Unused purchases qualify for a refund when 14 or fewer calendar days have passed since purchase. |
| `refund_ineligible` | `explain_refund_ineligibility` | false | If a refund request explicitly says the purchase was used or more than 14 calendar days have passed, explain ineligibility. |
| `invoice_copy` | `guide_invoice_download` | false | For a copy of an invoice, direct the customer to Billing → Invoices. |
| `payment_method` | `guide_payment_method_update` | false | For updating a payment method for future payments, direct the customer to Billing → Payment Methods. |

## Technical troubleshooting

| Intent | Action | Escalate | Rule |
| --- | --- | --- | --- |
| `sync_stalled` | `guide_sync_restart` | false | If a desktop sync is stalled and no restart has been attempted, have the customer restart the app and retry sync. |
| `sync_persistent` | `escalate_technical_support` | true | If desktop sync remains stalled after restarting the app and retrying sync, escalate to technical support. |
| `unsupported_browser` | `recommend_supported_browser` | false | If a web-app problem is reported on an explicitly unsupported browser, ask the customer to retry in current Chrome, Edge, Firefox or Safari. |
| `known_incident` | `direct_status_page` | false | If the official status banner already identifies the same active service incident, direct the customer to the status page. |
| `clear_web_cache` | `guide_clear_site_cache` | false | For stale web UI after a release on a supported browser, if the affected site cache was not cleared, guide clearing the site cache and reloading. |

## Product information

| Intent | Action | Escalate | Rule |
| --- | --- | --- | --- |
| `plan_comparison` | `explain_plan_limits` | false | For plan comparisons, explain Starter supports one workspace and Team supports ten. |
| `export_formats` | `list_export_formats` | false | For supported export formats, state that exports are available as CSV and JSON. |
| `trial_duration` | `state_trial_duration` | false | For the self-serve trial duration, state that it lasts seven calendar days. |
| `data_retention` | `state_data_retention` | false | For retention after workspace deletion, state that deleted workspace data is retained for 30 days. |
| `accessibility_docs` | `direct_accessibility_docs` | false | For accessibility documentation, direct the customer to the public Accessibility page. |

## Orders and deliveries

| Intent | Action | Escalate | Rule |
| --- | --- | --- | --- |
| `track_shipment` | `guide_order_tracking` | false | If the order has shipped and there is no delivery dispute, direct the customer to Orders → Track shipment. |
| `change_shipping_address` | `update_shipping_address` | false | For an address change on an explicitly unshipped order, update the shipping address. |
| `change_shipping_address` | `guide_carrier_address_change` | false | For an address change after the order has shipped, direct the customer to the carrier's address-change process. |
| `delivered_not_received` | `escalate_delivery_investigation` | true | If tracking says delivered and the customer has not received the parcel, escalate to a delivery investigation. |
| `cancel_order` | `cancel_unshipped_order` | false | If the customer asks to cancel an explicitly unshipped order, cancel it. |

