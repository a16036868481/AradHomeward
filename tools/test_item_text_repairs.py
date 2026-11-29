# Copyright (c) 2026 eirros. All rights reserved.
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'setup' / 'localization'))
from build_zh_hans_item_repairs import pack_bytes, repair_rows


class ItemTextRepairsTests(unittest.TestCase):
    def test_grade_three_cube_and_shared_explanation_are_repaired(self):
        name = '3등급 무색 큐브 조각'.encode('cp949')
        explain = '전이공간에서만 나오는 마법의 힘을 담은 돌. 크건 작건 항상 큐브 형태를 지니고 있다'.encode('cp949')
        chinese = '无色小晶块'.encode('gb18030')

        class Fixture:
            entries = {'graded.stk', 'normal.stk'}

            def read(self, path):
                if path == 'graded.stk':
                    return b'[name] `' + name + b'`\n[explain] `' + explain + b'`'
                return b'[name] `' + chinese + b'`'

        rows = repair_rows(Fixture(), [{'script':'graded.stk'}, {'script':'normal.stk'}])
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows['3殿鞭 公祸 钮宏 炼阿'], '3级无色小晶块')
        self.assertEqual(rows[name.decode('cp949')], '3级无色小晶块')
        self.assertEqual(rows[explain.decode('gb18030')],
                         '仅在异变空间中出产、蕴藏魔力的石头。无论大小，始终保持立方体形状。')
        self.assertNotIn(chinese.decode('gb18030'), rows)
        packed = pack_bytes(rows)
        self.assertEqual(packed[:8], b'ARLP\x01\x00\x00\x00')
        self.assertEqual(struct.unpack_from('<I', packed, 8), (4,))
