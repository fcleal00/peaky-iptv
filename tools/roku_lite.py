#!/usr/bin/env python3
"""
📘 roku_lite.py — listas LEVES para o canal Roku (v2.4).

Por quê: o Roku tem pouca memória e processa item por item devagar. Em vez de o próprio Roku cortar listas
enormes (o que ele ainda faz como segurança), a rotina do GitHub já entrega, em playlists/roku/, uma lista por
seção com no máximo MAX_ITEMS itens — escolhidos pelo que está mais procurado / em alta:

  Canais ao vivo (br.m3u, us.m3u, world.m3u) — pontos de cada canal:
    +4  vai passar, nas próximas 12 h, um filme ou série que está EM ALTA no Brasil (guide.json × discover.json)
    +3  tem guia de programação (canal "de verdade", com grade)
    +0,8 por fonte em que o canal aparece (até 5) — canal repetido em várias listas públicas = mais popular
    +3  é uma das emissoras principais do país (lista MAJOR abaixo)
    −4  só funciona no país de origem · −1,5 não é 24 h
  Filmes, desenhos (filmes.m3u, desenhos.m3u):
    nota ponderada (bayesiana) + 5 se está EM ALTA (discover.json) + popularidade TMDB (escala log, até ~4)
  Séries (series.m3u): as MAX_SHOWS séries com melhor pontuação, com todos os episódios
  Clipes (clipes.m3u): os primeiros MAX_ITEMS (já vêm organizados)

Os itens escolhidos mantêm a ORDEM original das listas (a ordem que a rotina já definiu para o menu).
As listas completas continuam iguais para a web, a TV Android e o iPhone.

Uso:  python tools/roku_lite.py playlists
"""
import json, math, os, re, sys, unicodedata

MAX_ITEMS, MAX_SHOWS, MAX_MB = 3000, 400, 3.5

SECTIONS = {   # arquivo leve → listas completas que entram nele (mesmas seções do canal Roku)
    "br.m3u": ["greedy-br.m3u"], "us.m3u": ["greedy-us.m3u"], "world.m3u": ["greedy-world.m3u"],
    "filmes.m3u": ["greedy-filmes-vod.m3u", "greedy-wikiflix-vod.m3u", "greedy-loc-vod.m3u", "greedy-extra-filmes-vod.m3u"],
    "series.m3u": ["greedy-series-vod.m3u", "greedy-extra-series-vod.m3u"],
    "desenhos.m3u": ["greedy-desenhos-vod.m3u", "greedy-extra-desenhos-vod.m3u"],
    "clipes.m3u": ["greedy-clipes-vod.m3u", "greedy-extra-clipes-vod.m3u"],
}
MAJOR = re.compile(r"\b(record|sbt|band|redetv|rede tv|cultura|globo|cnn|jovem pan|tv brasil|gazeta|futura|"
                   r"can[cç][aã]o nova|aparecida|rede vida|c[aâ]mara|senado|abc|cbs|nbc|fox|pbs|bloomberg|reuters|"
                   r"bbc|dw|france ?24|al jazeera|euronews|nhk|cgtn)\b", re.I)
ATTR = re.compile(r'([\w-]+)="([^"]*)"')


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def read(path):
    """[(linhas_do_item, attrs, nome, url)] — guarda as linhas originais (#EXTINF, #EXTVLCOPT, link) intactas."""
    out, block = [], []
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except FileNotFoundError:
        return out
    for ln in lines:
        if ln.startswith("#EXTINF"):
            block = [ln]
        elif ln.startswith("#EXTVLCOPT") and block:
            block.append(ln)
        elif ln and not ln.startswith("#") and block:
            block.append(ln)
            inf = block[0]
            out.append((block, dict(ATTR.findall(inf)), inf.rsplit(",", 1)[-1].strip(), ln.strip()))
            block = []
    return out


def wr(a):
    r, n = float(a.get("tvg-rating") or 0), float(a.get("tvg-votes") or 8)
    return (r * n + 6 * 40) / (n + 40) if r else 0


def main(folder):
    try:
        guide = json.load(open(os.path.join(folder, "guide.json"), encoding="utf-8"))
    except Exception:
        guide = {"ids": {}, "names": {}}
    try:
        disc = json.load(open(os.path.join(folder, "discover.json"), encoding="utf-8"))
    except Exception:
        disc = {}
    hot = {norm(r.get("name")) for k in ("filmes", "series") for r in disc.get(k, []) if r.get("name")}
    hot.discard("")
    ids = guide.get("ids", {})
    names = guide.get("names", {})

    def guide_of(a, name):
        cid = a.get("tvg-id", "").split("@")[0]
        if cid in ids: return ids[cid]
        k = re.sub(r"[^a-z0-9]", "", name.lower())
        return ids.get(names.get(k, ""), [])

    def airs_hot(progs):
        return any(norm(p[2]) in hot or any(h and h in norm(p[2]) for h in hot if len(h) > 5) for p in progs)

    outdir = os.path.join(folder, "roku")
    os.makedirs(outdir, exist_ok=True)
    report = {}
    for out_fn, srcs in SECTIONS.items():
        items, seen = [], set()
        for fn in srcs:
            for it in read(os.path.join(folder, fn)):
                if it[3] not in seen:
                    seen.add(it[3]); items.append(it)
        live = out_fn in ("br.m3u", "us.m3u", "world.m3u")
        reasons = {"em_alta": 0, "com_guia": 0}
        if out_fn == "series.m3u":
            best = {}
            for _, a, name, _ in items:
                g = a.get("group-title", "")
                show = g.split("·", 1)[1].strip() if g.startswith(("Séries ·", "Desenhos ·")) else name
                sc = wr(a) + (5 if norm(show) in hot else 0) + math.log10(1 + float(a.get("tvg-popularity") or 0)) * 1.5
                best[show] = max(best.get(show, 0), sc)
            keep_shows = set(sorted(best, key=lambda s: -best[s])[:MAX_SHOWS])
            reasons["em_alta"] = sum(1 for s in keep_shows if norm(s) in hot)
            chosen = [it for it in items if (it[1].get("group-title", "").split("·", 1)[-1].strip()
                                             if it[1].get("group-title", "").startswith(("Séries ·", "Desenhos ·")) else it[2]) in keep_shows]
        elif out_fn == "clipes.m3u":
            chosen = items[:MAX_ITEMS]
        else:
            scored = []
            for i, (block, a, name, url) in enumerate(items):
                if live:
                    progs = guide_of(a, re.sub(r"\s*\[[^\]]+\]", "", name))
                    trending = bool(progs) and airs_hot(progs)
                    sc = (4 if trending else 0) + (3 if progs else 0) + 0.8 * min(int(a.get("x-sources") or 1), 5) \
                        + (3 if MAJOR.search(name) else 0) - (4 if "[Geo-blocked]" in name else 0) - (1.5 if "[Not 24/7]" in name else 0)
                    reasons["em_alta"] += trending
                    reasons["com_guia"] += bool(progs)
                else:
                    title = re.sub(r"\s*\(\d{4}\)\s*$", "", name)
                    trending = norm(title) in hot
                    sc = wr(a) + (5 if trending else 0) + math.log10(1 + float(a.get("tvg-popularity") or 0)) * 1.5
                    reasons["em_alta"] += trending
                scored.append((sc, i))
            keep = {i for _, i in sorted(scored, key=lambda x: (-x[0], x[1]))[:MAX_ITEMS]}
            chosen = [it for i, it in enumerate(items) if i in keep]       # mantém a ordem original
        # teto de tamanho (o Roku baixa no máximo 4 MB por arquivo)
        lines, size = ["#EXTM3U"], 8
        for block, *_ in chosen:
            b = "\n".join(block) + "\n"
            if size + len(b.encode()) > MAX_MB * 1e6: break
            lines.extend(block); size += len(b.encode())
        with open(os.path.join(outdir, out_fn), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        report[out_fn] = {"total": len(items), "no_roku": sum(1 for l in lines if l.startswith("#EXTINF")),
                          **{k: v for k, v in reasons.items() if v}}
    with open(os.path.join(outdir, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print("✓ listas leves do Roku:", json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "playlists")
