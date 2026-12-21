"""Schedule new articles on the two verified institutional pages only.
Pushes and default manual runs are read-only. No historical bulk posts or mutation retries.
"""
import base64
import json
import os
import runpy
import re
import time as clock
from collections import Counter
from pathlib import Path
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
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
WRITE_REQUESTED=os.environ.get("BUFFER_WRITE")=="yes"
# Emergency switch. Pushes and default manual runs remain read-only.
# Independently inconsistent histories still block all writes in main().
AUDIT_ONLY=False
WRITE=WRITE_REQUESTED and not AUDIT_ONLY
# Successful createPost responses recorded in Actions runs 3, 5, 8, 10, 13 and 14.
# Immutable migration floor: the durable ledger must contain every one.
KNOWN_ACCEPTED={
    "facebook":{
        "denue-mapa-competidores-negocio-local",
        "inteligencia-marca-o-investigacion-mercados",
        "ventas-b2b-evitar-cotizaciones-urgentes-sin-alcance",
        "denue-negocio-no-aparece-como-verificar",
        "inteligencia-marca-medir-recomendacion-que-convierte",
        "consultoria-duplicidad-reportes-entre-sucursales",
        "denue-exportar-lista-excel-sin-perder-filtros",
        "inteligencia-marca-auditar-campana-y-pagina-destino",
    },
    "linkedin":{
        "denue-comparar-cobertura-cartera-por-municipio",
        "workshop-probar-formato-cotizacion-entre-areas",
        "denue-comparar-ediciones-cambios-establecimientos",
        "workshop-calibrar-criterios-calidad-casos",
        "denue-estimar-demanda-b2b-escenarios-consumo",
    },
}
api=runpy.run_path(str(ROOT/"scripts/buffer-connection.py"))
graphql=api["graphql"]

# Separate branch: no state commits to main or site builds. Entries contain
# only already-public article slugs, service and state; no IDs/tokens/copies.
LEDGER_BRANCH="buffer-ledger"
LEDGER_URL="https://api.github.com/repos/asuragaiden/socioestrategico-/contents/ledger.json"

def ledger_request(method, data=None):
    token=os.environ.get("BUFFER_LEDGER_TOKEN")
    if not token:
        raise RuntimeError("Falta el token del registro de distribucion")
    url=LEDGER_URL+("?ref="+LEDGER_BRANCH if method=="GET" else "")
    request=Request(url, method=method, headers={
        "Authorization":"Bearer "+token,
        "Accept":"application/vnd.github+json",
        "Content-Type":"application/json",
        "X-GitHub-Api-Version":"2022-11-28",
    }, data=json.dumps(data).encode() if data is not None else None)
    try:
        with urlopen(request,timeout=20) as response:
            return json.load(response)
    except HTTPError as exc:
        raise RuntimeError(f"Registro GitHub HTTP {exc.code}; no repetir escrituras") from None
    except (URLError,TimeoutError,ValueError):
        raise RuntimeError("Registro GitHub no verificable; no repetir escrituras") from None

class Ledger:
    def __init__(self):
        current=ledger_request("GET")
        self.sha=current.get("sha")
        try:
            self.entries=json.loads(base64.b64decode(current["content"]))["articles"]
        except (KeyError,ValueError,TypeError):
            raise RuntimeError("Registro de distribucion invalido") from None
        if not self.sha or not isinstance(self.entries,dict):
            raise RuntimeError("Registro de distribucion incompleto")
        for slug,entry in self.entries.items():
            if (not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*",slug)
                    or not isinstance(entry,dict) or entry.get("service") not in SLOTS
                    or entry.get("state") not in {"reserved","confirmed","observed"}):
                raise RuntimeError("Entrada de registro invalida")
        for service,slugs in KNOWN_ACCEPTED.items():
            if any(self.entries.get(slug)!={"service":service,"state":"confirmed"} for slug in slugs):
                raise RuntimeError("Registro historico incompleto; no publicar")

    def save(self, slug, service, state):
        if not WRITE:
            raise RuntimeError("Escritura de registro prohibida en modo lectura")
        current=self.entries.get(slug)
        if state in {"reserved","observed"} and current is not None:
            raise RuntimeError("Articulo ya reservado; no repetir")
        if state=="confirmed" and current!={"service":service,"state":"reserved"}:
            raise RuntimeError("Reserva no verificable; no repetir")
        updated=dict(self.entries)
        updated[slug]={"service":service,"state":state}
        encoded=base64.b64encode((json.dumps({"articles":updated},sort_keys=True,indent=2)+"\n").encode()).decode()
        # Contents API checks the old blob SHA: a stale run cannot overwrite a reservation.
        result=ledger_request("PUT",{"branch":LEDGER_BRANCH,"sha":self.sha,
            "message":f"Buffer ledger: {state} {service} {slug}","content":encoded})
        new_sha=(result.get("content") or {}).get("sha")
        if not new_sha:
            raise RuntimeError("Registro no confirmado; no repetir escrituras")
        self.sha=new_sha
        self.entries=updated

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

def list_posts(org,channel=None,statuses=None,since=None):
    filters={}
    if channel is not None:
        filters["channelIds"]=[channel]
    if statuses is not None:
        filters["status"]=statuses
    if since is not None:
        filters["startDate"]=utc(since)
    query="""query ($input: PostsInput!, $after: String) {
      posts(input: $input, first: 50, after: $after) {
        edges { node { id channelId text status dueAt sentAt createdAt } }
        pageInfo { hasNextPage endCursor }
      }
    }"""
    result=[]
    seen_ids=set()
    seen_cursors=set()
    after=None
    for _ in range(20):
        data=graphql(query,{"input":{"organizationId":org,"filter":filters},"after":after})["posts"]
        for edge in data["edges"]:
            node=edge["node"]
            if not node.get("id") or not node.get("channelId") or node.get("status") not in STATUSES:
                raise RuntimeError("Registro de historial incompleto o desconocido")
            if channel is not None and node["channelId"]!=channel:
                raise RuntimeError("Buffer devolvio registros de otro canal")
            if node["id"] in seen_ids:
                raise RuntimeError("Historial paginado con registros duplicados; no publicar")
            seen_ids.add(node["id"])
            result.append(node)
        if not data["pageInfo"]["hasNextPage"]:
            return result
        cursor=data["pageInfo"]["endCursor"]
        if not cursor or cursor in seen_cursors:
            raise RuntimeError("Paginacion incompleta")
        seen_cursors.add(cursor)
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
    __typename
    ... on PostActionSuccess { post { id channelId text status dueAt assets { id mimeType } } }
    ... on MutationError { message }
  }
}"""

def safe_error(value, sensitive=()):
    """Useful mutation diagnostics without credentials, private identifiers or URLs."""
    message=str(value or "sin mensaje")
    for secret in (os.environ.get("BUFFER_API_KEY"), *sensitive):
        if secret:
            message=message.replace(str(secret), "[redactado]")
    message=re.sub(r"https?://[^\s]+", "[url]", message)
    message=re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "[correo]", message)
    message=re.sub(r"\b[A-Za-z0-9_-]{20,}\b", "[id/token]", message)
    message=re.sub(r"[\x00-\x1f\x7f]", " ", message)
    return message[:300]

def article_url(slug):
    return BASE+"blog/"+slug+".html"

def matches_article(post, slug):
    # URL in Buffer text may include campaign UTMs; exclude exact article regardless.
    return article_url(slug) in (post.get("text") or "")

def recently_relevant(post, since):
    for field in ("createdAt","dueAt","sentAt"):
        value=post.get(field)
        if value and local(value)>=since:
            return True
    return False

def snapshot_channel(service, channel, org, now, org_all, ledger):
    """Read unfiltered-by-status/date results; filter locally.
    The Dec 19 audit established that Buffer's status/startDate filters
    returned zero although full channel history contained posts.
    """
    full=list_posts(org,channel)
    wide=[p for p in org_all if p["channelId"]==channel]
    direct={p["id"]:p for p in full}
    cross={p["id"]:p for p in wide}
    all_posts={**cross,**direct}
    issues=[]
    if direct.keys()!=cross.keys():
        issues.append("historial del canal y de la organizacion no coinciden")
    else:
        fields=("status","text","dueAt","sentAt")
        if any(any(direct[pid].get(f)!=cross[pid].get(f) for f in fields) for pid in direct):
            issues.append("estado o contenido del historial inconsistente")
    witnesses=[slug for slug,entry in ledger.entries.items()
               if entry["service"]==service and entry["state"]=="confirmed"]
    if witnesses and not all_posts:
        issues.append("historial vacio pese a tener publicaciones registradas")
    absent=sorted(slug for slug in witnesses if not any(
        matches_article(p,slug) for p in all_posts.values()))
    if absent:
        # A sent post may no longer expose the original URL in Buffer.
        # The independent ledger blocks every historical slug, regardless.
        for slug in absent:
            print(f"AVISO {service} {slug}: confirmado en registro, enlace original ausente; no se republicara",flush=True)
    recent=[p for p in all_posts.values() if recently_relevant(p,now-timedelta(days=14))]
    counts=Counter(p["status"] for p in all_posts.values())
    active=sum(p["status"] in ACTIVE for p in all_posts.values())
    print(f"AUDITORIA {service}: cola_local={active} recientes_local={len(recent)} "
          f"historial_canal={len(full)} historial_org={len(wide)} "
          f"estados={dict(sorted(counts.items()))}",flush=True)
    if issues:
        print(f"BLOQUEADO {service}: "+"; ".join(issues),flush=True)
    return (recent,all_posts),issues

def history_matches(post, article):
    # LinkedIn can change the displayed link after sending. Same editorial copy
    # is a conservative secondary exclusion, never proof of successful sending.
    if matches_article(post,article["slug"]):
        return True
    raw=article.get("social_copy") or ""
    copy=" ".join(raw.casefold().split())
    text=" ".join((post.get("text") or "").casefold().split())
    return bool(copy) and (text==copy or text.startswith(copy+" "))

def report_duplicates(posts,snapshots):
    for article in posts:
        slug=article["slug"]
        counts={service:sum(history_matches(p,article) for p in all_posts.values())
                for service,(_,all_posts) in snapshots.items()}
        if sum(counts.values())>1:
            print(f"DUPLICADO HISTORICO {slug}: "+
                  "; ".join(f"{k}={v}" for k,v in counts.items() if v),flush=True)

def validate_created(post,channel,slug,expected_due):
    if not post or not post.get("id") or post.get("channelId")!=channel:
        raise RuntimeError("Respuesta del post sin identificador o canal verificado")
    if post.get("status")!="scheduled":
        raise RuntimeError("Estado del post no programado: "+safe_error(post.get("status")))
    if local(post.get("dueAt"))!=expected_due or not matches_article(post,slug):
        raise RuntimeError("Horario o contenido del post no coincide")
    if not any((a.get("mimeType") or "").startswith("image/") for a in post.get("assets") or []):
        raise RuntimeError("No se confirmo la portada del post")

def confirm_post(post,channel,slug,expected_due,org):
    validate_created(post,channel,slug,expected_due)
    query="""query ($input: PostInput!) {
      post(input: $input) { id channelId text status dueAt assets { id mimeType } }
    }"""
    # Retry ONLY reads. Never repeat a createPost request with an unknown result.
    for attempt,delay in enumerate((0,2,4)):
        if delay:
            clock.sleep(delay)
        try:
            current=graphql(query,{"input":{"id":post["id"]}}).get("post")
            validate_created(current,channel,slug,expected_due)
            if current["id"]!=post["id"]:
                raise RuntimeError("La lectura devolvio un post distinto")
            listed=list_posts(org,channel)
            if any(p["id"]==post["id"] and p["status"]=="scheduled"
                   and local(p.get("dueAt"))==expected_due and matches_article(p,slug)
                   for p in listed):
                return current
        except (RuntimeError,ValueError,TypeError,KeyError):
            if attempt==2:
                break
    raise RuntimeError("Post aceptado pero no conciliado por lectura; no repetir la escritura")

def schedule(service,c,org,posts,now,verified,snapshots,ledger):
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
        if p["slug"] in ledger.entries:
            state=ledger.entries[p["slug"]]["state"]
            print(f"OMITIDO {service} {p['slug']}: registro {state}; no duplicar",flush=True)
            continue
        if any(history_matches(x,p) for x in other_posts):
            print(f"OMITIDO {service} {p['slug']}: ya existe en otro canal",flush=True)
            continue
        matches=[x for x in all_posts.values() if history_matches(x,p)]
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
        # Reserve durably BEFORE the only mutation. Even a crash or timeout
        # leaves the slug excluded. No retry without a manual reconciliation.
        ledger.save(p["slug"],service,"reserved")
        # Log the article BEFORE the only mutation; do not retry ambiguous writes.
        print(f"INTENTO {service} {p['slug']} {utc(dt)}",flush=True)
        response=graphql(MUTATION,{"input":payload}).get("createPost")
        if not isinstance(response,dict):
            raise RuntimeError(f"{p['slug']}: respuesta de createPost ausente; no reintentar")
        typename=safe_error(response.get("__typename"),(org,c["id"]))
        if response.get("__typename")!="PostActionSuccess":
            raise RuntimeError(f"{p['slug']}: Buffer {typename}: "+
                safe_error(response.get("message"),(org,c["id"])))
        result=response.get("post")
        print(f"ACEPTADO {service} {p['slug']}: verificando post y cola",flush=True)
        current=confirm_post(result,c["id"],p["slug"],dt,org)
        ledger.save(p["slug"],service,"confirmed")
        all_posts[current["id"]]=current
        print(f"PROGRAMADO {service} {p['slug']} {current.get('dueAt')} "
              f"({len(current.get('assets') or [])} imagen)",flush=True)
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
    if WRITE_REQUESTED and AUDIT_ONLY:
        print("PAUSA PREVENTIVA: publicacion suspendida hasta conciliar historial; sin escrituras",flush=True)
    if set(channels)!=set(SLOTS):
        raise RuntimeError("No se verificaron los dos canales institucionales")
    # Read both histories before any write, so a change of routing cannot mirror a recent article.
    ledger=Ledger()
    reserved=sum(x["state"]=="reserved" for x in ledger.entries.values())
    print(f"REGISTRO {len(ledger.entries)} articulos; {reserved} reservas pendientes de conciliacion",flush=True)
    snapshots={}
    org_all={}
    issues={}
    for service,c in channels.items():
        org=mapping[service]
        if org not in org_all:
            org_all[org]=list_posts(org)
        snapshots[service],issues[service]=snapshot_channel(service,c["id"],org,now,org_all[org],ledger)
    report_duplicates(posts,snapshots)
    if invalid or any(issues.values()):
        if WRITE:
            raise SystemExit("BLOQUEADO: conciliacion incompleta; ninguna escritura")
        print("AUDITORIA: bloqueo preventivo; sin simulacion de publicaciones inseguras",flush=True)
        return
    # Preserve also a post observed in either current history even if it
    # predates the ledger. This is an exclusion, not a claim it was sent.
    if WRITE:
        for article in posts:
            slug=article["slug"]
            if slug in ledger.entries:
                continue
            for service,(_,all_posts) in snapshots.items():
                if any(history_matches(p,article) for p in all_posts.values()):
                    ledger.save(slug,service,"observed")
                    print(f"REGISTRO OBSERVADO {service} {slug}; no duplicar",flush=True)
                    break
    verified={}
    failures=[]
    for service,c in channels.items():
        try:
            schedule(service,c,mapping[service],posts,now,verified,snapshots,ledger)
        except (RuntimeError,ValueError,TypeError,KeyError) as exc:
            print(f"ERROR {service}: {safe_error(exc,(mapping[service],c['id']))}",flush=True)
            failures.append(service)
    if failures:
        raise SystemExit("Revision necesaria; no repetir escrituras a ciegas")
    print("PASS distribucion institucional" if WRITE else "PASS auditoria/simulacion; sin escrituras",flush=True)

if __name__=="__main__":
    main()
