"""Check SEO invariants before deploying. Standard library only."""
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urlsplit,unquote
import json,re,sys,xml.etree.ElementTree as ET
ROOT=Path(__file__).resolve().parents[1];BASE='https://socioestrategico.pro/'
class Page(HTMLParser):
 def __init__(self,text):
  super().__init__(convert_charrefs=True);self.tags=[];self.ids=[];self.refs=[];self.feed(text)
 def handle_starttag(self,tag,attrs):
  a=dict(attrs);self.tags.append((tag,a))
  if 'id' in a:self.ids.append(a['id'])
  if tag in ['a','link'] and 'href' in a:self.refs.append(a['href'])
  if tag in ['img','script'] and 'src' in a:self.refs.append(a['src'])
 def attrs(self,tag,**match):return [a for t,a in self.tags if t==tag and all(a.get(k)==v for k,v in match.items())]
# Optional repository path manifest is for sparse local validation only.
known=set(json.loads(Path(sys.argv[1]).read_text())) if len(sys.argv)>1 else {x.relative_to(ROOT).as_posix() for x in ROOT.rglob('*') if x.is_file()}
known|={x.relative_to(ROOT).as_posix() for x in ROOT.rglob('*') if x.is_file()}
ns={'s':'http://www.sitemaps.org/schemas/sitemap/0.9'}
urls=[n.text for n in ET.parse(ROOT/'sitemap.xml').findall('s:url/s:loc',ns)]
assert len(urls)==len(set(urls)),'Duplicate sitemap URLs'
titles=[];descriptions=[]
for url in urls:
 assert url.startswith(BASE) and not urlsplit(url).query,url
 rel=url[len(BASE):] or 'index.html'
 if rel.endswith('/'):rel+='index.html'
 text=(ROOT/rel).read_text();p=Page(text)
 assert len(p.attrs('h1'))==1,(rel,'H1 count')
 assert len(p.ids)==len(set(p.ids)),(rel,'duplicate IDs')
 assert p.attrs('html')[0]['lang']=='es-MX',(rel,'language')
 canonical=p.attrs('link',rel='canonical');assert len(canonical)==1 and canonical[0]['href']==url,(rel,'canonical')
 robots=p.attrs('meta',name='robots');assert len(robots)==1 and 'noindex' not in robots[0]['content'],(rel,'robots')
 desc=p.attrs('meta',name='description');assert len(desc)==1 and desc[0]['content'].strip(),(rel,'description');descriptions.append(desc[0]['content'])
 title=re.findall(r'<title>(.*?)</title>',text);assert len(title)==1 and title[0].strip(),(rel,'title');titles.append(title[0])
 for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>',text):
  graph=json.loads(block)['@graph'];assert any(n.get('@type')=='WebSite' for n in graph),(rel,'WebSite schema')
 for ref in p.refs:
  u=urlsplit(ref)
  if u.scheme and not ref.startswith(BASE):continue
  if u.netloc and u.netloc!='socioestrategico.pro':continue
  if not u.path:
   if u.fragment:assert unquote(u.fragment) in p.ids,(rel,ref,'missing anchor')
   continue
  path=unquote(u.path)
  if path.startswith('/'):target=path.lstrip('/')
  else:target=(Path(rel).parent/path).as_posix()
  if not target or target.endswith('/'):target+='index.html'
  assert target in known,(rel,ref,'missing file')
  if u.fragment and (ROOT/target).exists():
   target_page=Page((ROOT/target).read_text());assert unquote(u.fragment) in target_page.ids,(rel,ref,'missing target anchor')
 print('PASS',rel)
assert len(titles)==len(set(titles)),'Duplicate titles'
assert len(descriptions)==len(set(descriptions)),'Duplicate descriptions'
for rel in ['adn-acceso.html','adn-crm-admin.html','diagnostico-financiero.html','404.html']:
 page=Page((ROOT/rel).read_text());assert any('noindex' in a['content'] for a in page.attrs('meta',name='robots')),rel
 assert BASE+rel not in urls,rel
home=Page((ROOT/'index.html').read_text());assert 'docencia' in home.ids,'Teaching content must be static'
assert len(home.attrs('details',**{'class':'mobile-menu'}))==1,'Mobile menu missing'
assert 'Sitemap: '+BASE+'sitemap.xml' in (ROOT/'robots.txt').read_text()
ET.parse(ROOT/'blog/feed.xml')

# A fresh publication must appear consistently in every discovery surface.
posts=json.loads((ROOT/'content/posts.json').read_text())
blog_urls={BASE+'blog/'+p['slug']+'.html' for p in posts}
assert blog_urls.issubset(set(urls)),('Articles missing from sitemap',sorted(blog_urls-set(urls)))
feed=ET.parse(ROOT/'blog/feed.xml').getroot()
rss_urls=[n.text for n in feed.findall('./channel/item/link')]
assert len(rss_urls)==len(set(rss_urls)) and set(rss_urls)==blog_urls,'RSS and article manifest mismatch'
blog_index=(ROOT/'blog/index.html').read_text()
for p in posts:
 assert '/blog/'+p['slug']+'.html' in blog_index,(p['slug'],'missing blog index link')
# Each article must ship a real 1200x630 JPEG and the metadata Facebook needs.
for post in posts:
 social_path='blog/og/'+post['slug']+'.jpg'
 cover=ROOT/social_path
 assert cover.is_file() and cover.stat().st_size>5000,(social_path,'missing social cover')
 assert cover.read_bytes()[:2]==bytes([255,216]),(social_path,'not a JPEG')
 page=Page((ROOT/('blog/'+post['slug']+'.html')).read_text())
 images=page.attrs('meta',**{'property':'og:image'})
 assert len(images)==1 and images[0]['content'].startswith(BASE+social_path+'?v='),(post['slug'],'missing og:image')
 assert page.attrs('meta',**{'property':'og:image:width'})[0]['content']=='1200',post['slug']
 assert page.attrs('meta',**{'property':'og:image:height'})[0]['content']=='630',post['slug']
 cards=page.attrs('meta',name='twitter:card')
 assert len(cards)==1 and cards[0]['content']=='summary_large_image',post['slug']
 assert len(page.attrs('meta',name='twitter:image'))==1,(post['slug'],'missing twitter:image')
blog_cover=ROOT/'blog/og/ideas-para-decidir.jpg'
assert blog_cover.is_file() and blog_cover.read_bytes()[:2]==bytes([255,216]),'Blog index cover missing'
by_date=sorted(posts,key=lambda p:p['date'],reverse=True)
home_links={a['href'] for a in home.attrs('a') if 'href' in a}
for p in by_date[:5]:
 assert '/blog/'+p['slug']+'.html' in home_links,(p['slug'],'missing latest homepage link')
for service in ['consultoria-de-negocios.html','inteligencia-en-marketing.html','estrategia-comercial.html','platicas-y-workshops.html']:
 page=Page((ROOT/service).read_text())
 hrefs={a['href'] for a in page.attrs('a') if 'href' in a}
 for p in [x for x in by_date if x['service']==service][:5]:
  assert '/blog/'+p['slug']+'.html' in hrefs,(service,p['slug'],'missing related link')
for url in [BASE,BASE+'blog/']:
 node=next(n for n in ET.parse(ROOT/'sitemap.xml').findall('s:url',ns) if n.findtext('s:loc',namespaces=ns)==url)
 assert node.findtext('s:lastmod',namespaces=ns),(url,'missing latest modification date')

print('PASS sitemap, RSS, fresh homepage and service links, canonical URLs and noindex boundaries')

# Stable hub navigation and bounded recommendations. Every article must remain
# reachable from the blog index, and related links must point to distinct posts.
hubs={'mercados','negocios','marketing','workshops'}
landing=Page(blog_index)
assert hubs.issubset(set(landing.ids)), 'Missing thematic hubs'
for key in hubs:
 assert '/blog/#'+key in home_links, (key,'missing homepage hub link')
for post in posts:
 rel='blog/'+post['slug']+'.html'
 page_text=(ROOT/rel).read_text()
 assert '<section class="related">' in page_text,(rel,'missing related section')
 related=Page(page_text.split('<section class="related">',1)[1])
 links={a['href'] for a in related.attrs('a') if a.get('href','').startswith('/blog/') and a['href'].endswith('.html')}
 assert 0<len(links)<=6,(rel,'related link count',len(links))
 assert '/'+rel not in links,(rel,'self recommendation')
 assert any(a.get('href') in {'/blog/#'+key for key in hubs} for a in related.attrs('a')),(rel,'missing hub link')
# Exact duplicate bodies are a hard stop; semantic similarity needs editorial review.
assert len({p['body'].strip() for p in posts})==len(posts),'Exact duplicate article body'
print('PASS thematic hubs, bounded related links and exact duplicate content check')
