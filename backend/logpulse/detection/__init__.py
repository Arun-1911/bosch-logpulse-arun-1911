"""Anomaly detectors. All run causally: a decision at time t uses only events before t.

Detectors never read labels. Their output is stored in the ``anomalies`` table; only
``logpulse.evaluation`` joins it to ground truth.
"""
