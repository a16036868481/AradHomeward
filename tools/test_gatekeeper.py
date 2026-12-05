"""The aliased NPC needs dialogue IDs before its four monster conditions."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'setup/portable'))
from fix_gatekeeper import DIALOGUE, MONSTERS, PADDING, legacy_pair, object_integers


class GatekeeperTests(unittest.TestCase):
    def original(self):
        return (b'[type] `[gate keeper]`\r\n[int data]\r\n'
                b'50073\r\n50074\r\n50075\r\n50076\r\n[/int data]\r\n[name] <9::name_6030>\r\n'+PADDING)

    def test_dialogue_is_restored_without_changing_monsters_or_entry_size(self):
        before, after = legacy_pair(self.original())
        self.assertEqual(len(before), len(after))
        self.assertEqual(object_integers(after), DIALOGUE + MONSTERS)
        self.assertEqual(before.split(b'[int data]')[0], after.split(b'[int data]')[0])

    def test_repaired_data_round_trips_to_the_same_supported_states(self):
        before, after = legacy_pair(self.original())
        self.assertEqual(legacy_pair(after), (before, after))

    def test_unknown_conditions_or_missing_padding_are_rejected(self):
        for raw in (self.original().replace(b'50076',b'50077'), self.original().rstrip(), b'[int data]\r\n3650\r\n[/int data]'):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    legacy_pair(raw)


if __name__ == '__main__':
    unittest.main()
