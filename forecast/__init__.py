"""Outage forecasting experiment. NOT part of the live site.

This package is a separate, post-v1 track. Nothing in `app/` imports it, it is not copied into
the Docker image, and it changes no page, endpoint or database table. Until the site has real
outage history, everything here runs on SYNTHETIC data made up by `forecast.data`.
"""

SYNTHETIC_WARNING = (
    "SYNTHETIC DATA. These outages were made up by a random generator, not recorded anywhere. "
    "The numbers below show that the code works and how a method behaves on a pattern I planted. "
    "They say nothing about how well real outages can be predicted."
)
