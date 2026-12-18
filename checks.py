"""Offline checks for the public data contract."""
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
import unittest
from publish import article_type,validate, profile_ok, public_address, read
from run import order
from registry import validISSN,ror_item
from scan import validaddress
class TestRelease(unittest.TestCase):
 def setUp(self):
  self.packet=read(Path('feed.json'),{})
  validate(self.packet)
 def test_only_layout(self):
  for key in ['text','body','html','assets','image','credentials','user','notes']:
   f=deepcopy(self.packet)
   f['entries'][0][key]='not allowed'
   with self.assertRaises(ValueError):validate(f)
 def test_duplicate(self):
  self.packet['entries'].append(self.packet['entries'][0])
  with self.assertRaises(AssertionError):validate(self.packet)
 def test_dangerous(self):
  for addr in ['https://school.edu/?sign=example','https://school.edu/?_enctoken=example','http://school.edu/','file:///path','https://localhost/','https://abc.net/path?a=1&token=test','https://user@abc.com/']:
   self.assertFalse(public_address(addr))
  with patch('socket.getaddrinfo',return_value=[(0,0,0,0,('127.0.0.1',443))]):
   self.assertRaises(ValueError,validaddress,'campus.edu')
  x=self.packet['entries'][0]
  x['page']['columns']=12
  self.assertFalse(profile_ok(x))
 def test_types(self):
  genres=('Original_Article','Review','Systematic_Review','Meta_Analysis','Case_Report','Protocol','Perspective','Editorial','Letter_to_the_Editor')
  names=[article_type('Template','https://journal.edu/Template_'+s+'.doc') for s in genres]
  self.assertEqual(len(set(names)),9)
  self.assertNotIn('期刊论文',names)
  self.assertEqual(article_type('中文系统综述模板','https://journal.edu/file.docx'),'中文 · 系统综述')
  self.assertEqual(article_type('论文','https://journal.edu/Random_Name.doc'),'期刊论文')
 def test_new_sites(self):
  demo=dict(id='https://ror.org/012345678',status='active',types=['education'],names=[dict(value='New Example University',types=['ror_display'])],links=[dict(type='website',value='https://campus.edu/')],locations=[dict(geonames_details=dict(country_name='China',country_code='CN'))])
  item=ror_item(demo)
  self.assertEqual(order({item['key']:item},{},1,1)[0]['name'],'New Example University')
  self.assertTrue(validISSN('1000-324X'))
  self.assertFalse(validISSN('1000-3244'))
if __name__=='__main__':unittest.main()
