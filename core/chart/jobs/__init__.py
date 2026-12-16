"""Background work that used to run under Dagster, as plain functions.

One process, ``chart-worker`` (:mod:`chart.jobs.worker`), runs them on the
host beside the API: scoring queued prediction requests, pulling a country's
climate when an operator or the recent-month check asks for it, and
rebuilding the seasonal forecast when Copernicus publishes a new issue.
Everything here is ordinary Python that a test can call directly.
"""
