"""Read-only Buffer connection check. Never log credentials or account IDs."""
import json
import os
import re
import unicodedata
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

def graphql(query, variables=None):
    token = os.environ.get("BUFFER_API_KEY")
    if not token:
        raise RuntimeError("Falta el secreto BUFFER_API_KEY")
    request = Request("https://api.buffer.com", method="POST",
                      headers={"Authorization": "Bearer " + token,
                               "Content-Type": "application/json"},
                      data=json.dumps({"query": query, "variables": variables or {}}).encode())
    try:
        with urlopen(request, timeout=25) as response:
            data = json.load(response)
    except HTTPError as exc:
        raise RuntimeError(f"Buffer HTTP {exc.code}; revisar permisos o disponibilidad") from None
    except (URLError, TimeoutError, ValueError):
        raise RuntimeError("No se pudo leer la respuesta de Buffer") from None
    if data.get("errors") or not data.get("data"):
        raise RuntimeError("Buffer devolvio un error GraphQL; revisar permisos y esquema")
    return data["data"]

def normalize(value):
    value = unicodedata.normalize("NFKD", value or "")
    return re.sub(r"[^a-z0-9]", "", value.lower())

def find_channels():
    orgs = graphql("query { account { organizations { id } } }")["account"]["organizations"]
    selected = {}
    for org in orgs:
        channels = graphql(
            """query Channels($org: OrganizationId!) {
              channels(input: {organizationId: $org}) {
                id name displayName service type isDisconnected isLocked isQueuePaused
              }
            }""", {"org": org["id"]})["channels"]
        for c in channels:
            service = c["service"].lower()
            if service not in ("facebook", "linkedin") or c["type"].lower() != "page":
                continue
            if "socioestrategico" not in {normalize(c.get("name")), normalize(c.get("displayName"))}:
                continue
            if service in selected:
                raise RuntimeError(f"Mas de una pagina institucional coincide en {service}; seleccionar explicitamente")
            if c["isDisconnected"] or c["isLocked"]:
                raise RuntimeError(f"Pagina institucional de {service} desconectada o bloqueada")
            selected[service] = c
    if set(selected) != {"facebook", "linkedin"}:
        raise RuntimeError("No se identificaron de forma inequivoca ambas paginas institucionales")
    return selected

if __name__ == "__main__":
    try:
        channels = find_channels()
        for service in ("facebook", "linkedin"):
            print(f"PASS {service}: pagina Socio Estrategico conectada; cola " +
                  ("pausada" if channels[service]["isQueuePaused"] else "activa"))
        print("PASS prueba de lectura. No se creo ninguna publicacion.")
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
