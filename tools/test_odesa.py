"""Odesa data regressions. ARAD_PREVIEW73_ROOT optionally selects an unmodified .73 install."""
import json
import os
from pathlib import Path
import posixpath
import re
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'setup' / 'portable'))
from fix_odesa import (
    BASE, BUNKER, BUNKER_HIT, CLIENT, DEFAULTS, EVENT, EXPECTED, HIT, LAUNCHER,
    LEGACY, LIBRARY, LOCALIZATION, REPAIR, SERVER, digest, fix_entry, repair_overlay,
    update_metadata,
)
from assets import Pvf


def metadata():
    return {
        REPAIR: json.dumps({'files': dict(BASE, other='unchanged')}),
        LOCALIZATION: json.dumps({'runtimeHashes': {LIBRARY: BASE[LIBRARY]}}),
        DEFAULTS: json.dumps({'serverFiles': [
            {'name': 'Script.pvf', 'mutable': False, 'sha256': BASE[SERVER]},
            {'name': 'features.ini', 'mutable': True},
        ]}),
    }


class OverlayTests(unittest.TestCase):
    def test_wrong_script_or_unrelated_entry_rejected(self):
        for path in (*EXPECTED, LAUNCHER + 'action/attack.act'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                fix_entry(path, b'not the approved input')

    def test_template_refresh_keeps_player_settings_and_other_pins(self):
        new = {path: 'updated' for path in BASE}
        result = update_metadata(metadata(), new)
        self.assertEqual(json.loads(result[REPAIR])['files'], dict(new, other='unchanged'))
        self.assertEqual(json.loads(result[LOCALIZATION])['runtimeHashes'][LIBRARY], 'updated')
        scripts = json.loads(result[DEFAULTS])['serverFiles']
        self.assertEqual(scripts[0]['sha256'], 'updated')
        self.assertEqual(scripts[1], {'name': 'features.ini', 'mutable': True})

    def test_refuse_stale_or_mutable_script_manifests(self):
        for path in (REPAIR, DEFAULTS, LOCALIZATION):
            files = metadata()
            pin = BASE[LIBRARY if path == LOCALIZATION else SERVER]
            files[path] = files[path].replace(pin, 'unknown')
            with self.assertRaises(ValueError):
                update_metadata(files, BASE)
        files = metadata()
        files[DEFAULTS] = files[DEFAULTS].replace('false', 'true')
        with self.assertRaises(ValueError):
            update_metadata(files, BASE)


@unittest.skipUnless(os.getenv('ARAD_PREVIEW73_ROOT'), 'Set ARAD_PREVIEW73_ROOT for real archive checks')
class InstalledOdesaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(os.environ['ARAD_PREVIEW73_ROOT'])
        cls.raw = {n: (root / n).read_bytes() for n in (*BASE, REPAIR, DEFAULTS, LOCALIZATION)}
        cls.fixed = repair_overlay(Pvf(root / CLIENT), Pvf(root / SERVER), cls.raw)
        # Parse the final packed bytes from scratch, without creating a second install.
        cls.readers = []
        for name in (CLIENT, SERVER):
            with patch.object(Path, 'read_bytes', return_value=cls.fixed[name]):
                cls.readers.append(Pvf(root / name))

    def test_only_four_entries_changed_and_clients_agree(self):
        for name, reader in zip((CLIENT, SERVER), self.readers):
            original, fixed = self.raw[name], self.fixed[name]
            self.assertEqual(len(original), len(fixed))
            pos = 0
            for start, size in sorted((reader.base + reader.entries[k][2], reader.entries[k][0])
                                      for k in EXPECTED):
                self.assertTrue(original[pos:start] == fixed[pos:start])
                self.assertFalse(original[start:start+size] == fixed[start:start+size])
                pos = start + ((size + 3) & ~3)
            self.assertTrue(original[pos:] == fixed[pos:])
        for path in EXPECTED:
            self.assertEqual(self.readers[0].read(path), self.readers[1].read(path))

    def test_all_action_references_exist(self):
        for reader in self.readers:
            for name in (LEGACY, LAUNCHER+'launcher.mob', BUNKER+'bunkertank.mob',
                         BUNKER+'bunkertank.a12legacy.mob'):
                refs = re.findall(rb'`([^`]+?\.act)`', reader.read(name), re.I)
                self.assertGreaterEqual(len(refs), 4)
                for ref in refs:
                    key = posixpath.join(posixpath.dirname(name), ref.decode('ascii').lower())
                    self.assertTrue(key in reader.entries, key)

    def test_damage_can_finish_without_forcing_a_new_attack(self):
        for reader in self.readers:
            for name in (HIT, BUNKER_HIT):
                action = reader.read(name)
                self.assertIn(b'[PARTICLE]', action)
                self.assertNotIn(b'[SET ACTION]', action)
                for tag in (b'TRIGGER', b'BEHAVIOR', b'CHECKUP'):
                    self.assertEqual(action.count(b'['+tag+b']'), action.count(b'[/'+tag+b']'))
            self.assertEqual(reader.read(BUNKER_HIT).count(b'[ADD LAYER]'), 1)
            self.assertEqual(reader.read(EVENT).split(), [b'[ai', b'pattern]', b'[return]', b'-1', b'[/ai', b'pattern]'])
            for prefix in (LAUNCHER, BUNKER):
                self.assertIn(b'[return] 0', reader.read(prefix+'ai/action.ai'))

    def test_all_nine_rooms_keep_original_monster_counts(self):
        for reader in self.readers:
            rooms = {}
            for num, path in re.findall(rb'(?m)^[ \t]*(\d+)\s+`([^`]+)`', reader.read('map/map.lst')):
                if not path.lower().startswith(b'odesa2/'):
                    continue
                room = reader.read('map/' + path.decode('ascii'))
                counts = re.findall(rb'(?m)^[ \t]*(6130[56])\s', room)
                if counts:
                    rooms[int(num)] = len(counts)
            self.assertEqual(rooms, {11111: 3, 11112: 8, 11113: 8, 11114: 5, 11115: 4,
                                     11120: 2, 11121: 3, 11122: 3, 11123: 2})

    def test_metadata_and_client_fingerprint_agree(self):
        pins = json.loads(self.fixed[REPAIR])['files']
        for path in BASE:
            self.assertEqual(pins[path], digest(self.fixed[path]))
        self.assertEqual(self.fixed[LIBRARY].count(bytes.fromhex(pins[CLIENT])), 1)
        self.assertNotIn(bytes.fromhex(BASE[CLIENT]), self.fixed[LIBRARY])
        self.assertEqual(json.loads(self.fixed[LOCALIZATION])['runtimeHashes'][LIBRARY], pins[LIBRARY])
        server = json.loads(self.fixed[DEFAULTS])['serverFiles']
        self.assertEqual([x['sha256'] for x in server if x['name'] == 'Script.pvf'], [pins[SERVER]])


if __name__ == '__main__':
    unittest.main()
