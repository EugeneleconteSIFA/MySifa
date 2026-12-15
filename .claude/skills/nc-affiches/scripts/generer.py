"""Genere les PDF imprimables des non-conformites clients.

Deux fichiers a partir d'un seul contenu JSON :
  - atelier    : garde, une page par NC atelier, 3 pages de controles qualite,
                 2 pages blanches, points d'attention (derniere page)
  - logistique : garde, points d'attention, une page par NC transport

Usage :
  python3 -I generer.py --contenu nc.json [--photos DIR] [--sortie DIR] [--travail DIR]

Dans les textes, {p:cle} est remplace par le numero de page de la NC `cle`,
et {p:cq1} {p:cq2} {p:cq3} par les pages des controles qualite (atelier).
"""
import argparse, base64, glob, html, io, json, os, re, shutil, subprocess, sys

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.abspath(os.path.join(ICI, "..", "..", "..", ".."))
e = html.escape
G = {"crit": "Critique", "maj": "Majeure", "min": "Mineure"}

PUBLICS = {
    "atelier": dict(bande="Conducteur et aide-conducteur : ce que vous devez faire",
                    kicker="Atelier · conducteurs et aide-conducteurs",
                    titre="Non-conformités clients", fichier="nc-clients-{slug}"),
    "logistique": dict(bande="Logistique : ce que vous devez faire",
                       kicker="Logistique · expédition",
                       titre="Problèmes de transport", fichier="nc-transport-{slug}"),
}


def chrome():
    if os.environ.get("CHROME"):
        return os.environ["CHROME"]
    motifs = [
        os.path.expanduser("~/Library/Caches/ms-playwright/chromium-*/chrome-mac*/*.app/Contents/MacOS/*"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux*/chrome"),
    ]
    for m in motifs:
        trouves = sorted(glob.glob(m))
        if trouves:
            return trouves[-1]
    for nom in ("google-chrome", "chromium", "chromium-browser"):
        if shutil.which(nom):
            return shutil.which(nom)
    sys.exit("Chrome introuvable : definir la variable CHROME.")


def imprimer(src, dst):
    subprocess.run([chrome(), "--headless", "--disable-gpu", "--no-pdf-header-footer",
                    "--host-resolver-rules=MAP * ^NOTFOUND", f"--print-to-pdf={dst}",
                    "file://" + os.path.abspath(src)],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def img_data(p, maxside=1400):
    from PIL import Image
    im = Image.open(p).convert("RGB")
    im.thumbnail((maxside, maxside))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


def pages_ref(texte, refs):
    return re.sub(r"\{p:(\w+)\}", lambda m: str(refs[m.group(1)]), texte)


def page_nc(nc, bande, photos_dir, refs):
    t = lambda s: e(pages_ref(s, refs))
    photo_html = ""
    if photos_dir:
        dossier = os.path.join(photos_dir, nc["cle"])
        photos = sorted(glob.glob(os.path.join(dossier, "*.jp*g")) + glob.glob(os.path.join(dossier, "*.png")))[:4]
        cap = {}
        f = os.path.join(dossier, "legendes.txt")
        if os.path.exists(f):
            for ligne in open(f, encoding="utf-8"):
                if "|" in ligne:
                    a, b = ligne.rstrip("\n").split("|", 1)
                    cap[a.strip()] = b.strip()
        if photos:
            figs = "".join(
                f'<figure><img src="{img_data(p)}" alt="{e(cap.get(os.path.basename(p), "Photo"))}">'
                f'<figcaption>{e(cap.get(os.path.basename(p), ""))}</figcaption></figure>' for p in photos)
            photo_html = f'<div class="photos n{len(photos)}">{figs}</div>'
    cause = nc.get("cause")
    cause_html = f"<p>{t(cause)}</p>" if cause else '<p class="vide">En cours d’analyse.</p>'
    acts = "".join(f'<div class="act"><span class="num">{k}</span><div><h3>{t(a)}</h3><p>{t(d)}</p></div></div>'
                   for k, (a, d) in enumerate(nc["actions"], 1))
    note = nc.get("note")
    note_html = f'<p class="note">{t(note)}</p>' if note else ""
    aide_html = ""
    aide = nc.get("aide")
    if aide:
        lis = ""
        for x in aide["etapes"]:
            if isinstance(x, str):
                lis += f"<li>{t(x)}</li>"
            else:
                qs = "".join(f"<li>{t(q)}</li>" for q in x.get("questions", []))
                lis += f"<li>{t(x['texte'])}<ul>{qs}</ul>{t(x.get('fin', ''))}</li>"
        aide_html = f'<div class="aide"><p class="lbl">{t(aide["titre"])}</p><ol>{lis}</ol></div>'
    return f'''<section class="page">
<header><div><p class="kicker">Non-conformité client · {e(nc["famille"])}</p><h1>{e(nc["client"])}</h1><p class="meta">{t(nc["meta"])}</p></div><span class="chip {nc["gravite"]}">{G[nc["gravite"]]}</span></header>
{photo_html}
<div class="duo">
<div class="bloc"><p class="lbl">Constat du client</p><p>{t(nc["constat"])}</p></div>
<div class="bloc"><p class="lbl">Cause</p>{cause_html}</div>
</div>
<div class="actions"><p class="lbl-band">{e(bande)}</p>{acts}{note_html}</div>
{aide_html}
<div class="spacer"></div>
</section>'''


def page_garde(P, ncs, refs, C):
    fams = {}
    for nc in ncs:
        fams.setdefault(nc["famille"], []).append(nc)
    cnt = {g: sum(1 for n in ncs if n["gravite"] == g) for g in G}
    stats = "".join(f'<div class="stat {g}"><b>{cnt[g]}</b><span>{G[g]}{"s" if cnt[g] > 1 and g != "crit" else ""}</span></div>'
                    for g in G if cnt[g])
    cards = ""
    for fam, items in fams.items():
        rows = "".join(f'<li><span class="pg">p. {refs[n["cle"]]}</span><span class="cli">{e(n["client"])}</span>'
                       f'<span class="dot {n["gravite"]}">{G[n["gravite"]]}</span></li>' for n in items)
        cards += (f'<div class="typo"><div class="typo-h"><h2>{e(fam)}</h2><span class="nb">{len(items)}</span></div>'
                  f'<p>{e(C.get("familles", {}).get(fam, ""))}</p><ul>{rows}</ul></div>')
    return f'''<section class="page cover">
<header><div><p class="kicker">{e(P["kicker"])}</p><h1>{e(P["titre"])}</h1><p class="meta">Ouvertes au {e(C["date"])} · {len(ncs)} NC · une page par NC</p></div></header>
<div class="stats">{stats}</div>
<p class="lbl-sec">Typologie des non-conformités</p>
<div class="typos">{cards}</div>
<div class="spacer"></div>
</section>'''


def page_points(points, refs):
    t = lambda s: e(pages_ref(s, refs))
    pts = "".join(
        f'<div class="pt"><span class="pt-n">{k}</span><div><h2>{t(p[0])}</h2><p>{t(p[1])}</p>'
        + (f'<p class="vu">Vu chez {t(p[2])}</p>' if len(p) > 2 and p[2] else "")
        + "</div></div>" for k, p in enumerate(points, 1))
    return f'''<section class="page points">
<header><div><p class="kicker">À retenir</p><h1>{len(points)} points d’attention</h1></div></header>
<div class="pts">{pts}</div>
</section>'''


def construire(public, C, photos, sortie, travail, css):
    import pymupdf
    P = PUBLICS[public]
    ncs = [n for n in C["nc"] if n.get("public", "atelier") == public]
    if not ncs:
        print(f"{public} : aucune NC, fichier non genere")
        return None
    # numeros de page
    refs = {}
    debut = 2 if public == "atelier" else 3
    for i, n in enumerate(ncs):
        refs[n["cle"]] = debut + i
    if public == "atelier":
        for k in range(3):
            refs[f"cq{k + 1}"] = debut + len(ncs) + k
    pages = [page_garde(P, ncs, refs, C)]
    pts = page_points(C["points"][public], refs)
    if public == "logistique":
        pages.append(pts)
    pages += [page_nc(n, P["bande"], photos, refs) for n in ncs]
    nom = P["fichier"].format(slug=C["slug"])
    doc = (f'<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>{e(P["titre"])} · {e(C["mois"])}</title>'
           f'<style>{css}</style></head><body>{"".join(pages)}</body></html>')
    h = os.path.join(travail, nom + ".html")
    open(h, "w", encoding="utf-8").write(doc)
    tmp = os.path.join(travail, nom + ".pdf")
    imprimer(h, tmp)
    final = os.path.join(sortie, nom + ".pdf")
    if public == "atelier":
        # points d'attention : imprimes a part, en derniere page apres 2 blanches
        hp = os.path.join(travail, nom + "-points.html")
        open(hp, "w", encoding="utf-8").write(doc.split("<body>")[0] + "<body>" + pts + "</body></html>")
        tp = os.path.join(travail, nom + "-points.pdf")
        imprimer(hp, tp)
        cq = os.path.join(travail, "controles-qualite.pdf")
        imprimer(os.path.join(RACINE, "static", "affiches", "affiche-controles-qualite.html"), cq)
        out = pymupdf.open()
        out.insert_pdf(pymupdf.open(tmp))
        cqd = pymupdf.open(cq)
        if len(cqd) != 3:
            print(f"ATTENTION : affiche-controles-qualite fait {len(cqd)} pages, les renvois {{p:cq*}} supposent 3.")
        out.insert_pdf(cqd)
        r = out[0].rect
        out.new_page(width=r.width, height=r.height)
        out.new_page(width=r.width, height=r.height)
        out.insert_pdf(pymupdf.open(tp))
        out.save(final, garbage=3, deflate=True)
    else:
        shutil.copyfile(tmp, final)
    d = pymupdf.open(final)
    print(f"{final} : {len(d)} pages")
    for i, pg in enumerate(d, 1):
        lignes = pg.get_text().split("\n")
        titre = lignes[1] if len(lignes) > 1 else "(blanche)"
        blocs = [b["bbox"][3] for b in pg.get_text("dict")["blocks"]]
        rempli = round(max(blocs) / pg.rect.height * 100) if blocs else 0
        print(f"  {i:>2}  {titre[:40]:<40} {rempli}%")
    return final


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--contenu", required=True)
    ap.add_argument("--photos", default=None, help="un sous-dossier par cle de NC, legendes.txt optionnel (nom|legende)")
    ap.add_argument("--sortie", default=os.path.join(RACINE, "static", "affiches"))
    ap.add_argument("--travail", default=None)
    a = ap.parse_args()
    C = json.load(open(a.contenu, encoding="utf-8"))
    travail = a.travail or os.path.join(os.path.dirname(os.path.abspath(a.contenu)), "travail")
    os.makedirs(travail, exist_ok=True)
    css = open(os.path.join(ICI, "style.css"), encoding="utf-8").read()
    for public in ("atelier", "logistique"):
        construire(public, C, a.photos, a.sortie, travail, css)


if __name__ == "__main__":
    main()
