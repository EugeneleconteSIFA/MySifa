"""Salle d'encre — lien court et affiche à QR code (14/12/2026).

`/stock/salle/{salle}` : l'adresse que porte le QR code collé à l'entrée de
la salle. Courte pour que le code reste gros et se lise de loin au téléphone.
Elle renvoie vers MyStock › Plan entrepôt › la salle ; sans session, vers la
connexion, qui y revient ensuite.

`/stock/salle/{salle}/affiche` : l'affiche A4 à imprimer. Le QR code est
dessiné dans le navigateur par bwip-js (même bibliothèque que MyTools ›
Codes) : rien à installer sur le serveur.
"""

from __future__ import annotations

import html as _html
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from database import get_db
from services.auth_service import get_current_user, user_has_app_access
from app.services import salle_encre as svc
from app.web.access_denied import access_denied_response
from app.web.components import T, bloc_tokens

router = APIRouter()


def _cible(salle: str) -> str:
    return "/stock?tab=plan-entrepot&salle=" + quote(salle) + "&vue_salle=emplacements"


def _utilisateur(request: Request, retour: str):
    """L'utilisateur, ou la redirection vers la connexion qui revient ici."""
    try:
        return get_current_user(request), None
    except HTTPException as e:
        if e.status_code == 401:
            return None, RedirectResponse(url="/?next=" + quote(retour, safe="/"), status_code=302)
        raise


def _salle_ou_404(salle: str) -> str:
    try:
        return svc.salle_valide(salle)
    except svc.Refus:
        raise HTTPException(404, "Salle inconnue.")


def _nom_salle(salle: str) -> str:
    """Le libellé de la salle sur le plan du site, sinon « Salle <code> »."""
    try:
        with get_db() as conn:
            r = conn.execute(
                "SELECT libelle FROM plan_site_elements WHERE type='salle' AND UPPER(prefixe)=? LIMIT 1",
                (salle,),
            ).fetchone()
        if r and (r[0] or "").strip():
            return r[0].strip()
    except Exception:
        pass
    return "Salle " + salle


def _origine(request: Request) -> str:
    """Adresse publique de l'instance qui sert la page (v1 ou prod)."""
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    hote = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{hote}"


@router.get("/stock/salle/{salle}")
def salle_lien_court(salle: str, request: Request):
    salle = _salle_ou_404(salle)
    user, redir = _utilisateur(request, _cible(salle))
    if redir:
        return redir
    if not user_has_app_access(user, "stock"):
        return access_denied_response("MyStock")
    return RedirectResponse(url=_cible(salle), status_code=302)


@router.get("/stock/salle/{salle}/affiche", response_class=HTMLResponse)
def salle_affiche(salle: str, request: Request):
    salle = _salle_ou_404(salle)
    user, redir = _utilisateur(request, f"/stock/salle/{quote(salle)}/affiche")
    if redir:
        return redir
    if not user_has_app_access(user, "stock"):
        return access_denied_response("MyStock")
    nom = _nom_salle(salle)
    lien = _origine(request) + "/stock/salle/" + quote(salle)
    page = _AFFICHE
    for k, v in {
        "__TOKENS__": bloc_tokens(),
        "__NOM__": _html.escape(nom),
        "__LIEN__": _html.escape(lien),
        "__LIEN_JS__": lien.replace("\\", "").replace("'", ""),
        "__SUR__": T.SUR_ACCENT,
    }.items():
        page = page.replace(k, v)
    return HTMLResponse(page, headers={"Cache-Control": "no-store"})


_AFFICHE = """<!doctype html>
<html lang="fr"><head><meta charset="utf-8">
<title>Affiche · __NOM__</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
__TOKENS__
@page{size:A4;margin:0}
*{box-sizing:border-box;-webkit-print-color-adjust:exact;print-color-adjust:exact}
html,body{margin:0;background:var(--bg);color:var(--text);font-family:'Segoe UI',system-ui,sans-serif}
.barre{display:flex;gap:10px;justify-content:center;padding:14px}
.barre button{border-radius:10px;padding:10px 18px;font-weight:700;font-size:14px;cursor:pointer;
  background:var(--accent);color:__SUR__;border:1px solid var(--accent)}
.page{width:210mm;min-height:297mm;margin:0 auto 20px;background:var(--card);border:1px solid var(--border);
  padding:22mm 18mm 16mm;display:flex;flex-direction:column;align-items:center;text-align:center;gap:9mm}
.surtitre{font-size:15px;font-weight:700;letter-spacing:3px;text-transform:uppercase;color:var(--muted)}
h1{font-size:54px;line-height:1.05;margin:0;font-weight:800}
.consigne{font-size:22px;color:var(--text2);max-width:150mm;line-height:1.35;margin:0}
.qr{width:120mm;height:120mm;display:flex;align-items:center;justify-content:center;
  border:2px solid var(--border);border-radius:14px;padding:8mm;background:var(--card)}
.qr img{width:100%;height:100%;image-rendering:pixelated}
.etapes{display:flex;gap:6mm;justify-content:center;width:100%}
.etape{flex:1;border:1px solid var(--border);border-radius:12px;padding:5mm 4mm;font-size:15px;line-height:1.35;color:var(--text2)}
.etape b{display:block;font-size:26px;color:var(--accent);margin-bottom:2mm}
.lien{font-size:13px;color:var(--muted);margin-top:auto;word-break:break-all}
.erreur{color:var(--danger);font-size:15px}
@media print{body{background:var(--card)}.barre{display:none}.page{border:none;margin:0}}
</style></head>
<body class="light">
<div class="barre"><button type="button" onclick="window.print()">Imprimer l'affiche</button></div>
<div class="page">
  <div class="surtitre">Inventaire des encres</div>
  <h1>__NOM__</h1>
  <p class="consigne">Scanne le code avec ton téléphone pour ouvrir la liste des emplacements à cocher.</p>
  <div class="qr" id="qr"><span class="erreur" id="qr-msg">Chargement du code…</span></div>
  <div class="etapes">
    <div class="etape"><b>1</b>Démarre l'inventaire, ou reprends celui en cours.</div>
    <div class="etape"><b>2</b>Touche un emplacement et saisis ses pots, ou coche-le s'il est vide.</div>
    <div class="etape"><b>3</b>Une case cochée = emplacement fait. Clos quand tout est coché.</div>
  </div>
  <div class="lien">__LIEN__</div>
</div>
<script src="https://cdn.jsdelivr.net/npm/bwip-js@4.5.1/dist/bwip-js-min.js"></script>
<script>
(function(){
  var cible = document.getElementById('qr');
  try {
    var svg = bwipjs.toSVG({ bcid: 'qrcode', text: '__LIEN_JS__', eclevel: 'M', scale: 1 });
    var img = document.createElement('img');
    img.alt = 'QR code vers __LIEN_JS__';
    img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
    cible.innerHTML = '';
    cible.appendChild(img);
  } catch (e) {
    document.getElementById('qr-msg').textContent = 'Code non généré — vérifie la connexion internet puis recharge la page.';
  }
})();
</script>
</body></html>
"""
