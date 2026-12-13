"""How to report a fault to the people who fix it.

I only put a phone number in here when I am sure it is right. For everyone else
the steps tell the person where to find their own municipality's fault line.
To add a municipality, add a line to MUNICIPALITY_CONTACTS and check it first.
"""

# Verified contact details, keyed by (municipality, category). Empty on purpose
# until someone has checked a number against the municipality's own website.
MUNICIPALITY_CONTACTS: dict[tuple[str, str], str] = {}

ESKOM_PHONE = "08600 37566"

GENERIC = {
    "electricity": [
        "Check your own breaker and your neighbours first, so you know it is not only your house.",
        "If your area buys power from Eskom, phone the Eskom contact centre on "
        + ESKOM_PHONE
        + ". If you buy prepaid power from your municipality, use the faults number on its website or your bill.",
        "Say your street, suburb and meter number. Ask for a reference number and write it down.",
    ],
    "water": [
        "Check with a neighbour that the water is off for them too.",
        "Phone your municipality's water faults line. The number is on your water bill and on its website.",
        "Say your street, suburb and what you see (no water, low pressure, a burst pipe). Ask for a reference number.",
    ],
}
FALLBACK = [
    "Find the faults line for this service on your municipality's website or your bill.",
    "Say your street, suburb and what you see. Ask for a reference number and write it down.",
]


def how_to_report(category: str, municipality: str | None) -> dict:
    """Steps to log a fault, plus a checked phone number when we have one."""
    steps = GENERIC.get(category, FALLBACK)
    phone = MUNICIPALITY_CONTACTS.get((municipality or "", category))
    return {
        "municipality": municipality,
        "steps": steps,
        "phone": phone,
        "eskom_phone": ESKOM_PHONE if category == "electricity" else None,
        "phone_note": None if phone else "No checked number for this municipality yet.",
    }
