"""Verify full-result browsing without changing native reward choices or states."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'trainer'))
from catalog_browse import item_page, QuestBrowser


class ItemPages(unittest.TestCase):
    def setUp(self):
        self.items=[dict(id=i,name='Item '+str(i),level=i%66,rarity=i%5,
                         category='equipment' if i%2 else 'material',
                         subtype='weapon' if i%3 else 'coat') for i in range(180,0,-1)]

    def test_global_level_order_across_pages(self):
        query=dict(sort='level',direction='desc',pageSize=50)
        rows=[]
        for page in range(1,5):
            rows.extend(item_page(self.items,dict(query,page=page),lambda _:True)['items'])
        expected=sorted(self.items,key=lambda row:(row['level'],row['id']),reverse=True)
        self.assertEqual(rows,expected)
        self.assertEqual(len({row['id'] for row in rows}),180)

    def test_combined_slot_type_and_level_filter(self):
        query=dict(category='equipment',subtype='weapon',minLevel=25,maxLevel=35,pageSize=200,sort='id')
        page=item_page(self.items,query,lambda _:True)
        expected=[row for row in sorted(self.items,key=lambda row:row['id'])
                  if row['id']%2 and row['id']%3 and 25<=row['level']<=35]
        self.assertEqual(page['items'],expected)
        self.assertEqual(page['total'],len(expected))

    def test_zero_based_picker_and_page_clamping(self):
        page=item_page(self.items,dict(page=999,pageSize=100),lambda _:True,first_page=0)
        self.assertEqual((page['page'],len(page['items'])),(1,80))
        self.assertEqual(item_page(self.items,dict(page=0),lambda _:False,first_page=0)['pages'],1)

    def test_displayed_name_sort_and_invalid_ranges(self):
        result=item_page(self.items,dict(sort='name'),lambda row:row['id'] in (1,2),names={'Item 1':'Zulu','Item 2':'Alpha'})
        self.assertEqual([row['id'] for row in result['items']],[2,1])
        with self.assertRaises(ValueError):item_page(self.items,dict(minLevel=50,maxLevel=10),lambda _:True)
        with self.assertRaises(ValueError):item_page(self.items,dict(sort='not-a-column'),lambda _:True)


class QuestPages(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='quest-browse-')
        self.path=Path(self.temp.name)/'gm_quests.json'
        self.rows=[dict(id=i,name='Quest '+str(i),status='active' if i%3==0 else 'available',
                        levels=[i%60,99],choices=[dict(id=701+i,count=2,name='Choice')],
                        materials=[],rewards=[dict(id=1000+i,count=1,name='Reward')]) for i in range(1,161)]
        self.path.write_text(json.dumps([dict(id=row['id'],repeatable=row['id']%2==0) for row in self.rows]),'utf-8')
        self.calls=[]
        def fetch(path):
            self.calls.append(path)
            query={key:value[0] for key,value in parse_qs(urlsplit(path).query).items()}
            rows=[row for row in self.rows if query['state']=='all' or row['status']==query['state']]
            page=int(query['page'])
            return dict(ready=True,total=len(rows),items=deepcopy(rows[page*30:(page+1)*30]),level=60,online=True)
        self.fetch=fetch
        self.browser=QuestBrowser(fetch,self.path)

    def tearDown(self):self.temp.cleanup()

    def test_repeat_group_spans_native_pages_and_preserves_rewards(self):
        result=self.browser.page(dict(id=1,group='repeatable',pageSize=200,sort='id'))
        self.assertEqual(result['total'],80)
        self.assertEqual([row['id'] for row in result['items']],list(range(2,161,2)))
        for row in result['items']:
            original=self.rows[row['id']-1]
            self.assertEqual(row['rewards'],original['rewards'])
            self.assertEqual(row['choices'],original['choices'])
            self.assertEqual(row['status'],original['status'])
        self.assertEqual(len(self.calls),6)

    def test_larger_pages_cached_filter_and_state_refresh(self):
        result=self.browser.page(dict(id=1,pageSize=100,sort='id'))
        self.assertEqual(len(result['items']),100)
        self.browser.page(dict(id=1,group='regular',pageSize=50))
        self.assertEqual(len(self.calls),6)
        self.rows[0]['status']='completed';self.browser.invalidate()
        changed=self.browser.page(dict(id=1,q='Quest 1',sort='id'))
        self.assertEqual(changed['items'][0]['status'],'completed')
        self.assertEqual(len(self.calls),12)

    def test_status_level_and_translated_name_search(self):
        result=self.browser.page(dict(id=1,state='active',minLevel=20,maxLevel=30,pageSize=200))
        self.assertTrue(result['items'])
        self.assertTrue(all(row['status']=='active' and 20<=row['levels'][0]<=30 for row in result['items']))
        result=self.browser.page(dict(id=1,q='translated',sort='name'),{'Quest 4':'Translated name'})
        self.assertEqual([row['id'] for row in result['items']],[4])

    def test_incomplete_native_pages_fail_instead_of_omitting_tasks(self):
        def incomplete(path):
            result=self.fetch(path)
            if 'page=1' in path:result['items']=[]
            return result
        with self.assertRaises(ValueError):QuestBrowser(incomplete,self.path).page(dict(id=1))

    def test_native_not_ready_without_definition_file(self):
        self.path.unlink()
        browser=QuestBrowser(lambda _:dict(ready=False,total=0,items=[]),self.path)
        result=browser.page(dict(id=1))
        self.assertFalse(result['ready'])
        self.assertEqual(result['items'],[])


if __name__=='__main__':unittest.main()
