# Copyright (c) 2026 eirros. All rights reserved.
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'trainer'))
from skill_progression import earned_skill_points, parse_skill_point_gains


class SkillProgressionTests(unittest.TestCase):
    def test_default_has_the_early_experience_curve_through_level_sixty(self):
        path = Path(__file__).resolve().parents[1] / 'setup/portable/sp_table.etc'
        gains = parse_skill_point_gains(path.read_text(encoding='utf-8'))
        self.assertEqual(gains, tuple(range(30, 89)))
        self.assertEqual(sum(gains), 3481)

    def test_awards_points_at_thresholds_and_during_a_level(self):
        gains = parse_skill_point_gains('// header\n[sp table]\n1 0\n2 55\n3 55\n[/sp table]\n')
        thresholds = (1000, 2652)
        for exp, expected in ((0, 0), (999, 54), (1000, 55), (1826, 82), (2652, 110), (4000, 110)):
            with self.subTest(exp=exp):
                self.assertEqual(earned_skill_points(exp, thresholds, gains), expected)

    def test_rejects_a_noncontiguous_skill_point_table(self):
        with self.assertRaises(ValueError):
            parse_skill_point_gains('[sp table]\n1 0\n3 55\n[/sp table]')
