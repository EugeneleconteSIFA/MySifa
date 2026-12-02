"""Convertit les livrets et affiches atelier (static/affiches) en fiches « Aide machine ».

Sortie : app/core/migrations/donnees/aide_machine_fiches_2026_11_30.json (seed).
Usage : python3 scripts/aide_machine_fiches_depuis_affiches.py static/affiches <sortie.json>
Format du contenu : markdown léger (## titres, listes, tableaux |, > encadré,
« [!] » en tête d item = point impératif, ![légende](url) image).
"""
import json, re, sys
from bs4 import BeautifulSoup, NavigableString, Tag

BASE = sys.argv[1]
BLOCK = {"p","div","ol","ul","table","h1","h2","h3","h4","figure","section","header","blockquote"}
SKIP_CLS = {"hd","ft","logo-brand","logo-txt","logo-sub","logo-mark","cover","legend","hl","num","eyebrow"}

def cls(el): return set(el.get("class") or [])

def inline(el, sep_br="\n"):
    out = []
    for c in el.children:
        if isinstance(c, NavigableString):
            out.append(str(c)); continue
        if not isinstance(c, Tag): continue
        k = cls(c)
        if k & SKIP_CLS: continue
        if c.name == "br": out.append(sep_br); continue
        if c.name in ("b","strong"):
            t = inline(c, sep_br).strip()
            if t: out.append(f" **{t}** ")
            continue
        if c.name == "span" and ("path" in k or "f" in k):
            out.append(f" `{inline(c).strip()}` "); continue
        sub = inline(c, sep_br)
        out.append((' ' + sub + ' ') if c.name in ('span','div','small','p','li','a') else sub)
    s = "".join(out)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r" *\n *", "\n", s)
    s = re.sub(r"\*\* +([,.;:)])", r"**\1", s)
    s = re.sub(r"\( +\*\*", "(**", s)
    return s.strip()

def img_url(src, page_url):
    if src.startswith("/") or src.startswith("http"): return src
    return "/static/affiches/" + src

def has_block(el):
    return any(isinstance(c, Tag) and c.name in BLOCK for c in el.children)

def blocks(el, out):
    for c in el.children:
        if isinstance(c, NavigableString):
            t = str(c).strip()
            if t: out.append(t)
            continue
        if not isinstance(c, Tag) or c.name in ("style","script"): continue
        k = cls(c)
        if k & SKIP_CLS: continue
        n = c.name
        if n == "header":
            for p in c.find_all("p"): out.append(inline(p))
            continue
        if n in ("h1",):
            continue
        if n == "h2": out.append("## " + inline(c)); continue
        if n in ("h3","h4"): out.append("### " + inline(c)); continue
        if n == "p":
            t = inline(c)
            if t: out.append(("_" + t + "_") if "why" in k else t)
            continue
        if n in ("ol","ul"):
            lines = []
            i = 0
            for li in c.find_all("li", recursive=False):
                i += 1
                t = inline(li).replace("\n", " · ")
                if not t: continue
                imp = "[!] " if (cls(li) & {"al","alert"}) else ""
                lines.append((f"{i}. " if n == "ol" else "- ") + imp + t)
            if lines: out.append("\n".join(lines))
            continue
        if n == "table":
            rows = []
            for tr in c.find_all("tr"):
                cells = [inline(td, " / ").replace("|", "/").replace("\n"," ") for td in tr.find_all(["th","td"])]
                rows.append(cells)
            if not rows: continue
            w = max(len(r) for r in rows)
            rows = [r + [""]*(w-len(r)) for r in rows]
            md = ["| " + " | ".join(rows[0]) + " |", "|" + "---|"*w]
            md += ["| " + " | ".join(r) + " |" for r in rows[1:]]
            out.append("\n".join(md))
            continue
        if n == "figure":
            im = c.find("img"); cap = c.find("figcaption")
            if im and im.get("src"):
                out.append(f"![{inline(cap) if cap else ''}]({img_url(im['src'], '')})")
            continue
        if n == "img":
            if c.get("src"): out.append(f"![]({img_url(c['src'], '')})")
            continue
        if n == "div" and "step" in k:
            t = c.find(class_="t")
            num = t.find(class_="n") if t else None
            h = t.find(["h3","h2"]) if t else None
            titre = ((num.get_text(strip=True) + ". ") if num and num.get_text(strip=True) != "!" else "") + (inline(h) if h else "")
            out.append("### " + ("[!] " if "al" in k else "") + titre)
            x = c.find(class_="x")
            if x: blocks(x, out)
            for f in c.find_all("figure"): blocks_one(f, out)
            continue
        if n in ("div","section","blockquote","span","a","small","em","i"):
            if "box" in k or "note" in k or "alert" in k or "reflex" in k:
                t = inline(c) if not has_block(c) else None
                if t: out.append("> " + t.replace("\n", "\n> ")); continue
            if has_block(c): blocks(c, out)
            else:
                t = inline(c)
                if t: out.append(t)
            continue
        t = inline(c)
        if t: out.append(t)

def blocks_one(el, out):
    wrap = BeautifulSoup("<div></div>", "html.parser").div
    wrap.append(el.__copy__())
    blocks(wrap, out)

def md_of(el):
    out = []
    blocks(el, out)
    txt = "\n\n".join(o.strip() for o in out if o.strip())
    return re.sub(r"\n{3,}", "\n\n", txt)

fiches = []
def livret(fichier, mapping, source):
    soup = BeautifulSoup(open(f"{BASE}/{fichier}", encoding="utf-8").read(), "html.parser")
    for sec in soup.find_all("section", class_="chap"):
        h = sec.find("header")
        if not h: continue
        n = h.find(class_="n").get_text(strip=True)
        titre = h.find("h1").get_text(" ", strip=True)
        theme, machines, equip = mapping.get(n, ("formation", [], ""))
        fiches.append({"cle": f"{fichier.replace('.html','')}#{n}", "titre": titre, "theme": theme,
                       "machines": machines, "equipement": equip,
                       "source": f"{source}, chapitre {n}", "source_url": f"/static/affiches/{fichier}",
                       "contenu": md_of(sec)})

COH = ["Cohésio 1", "Cohésio 2"]
livret("livret-atelier.html", {
    "1": ("securite", [], ""), "2": ("formation", [], ""), "3": ("routine_matin", COH, ""),
    "4": ("preparation", COH, ""), "5": ("formation", COH, ""), "6": ("controle", COH, ""),
    "7": ("reglage", COH, "Turret"), "8": ("reglage", COH, "Découpe rotative"),
    "9": ("depannage", ["Cohésio 1"], "Fondoir Robatech"), "10": ("reglage", [], "Racles"),
    "11": ("preparation", COH, "Errepi"), "12": ("reglage", COH, "Bunch"),
    "13": ("fin_journee", COH, ""), "14": ("formation", [], ""),
}, "Livret atelier Cohésio")
livret("livret-errepi.html", {
    "1": ("formation", COH, "Errepi"), "2": ("preparation", COH, "Errepi"), "3": ("reglage", COH, "Errepi"),
    "4": ("depannage", COH, "Errepi"), "5": ("entretien", COH, "Errepi"), "6": ("formation", COH, "Errepi"),
}, "Livret de formation Errepi")

AFF = {
    "affiche-bunch.html": ("reglage", COH, "Bunch"),
    "affiche-cohesio1-tensions.html": ("reglage", ["Cohésio 1"], "Turret"),
    "affiche-errepi.html": ("preparation", COH, "Errepi"),
    "affiche-fondoir-robatech.html": ("depannage", ["Cohésio 1"], "Fondoir Robatech"),
    "affiche-racles.html": ("reglage", [], "Racles"),
    "affiche-turret-cohesio2.html": ("reglage", ["Cohésio 2"], "Turret"),
    "affiche-turret-serame.html": ("reglage", ["Cohésio 2"], "Turret Serame"),
    "affiche-bigbag-encres.html": ("preparation", [], "Encres"),
}
for f, (theme, machines, equip) in AFF.items():
    soup = BeautifulSoup(open(f"{BASE}/{f}", encoding="utf-8").read(), "html.parser")
    pages = soup.find_all("div", class_="page") or [soup.body]
    h1 = soup.find("h1")
    titre = h1.get_text(" ", strip=True) if h1 else soup.title.get_text(strip=True)
    contenu = "\n\n".join(md_of(p) for p in pages)
    fiches.append({"cle": f.replace(".html",""), "titre": titre, "theme": theme, "machines": machines,
                   "equipement": equip, "source": "Affiche atelier", "source_url": f"/static/affiches/{f}",
                   "contenu": contenu})

for i, f in enumerate(fiches): f["ordre"] = (i + 1) * 10
json.dump(fiches, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(len(fiches), "fiches", sum(len(f["contenu"]) for f in fiches), "car.")
