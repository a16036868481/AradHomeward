"""Voucher data, interrupted builds and unknown resource rejection."""
import copy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'setup/portable'))
import fix_skill_style_vouchers as fix

VOUCHER = (b'[name] <13::name_821>\r\n[name2] <13::name2_821>\r\n[explain]\r\n'
           b'<13::explain_821>\r\n[grade] 1\r\n[attach type] `[trade]`\r\n[rarity] 2\r\n'
           b'[usable job]\r\n`[all]`\r\n[/usable job]\r\n[minimum level] 1\r\n\r\n'
           b'[icon] `Item/stackable/cash.img` 138\r\n\r\n[stackable type] `[etc]` 0\r\n\r\n'
           b'[move wav] `SCRAP_TOUCH`\r\n\r\n\r\n\r\n\r\n\r\n')


class SkillStyleVoucherTests(unittest.TestCase):
    def test_one_unlock_reward_and_existing_metadata_preserved(self):
        updated = fix.voucher_script(VOUCHER)
        self.assertEqual(updated[:-len(fix.REWARD)].replace(fix.NEW_TYPE, fix.OLD_TYPE), VOUCHER)
        self.assertEqual(updated.count(b'821 1 1'), 1)
        self.assertEqual(fix.voucher_script(updated), updated)

    def test_unknown_voucher_is_rejected(self):
        for bad in (VOUCHER.replace(b'[minimum level] 1', b'[minimum level] 9'),
                    fix.voucher_script(VOUCHER).replace(b'821 1 1', b'821 1 2')):
            with self.assertRaises(ValueError):
                fix.voucher_script(bad)

    def stage(self, root):
        before = dict(recipe='fixture', files={'unchanged-server': 'preserved'})
        after = copy.deepcopy(before)
        pending = root / fix.PENDING
        pending.mkdir(parents=True)
        for index, name in enumerate(fix.FILES):
            destination = root / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(b'before'+bytes([index]))
            before['files'][name] = fix.digest(destination.read_bytes())
            data = b'after'+bytes([index])
            (pending / str(index)).write_bytes(data)
            after['files'][name] = fix.digest(data)
        (root / fix.STATE).write_text(json.dumps(before), 'utf-8')
        (pending / 'transaction.json').write_text(json.dumps(
            dict(before=before, after=after, files=list(fix.FILES))), 'utf-8')
        return after

    def test_interrupted_install_resumes_with_exact_hash_checks(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            after = self.stage(root)
            original = fix.atomic_replace
            calls = []

            def interrupted(path, data):
                calls.append(path)
                if len(calls) == 2:
                    raise OSError('fixture interrupted the second replacement')
                original(path, data)

            with patch.object(fix, 'atomic_replace', interrupted), self.assertRaises(OSError):
                fix.recover(root)
            self.assertTrue(fix.recover(root))
            self.assertFalse(fix.recover(root))
            self.assertEqual(json.loads((root / fix.STATE).read_text('utf-8')), after)
            for name in fix.FILES:
                self.assertEqual(fix.digest((root / name).read_bytes()), after['files'][name])

    def test_changed_resource_rejected_before_any_other_file_is_replaced(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            self.stage(root)
            (root / fix.LIBRARY).write_bytes(b'unrecognized changed bytes')
            with self.assertRaises(ValueError):
                fix.recover(root)
            self.assertEqual((root / fix.ARCHIVES[0]).read_bytes(), b'before\0')


if __name__ == '__main__':
    unittest.main()
