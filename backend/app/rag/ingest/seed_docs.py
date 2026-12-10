"""
Seed knowledge-base documents for the demo.
Called from make seed → docker compose exec backend python -m app.rag.ingest.seed_kb
or from the lifespan hook in DEMO_MODE.

SPEC.md section 13: seed data must include product manual, FAQ, return policy.
"""
from __future__ import annotations

SEED_DOCUMENTS = [
    {
        "filename": "product_manual.md",
        "title": "Product Manual",
        "doc_type": "manual",
        "content": """\
# Product Manual — ResolveAI Demo Store

## 1. Setting Up Your Device

Unbox the device and charge it fully before first use (at least 2 hours).
Press and hold the power button for 3 seconds to turn on.
Follow the on-screen setup wizard to connect to Wi-Fi.

## 2. Basic Operations

- **Power on/off**: Hold the power button for 3 seconds.
- **Volume**: Use the side buttons. Long-press to mute.
- **Brightness**: Swipe down from the top and adjust the slider.
- **Screen timeout**: Settings → Display → Screen timeout.

## 3. Troubleshooting

### Device won't turn on
Ensure the device is charged. If the battery is completely drained,
connect to a charger for 15 minutes before pressing the power button.

### Wi-Fi connection drops
Restart the router and the device. Go to Settings → Network → Forget this network,
then reconnect. If the issue persists, contact support.

### Screen unresponsive
Hold Power + Volume Down for 10 seconds to force restart.

## 4. Warranty

The device comes with a 1-year limited warranty covering manufacturing defects.
Physical damage, water damage, and unauthorized modifications are not covered.
Contact support with your order number and proof of purchase.

## 5. Safety

- Do not expose to temperatures above 45°C or below -10°C.
- Keep away from water and high humidity.
- Do not attempt to open or repair the device yourself.
""",
    },
    {
        "filename": "faq.md",
        "title": "Frequently Asked Questions",
        "doc_type": "faq",
        "content": """\
# Frequently Asked Questions

## Orders

**Q: How do I track my order?**
A: Once shipped, you will receive an email with a tracking link.
You can also check the status in My Orders on our website or ask our assistant.

**Q: Can I change my order after placing it?**
A: Orders can be modified within 1 hour of placement if they have not entered processing.
Contact support immediately with your order ID.

**Q: What if my order arrives damaged?**
A: Take photos of the damage and contact support within 48 hours of delivery.
We will arrange a replacement or full refund.

## Payments

**Q: What payment methods do you accept?**
A: We accept all major credit/debit cards, UPI, net banking, and wallets.

**Q: When will my refund be processed?**
A: Refunds are processed within 5-7 business days after we receive the return.
The amount will be credited to your original payment method.

**Q: My payment failed but money was deducted. What do I do?**
A: This is usually a temporary hold that is auto-reversed within 3-5 business days.
If not reversed, contact support with your payment reference number.

## Returns & Replacements

**Q: What is your return policy?**
A: We offer a 30-day return window for most products in original, unused condition.
Electronics must be in sealed original packaging unless defective.

**Q: How do I initiate a return?**
A: Go to My Orders, select the order, and click Return/Replace.
Our logistics partner will schedule a pickup within 2 business days.

**Q: Can I exchange a product for a different size or colour?**
A: Yes, for eligible products. Use the Replace option in My Orders.

## Account

**Q: How do I reset my password?**
A: Click Forgot Password on the login page and follow the email instructions.

**Q: How do I update my delivery address?**
A: Go to Account → Addresses to manage saved addresses.
For an order that has not shipped, contact support within 72 hours of placing it to change the address.
""",
    },
    {
        "filename": "return_policy.md",
        "title": "Return and Refund Policy",
        "doc_type": "policy",
        "content": """\
# Return and Refund Policy

Effective date: 1 January 2026

## 1. Eligibility

Products are eligible for return within **30 days** of delivery if they are:
- In original, unused condition with all tags and accessories.
- In original packaging (sealed, for electronics).
- Accompanied by proof of purchase (order ID or invoice).

**Non-returnable items**: digital downloads, perishables, customised products,
intimate apparel, and items marked "Final Sale".

## 2. Defective or Damaged Products

If you receive a defective or damaged product, report it within **48 hours** of delivery.
We will offer a free replacement or full refund including original shipping charges.
Evidence (photos/video) may be requested.

## 3. Return Process

1. Initiate a return via My Orders or by contacting support.
2. Our logistics partner will schedule a pickup within 2 business days.
3. Once we receive and inspect the item (3-5 business days), we will process your refund.

## 4. Refunds

Refunds are credited to your original payment method:
- Credit/debit card: 5-7 business days after approval.
- UPI / wallets: 3-5 business days after approval.
- Bank transfer: 7-10 business days after approval.

Shipping charges are non-refundable unless the return is due to our error.

## 5. Exchanges

Exchanges are available for size or colour variants of the same product,
subject to stock availability. Use the Replace option in My Orders.

## 6. Warranty Returns

Products under manufacturer warranty should be serviced through the
authorised service centre. Contact support for guidance.

## 7. Contact

For all return and refund queries, contact our support team with your order ID.
Response time: within 1 business day.
""",
    },
    {
        "filename": "shipping_policy.md",
        "title": "Shipping Policy",
        "doc_type": "policy",
        "content": """\
# Shipping Policy

## Delivery Timelines

| Order type          | Standard  | Express  |
|---------------------|-----------|----------|
| Metro cities        | 2-4 days  | Next day |
| Tier-2 cities       | 3-5 days  | 2 days   |
| Remote areas        | 5-8 days  | 3-4 days |

Timelines are business days and start after order confirmation.

## Shipping Charges

- Orders above ₹499: Free standard shipping.
- Orders below ₹499: ₹49 shipping charge.
- Express shipping: ₹99 for all orders.

## Tracking

You will receive an SMS and email with the tracking number once your order ships.
Use the carrier's website or our order-tracking page to check status.

## Failed Delivery

If delivery fails after three attempts, the package is returned to us.
We will contact you to rebook delivery or issue a refund (minus shipping charges).

## International Shipping

Currently we ship within India only. International shipping is coming soon.
""",
    },
    {
        "filename": "warranty_policy.md",
        "title": "Warranty Policy",
        "doc_type": "policy",
        "content": """\
# Warranty Policy

## Coverage

Most electronics and wearables include a manufacturer warranty of 6 to 24 months.
The warranty period for each product is shown on its product page and invoice.
Warranty covers manufacturing defects under normal use.

## Exclusions

The warranty does not cover:
- Physical damage, cracks, or broken screens.
- Water or liquid damage.
- Damage from unauthorised repair or modification.
- Normal wear and tear (for example, worn straps or scratched cases).

## Claiming Warranty

1. Contact support with your order ID and a description of the defect.
2. Provide photos or a short video where possible.
3. We will arrange inspection at an authorised service centre or a replacement.

Consumables such as yoga mats, phone cases, and sleeves carry no warranty.
""",
    },
    {
        "filename": "cancellation_policy.md",
        "title": "Cancellation Policy",
        "doc_type": "policy",
        "content": """\
# Cancellation Policy

## When You Can Cancel

You can cancel an order free of charge within **72 hours** of placing it,
as long as it has not shipped. Once an order is shipped, it cannot be cancelled;
please wait for delivery and then request a return.

## How to Cancel

Contact support with your order ID and ask to cancel.
If the order is still in confirmed or processing status, we will cancel it immediately.
Any amount already paid is refunded to the original payment method.

## After Cancellation

Cancelled orders cannot be reinstated. You are welcome to place a new order.
Refunds for cancelled orders follow the standard refund timelines.
""",
    },
    {
        "filename": "address_change_policy.md",
        "title": "Address Change Policy",
        "doc_type": "policy",
        "content": """\
# Address Change Policy

## Before Shipping

You can change the delivery address of an order within **72 hours** of placing it,
provided the order has not shipped. Contact support with your order ID and the
full new address (street, city, state, and postal code).

## After Shipping

Once an order has shipped, the address cannot be changed. You may contact the
carrier to request a redirect where available, or wait for delivery and arrange
a return.

## Accuracy

Please double-check the postal code and landmark. Addresses with an invalid
postal code may be rejected by the carrier.
""",
    },
    {
        "filename": "product_catalog.md",
        "title": "Product Catalog",
        "doc_type": "faq",
        "content": """\
# Product Catalog

## Electronics and Computers
- 4K Monitor 27 inch — computers — 24-month warranty.
- Mechanical Keyboard — computers — 24-month warranty.
- Gaming Mouse — computers — 24-month warranty.
- USB-C Hub 7-in-1 — computers — 12-month warranty.

## Audio and Wearables
- Smartwatch Pro — wearables — 12-month warranty.
- Fitness Band — wearables — 12-month warranty.
- Wireless Earbuds — audio — 6-month warranty.
- Bluetooth Speaker — audio — 12-month warranty.

## Home and Kitchen
- Electric Kettle — home — 12-month warranty.
- Air Fryer 4L — home — 12-month warranty.
- Coffee Maker — home — 12-month warranty.
- Smart Bulb 4-Pack — home — 12-month warranty.
- Desk Lamp — home — 12-month warranty.
- Ceramic Dinner Set — home — no warranty.

## Accessories and Apparel
- Power Bank 20000mAh — accessories — 12-month warranty.
- Laptop Stand — accessories — 6-month warranty.
- Everyday Backpack — accessories — 6-month warranty.
- Phone Case — accessories — no warranty.
- Tablet Sleeve — accessories — no warranty.
- Running Shoes — apparel — 3-month warranty.
- Yoga Mat — fitness — no warranty.
""",
    },
]

