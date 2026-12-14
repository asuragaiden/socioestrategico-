"""Schedule new articles on the two verified institutional pages only.
Pushes and default manual runs are read-only. No historical bulk posts or mutation retries.
"""
import json
import os
import runpy
from pathlib import Path
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from html.parser import HTMLParser

ROOT=Path(__file__).resolve().parents[1]
BASE="https://socioestrategico.pro/"
TZ=ZoneInfo("America/Mexico_City")
START=date(2026,12,15)
SLOTS={"facebook":[(9,30),(13,30),(19,30)],
       "linkedin":[(10,0),(17,0)]}
ACTIVE={"scheduled","sending","needs_approval"}
STATUSES=["draft","error","needs_approval","scheduled","sending","sent"]
WRITE=os.environ.get("BUFFER_WRITE")=="yes"
api=runpy.run_path(str(ROOT/"scripts/buffer-connection.py"))
graphql=api["graphql"]

def utc(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")

def local(value):
    return datetime.fromisoformat(value.replace("Z","+00:00")).astimezone(TZ) if value else None

class Meta(HTMLParser):
    image=None
    canonical=None
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="meta" and a.get("property")=="og:image":
            self.image=a.get("content")
        if tag=="link" and a.get("rel")=="canonical":
            self.canonical=a.get("href")

def fetch(url,limit):
    with urlopen(Request(url,headers={"User-Agent":"SocioEstrategico-Social/1.0"}),timeout=20) as r:
        if r.status!=200 or r.geturl()!=url:
            raise RuntimeError("Recurso publico no verificado")
        return r.read(limit),r.headers.get_content_type()

def verify(p):
    slug=p["slug"]
    url=BASE+"blog/"+slug+".html"
    raw,mime=fetch(url,2_000_000)
    m=Meta()
    m.feed(raw.decode("utf-8"))
    if mime!="text/html" or m.canonical!=url:
        raise RuntimeError("Canonica publica incorrecta")
    if not m.image or not m.image.startswith(BASE+"blog/og/"+slug+".jpg"):
        raise RuntimeError("Portada incorrecta")
    img,mime=fetch(m.image,4_000_000)
    if mime!="image/jpeg" or not img.startswith(b"\xff\xd8") or len(img)<5000:
        raise RuntimeError("Portada no verificada")
    return url,m.image

def list_posts(org,channel,statuses,since=None):
    filters={"channelIds":[channel],"status":statuses}
    if since is not None:
        filters["startDate"]=utc(since)
    query="""query ($input: PostsInput!, $after: String) {
      posts(input: $input, first: 50, after: $after) {
        edges { node { id text status dueAt sentAt } }
        pageInfo { hasNextPage endCursor }
      }
    }"""
    result=[]
    after=None
    for _ in range(20):
        data=graphql(query,{"input":{"organizationId":org,"filter":filters},"after":after})["posts"]
        result.extend(edge["node"] for edge in data["edges"])
        if not data["pageInfo"]["hasNextPage"]:
            return result
        cursor=data["pageInfo"]["endCursor"]
        if not cursor or cursor==after:
            raise RuntimeError("Paginacion incompleta")
        after=cursor
    raise RuntimeError("Historial incompleto; no publicar")

def copy_for(p,service,url):
    if p.get("social_channel")!=service:
        raise ValueError("Canal editorial incorrecto")
    text=p["social_copy"].strip()
    return text+"\n\n"+url+"?"+urlencode({"utm_source":service,
        "utm_medium":"organic_social","utm_campaign":"blog_socio_estrategico","utm_content":p["slug"]})

MUTATION="""mutation ($input: CreatePostInput!) {
  createPost(input: $input) {
    ... on PostActionSuccess { post { id status dueAt assets { id mimeType } } }
    ... on MutationError { message }
  }
}"""

def schedule(service,c,org,posts,now,verified,snapshots):
    if c["isQueuePaused"]:
        raise RuntimeError(service+": cola pausada")
    history,all_posts=snapshots[service]
    other_posts=[x for name,(_,snapshot) in snapshots.items() if name!=service for x in snapshot.values()]
    active_count=sum(p["status"] in ACTIVE for p in all_posts.values())
    room=max(0,10-active_count)
    occupied={}
    for p in all_posts.values():
        if p["status"] not in ACTIVE|{"sent"}:
            continue
        dt=local(p.get("sentAt") if p["status"]=="sent" else p.get("dueAt"))
        if dt is None:
            if p["status"] in ACTIVE:
                raise RuntimeError(service+": post activo sin horario; revisar Buffer")
            continue
        occupied.setdefault(dt.date(),[]).append(dt)
    available=[]
    for offset in (0,1):
        day=now.date()+timedelta(days=offset)
        used=occupied.get(day,[])
        capacity=max(0,len(SLOTS[service])-len(used))
        slots=[datetime.combine(day,time(h,m),TZ) for h,m in SLOTS[service]]
        slots=[dt for dt in slots if dt>now+timedelta(minutes=10)
               and all(abs((dt-u).total_seconds())>=3600 for u in used)]
        available.extend(slots[:capacity])
    available=available[:min(room,len(SLOTS[service]))]
    # A failed or draft post also blocks duplicates, requiring human review.
    candidates=[]
    for p in posts:
        if p.get("social_channel")!=service:
            continue
        url=BASE+"blog/"+p["slug"]+".html"
        if any(url in (x.get("text") or "") for x in other_posts):
            print(f"OMITIDO {service} {p['slug']}: ya existe en otro canal",flush=True)
            continue
        matches=[x for x in all_posts.values() if url in (x.get("text") or "")]
        if matches:
            if any(x["status"] in {"error","draft","needs_approval"} for x in matches):
                print(f"REVISAR {service} {p['slug']}: estado no publicable; no duplicar",flush=True)
            continue
        candidates.append(p)
    print(f"PASS {service}: cola {active_count}/10; candidatos {len(candidates)}; horarios disponibles {len(available)}",flush=True)
    for p in candidates:
        if not available:
            break
        try:
            if p["slug"] not in verified:
                verified[p["slug"]]=verify(p)
            url,image=verified[p["slug"]]
        except Exception:
            print(f"OMITIDO {service} {p['slug']}: recurso publico no verificable",flush=True)
            continue
        dt=available.pop(0)
        if not WRITE:
            print(f"SIMULADO {service} {p['slug']} {dt.isoformat()}",flush=True)
            continue
        payload={"channelId":c["id"],"text":copy_for(p,service,url),
            "schedulingType":"automatic","mode":"customScheduled","dueAt":utc(dt),
            "needsApproval":False,"aiAssisted":True,"assets":[{"image":{"url":image}}]}
        if service=="facebook":
            payload["metadata"]={"facebook":{"type":"post"}}
        # Do not retry writes with an ambiguous outcome.
        data=graphql(MUTATION,{"input":payload})["createPost"]
        result=data.get("post")
        if not result or result.get("status")!="scheduled":
            raise RuntimeError(f"{service}: resultado inesperado; revisar Buffer antes de repetir")
        print(f"PROGRAMADO {service} {p['slug']} {result.get('dueAt')} ({len(result.get('assets') or [])} imagen)",flush=True)
    errors=[p for p in history if p["status"]=="error" and "utm_campaign=blog_socio_estrategico" in (p.get("text") or "")]
    if errors:
        raise RuntimeError(f"{service}: {len(errors)} publicaciones con error; revisar Buffer")

def main():
    now=datetime.now(TZ)
    floor=max(START,now.date()-timedelta(days=6))
    posts=[p for p in json.loads((ROOT/"content/posts.json").read_text())
           if floor<=date.fromisoformat(p["date"])<=now.date()]
    posts.sort(key=lambda p:p["date"])
    # Editorial routing is exclusive and deliberately fails closed for missing data.
    slugs=set()
    copies=set()
    assigned={}
    eligible=[]
    invalid=False
    for p in posts:
        service=p.get("social_channel")
        raw=p.get("social_copy")
        text=raw.strip() if isinstance(raw,str) else ""
        normalized=" ".join(text.casefold().split())
        key=(p["date"],service)
        if (service not in SLOTS or not 25<=len(text.split())<=180
                or "http://" in normalized or "https://" in normalized or "www." in normalized
                or normalized in copies or p["slug"] in slugs
                or assigned.get(key,0)>=len(SLOTS.get(service,[]))):
            print(f"OMITIDO {p['slug']}: asignacion/copy editorial ausente, invalido o duplicado",flush=True)
            invalid=True
            continue
        slugs.add(p["slug"])
        copies.add(normalized)
        assigned[key]=assigned.get(key,0)+1
        eligible.append(p)
    posts=eligible
    channels=api["find_channels"]()
    orgs=graphql("query { account { organizations { id } } }")["account"]["organizations"]
    mapping={}
    for org in orgs:
        ids={c["id"] for c in graphql("query ($org: OrganizationId!) { channels(input: {organizationId: $org}) { id } }",{"org":org["id"]})["channels"]}
        for service,c in channels.items():
            if c["id"] in ids:
                if service in mapping:
                    raise RuntimeError("Organizacion ambigua")
                mapping[service]=org["id"]
    if set(mapping)!=set(channels):
        raise RuntimeError("Canales sin organizacion")
    print(f"Modo {'PUBLICACION' if WRITE else 'SOLO LECTURA'}; articulos elegibles {len(posts)} desde {floor}",flush=True)
    if set(channels)!=set(SLOTS):
        raise RuntimeError("No se verificaron los dos canales institucionales")
    # Read both histories before any write, so a change of routing cannot mirror a recent article.
    snapshots={}
    for service,c in channels.items():
        org=mapping[service]
        active=list_posts(org,c["id"],sorted(ACTIVE))
        history=list_posts(org,c["id"],STATUSES,now-timedelta(days=14))
        snapshots[service]=(history,{p["id"]:p for p in active+history})
    verified={}
    failures=["metadatos editoriales"] if invalid else []
    for service,c in channels.items():
        try:
            schedule(service,c,mapping[service],posts,now,verified,snapshots)
        except RuntimeError as exc:
            print(f"ERROR {service}: {exc}",flush=True)
            failures.append(service)
    if failures:
        raise SystemExit("Revision necesaria; no repetir escrituras a ciegas")
    print("PASS distribucion institucional",flush=True)

if __name__=="__main__":
    main()
