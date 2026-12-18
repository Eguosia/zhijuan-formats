"""Public CC0 registry readers. Only identifiers, bibliography and public website addresses are retained."""
from pathlib import Path as P
from urllib.parse import urlsplit,urlunsplit,quote
import json,re,os,time,subprocess,hashlib,csv,sys,datetime,collections
DATA=P(os.environ.get('ZJ_DISCOVERY_HOME','data'))
DATA.mkdir(parents=True,exist_ok=True)
def read(p,default):
 try:return json.loads(p.read_text())
 except (ValueError,FileNotFoundError):return default
def save(p,obj):
 tmp=p.with_name(p.name+'.part'+str(os.getpid()))
 tmp.write_text(json.dumps(obj,ensure_ascii=False,separators=(',',':')))
 tmp.replace(p)
def registry_get(url,limit=5000000):
 host=urlsplit(url).hostname
 if host not in ['api.ror.org','api.openalex.org','doaj.org']:raise ValueError('registry')
 r=subprocess.run(['/usr/bin/curl','-q','-sSf','--proto','=https','--proto-redir','=https','--max-redirs','2','--location','--compressed','--connect-timeout','8','--max-time','95' if limit>5e6 else '20','--max-filesize',str(limit),url],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
 if r.returncode or len(r.stdout)>limit:raise OSError(host+' '+r.stderr.decode('utf8','ignore')[:130])
 return r.stdout
def public(url):
 try:
  x=urlsplit((url or '').strip())
  if x.scheme not in ('http','https') or x.username or x.password or x.port not in (None,443,80):return ''
  h=(x.hostname or '').lower().encode('idna').decode('ascii').strip('.')
  if not re.fullmatch(r'[a-zA-Z0-9.-]+\.[a-z]{2,24}',h) or h.endswith(('.localhost','.local','.internal','.example','.test','.invalid','.home','.arpa')):return ''
  if len(url)>1050 or any(c in url for c in '\n\r\t\\'):return ''
  return urlunsplit(('https',h,quote(x.path,safe='/!%:@$&,;+=~.-_()'),quote(x.query,safe='!%:/@$&,;+=~.-_?()'), ''))
 except (UnicodeError,ValueError,AttributeError):return ''
def clean(s,limit=155):
 return ' '.join(str(s or '').split())[:limit]
def han(s):return bool(re.search(r'[一-鿿]',s or ''))
def validISSN(s):
 code=re.sub(r'[^0-9X]','',(s or '').upper())
 if len(code)==8 and code[:7].isdigit() and sum((8-i)*(10 if c=='X' else int(c)) for i,c in enumerate(code))%11==0:
  return code[:4]+'-'+code[4:]
 return ''
def ror_item(item):
 if item.get('status')!='active' or 'education' not in item.get('types',[]):return
 names=item['names']
 main=next((n['value'] for n in names if 'ror_display' in n['types']),names[0]['value'])
 if not re.search(r'univ|college|大学|学院|hochschule|polytech|école|institute (of|for)|institut[o ]|school of|technisch|universit|universi|академ|универс|대학교|कालेज|جامع|politec|academ(y|ia)|universidad|högskola', ' '.join(n['value'] for n in names),re.I):return
 url=next((public(v['value']) for v in item['links'] if v['type']=='website' and public(v['value'])),'')
 if not url:return
 cc=item['locations'][0]['geonames_details']['country_code']
 primary=next((n['value'] for n in names if n.get('lang')=='zh' and han(n['value'])),main)
 alt=' '.join(dict.fromkeys([main]+[n['value'] for n in names if n.get('lang')=='en' or 'acronym' in n['types']]))
 return dict(key='r-'+item['id'].split('/')[-1],name=clean(primary),alt=clean(alt if alt!=primary else ''),country=cc,region=item['locations'][0]['geonames_details']['country_name'],url=url,record=item['id'],kind='school',provider='ROR')
def ror_url(cc,page):
 return 'https://api.ror.org/v2/organizations?filter=types:education,country.country_code:'+cc.lower()+'&page='+str(page)
def oa_url(page):
 return 'https://api.openalex.org/sources?filter=country_code:cn,type:journal&per_page=200&select=id,display_name,alternate_titles,issn_l,issn,homepage_url,country_code,is_in_doaj,host_organization_name&page='+str(page)
def fetch_pages(root,keys):
 for country,page in keys:
  if (root.parent.parent/'paused').exists():return
  p=root/(country+'-'+str(page)+'.json')
  if p.exists() and time.time()-p.stat().st_mtime<(14 if country=="oa" else 28)*86400:continue
  try:
   resp=json.loads(registry_get(oa_url(page) if country=='oa' else ror_url(country,page)))
   if country=='oa':
    data=resp['results']
    if not data:
     for old in root.glob('oa-*.json'):
      if int(old.stem.split('-')[1])>=page:old.unlink()
     break
    save(p,data)
   else:
    if resp['number_of_results']==0:save(p,dict(count=0,items=[]));continue
    rows=list(filter(None,map(ror_item,resp['items'])))
    save(p,dict(count=resp['number_of_results'],items=rows))
  except Exception as e:
   print(country,page,str(e)[:105],flush=True)
   if country=='oa' or '429' in str(e) or '403' in str(e):return False
  time.sleep(.32)
countries='cn us gb au jp kr de br fr ca it in es id tw hk sg ar mx tr ir pk za ru se ch at nl ie fi be no dk il eg cl co my th vn pt nz pl gr cy cz bg ro ng ua ae sa bd kz hu ee hr is ma ke ve pe uz ua dz iq bd ph lk sy ps lb et gh rs sk si al az jo kh la mo np qa om bh kw ly et tz ug ye sd cm ci ml sn cd ao zm zw mg bw ls bj tn rw lt lv md am ge by ba mk mt lu ad sm pa uy ec bo cr cu do gt sv tt jm pr hn ni ht bz af mn bt bn mv pg fj na mz mu md mm bf ne tg so ga kg tj cy xk me tm ml gy py bs sr bb np ng'.split()
def rescan(root=DATA,budget=20):
 now=time.time()
 if not (root/'doaj.csv').exists() or now-(root/'doaj.csv').stat().st_mtime>7*86400:
  try:
   d=registry_get('https://doaj.org/csv',55000000)
   if d.count(b'\n')>10000 and all(k in d[:4000] for k in [b'Journal title',b'Journal ISSN',b'Journal EISSN',b'URL in DOAJ',b'Country of publisher',b'instructions for authors',b'Subjects',b'Languages in which']):
    t=root/'registry.part';t.write_bytes(d);t.replace(root/'doaj.csv')
  except Exception as e:print('DOAJ',e)
 f=root/'cursor.json';c=read(f,dict(index=0,pages={},oa=0))
 last=c.get('oa',0)
 if time.time()-last>14*86400:
  if fetch_pages(root,[('oa',i) for i in range(1,51)]) is not False and (root/'oa-1.json').exists():c['oa']=time.time()
 seq=list(dict.fromkeys(countries))
 # Cover new Chinese campuses in every batch without starving the international rotation.
 for position in range(budget):
  if position%8==0:cc='cn'
  else:cc=seq[c['index']%len(seq)];c['index']+=1
  page=c['pages'].get(cc,1)
  # Skip fresh pages in the current region, then resume the first unseen page.
  while page<500:
   prev=root/(cc+'-'+str(page)+'.json')
   if not prev.is_file() or now-prev.stat().st_mtime>28*86400 or page*20>=read(prev,{}).get('count',0):break
   page+=1
  p=root/(cc+'-'+str(page)+'.json')
  if fetch_pages(root,[(cc,page)]) is False:break
  if not p.is_file():continue
  v=read(p,{})
  c['pages'][cc]=page+1 if page*20<min(10000,v.get('count',0)) else 1
  save(f,c)
 save(f,c)
def canon(text):
 return re.sub(r'[\W_]+','',text.lower())
def records(root=DATA):
 # Merge exact ISSN pairs first. Never combine unrelated journals hosted by the same publisher.
 def key(x):return hashlib.sha256(x.encode()).hexdigest()[:18]
 items={};equiv={}
 def include(t):
  ids=t['issn']
  norm=canon(t['name'])
  marks=['i'+c for c in ids]
  if len(norm)>=5 and t['url']:marks+=['a'+norm+t['url'].rstrip('/')]
  found=list(dict.fromkeys(equiv[v] for v in marks if v in equiv))
  existing=found[0] if found else None
  for duplicate in found[1:]:
   other=items.pop(duplicate)
   first=items[existing]
   first['issn']=sorted(set(first['issn']+other['issn']))
   for k in ['alt','url','guide','publisher','subject']:
    if other.get(k) and not first.get(k):first[k]=other[k]
   for k in list(equiv):
    if equiv[k]==duplicate:equiv[k]=existing
  if existing:
   s=items[existing]
   if han(t['name']) and not han(s['name']):s['alt']=s['name'];s['name']=t['name']
   if not s['url']:s['url']=t['url']
   if t['provider']=='高校官网' and s['country']=='CN':
    if s['provider']=='OpenAlex' and canon(s['name'])!=canon(t['name']):s['alt']=s['name'];s['name']=t['name']
    if s['provider']=='OpenAlex':
     s['url']=t['url'];s['provider']=t['provider'];s['other']=s['record'];s['record']=t['record']
    if not s['guide']:s['guide']=t['guide']
   s['issn']=sorted(set(s['issn']+ids))
   if s['provider']!=t['provider']:s['other']=t['record']
   k=existing
  else:
   k=t['key'];items[k]=t
  for v in marks:equiv[v]=k
 if (root/'doaj.csv').is_file():
  with (root/'doaj.csv').open(encoding='utf-8-sig') as f:
   rr=csv.reader(f);hdr=next(rr)
   fields=['Journal title','Journal URL','URL in DOAJ','Alternative title','Journal ISSN','Journal EISSN','Country of publisher','Publisher',"URL for journal's instructions for authors",'Subjects','Languages in which']
   ix=[next(i for i,h in enumerate(hdr) if h.startswith(k)) for k in fields]
   for row in rr:
    if len(row)<=max(ix):continue
    title,url,ref,alt,pi,ei,region,publisher,guide,subject,lang=[row[i] for i in ix]
    if not title or not ref.startswith('https://doaj.org/'):continue
    ids=sorted(set(filter(None,[validISSN(pi),validISSN(ei)])))
    name,alias=(alt,title) if han(alt) and not han(title) else (title,alt)
    include(dict(key='d-'+key(ref),kind='journal',name=clean(name),alt=clean(alias),region=region,country='CN' if region=='China' else '',publisher=clean(publisher,110),url=public(url),record=ref,guide=public(guide),subject=clean(subject,120),lang=clean(lang,52),issn=ids,provider='DOAJ'))
 for f in sorted(root.glob('oa-*.json')):
  for t in read(f,[]):
   if t.get('country_code')!='CN' or not t.get('display_name') or not (t.get('id') or '').startswith('https://openalex.org/S'):continue
   ids=sorted(set(filter(None,map(validISSN,(t.get('issn') or [])+[t.get('issn_l')]))))
   alias=[s for s in t.get('alternate_titles') or [] if s]
   name=next((s for s in alias if han(s)),t['display_name'])
   include(dict(key='o-'+t['id'].split('/')[-1],kind='journal',name=clean(name),alt=clean(t['display_name'] if t['display_name']!=name else ' '.join(alias)),region='China',country='CN',publisher=clean(t.get('host_organization_name')),url=public(t.get('homepage_url')),record=t['id'],guide='',issn=ids,provider='OpenAlex'))
 for t in read(root/'campus.json',{}).values():
  if t['provider']=='高校官网' and public(t['url']):
   include(t)
 for f in sorted(root.glob('??-*.json')):
  if f.name.startswith('oa-'):continue
  for item in read(f,{}).get('items',[]):
   mark='r'+canon(item['name'])+'|'+item['url'].rstrip('/')
   if mark not in equiv or equiv[mark]==item['key']:
    items[item['key']]=item;equiv[mark]=item['key']
 return items
def stats(d):
 l=list(d.values())
 print('total',len(l),'institutions',sum(t['kind']=='school' for t in l),'all journals',sum(t['kind']=='journal' for t in l),'CN journals',sum(t['kind']=='journal' and t['country']=='CN' for t in l),'CN with links',sum(bool(t['url'] or t['guide']) and t['kind']=='journal' and t['country']=='CN' for t in l),'CN schools',sum(t['kind']=='school' and t['country']=='CN' for t in l),flush=True)
