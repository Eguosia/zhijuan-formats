"""Small, stateful public-website crawler. Only GET author resources, never follow login or private links."""
import sys,re,time,os,threading,subprocess,hashlib,json,socket,ipaddress,tempfile,zipfile,io,html,random
from html.parser import HTMLParser
from pathlib import Path as P
from urllib.parse import urlsplit,urljoin,unquote
from urllib.robotparser import RobotFileParser
from concurrent.futures import ThreadPoolExecutor,as_completed
from registry import DATA,read,save,public,clean,records,stats,han,canon
from xml.etree import ElementTree as E
UA='ZhiJuanTemplateReader/8.1 (public academic formats only)'
locks={};slow={};policies={};guard=threading.Lock()
def getlock(key):
 with guard:return locks.setdefault(key,threading.RLock())
def hostname(url):return (urlsplit(url).hostname or '').lower().removeprefix('www.')
def hashkey(text):return hashlib.sha256(text.encode('utf8')).hexdigest()[:20]
def validaddress(host):
 resolved=socket.getaddrinfo(host,443,0,socket.SOCK_STREAM)
 choices=[]
 for info in resolved:
  raw=info[4][0];addr=ipaddress.ip_address(raw)
  if not addr.is_global or addr.is_multicast or addr.is_link_local or addr.is_loopback or addr.is_reserved:raise ValueError('non-public host')
  choices.append(raw)
 return next((s for s in choices if ':' not in s),None) or '['+choices[0]+']'
def wire(url,limit):
 host=urlsplit(url).hostname
 ip=validaddress(host)
 with tempfile.TemporaryDirectory() as td:
  f=P(td)/'payload'
  s=subprocess.run(['/usr/bin/curl','-q','--noproxy','*','--proto','=https','--globoff','--max-filesize',str(limit),'--connect-timeout','6','--max-time','14','--resolve',host+':443:'+ip,'--user-agent',UA,'-s','-w','%{response_code}\n%{redirect_url}','-o',str(f),url],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=21)
  if s.returncode or not f.exists() or f.stat().st_size>limit:raise ValueError('unavailable')
  c,redirect=s.stdout.decode('utf8','replace').split('\n',1)
  return int(c),redirect,f.read_bytes()
def allow(url):
 host=urlsplit(url).hostname
 if host not in policies:
  status,redirect,data=wire('https://'+host+'/robots.txt',512000)
  if status in (404,410):policies[host]=None
  elif status==200 and not data.lstrip().startswith(b'<'):
   policy=RobotFileParser()
   policy.parse(data.decode('utf8','ignore').splitlines())
   policies[host]=policy
  elif status in (301,302,303,307,308) and public(redirect) and hostname(redirect)==hostname(url) and urlsplit(redirect).path=='/robots.txt':
   status,_,data=wire(public(redirect),512000)
   if status==200:
    policy=RobotFileParser();policy.parse(data.decode('utf8','ignore').splitlines());policies[host]=policy
   else:policies[host]=None if status in (404,410) else False
  else:policies[host]=False
 p=policies[host]
 if p is False:raise ValueError('policy unavailable')
 if p is not None and not p.can_fetch(UA,url):raise ValueError('not for automated access')
 rate=p.request_rate(UA) if p else None
 return max(2.0,(p and p.crawl_delay(UA)) or 0,rate.seconds/max(1,rate.requests) if rate else 0)
def get(url,limit,permitted):
 for _ in range(4):
  url=public(url)
  if not url or not permitted(url):raise ValueError('outside site')
  host=urlsplit(url).hostname
  with getlock(host):
   delay=allow(url)
   if delay>12:raise ValueError('deferred')
   wait=slow.get(host,0)+delay-time.monotonic()
   if wait>0:time.sleep(wait)
   status,redirect,data=wire(url,limit)
   slow[host]=time.monotonic()
  if status==200:return url,data
  if status in (429,403):policies[host]=False
  if status not in (301,302,303,307,308):break
  url=redirect
 raise ValueError('unavailable')
def decode(d):
 try:return d.decode('utf-8-sig')
 except UnicodeError:
  for enc in ['gb18030','big5'] if re.search(rb'gbk|gb2312|gb18030',d[:1900],re.I) else ['big5','gb18030']:
   try:return d.decode(enc)
   except UnicodeError:pass
 return d.decode('utf8','replace')
class Links(HTMLParser):
 def __init__(self):
  super().__init__();self.links=[];self.parts=[];self.anchor=None;self.label='';self.title=False;self.name=''
 def handle_starttag(self,tag,attrs):
  a=dict(attrs)
  if tag=='title':self.title=True
  if tag=='a':
   self.anchor=a.get('href');self.label=a.get('title') or '';self.parts=[]
  if tag=='img' and self.anchor and a.get('alt'):self.parts.append(a['alt'])
 def handle_data(self,text):
  if self.title:self.name+=text[:200]
  if self.anchor and len(self.parts)<50:self.parts.append(text[:300])
 def handle_endtag(self,tag):
  if tag=='title':self.title=False
  if tag=='a' and self.anchor:
   self.links.append((self.anchor,clean(' '.join(self.parts) or self.label,155)))
   self.anchor=None
def readlinks(data,base):
 p=Links();text=decode(data);p.feed(text)
 result={}
 for h,n in p.links[:2200]:
  if not h or h.startswith(('#','javascript:','mailto:')):continue
  x=public(urljoin(base,h))
  if x and x!=base and len(n)>0:result.setdefault(x,n)
 return result,clean(p.name)
bad=re.compile('评奖|回执|公函|初审表|一览表|审查表|申请书|信息表|正文修改说明|修改说明|参考文献格式|摘要模板|摘要模版|补充材料|摘要范例|图文摘要|title page|progress report|abstract template|declaration|supplementary|reference template|preliminary pages|checklist|lista de chequeo|evaluaci[oó]n|declaraci[oó]n|carta de|autorización|deklara|dichiarazione|revis[oó]r|проверки|disclosure|review form|author statement|authorship|附录模板|生成式|人工智能使用|声明|清单|回执|封面|评议|学术论坛|证明|版权|转让|版权协议|基金申报|证明|承诺|答辩|推荐表|信息表|审批|工作安排|签字|征订|审稿费|授权|诚信|审查|申请表|登记表|利益冲突|使用说明|意见表|通知书|合同|许可协议|承諾|[.]docm|[.]dotm|copyright|checklist|cover.letter|declaration|thesis.application|authorization|permission|license|consent|reviewer|payment|forms?\\b|evaluation|invoice|cover.page|title.page|calendar|sample.reference|recommendation|publication.agreement|[.]pdf|[.]rar|[.]exe|[.]zip|[.]ppt|[.]xls|[.]latex',re.I)
formatHint=re.compile('论文格式|排版格式|格式范例|写作格式|投稿格式|排版示例|论文样例|稿件要求|模[板版]|範本|格式样[稿例]|样[稿文]|论文样[式例]|样张|排版样|论文范例|稿件格式|撰写样式|投稿格式|template|plantilla|mod[eè]le|vorlage|šablona|formato|写作范本|論文範例|テンプレート|양식|modelo|шаблон|şablon|mallipohja',re.I)
writing=re.compile('article|thes[ei]s|dissertation|master|bachelor|manuscript|gradua|paper|博士|硕士|毕业|学士|期刊|论文|撰写|投稿|论著|稿件|模板|综述|学位|范文|期刊|期刊|科学|研究|論文|投稿|article|word|tese|skripsi',re.I)
def score(url,name,kind):
 if re.search('sign.in|logout|register|/login|/cart|tencent|weixin|facebook|[.](?:js|png|jpg)(?:$|[?])',url,re.I):return 0
 if re.search('登录|管理系统|查重系统|网上投稿|在线投稿|在线审稿|往期|过刊|校友|招生网|投稿系统|查询系统|校内',name):return 0
 if formatHint.search(name):return 11
 if kind=='school':
  if re.search('学位论文|论文写作|学位授予|学位工作|学位申请|本科毕业|thes[ei]s|dissertation|publicar tesis|論文寫作|thèse|abschlussarbeit|dissertaç',name,re.I):return 10
  if re.search('研究生院|研究生部|学位办|研究生处|graduate school|graduate college|doctoral school|postgraduate|研究生教育|studies.*research',name,re.I):return 7
  if re.search('毕业设计|下载中心|学生下载|表格下载|常用下载|资料下载|教务处|学士学位|degree completion|formatting|doctoral students|graduate studies|current students',name,re.I):return 6
  if re.search('graduate|library|图书馆|研究生|postgrad|thesis|bibliothek',name,re.I):return 3
 else:
  if re.search('下载|模板|稿件格式|投稿须知|author guidelines|manuscript preparation|files for authors|author instructions|資源下載|подачи',name,re.I):return 10
  if re.search('作者|author|投稿|撰稿|征稿|写作|guidelines|submission|instrucciones|normas|diretrizes|指南|编辑部|downloads',name,re.I):return 7
 return 0
def discover(row,depth=4,stop=lambda:False,journals=None,converter=None,target=None):
 kind=row['kind']
 starts=list(dict.fromkeys(filter(None,[public(row.get('guide')),public(row.get('url'))])))
 if not starts:return []
 hosts={hostname(s) for s in starts}
 def permitted(u):
  host=hostname(u)
  if host in hosts:return True
  return any(host.endswith('.'+h) and h.count('.')>=1 and h not in ['edu.cn','com.cn','ac.uk','edu.tw','edu.au','ac.jp','ac.in','org.cn','github.io','wordpress.com','blogspot.com','weebly.com','wixsite.com','google.com'] for h in hosts)
 stack=[(17-i*7,x) for i,x in enumerate(starts)];seen=set();result=[];sources=set()
 for num in range(depth):
  if not stack:break
  stack.sort(key=lambda v:-v[0]);_,page=stack.pop(0)
  if page in seen:continue
  seen.add(page)
  try:
   if stop():return []
   base,data=get(page,3600000,permitted)
   seen.add(base)
   urls,title=readlinks(data,base)
   if num==0 and journals is not None and kind=='school' and row.get('provider')=='ROR':
    journals.extend(campus_journals(row,urls,permitted,stop))
  except Exception as err:
   continue
  for url,n in urls.items():
   if not permitted(url) or url in seen or url in sources or re.search(r'/login|/sign[-_]?in|logout|/register|[?&](?:pass|signature|token|access_key|secret|code|auth)=',url,re.I):continue
   filename=unquote(urlsplit(url).path.split('/')[-1]);key=n+' '+filename
   if bad.search(key):continue
   if re.search(r'\.do[tc]x\b|\.doc\b|download(?:attach)?[.](?:jsp|asp|php)|filedown|/fileup/|/downloadfile|filedownload|download[.]do|downloadwebfiles|/attachment|下载附件|附件下载|\.docx\?',key+' '+url,re.I) or re.search('word.{0,19}template|template.{0,19}word',key,re.I):
    if formatHint.search(key) and (kind=='journal' or writing.search(key)):
     if target and target!=url:continue
     sources.add(url)
     if len(sources)>12:continue
     try:
      if stop():return []
      f,payload=get(url,16000000,permitted)
      legacy=not payload.startswith(b'PK')
      if legacy:
       if converter is None:continue
       normalized=converter(payload)
       if not normalized:continue
       meta=parseword(normalized)
       if meta:meta.update(legacy=True,normalizedSHA=meta['sha'],sha=hashlib.sha256(payload).hexdigest())
      else:meta=parseword(payload)
      if not meta:continue
      result.append(dict(meta,anchor=n,url=url,origin=base,source=row['key'],pageTitle=title))
     except Exception:continue
   else:
    pts=score(url,n,kind)
    if pts and not any(u==url for _,u in stack):stack.append((pts,url))
  if result:break
 return result
def parseword(d):
 z=zipfile.ZipFile(io.BytesIO(d));files=z.infolist()
 if len({v.filename for v in files})!=len(files) or len(files)>1600 or sum(f.file_size for f in files)>62000000 or any(f.compress_type not in [0,8] or f.flag_bits&1 or re.search('vbaProject|activeX|^/|[.][.]/|_xmlsignatures',f.filename,re.I) for f in files):return
 def readxml(name):
  if z.getinfo(name).file_size>8000000:raise ValueError()
  data=z.read(name)
  if b'\x00' in data or re.search(b'<!DOCTYPE|<!ENTITY|macroEnabled',data,re.I):raise ValueError()
  return E.fromstring(data)
 doc,style,ct=map(readxml,['word/document.xml','word/styles.xml','[Content_Types].xml'])
 w='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
 body=doc.find(w+'body')
 if body is None or len(body.findall(w+'p'))<8:return
 # Never retain text or embedded files. Count the language/structure signals only.
 txt=' '.join(t.text or '' for t in body.iter(w+'t'))[:28000]
 terms=re.findall('摘要|关键词|参考文献|引言|绪论|研究方法|结论|abstract|keywords?|references|introduction|methods|results|discussion|summary|acknowledg[e]?ments|bibliography|resumen|palabras clave|bibliograf|zusammenfassung|literaturverzeichnis|论文题目|学位论文|硕士学位|博士学位|学士学位|thesis|dissertation',txt,re.I)
 if len(set(s.lower() for s in terms))<3 or len(txt.strip())<650:return
 sections=list(body.iter(w+'sectPr'))
 if not sections or len(sections)>90:return
 from formats import extract
 layout=extract(body,style)
 if layout:return dict(sha=hashlib.sha256(d).hexdigest(),**layout)

def campus_journals(row,links,permitted,stop):
 """Only journals named by a verified campus host and identified on their own page."""
 from registry import validISSN
 if row['country']!='CN' or row['kind']!='school':return []
 name=row['name']
 if not re.fullmatch('[一-鿿]{2,22}(大学|学院)',name):return []
 found=[];seen=set()
 queue=[u for u,n in links.items() if permitted(u) and len(n)<44 and re.search('学报|期刊中心|学术期刊|期刊社|期刊编辑部',n)]
 for _ in range(4):
  if not queue or stop():break
  u=queue.pop(0)
  if u in seen:continue
  seen.add(u)
  try:
   page,d=get(u,2200000,permitted)
   related,title=readlinks(d,page)
   title=re.sub(r'\s+','',title)
   match=re.search(re.escape(name)+r'学报(?:[（(][\u4e00-\u9fff、·]{1,22}[)）])?',title)
   if not match:
    queue.extend(v for v,n in related.items() if permitted(v) and v not in seen and '学报' in n and len(n)<48)
    continue
   journal=match[0].replace('(','（').replace(')','）')
   plain=re.sub(r'<[^<>]{0,800}>',' ',decode(d))
   ids=set(filter(None,(validISSN(v) for v in re.findall(r'\bISSN[\s:：]*([0-9]{4}\s*[-－–]?\s*[0-9]{3}[0-9X])',plain,re.I))))
   if len(ids)>2 or (not ids and '（' not in journal):continue
   guide=next((v for v,n in related.items() if permitted(v) and re.fullmatch('投稿须知|投稿指南|下载中心|稿件模板|作者指南|投稿要求',n)), '')
   if not guide and not any(re.search('投稿|编辑部|期刊简介|在线阅读|当期目录',n) for n in related.values()):continue
   key='c-'+hashkey(row['key']+'|'+canon(journal))
   if any(x['key']==key for x in found):continue
   found.append(dict(key=key,name=journal,alt='',provider='高校官网',kind='journal',record=row['url'],country='CN',region='China',publisher=name,url=page,guide=guide,issn=sorted(ids),campus=row['key']))
  except (OSError,ValueError,UnicodeError,subprocess.SubprocessError):continue
 return found

