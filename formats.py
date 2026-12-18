"""Recognize plain OOXML paragraph and section settings. Never store manuscript text."""
import re,collections,datetime,hashlib
from urllib.parse import urlsplit
W='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
def child(node,key):
 return node.find(W+key) if node is not None else None
def att(node,key='val'):
 return node.get(W+key) if node is not None else None
def val(node,key):return att(child(node,key))
def props(x):
 p=child(x,'pPr');r=child(x,'rPr');f=child(r,'rFonts');s=child(p,'spacing');i=child(p,'ind')
 values={}
 for k,v,lo,hi in [('sz',val(r,'sz'),10,160),('before',att(s,'before'),0,3000),('after',att(s,'after'),0,3000),('line',att(s,'line'),50,2400),('first',att(i,'firstLine'),0,3000),('chars',att(i,'firstLineChars'),0,1000)]:
  if v and v.isdigit() and lo<=int(v)<=hi:values[k]=int(v)
 for k,v in [('east',att(f,'eastAsia')),('latin',att(f,'ascii') or att(f,'hAnsi'))]:
  if v and re.fullmatch(r'[\w .-]{1,72}',v):values[k]=v
 for k,tag in [('bold','b'),('italic','i')]:
  if child(r,tag) is not None:values[k]=val(r,tag) not in ('false','off','0')
 if val(p,'jc') in ('center','both','left','right','distribute'):values['align']=val(p,'jc')
 if att(s,'lineRule') in ('auto','atLeast','exact'):values['rule']=att(s,'lineRule')
 return values
def page(s):
 size=child(s,'pgSz');m=child(s,'pgMar')
 if size is None or m is None:return
 try:
  x={k:int(att(m,k) or v) for k,v in dict(top=1440,bottom=1440,left=1440,right=1440,header=720,footer=720,gutter=0).items()}
  if any(n<0 or n>4900 for n in x.values()):return
  x.update(width=int(att(size,'w')),height=int(att(size,'h')),columns=int(att(child(s,'cols'),'num') or 1))
  if not all(5700<=x[k]<=24800 for k in ['width','height']) or x['columns'] not in [1,2]:return
  if x['left']+x['right']+x['gutter']>x['width']-2500 or x['top']+x['bottom']>x['height']-2500:return
  return x
 except (ValueError,TypeError):return
def extract(body,styles):
 nodes={att(m,'styleId'):m for m in styles.iter(W+'style') if att(m,'type')=='paragraph' and att(m,'styleId')}
 if not nodes or len(nodes)>2200:return
 def named(reg):return next((k for k,n in nodes.items() if re.match(reg,val(n,'name') or '',re.I)),None)
 default=next((k for k,n in nodes.items() if att(n,'default')=='1'),None) or named('^(normal|正文)$') or next(iter(nodes))
 d=child(styles,'docDefaults')
 base={**props(child(d,'rPrDefault')),**props(child(d,'pPrDefault'))}
 cache={}
 def resolve(k,prior=()):
  if k not in nodes or k in prior or len(prior)>16:return base
  if k not in cache:cache[k]={**resolve(val(nodes[k],'basedOn'),prior+(k,)),**props(nodes[k])}
  return cache[k]
 def text(n):return ''.join(t.text or '' for t in n.iter(W+'t')).strip()
 parts=[];part=[];freq=collections.Counter();pages=[]
 for p in body:
  if p.tag not in [W+'p',W+'sectPr']:continue
  pr=child(p,'pPr');end=p if p.tag==W+'sectPr' else child(pr,'sectPr')
  value=text(p);idx=val(pr,'pStyle');k=idx or default
  if value and next(p.iter(W+'instrText'),None) is None:
   part.append((p,idx,value))
   if k in nodes and len(value)>=24 and end is None and not re.match(r'toc|目录|heading|标题|caption|题注|author|title|index',val(nodes[k],'name') or '',re.I) and val(child(nodes[k],'pPr'),'outlineLvl') not in list('012345678'):
    freq[k]+=min(len(value),240)
  if end is not None:
   parts.append(part);part=[];pages.append(page(end))
 ok=[i for i,x in enumerate(pages) if x and parts[i]]
 if not ok or len(pages)>90:return
 primary=named('^(论文正文|学位论文正文|thesis body|main text|maintext)$') or (freq.most_common(1)[0][0] if freq else default)
 ids={'p':primary,'title':named('^(title|标题|titel|título)$'),'caption':named('^(caption|题注|beschriftung|legenda)$')}
 for n in [1,2,3]:
  ids['h'+str(n+1)]=named(r'^(heading|标题|標題|überschrift|titre|título|otsikko)\s*'+str(n)+'$') or next((k for k,v in nodes.items() if val(child(v,'pPr'),'outlineLvl')==str(n-1)),None)
 def rank(i):
  if any(len(t)<90 and (j<6 or k==ids['h2']) and re.match(r'^(?:第[1一]章|[1Ⅰ][.\s　]+)?(?:绪论|引言|前言|introduction\b|chapter\s+(?:1|I)\b|einleitung\b|introdução\b)',t,re.I) and '...' not in t and '\t' not in t for j,(_,k,t) in enumerate(parts[i])):return 2,-i
  if any(k and k==ids['h2'] and re.match('^(第.{1,3}章|chapter [1i])',t,re.I) for _,k,t in parts[i]):return 1,-i
  return 0,sum(min(200,len(t)) for _,k,t in parts[i]),i
 index=max(ok,key=rank)
 style={k:resolve(v).copy() for k,v in ids.items() if v}
 votes=collections.defaultdict(collections.Counter);cnt=0
 for p,k,t in parts[index]:
  if k!=primary and not (not k and primary in ['1','a','Normal','0']):continue
  if len(t)<12 or re.match(r'^(\[|目录|Fig|Table|图|表|Contents|参考文献)',t,re.I):continue
  cnt+=1
  run=max(p.findall(W+'r'),key=lambda x:len(text(x)),default=None)
  for attr,value in {**props(p),**props(run)}.items():
   if attr not in ['bold','italic','align']:votes[attr][value]+=1
 for attr,v in votes.items():
  value,n=v.most_common(1)[0]
  if n>=max(2,cnt*.45):style['p'][attr]=value
 if not style['p'] or not any(k in style['p'] for k in ['sz','east','latin','line']):return
 return dict(page=pages[index],style=style,section=index+1,sections=len(pages))
def discipline(s):
 for title,pattern in [
 ('医学与健康','医[学药院疗师]|临床|外科|内科|护理|健康|肿瘤|药学|中药|medicine|medic(al|in)|pharmac|biomed|health|clinical|surg|oncolog|nurs(ing|e)|dental|patholog'),
 ('农林与食品','农业|林业|园艺|农林|作物|水产|畜牧|食品|农学|agricult|food|horticultur|forestr|veterin|agronom'),
 ('数学与计算','数学|计算机|软件|人工智能|网络|信息技术|math|statistics|informatics|comput|software|artificial intelligence'),
 ('理学与环境','化学|物理|天文|生物|地理|地质|地球|生态|环境|海洋|气象|自然科学|chem|physics|biolog|biodivers|ecolog|environment|geolog|geograph|climate|astronomy'),
 ('工程与技术','工程|材料|电[力子气]|通信|建筑|机械|水利|交通|工业|自动化|科技|技术|能源|engineering|material|technolog|architect|construction|electronics|robotics'),
 ('经济与管理','经济|会计|金融|管理|财经|贸易|management|business|economic|financ|accounting|marketing'),
 ('教育与心理','教育|教学|心理|师范|体育|educat|learning|psycholog|pedagog|sport'),
 ('法政与社会','法学|法律|政治|社会|国际关系|新闻|传播|law|politic|social science|sociolog|journalism|communication'),
 ('人文与艺术','历史|历史学|文学|美术|艺术|文化|语言|哲学|music|history|philosoph|linguist|literature|humanit|religio|literary|arts')]:
  if re.search(pattern,s,re.I):return title
 return '综合或未分类'
def continent(cc):
 for part,codes in [('亚洲','cn jp kr in id tw hk sg tr ir pk il my th vn cy ae sa bd kz uz iq ph lk sy ps lb jo kh la mo np qa om bh kw ye az am ge af mn bt bn mv mm kg tj tm'),('欧洲','gb de fr it es ru se ch at nl ie fi be no dk pt pl gr cz bg ro ua hu ee hr is rs sk si al lt lv md by ba mk mt lu ad sm xk me'),('北美洲','us ca mx pa cr cu do gt sv tt jm pr hn ni ht bz bs bb'),('南美洲','br ar cl co ve pe uy ec bo gy py sr'),('大洋洲','au nz pg fj'),('非洲','za eg ng ma ke dz et gh ly tz ug sd cm ci ml sn cd ao zm zw mg bw ls bj tn rw na mz mu bf ne tg so ga')]:
  if cc.lower() in codes.split():return part
 return '未注明'
def make_row(row,f):
 s=f['anchor'];school=row['kind']=='school'
 if school and not re.search('学位论文|硕士论文|博士论文|毕业论文|本科生论文|論文|thes[ei]s|dissertation|doctoral|bachelor|master|skripsi|tese|tesis|abschlussarbeit',s,re.I):return
 if re.search('申请|答辩|中期|开题|封面|协议|许可|说明书|推荐|计划表|通知|submission form|propos(al|ition)|certificate|front matter|title ?page|sample article|copyright|cover sheet|abstract only',s,re.I):return
 degree=' / '.join(t for t,r in [('学士','本科|学士|bachelor'),('硕士','硕士|碩士|master'),('博士','博士|doctor|phd')] if re.search(r,s,re.I)) if school else ''
 major=discipline(s if school else row.get('subject','')+' '+row['name'])
 if school and major=='综合或未分类':major='未注明'
 faculty=next(iter(re.findall(r'[\u4e00-\u9fff]{2,12}学院',s)),'未注明') if school else row.get('publisher') or '未注明'
 marker=hashlib.sha256((row['key']+'|'+f['url']).encode()).hexdigest()[:22]
 scope=re.sub(r'\.(?:docx?|dotx)$','',s,flags=re.I).strip()[:74]
 return dict(id='live_'+marker,issn=row.get('issn',[]),countryName=row.get('region',''),legacy=f.get('legacy',False),normalizedSHA=f.get('normalizedSHA',f['sha']),sourceKey=row['key'],dynamic=True,sha=f['sha'],url=f['url'],origin=f['origin'],scope=scope or 'Word',kind=row['kind'],school=row['name'],original=row.get('alt') or row['name'],faculty=faculty,major=major,degree=degree or '未注明',continent=continent(row['country']),region=('中国' if row['country']=='CN' else row['region']) if school else ('中国期刊' if row['country']=='CN' else '国际期刊'),checked=datetime.date.today().isoformat(),**{k:f[k] for k in ('style','page','section','sections')})
