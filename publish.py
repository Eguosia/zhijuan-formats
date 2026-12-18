"""Build a public, numeric, read-only feed. No original text, HTML, documents or account data are published."""
from pathlib import Path as P
import os,sys,json,time,hashlib,re,subprocess,datetime,concurrent.futures
from urllib.parse import urlsplit,parse_qsl,unquote
cache=P(os.environ.get('FORMAT_CACHE','.cache')).resolve()
os.environ['ZJ_DISCOVERY_HOME']=str(cache/'data')
os.environ['ZJ_DISCOVERY_STORE']=str(cache)
from registry import DATA,read,save,records,canon,rescan,public,validISSN
from run import order,verified
from scan import discover,hostname,hashkey
from formats import make_row

def digest(d):return hashlib.sha256(d).hexdigest()
def public_address(v):
 if not isinstance(v,str) or not v.startswith('https://') or not public(v):return False
 if any(re.search('token|secret|credential|signature|^sign$|^auth|pass(word)?$|session|(?:^|_)key$',k,re.I) for k,_ in parse_qsl(urlsplit(v).query)):return False
 return not re.search(r'(?i)(?:(?:/login|/admin|/signin)(?:/|$|\?))|(?:^|[?&])(?:key|token|code|credential|password|pass|auth|signature|sid|session|access_token|x-amz-[\w-]+)=',v)
def profile_ok(x):
 if not isinstance(x,dict) or x.get('kind') not in ['journal','school'] or x.get('dynamic') is not True:return False
 if not re.fullmatch('live_[a-f0-9]{22}',x['id']) or not re.fullmatch('[rdoc]-[a-zA-Z0-9]+',x['sourceKey']):return False
 if not re.fullmatch('[0-9a-f]{64}',x['sha']) or not all(public_address(x[k]) for k in ['origin','url']):return False
 if not all(isinstance(x[k],str) and 0<len(x[k])<230 and not re.search(r'[\0-\x1f<>]',x[k]) for k in ('school','scope','region','checked','original','degree','faculty','major','continent')):return False
 if not re.fullmatch(r'\d{4}-\d\d-\d\d',x['checked']):return False
 if not 1<=x['section']<=x['sections']<=90:return False
 if not all(type(x.get(k,''))==str for k in ['countryName','normalizedSHA']):return False
 if 'normalizedSHA' in x and not re.fullmatch('[0-9a-f]{64}',x['normalizedSHA']):return False
 if 'legacy' in x and type(x['legacy'])!=bool:return False
 if not isinstance(x.get('issn',[]),list) or not all(i and validISSN(i)==i for i in x.get('issn',[])):return False
 p=x['page']
 if set(p)!=set('top bottom left right gutter header footer width height columns'.split()):return False
 if not all(type(n)==int for n in p.values()) or not all(5700<=p[k]<=24800 for k in ('width','height')) or p['columns'] not in [1,2]:return False
 if not all(0<=p[k]<=4900 for k in ['top','bottom','left','right','gutter','header','footer']):return False
 if p['left']+p['right']+p['gutter']>p['width']-2500 or p['top']+p['bottom']>p['height']-2500:return False
 if not 15<=x['style']['p'].get('sz',0)<=36:return False
 for k,v in x['style'].items():
  if k not in ['p','title','h2','h3','h4','caption']:return False
  for field,n in v.items():
   bounds={'sz':(10,160),'before':(0,3000),'after':(0,3000),'first':(0,3000),'chars':(0,1000),'line':(50,2400)}
   if field in bounds:
    lo,hi=bounds[field]
    if type(n)!=int or not lo<=n<=hi:return False
   elif field in ('latin','east'):
    if not re.fullmatch(r'[\w .-]{1,72}',n):return False
   elif field in ['italic','bold']:
    if type(n)!=bool:return False
   elif field=='align':
    if n not in ['left','right','center','both','distribute']:return False
   elif field=='rule':
    if not v.get('line') or n not in ['auto','exact','atLeast']:return False
   else:return False
 return True
def validate(feed):
 assert set(feed)=={'generated','version','entries'} and feed['version']==1 and 0<feed['generated']<time.time()+600
 rows=feed['entries'];assert 0<len(rows)<=6500
 allowed=set('id sourceKey dynamic sha url origin scope kind school original faculty major degree continent region checked style page section sections legacy normalizedSHA issn countryName'.split())
 for x in rows:
  if not set(x)<=allowed or not profile_ok(x):raise ValueError('Rejected profile '+str(x.get('id',''))[:45])
 for k in ('id','sha'):assert len(set(t[k] for t in rows))==len(rows)
 assert len(json.dumps(feed,ensure_ascii=False).encode('utf8'))<8000000

def convert(d):
 # Run LibreOffice without network, privileges or host mounts. Only stdio carries bytes.
 if os.environ.get('ALLOW_DOC')!='container' or not d.startswith(bytes.fromhex('d0cf11e0a1b11ae1')):return
 stream=d.replace(b'\0',b'')
 if b'WordDocument' not in stream or re.search(b'_VBA_PROJECT|PROJECTwm|VBAProject|DDEAUTO',stream,re.I):return
 args=['docker','run','--rm','-i','--network','none','--user','65534:65534','--read-only','--tmpfs','/tmp:rw,nosuid,nodev,noexec,size=190m','--cap-drop=ALL','--security-opt=no-new-privileges','--memory=650m','--pids-limit=80','--cpus=1','zhijuan-convert']
 try:
  ret=subprocess.run(args,input=d,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=65)
  if not ret.returncode and len(ret.stdout)<=17000000 and ret.stdout[:2]==b'PK':return ret.stdout
 except (OSError,subprocess.SubprocessError):return

def article_type(label,url):
 # Match only known genre names. Do not publish arbitrary anchor or filename text.
 def match(s):
  for kind,pattern in [
   ('系统综述',r'systematic review|系统综述|系统评价'),
   ('Meta 分析',r'meta ?analys[ie]s|荟萃分析|meta ?分析'),
   ('范围综述',r'scoping review|范围综述'),
   ('病例报告',r'case reports?|病例报告|个案报告'),
   ('研究方案',r'\bprotocol\b|研究方案'),
   ('观点',r'\bperspectives?\b|观点|观点文章'),
   ('社论',r'\beditorial\b|社论'),
   ('读者来信',r'letter to (the )?editor|读者来信|致编辑的信'),
   ('综述',r'\breview\b|综述'),
   ('数据论文',r'data (article|paper)|数据论文'),
   ('研究论文',r'(original|research) (research |scientific )?(article|paper)|原著|研究论文|论著'),
   ('短篇报道',r'short communication|brief report|研究简报|短篇报道'),
   ('快报',r'rapid communication|快报'),
   ('技术报告',r'technical (note|report)|技术报告')]:
   if re.search(pattern,s,re.I):return kind
  return ''
 text=re.sub(r'[_\s.-]+',' ',unquote(urlsplit(url).path.split('/')[-1]))
 label=re.sub(r'[_\s.-]+',' ',label)
 scope=match(label) or match(text) or '期刊论文'
 for lang,pattern in [('英文',r'英文|\benglish\b'),('中文',r'中文|\bchinese\b')]:
  if re.search(pattern,label+' '+text,re.I):return lang+' · '+scope
 return scope

def tighten(layout):
 if not layout:return None
 for p in layout['style'].values():
  if not p.get('line'):p.pop('rule',None)
 if layout['kind']=='journal':
  layout['scope']=article_type(layout['scope'],layout['url'])
 else:
  layout['scope']=(layout['degree']+' · ' if layout['degree']!='未注明' else '')+'学位论文'
 return layout if profile_ok(layout) else None

def refresh(feed,limit,renew):
 started=time.monotonic()
 if renew:rescan(DATA,24)
 index=records()
 print('Registry entries',len(index),'including',sum(t.get('country')=='CN' and t.get('kind')=='journal' for t in index.values()),'Chinese journal leads',flush=True)
 if not index:raise RuntimeError('No registry data. Preserving previous feed.')
 existing={x['id']:dict(x) for x in feed['entries']}
 bundled=set(read(P('baseline.json'),[]))
 tried=read(cache/'checks.json',{})
 journals=read(DATA/'campus.json',{})
 now=int(time.time())
 # Previously capped sources deserve a new pass after lifting the per-page limit.
 extended=set()
 for x in existing.values():
  if x['kind']=='journal' and x['scope']=='期刊论文':
   key=x['sourceKey']
   if article_type('',x['url'])!='期刊论文':
    x['scope']=article_type('',x['url'])
    if key in index and key not in extended:extended.add(key)
 queue=order(index,tried,limit,now)
 for key in sorted(extended):
  if index[key] not in queue and index[key]['provider'] in ('DOAJ','高校官网'):queue.insert(0,index[key])
 if not queue and not existing:return
 stop=lambda:time.monotonic()-started>1450
 known={}
 for item in existing.values():known.setdefault((item['school'],item['scope']),set()).add(item['url'])
 def new(t):
  if stop():return
  found=[]
  hits=discover(t,depth=6 if t['kind']=='school' else 4,stop=stop,journals=found,converter=convert)
  entries=[]
  for hit in hits:
   try:
    # A generic publisher guide alone cannot establish the intended venue.
    if not public_address(hit['url']) or not public_address(hit['origin']):continue
    row=tighten(verified(t,hit))
    if row:entries.append(row)
   except (KeyError,ValueError,TypeError):pass
  # Keep multiple genuine files distinguishable even when no subtype was stated.
  scopes=[entry['scope'] for entry in entries]
  for entry in entries:
   if scopes.count(entry['scope'])>1 or known.get((entry['school'],entry['scope']),set())-{entry['url']}:
    entry['scope']+=' · '+entry['sha'][:6]
  return t['key'],entries,found
 def revisit(t):
  if stop():return
  # Recheck the actual landing page, never guess a replacement URL.
  row={'kind':t['kind'],'key':t['sourceKey'],'name':t['school'],'url':t['origin']}
  hits=discover(row,depth=1,stop=stop,converter=convert,target=t['url'] if t['url']!=t['origin'] else None)
  matched=[h for h in hits if h['url']==t['url']]
  if t['url']==t['origin']:matched=[h for h in hits if h['sha']==t['sha']]
  updated=[]
  if len(matched)==1:
   hit=matched[0]
   v=dict(t)
   if hit['sha']==t['sha']:
    v['checked']=datetime.date.today().isoformat()
    updated.append(v)
   elif any(len(canon(n))>=4 and canon(n) in canon(hit['pageTitle']) for n in (t['school'],t['original'])) and hit['style'].get('p',{}).get('sz'):
    # A source may use the same file address for a new revision. Keep its venue and scope.
    if not make_row(dict(row,country='CN' if t['region'] in ('中国期刊','中国') else '',region=t['region']),hit):return t['id'],[],[]
    for k in ['sha','style','page','sections','section']:v[k]=hit[k]
    v.pop('normalizedSHA',None);v.pop('legacy',None)
    if hit.get('legacy'):v.update(legacy=True,normalizedSHA=hit['normalizedSHA'])
    update=v if profile_ok(v) else None
    if update:updated.append(update)
  return t['id'],updated,[]
 touched=0
 check=[x for x in existing.values() if now-tried.get(x['id'],0)>7*86400]
 check.sort(key=lambda x:(tried.get(x['id'],0),x['checked'],x['region']!='中国期刊'))
 # Interleave China journals with other venues, including when the cache is cold.
 cn=[x for x in check if x['region']=='中国期刊']
 other=[x for x in check if x['region']!='中国期刊']
 check=[x for i in range(max(len(cn),len(other))) for x in cn[i:i+1]+other[i:i+1]]
 rechecked=0
 with concurrent.futures.ThreadPoolExecutor(5) as pool:
  futures=[pool.submit(revisit,t) for t in check[:max(8,min(32,limit//4))]]
  futures+=[pool.submit(new,t) for t in queue]
  for future in concurrent.futures.as_completed(futures):
   try:value=future.result()
   except Exception:continue
   if not value or stop():continue
   key,rows,sites=value;tried[key]=now;touched+=1
   if key.startswith('live_') and rows:rechecked+=1
   for t in sites:journals[t['key']]=t
   for x in rows:
    if x['sha'] in bundled and x['id'] not in existing:continue
    if any(p['sha']==x['sha'] and p['id']!=x['id'] for p in existing.values()):continue
    if any(p['url']==x['url'] and p['id']!=x['id'] for p in existing.values()):continue
    if x['id'] in existing and x['id']!=key:continue
    if x['id'] not in existing and len(existing)>=6500:continue
    existing[x['id']]=x
 if not touched:raise RuntimeError('No registry checks completed')
 save(cache/'checks.json',tried);save(DATA/'campus.json',journals)
 print('Completed',touched,'source attempts. Confirmed prior layouts',rechecked,'New layouts',len(existing)-len(feed['entries']))
 rows=list(existing.values())
 if rows!=feed['entries']:
  nextfeed=dict(generated=now,version=1,entries=rows)
  validate(nextfeed);save(P('feed.json'),nextfeed)
if __name__=='__main__':
 feed=read(P('feed.json'),{})
 validate(feed)
 if '--verify' not in sys.argv:refresh(feed,int(os.environ.get('BATCH_SIZE','108')),'--cached' not in sys.argv)
 print('Public layouts',len(read(P('feed.json'),{})['entries']))

