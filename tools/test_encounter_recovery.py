"""Closed branches, legal transitions and unchanged actor-specific actions.

Set ARAD_GAME87 and ARAD_GAME88 to two installations or their data roots.
"""
import os
from pathlib import Path
import re
import unittest

from test_encounters import linked, mapped, mob_index, normalized, section, strings
import fix_encounter_recovery as fix
from pvf_overlay import sync_pin


def choices(data):
    """Only control labels and an idle fallback may differ."""
    tokens = re.sub(rb'\[/?think\]|\[/?ai pattern\]|\[false\]|\[return\]\s*-1\b',
                    b' ', fix.clean(data), flags=re.I)
    return tokens.split()


class EncounterRecovery(unittest.TestCase):
    def test_preserve_label_order_and_nested_assignment(self):
        for text in (b'[think] [false] [return] 7 [true] [return] 4 [/think]',
                     b'[think] [void] [think] [true] [return] 5 [false] [return] -1 [/think] [/think]'):
            self.assertEqual(fix.finish_branches(text), text)

    def test_fill_idle_path_only_once(self):
        for end in (b'[false] ', b''):
            text = b'[think] [true] [return] 6 ' + end + b'[/think]'
            result = fix.finish_branches(text)
            self.assertEqual(choices(text), choices(result))
            self.assertEqual(result.count(b'[false] [return] -1'), 1)
            self.assertEqual(fix.finish_branches(result), result)

    def test_unsafe_edits_rejected(self):
        for bad in (b'[think]', b'[/think]', b'[true]', b'[think] [true] [true] [/think]'):
            with self.assertRaises(ValueError):
                fix.finish_branches(bad)
        with self.assertRaises(ValueError):
            fix.repair(fix.BURROW, b'unknown revision')

    @unittest.skipUnless(os.getenv('ARAD_GAME87') and os.getenv('ARAD_GAME88'), 'requires .87 and .88 data')
    def test_shipping_files(self):
        prior, current = (Path(os.environ['ARAD_GAME'+v]) for v in ('87', '88'))
        with mapped(prior/fix.CLIENT) as old, mapped(current/fix.CLIENT) as pv:
            self.assertEqual(fix.digest(old.data), fix.BASE[fix.CLIENT])
            self.assertEqual((current/fix.LIBRARY).read_bytes(),
                             sync_pin((prior/fix.LIBRARY).read_bytes(), fix.digest(pv.data), fix.BASE))
            self.assertEqual(old.entries.keys(), pv.entries.keys())
            changes = fix.edits(old)
            self.assertEqual(len(changes), 52)
            self.assertEqual({k for k in old.entries if old.entries[k] != pv.entries[k]
                              and old.read(k) != pv.read(k)}, set(changes))
            for path, (before, after) in changes.items():
                self.assertEqual(pv.read(path), after, path)
                if path.endswith('.ai'):
                    self.assertEqual(choices(before), choices(after), path)
                    text = normalized(pv, path)
                    self.assertEqual(text.count('[ai pattern]'), 1, path)
                    self.assertEqual(text.count('[/ai pattern]'), 1, path)
                    self.assertEqual(text.count('[think]'), text.count('[/think]'), path)
                    self.assertNotRegex(text, r'\[(?:true|false)\]\s*\[/think\]')
            actors = mob_index(pv)
            for actor, target in ((61146, 1), (61143, 8)):
                profile = actors[actor]
                actions = strings(section(normalized(pv, profile), 'attack action'))
                source = linked(pv, profile, actions[6])
                next_action = normalized(pv, linked(pv, profile, actions[target]))
                self.assertRegex(normalized(pv, source), rf'\[set action\]\s+\[attack\]\s+{target}\s+\[now\]')
                if actor == 61146:
                    self.assertIn('[remove category] 24', next_action)
                else:
                    self.assertEqual(old.read(source), pv.read(source))


if __name__ == '__main__':
    unittest.main()
