#!/usr/bin/env python3
"""
RTL.be — suivi des positions des articles sur la home page (top 20).

  python rtl_tracker.py snapshot                  # capture le top 20 maintenant -> data/positions.csv
  python rtl_tracker.py report                    # rapport HTML du jour -> reports/rtl_YYYY-MM-DD.html
  python rtl_tracker.py report --date 2026-12-15
  python rtl_tracker.py summary --date hier         # bilan Markdown de la veille
  python rtl_tracker.py article 809989            # historique d'un article (id ou URL complète)

Classement = ordre éditorial de la home (manchette, niveau-1, niveau-2, horizontal...).
Exclus : le « Fil info » (flux chronologique automatique), le carrousel vidéo, menus et pied de page.
Planifier `snapshot` toutes les 5 à 10 minutes (cron, Planificateur de tâches ou GitHub Actions).
"""
import argparse
import csv
import html
import json
import os
import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

HOME_URL = "https://www.rtl.be/"
TOP_N = 20
TZ = ZoneInfo("Europe/Brussels")
BASE = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE, "data", "positions.csv")
REPORT_DIR = os.path.join(BASE, "reports")
FIELDS = ["timestamp", "position", "article_id", "type", "block", "title", "url"]
ID_RE = re.compile(r"/(article|video)/(\d+)")
UA = "Mozilla/5.0 (compatible; rtl-home-position-tracker/1.0)"


# ---------------------------------------------------------------- capture
def parse_home(page_html, top_n=TOP_N):
    soup = BeautifulSoup(page_html, "html.parser")
    seen, rows = set(), []
    for art in soup.find_all("article"):
        cls = " ".join(art.get("class", []))
        if "carousel" in cls or "r-direct" in cls:
            continue
        excluded = False
        for parent in art.parents:
            pcls = " ".join(parent.get("class", []) or [])
            if parent.name in ("header", "footer", "nav") or "r-direct" in pcls or "carousel" in pcls:
                excluded = True
                break
        if excluded:
            continue
        link = next((a for a in art.find_all("a", href=True) if ID_RE.search(a["href"])), None)
        if not link:
            continue
        m = ID_RE.search(link["href"])
        art_id = m.group(2)
        if art_id in seen:
            continue
        seen.add(art_id)
        block = ""
        for parent in art.parents:
            bm = re.search(r"r-viewmode--o-([\w-]+)", " ".join(parent.get("class", []) or []))
            if bm:
                block = bm.group(1)
                break
        heading = art.find(["h2", "h3"])
        title = (link.get_text(" ", strip=True) or (heading.get_text(" ", strip=True) if heading else ""))
        href = link["href"].split("?")[0]
        if href.startswith("/"):
            href = "https://www.rtl.be" + href
        rows.append({
            "position": len(rows) + 1,
            "article_id": art_id,
            "type": m.group(1),
            "block": block,
            "title": re.sub(r"\s+", " ", title),
            "url": href,
        })
        if len(rows) >= top_n:
            break
    return rows


def snapshot(source_file=None):
    if source_file:
        page = open(source_file, encoding="utf-8").read()
    else:
        r = requests.get(HOME_URL, headers={"User-Agent": UA, "Cache-Control": "no-cache"}, timeout=30)
        r.raise_for_status()
        page = r.text
    rows = parse_home(page)
    if len(rows) < 10:
        sys.exit(f"Seulement {len(rows)} articles trouvés : la structure de la page a peut-être changé.")
    ts = datetime.now(TZ).replace(microsecond=0).isoformat()
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    new = not os.path.exists(DATA_FILE)
    with open(DATA_FILE, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        for row in rows:
            w.writerow({"timestamp": ts, **row})
    print(f"{ts} : {len(rows)} positions enregistrées (n°1 = {rows[0]['title'][:70]})")


# ---------------------------------------------------------------- analyse
def load(day=None):
    if not os.path.exists(DATA_FILE):
        sys.exit("Aucune donnée : lancez d'abord `snapshot`.")
    snaps = defaultdict(list)
    with open(DATA_FILE, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            ts = datetime.fromisoformat(row["timestamp"]).astimezone(TZ)
            if day and ts.date().isoformat() != day:
                continue
            row["position"] = int(row["position"])
            snaps[ts].append(row)
    return dict(sorted(snaps.items()))


def build_stats(snaps):
    times = list(snaps)
    if not times:
        return times, {}
    gaps = [(b - a) for a, b in zip(times, times[1:])]
    typical = sorted(gaps)[len(gaps) // 2] if gaps else timedelta(minutes=10)
    arts = {}
    for i, t in enumerate(times):
        # durée représentée par cette capture : jusqu'à la suivante, plafonnée à 2x l'intervalle habituel
        dur = min(times[i + 1] - t, 2 * typical) if i + 1 < len(times) else typical
        for row in snaps[t]:
            a = arts.setdefault(row["article_id"], {
                "id": row["article_id"], "title": row["title"], "url": row["url"],
                "first": t, "last": t, "best": 99, "worst": 0, "minutes": 0.0,
                "min_top1": 0.0, "min_top5": 0.0, "pos_minutes": 0.0, "series": {}, "blocks": set(),
            })
            p = row["position"]
            mins = dur.total_seconds() / 60
            a["title"] = row["title"]
            a["last"] = t
            a["best"] = min(a["best"], p)
            a["worst"] = max(a["worst"], p)
            a["minutes"] += mins
            a["pos_minutes"] += p * mins
            a["min_top1"] += mins if p == 1 else 0
            a["min_top5"] += mins if p <= 5 else 0
            a["series"][t] = p
            if row["block"]:
                a["blocks"].add(row["block"])
    for a in arts.values():
        a["avg"] = a["pos_minutes"] / a["minutes"] if a["minutes"] else None
    return times, arts


def fmt_dur(m):
    m = int(round(m))
    return f"{m // 60}h{m % 60:02d}" if m >= 60 else f"{m} min"


def find_article(arts, key):
    m = ID_RE.search(key)
    key = m.group(2) if m else key
    return arts.get(key)


def cmd_article(key, day):
    times, arts = build_stats(load(day))
    a = find_article(arts, key)
    if not a:
        sys.exit("Article jamais vu dans le top 20" + (f" le {day}." if day else "."))
    print(f"{a['title']}\n{a['url']}\n")
    print(f"Présent dans le top {TOP_N} : {a['first']:%d/%m %H:%M} → {a['last']:%d/%m %H:%M}  "
          f"({fmt_dur(a['minutes'])} au total)")
    print(f"Meilleure position : {a['best']}  |  pire : {a['worst']}  |  moyenne pondérée : {a['avg']:.1f}")
    print(f"Temps en n°1 : {fmt_dur(a['min_top1'])}  |  temps dans le top 5 : {fmt_dur(a['min_top5'])}\n")
    print("Évolution (changements de position) :")
    prev = None
    for t in times:
        p = a["series"].get(t)
        if p != prev:
            print(f"  {t:%d/%m %H:%M}  {'position ' + str(p) if p else 'sorti du top ' + str(TOP_N)}")
            prev = p


def cmd_report(day):
    day = resolve_day(day)
    snaps = load(day)
    times, arts = build_stats(snaps)
    if not times:
        print(f"Aucune capture le {day} : pas de rapport HTML.")
        return
    ordered = sorted(arts.values(), key=lambda a: (a["avg"] if a["avg"] else 99) - a["minutes"] / 1440)
    labels = [t.strftime("%H:%M") for t in times]
    datasets = []
    for a in ordered:
        datasets.append({
            "id": a["id"], "label": a["title"][:80],
            "data": [a["series"].get(t) for t in times],
        })
    rows_html = "".join(
        f"<tr data-id='{a['id']}'><td><input type=checkbox class=sel value='{a['id']}' {'checked' if i < 6 else ''}></td>"
        f"<td><a href='{html.escape(a['url'])}' target=_blank>{html.escape(a['title'])}</a>"
        f"<div class=meta>#{a['id']} · {', '.join(sorted(a['blocks']))}</div></td>"
        f"<td class=n>{a['best']}</td><td class=n>{a['avg']:.1f}</td><td class=n>{a['worst']}</td>"
        f"<td class=n>{fmt_dur(a['minutes'])}</td><td class=n>{fmt_dur(a['min_top1']) if a['min_top1'] else '–'}</td>"
        f"<td class=n>{a['first']:%H:%M}</td><td class=n>{a['last']:%H:%M}</td></tr>"
        for i, a in enumerate(ordered)
    )
    grid = "".join(
        f"<tr><th>{t:%H:%M}</th>" + "".join(
            f"<td title='{html.escape(r['title'])}'>{r['article_id']}</td>" for r in sorted(snaps[t], key=lambda r: r['position'])
        ) + "</tr>" for t in times
    )
    page = REPORT_TEMPLATE.format(
        day=day, n_snaps=len(times), n_arts=len(arts), first=times[0].strftime("%H:%M"),
        last=times[-1].strftime("%H:%M"), top=TOP_N, rows=rows_html, grid=grid,
        head="".join(f"<th>{i}</th>" for i in range(1, TOP_N + 1)),
        labels=json.dumps(labels), datasets=json.dumps(datasets, ensure_ascii=False),
    )
    os.makedirs(REPORT_DIR, exist_ok=True)
    out = os.path.join(REPORT_DIR, f"rtl_{day}.html")
    open(out, "w", encoding="utf-8").write(page)
    print(f"Rapport : {out}  ({len(times)} captures, {len(arts)} articles)")


def resolve_day(day):
    today = datetime.now(TZ).date()
    if day in (None, "", "today", "aujourdhui"):
        return today.isoformat()
    if day in ("yesterday", "hier"):
        return (today - timedelta(days=1)).isoformat()
    return day


def cmd_summary(day, out_file=None, report_url=None):
    """Bilan Markdown d'une journée (utilisé pour l'issue GitHub du matin)."""
    day = resolve_day(day or "hier")
    snaps = load(day)
    times, arts = build_stats(snaps)
    md = [f"# RTL.be — positions sur la home page le {datetime.fromisoformat(day):%d/%m/%Y}", ""]
    if not times:
        md.append(f"⚠️ Aucune capture enregistrée ce jour-là. Vérifiez l'onglet *Actions* du dépôt.")
    else:
        gaps = [(b - a).total_seconds() / 60 for a, b in zip(times, times[1:])]
        med = sorted(gaps)[len(gaps) // 2] if gaps else 10
        holes = [f"{a:%H:%M}→{b:%H:%M}" for a, b in zip(times, times[1:]) if (b - a) > timedelta(minutes=max(30, 2.5 * med))]
        md.append(f"{len(times)} captures de {times[0]:%H:%M} à {times[-1]:%H:%M} "
                  f"(intervalle médian {med:.0f} min) · "
                  f"{len(arts)} articles passés par le top {TOP_N}.")
        if holes:
            md.append(f"⚠️ Captures manquantes (trous anormaux) : {', '.join(holes[:8])}.")
        if report_url:
            md.append(f"\n📊 [Rapport interactif (graphique + grille complète)]({report_url})")
        # Manchettes (position 1) au fil de la journée
        md += ["", "## Position n°1 au fil de la journée", "", "| De | À | Article |", "|---|---|---|"]
        cur, start = None, None
        for i, t in enumerate(times + [None]):
            top = None if t is None else next((r for r in snaps[t] if r["position"] == 1), None)
            tid = top["article_id"] if top else None
            if tid != cur:
                if cur:
                    a = arts[cur]
                    end = t if t else times[-1]
                    md.append(f"| {start:%H:%M} | {end:%H:%M} | [{a['title']}]({a['url']}) |")
                cur, start = tid, t
        # Tableau par article
        ordered = sorted(arts.values(), key=lambda a: (a["best"], a["avg"]))
        md += ["", f"## Tous les articles passés par le top {TOP_N}", "",
               "Trié par meilleure position, puis position moyenne (pondérée par le temps).", "",
               "| Meilleure | Moy. | Pire | Temps top 20 | Temps n°1 | Entrée | Sortie | Article |",
               "|---:|---:|---:|---:|---:|---:|---:|---|"]
        for a in ordered:
            title = a["title"].replace("|", "∣")
            md.append(f"| {a['best']} | {a['avg']:.1f} | {a['worst']} | {fmt_dur(a['minutes'])} | "
                      f"{fmt_dur(a['min_top1']) if a['min_top1'] else '–'} | {a['first']:%H:%M} | {a['last']:%H:%M} | "
                      f"[{title}]({a['url']}) <sub>#{a['id']}</sub> |")
        # Top 5 à chaque heure pleine
        md += ["", "## Top 5 heure par heure", "", "| Heure | 1 | 2 | 3 | 4 | 5 |", "|---|---|---|---|---|---|"]
        done = set()
        for t in times:
            if t.hour in done:
                continue
            done.add(t.hour)
            ranked = sorted(snaps[t], key=lambda r: r["position"])[:5]
            md.append(f"| {t:%H:%M} | " + " | ".join(
                f"[{r['title'][:45].replace('|', '∣')}…]({r['url']})" for r in ranked) + " |")
    text = "\n".join(md) + "\n"
    if len(text) > 60000:
        text = text[:60000] + "\n\n… (tronqué, voir le rapport interactif)\n"
    if out_file:
        open(out_file, "w", encoding="utf-8").write(text)
        print(f"Bilan : {out_file}")
    else:
        print(text)


REPORT_TEMPLATE = """<!DOCTYPE html><html lang=fr><head><meta charset=utf-8>
<title>RTL.be — positions home page — {day}</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>
<style>
body{{font-family:system-ui,-apple-system,Segoe UI,sans-serif;margin:0;padding:24px 32px;color:#1d1d1f;background:#fafafa}}
h1{{font-size:22px;margin:0 0 4px}} .sub{{color:#666;font-size:13px;margin-bottom:20px}}
.card{{background:#fff;border:1px solid #e5e5e5;border-radius:10px;padding:16px;margin-bottom:20px}}
table{{border-collapse:collapse;width:100%;font-size:13px}} th,td{{padding:6px 8px;border-bottom:1px solid #eee;text-align:left;vertical-align:top}}
th{{font-weight:600;color:#555;position:sticky;top:0;background:#fff;cursor:pointer}} td.n{{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}}
a{{color:#c8102e;text-decoration:none}} a:hover{{text-decoration:underline}} .meta{{color:#999;font-size:11px}}
input#q{{padding:7px 10px;width:320px;border:1px solid #ccc;border-radius:6px;margin-bottom:10px}}
.grid td,.grid th{{font-size:11px;padding:3px 5px;text-align:center}} .grid td.hl{{background:#c8102e;color:#fff}}
.scroll{{max-height:520px;overflow:auto}} button{{margin-left:8px;padding:6px 10px;border:1px solid #ccc;border-radius:6px;background:#fff;cursor:pointer}}
</style></head><body>
<h1>RTL.be — position des articles sur la home page</h1>
<div class=sub>{day} · {n_snaps} captures de {first} à {last} · {n_arts} articles passés par le top {top} · hors « Fil info » et carrousel vidéo</div>
<div class=card><canvas id=chart height=110></canvas></div>
<div class=card>
<input id=q placeholder="Filtrer par titre ou n° d'article…"><button id=none>Tout décocher</button>
<div class=scroll><table id=t><thead><tr><th></th><th>Article</th><th>Meilleure</th><th>Moyenne</th><th>Pire</th><th>Temps top {top}</th><th>Temps n°1</th><th>Entrée</th><th>Sortie</th></tr></thead>
<tbody>{rows}</tbody></table></div></div>
<div class=card><b>Grille complète</b> (n° d'article par position et par capture — survolez pour le titre, cliquez pour surligner)
<div class=scroll><table class=grid><thead><tr><th>Heure</th>{head}</tr></thead><tbody>{grid}</tbody></table></div></div>
<script>
const labels={labels}, all={datasets};
const pal=['#c8102e','#1f6feb','#2da44e','#bf8700','#8250df','#e16f24','#0a7ea4','#cf222e','#6e7781','#1b7c83'];
const chart=new Chart(document.getElementById('chart'),{{type:'line',data:{{labels,datasets:[]}},
 options:{{animation:false,spanGaps:false,interaction:{{mode:'nearest',intersect:false}},
 scales:{{y:{{reverse:true,min:1,max:{top},ticks:{{stepSize:1}},title:{{display:true,text:'Position'}}}}}},
 plugins:{{legend:{{position:'bottom',labels:{{boxWidth:10,font:{{size:11}}}}}}}},elements:{{line:{{stepped:true}},point:{{radius:2}}}}}}}});
function refresh(){{const ids=[...document.querySelectorAll('.sel:checked')].map(c=>c.value);
 chart.data.datasets=all.filter(d=>ids.includes(d.id)).map((d,i)=>({{label:d.label,data:d.data,borderColor:pal[i%pal.length],backgroundColor:pal[i%pal.length],borderWidth:2}}));chart.update();}}
document.querySelectorAll('.sel').forEach(c=>c.onchange=refresh);
document.getElementById('none').onclick=()=>{{document.querySelectorAll('.sel').forEach(c=>c.checked=false);refresh();}};
document.getElementById('q').oninput=e=>{{const q=e.target.value.toLowerCase();document.querySelectorAll('#t tbody tr').forEach(r=>r.style.display=r.innerText.toLowerCase().includes(q)||r.dataset.id.includes(q)?'':'none');}};
document.querySelectorAll('.grid td').forEach(td=>td.onclick=()=>{{const v=td.textContent;document.querySelectorAll('.grid td').forEach(x=>x.classList.toggle('hl',x.textContent===v&&!td.classList.contains('hl')||false));}});
refresh();
</script></body></html>"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("snapshot", help="capture le top 20 actuel")
    s.add_argument("--file", help="analyser un fichier HTML local au lieu du site (test)")
    r = sub.add_parser("report", help="rapport HTML d'une journée")
    r.add_argument("--date", help="AAAA-MM-JJ, 'hier' ou 'aujourdhui' (défaut)")
    m = sub.add_parser("summary", help="bilan Markdown d'une journée (défaut : hier)")
    m.add_argument("--date", default="hier", help="AAAA-MM-JJ, 'hier' ou 'aujourdhui'")
    m.add_argument("--out", help="fichier de sortie")
    m.add_argument("--report-url", help="lien vers le rapport HTML à inclure")
    a = sub.add_parser("article", help="historique d'un article")
    a.add_argument("article", help="id (ex. 809989) ou URL complète")
    a.add_argument("--date", help="limiter à une journée AAAA-MM-JJ")
    args = ap.parse_args()
    if args.cmd == "snapshot":
        snapshot(args.file)
    elif args.cmd == "report":
        cmd_report(args.date)
    elif args.cmd == "summary":
        cmd_summary(args.date, args.out, args.report_url)
    else:
        cmd_article(args.article, args.date)


if __name__ == "__main__":
    main()
