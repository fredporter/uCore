"""The reviewed application catalogue.

``manifest`` is the contract and the validator, ``resolver`` decides what this
host can actually offer, and ``installer`` is the only writer of an installed
payload.  The catalogue file itself is ``config/app-catalogue.json`` and is gated
by ``scripts/check_app_catalogue.py``.
"""
