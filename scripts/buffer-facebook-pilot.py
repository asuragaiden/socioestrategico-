"""One-time, explicitly authorized institutional publishing pilot."""
import runpy
import json
import time
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from html.parser import HTMLParser

ROOT = Path(__file__).resolve().parents[1]
api = runpy.run_path(str(ROOT / "scripts/buffer-connection.py"))
graphql = api["graphql"]
channels = {"facebook": api["find_channels"]()["facebook"]}
slug = "inteligencia-de-mercados-mexico-denue"
base = "https://socioestrategico.pro/"
url = base + "blog/" + slug + ".html"
article = next(p for p in json.loads((ROOT/"content/posts.json").read_text()) if p["slug"] == slug)

class Meta(HTMLParser):
    image = None
    canonical = None
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and a.get("property") == "og:image":
            self.image = a.get("content")
        if tag == "link" and a.get("rel") == "canonical":
            self.canonical = a.get("href")

def fetch(address, limit):
    with urlopen(Request(address, headers={"User-Agent": "SocioEstrategico-Social/1.0"}), timeout=20) as r:
        if r.status != 200 or not r.geturl().startswith(base):
            raise RuntimeError("No se verifico el recurso publico")
        return r.read(limit), r.headers.get_content_type()

html, mime = fetch(url, 2_000_000)
m = Meta()
m.feed(html.decode("utf-8"))
assert mime == "text/html" and m.canonical == url, "URL publica no canonica"
assert m.image and m.image.startswith(base + "blog/og/" + slug + ".jpg"), "Portada no encontrada"
img, mime = fetch(m.image, 4_000_000)
assert mime == "image/jpeg" and img.startswith(b"\xff\xd8") and len(img)>5000, "Portada no verificada"
print("PASS articulo y portada publicos", flush=True)

copies = {
    "facebook": "¿Sabes cuántos negocios podrían formar parte de tu mercado? El DENUE del INEGI te permite explorar establecimientos por actividad y zona. Pero un directorio no es una lista de clientes: hay que validar necesidades antes de vender. En esta guía te compartimos cinco pasos para convertir esos datos en una decisión comercial.\n\nLee la guía completa:",
    "linkedin": "La inteligencia de mercados comienza con una pregunta de negocio, no con una base de datos. El DENUE ayuda a delimitar territorios y actividades económicas; el reto es distinguir establecimientos observados de demanda potencial. En Socio Estratégico proponemos un método para pasar de datos a hipótesis verificables, contrastar evidencia y priorizar una prueba comercial.\n\nConsulta la guía:"
}
def tracking(service):
    return url + "?" + urlencode({"utm_source":service,"utm_medium":"organic_social","utm_campaign":"blog_socio_estrategico","utm_content":slug})

# Locate the organization of each verified institutional channel.
orgs = graphql("query { account { organizations { id } } }")["account"]["organizations"]
org_by_service = {}
for org in orgs:
    ids = {c["id"] for c in graphql("query ($org: OrganizationId!) { channels(input: {organizationId: $org}) { id } }", {"org":org["id"]})["channels"]}
    for service,c in channels.items():
        if c["id"] in ids:
            if service in org_by_service:
                raise RuntimeError("Organizacion ambigua")
            org_by_service[service] = org["id"]
assert set(org_by_service) == set(channels), "Canales sin organizacion"
existing = {}
for service,c in channels.items():
    if c["isQueuePaused"]:
        raise RuntimeError("Cola pausada: " + service)
    after = None
    for _ in range(20):
        q = graphql("""query ($input: PostsInput!, $after: String) {
          posts(input: $input, first: 50, after: $after) {
            edges { node { id text status } }
            pageInfo { hasNextPage endCursor }
          }
        }""", {"input":{"organizationId":org_by_service[service],"filter":{"channelIds":[c["id"]],"status":["draft","error","needs_approval","scheduled","sending","sent"]}},"after":after})["posts"]
        matches = [x["node"] for x in q["edges"] if url in (x["node"].get("text") or "")]
        if matches:
            existing[service] = matches[0]
            break
        if not q["pageInfo"]["hasNextPage"]:
            break
        after = q["pageInfo"]["endCursor"]
    else:
        raise RuntimeError("Historial demasiado amplio; no se publica sin comprobar duplicados")

mutation = """mutation ($input: CreatePostInput!) {
  createPost(input: $input) {
    ... on PostActionSuccess { post { id status assets { id mimeType } } }
    ... on MutationError { message }
  }
}"""
results = {}
failures = []
for service,c in channels.items():
    if service in existing:
        p = existing[service]
        print(f"OMITIDO {service}: articulo ya presente en Buffer ({p['status']})", flush=True)
        if p["status"] != "sent":
            failures.append(service)
        continue
    try:
        result = graphql(mutation, {"input":{"channelId":c["id"],"text":copies[service]+"\n"+tracking(service),"schedulingType":"automatic","mode":"shareNow","needsApproval":False,"aiAssisted":True,"metadata":{"facebook":{"type":"post"}},"assets":[{"image":{"url":m.image}}]}})["createPost"]
        if not result.get("post"):
            message = str(result.get("message", "")).lower()
            reason = next((label for key,label in [("metadata","metadata"),("permission","permisos"),("token","autenticacion"),("limit","limite"),("asset","imagen"),("media","imagen"),("type","tipo de post"),("duplicate","duplicado")] if key in message), "sin categoria")
            print(f"ERROR {service}: Buffer rechazo la solicitud ({reason})", flush=True)
            failures.append(service)
            continue
        post = result["post"]
        results[service] = post["id"]
        print(f"ACEPTADO {service}: estado {post['status']}; imagenes {len(post.get('assets') or [])}", flush=True)
    except Exception:
        print(f"ERROR {service}: resultado no confirmado; no repetir automaticamente", flush=True)
        failures.append(service)
# Read status only; never retry a mutation with ambiguous outcome.
for i in range(12):
    for service,post_id in list(results.items()):
        try:
            p = graphql("""query ($id: PostId!) {
              post(input: {id:$id}) { id status externalLink sentAt }
            }""", {"id":post_id})["post"]
            status = p["status"]
            if status == "sent":
                print(f"PUBLICADO {service}: {p.get('externalLink') or 'sin enlace externo informado'}", flush=True)
                del results[service]
            elif status == "error":
                print(f"ERROR {service}: fallo de publicacion", flush=True)
                failures.append(service)
                del results[service]
        except Exception:
            print(f"AVISO {service}: lectura de estado no disponible", flush=True)
    if not results:
        break
    time.sleep(8)
for service in results:
    print(f"PENDIENTE {service}: aceptado pero aun no confirmado como publicado", flush=True)
if failures or results:
    raise SystemExit("Prueba parcial; revisar Buffer antes de repetir")
