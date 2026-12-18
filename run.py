import collections
from formats import make_row
from scan import hostname
from registry import canon
def eligible(t):
 # Standalone bibliographic leads can be obsolete. Never download their attachments automatically.
 return t['provider'] in ('DOAJ','ROR','高校官网') and bool(t.get('guide') or t.get('url'))
def order(rows,seen,limit,now):
 # Reserve slots for both new discoveries and revisions, across all four groups.
 bins=collections.defaultdict(list)
 for k,t in rows.items():
  if not eligible(t):continue
  label='university' if t['kind']=='school' else 'journal'
  if t['country']=='CN':label='cn'+label
  when=seen.get(k,0)
  if when and now-when<28*86400:continue
  bins[(bool(when),label)].append(k)
 for group,keys in bins.items():keys.sort(key=lambda k:(seen.get(k,0),0 if rows[k]['provider']=='高校官网' else 1,k),reverse=True)
 pattern=['cnjournal','cnuniversity','journal','university','cnjournal','cnjournal','cnuniversity','journal']
 result=[];rounds=0
 while len(result)<limit and any(bins.values()):
  for group in pattern:
   if len(result)>=limit:break
   for repeat in (rounds%4==3,rounds%4!=3):
    candidates=bins[(repeat,group)]
    if candidates:result.append(rows[candidates.pop()]);break
  rounds+=1
 return result
def verified(t,item):
 if t['provider'] in ('DOAJ','高校官网'):
  # Match the journal itself, not just a publisher/domain shared by many journals.
  title=canon(item.get('pageTitle',''))
  if not any(len(canon(name))>=4 and canon(name) in title for name in (t['name'],t.get('alt',''))):return
  if not any(v in item['anchor'].lower() for v in ['论文','模板','模版','格式','投稿','稿件','word','template','plantilla','manuscript','article','paper','范例','样稿']):return
  if any(c in item['anchor'].lower() for c in ['reviewer','author agreement','abstract template','permission','guide for authors','for reviewers']):return
 elif t['provider']=='ROR':
  if not hostname(item['origin']).endswith('.'+hostname(t['url'])) and hostname(item['origin'])!=hostname(t['url']):return
 else:return
 if not item.get('style',{}).get('p',{}).get('sz'):return
 return make_row(t,item)
