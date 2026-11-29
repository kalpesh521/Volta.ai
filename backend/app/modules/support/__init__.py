"""
Help and support: the public "Contact us" form.

    models.py      `SupportRequest`: one row per message, with a short public reference (for example `VLT-7K3QX9`)
    schemas.py     the request body and the receipt returned to the browser
    repository.py  persistence
    service.py     stores the request and queues two emails after commit: one to the support inbox, one to the sender
    router.py      `POST /support/contact` (public, rate limited; a signed-in caller is linked to their account)

Spam control is a hidden honeypot field plus the per-IP rate limit. A bot that fills the honeypot gets a normal-looking
receipt and nothing is stored or emailed, so it learns nothing.
"""
