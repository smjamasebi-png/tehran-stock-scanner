import unittest

import numpy as np
import pandas as pd

from data.volume_audit_selection import select_volume_audit_indices


def history(length=140, drift=0.4):
    x = np.arange(length, dtype=float)
    close = 100 + drift * x + 2 * np.sin(x / 4)
    return pd.DataFrame({
        "date": 14000101 + x.astype(int),
        "close": close,
        "high": close + 1.5,
        "low": close - 1.5,
        "volume": 100000 + (x % 9) * 5000,
    })


class VolumeAuditSelectionTests(unittest.TestCase):
    def test_union_includes_technical_and_horizon_leaders_with_a_hard_cap(self):
        rows = []
        for i in range(12):
            rows.append({
                "symbol": f"S{i}", "ins_code": str(i + 1),
                "score": 100 - i, "available_points": 80,
                "_horizon_history": history(drift=0.8 if i >= 8 else -0.2),
            })
        result = select_volume_audit_indices(
            rows, technical_limit=3, horizon_limit=2, max_total=7
        )
        self.assertEqual(result["technical_indices"], [0, 1, 2])
        self.assertLessEqual(len(result["indices"]), 7)
        self.assertTrue(set([0, 1, 2]).issubset(result["indices"]))
        self.assertTrue(set(result["horizon_indices"]).issubset(result["indices"]))
        self.assertEqual(len(result["indices"]), len(set(result["indices"])))

    def test_horizon_selection_does_not_depend_on_unverified_volume(self):
        rows = [
            {"score": 80, "available_points": 80, "_horizon_history": history(drift=0.7),
             "volume_audit_status": "not_audited_volume_rule_excluded"},
            {"score": 70, "available_points": 80, "_horizon_history": history(drift=-0.3),
             "volume_audit_status": "verified"},
        ]
        first = select_volume_audit_indices(rows, technical_limit=1, horizon_limit=1)
        rows[0]["volume_audit_status"] = "verified"
        rows[1]["volume_audit_status"] = "not_audited_volume_rule_excluded"
        second = select_volume_audit_indices(rows, technical_limit=1, horizon_limit=1)
        self.assertEqual(first["indices"], second["indices"])

    def test_empty_and_missing_history_are_safe(self):
        self.assertEqual(select_volume_audit_indices([])["indices"], [])
        rows = [{"score": 90, "available_points": 70, "_horizon_history": None}]
        result = select_volume_audit_indices(rows, technical_limit=1, horizon_limit=5)
        self.assertEqual(result["indices"], [0])
        self.assertEqual(result["horizon_added"], 0)


if __name__ == "__main__":
    unittest.main()
