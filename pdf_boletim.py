"""
VigiaArbo: gera o boletim em PDF (A4), com matplotlib, sem depender de internet.

O app.py monta um dicionário `ctx` com os mesmos números e textos que aparecem na tela
e chama gerar_pdf(ctx), que devolve os bytes do PDF para o botão de download.
"""
from __future__ import annotations

import io
import re
import textwrap

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import MaxNLocator
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402
from matplotlib.patches import FancyBboxPatch, Polygon, Rectangle  # noqa: E402

A4 = (8.27, 11.69)
CINZA = "#555555"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.edgecolor": "#bbbbbb", "axes.titlesize": 9,
                     "axes.titleweight": "bold", "axes.titlelocation": "left", "legend.frameon": False,
                     "legend.fontsize": 7})


# ------------------------------------------------------------------ utilidades
def _sem_html(t: str) -> str:
    return re.sub(r"<[^>]+>", "", str(t)).replace("&lt;", "<").replace("&gt;", ">").replace("&nbsp;", " ")


def _fmt(n) -> str:
    return f"{int(round(n)):,}".replace(",", ".")


def _nome_bairro(b) -> str:
    pequenas = {"Da", "De", "Do", "Das", "Dos", "E", "Na", "No"}
    return " ".join(w.lower() if w in pequenas and i else w for i, w in enumerate(str(b).title().split()))


def _mistura(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    t = max(0.0, min(1.0, t))
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


class _Pagina:
    """Uma página A4 com cursor vertical (em fração da altura, de cima para baixo)."""

    def __init__(self, pdf, ctx, numero):
        self.pdf, self.ctx = pdf, ctx
        self.fig = plt.figure(figsize=A4)
        self.y = 0.95
        self.esq, self.larg = 0.08, 0.84
        self.fig.text(0.08, 0.025, f"{ctx['nome_app']} · {ctx['instituicao']} · {ctx['edicao']}", fontsize=6.5,
                      color="#777777")
        self.fig.text(0.92, 0.025, f"{numero}", fontsize=7, color="#777777", ha="right")

    def secao(self, titulo, cor):
        self.y -= 0.01
        self.fig.add_artist(Rectangle((self.esq, self.y - 0.022), 0.006, 0.024, color=cor,
                                      transform=self.fig.transFigure))
        self.fig.text(self.esq + 0.015, self.y - 0.017, titulo, fontsize=13, weight="bold", color=cor)
        self.y -= 0.04

    def subtitulo(self, titulo):
        self.fig.text(self.esq, self.y - 0.012, titulo, fontsize=9, weight="bold", color="#222222")
        self.y -= 0.022

    def paragrafo(self, texto, tamanho=8.5, largura=105, cor="#222222", entre=0.0155):
        for linha in textwrap.wrap(_sem_html(texto), largura):
            self.fig.text(self.esq, self.y - 0.01, linha, fontsize=tamanho, color=cor)
            self.y -= entre
        self.y -= 0.006

    def eixo(self, altura, esq=None, larg=None, avancar=True):
        """Eixo de um gráfico ocupando `altura` (com espaço para título em cima e rótulo do eixo x embaixo)."""
        ax = self.fig.add_axes([esq if esq is not None else self.esq + 0.04, self.y - altura + 0.04,
                                larg if larg is not None else self.larg - 0.05, altura - 0.07])
        if avancar:
            self.y -= altura
        return ax

    def tabela(self, df, titulo=None, larg_indice=0.16):
        if titulo:
            self.subtitulo(titulo)
        linhas = len(df) + 1
        alt = 0.018 * linhas + 0.02
        ax = self.fig.add_axes([self.esq, self.y - alt, self.larg, alt])
        ax.axis("off")
        cel = [[str(v) for v in row] for row in df.astype(object).fillna(0).values]
        cols = [textwrap.fill(str(c), 13) for c in df.columns]
        n = len(cols)
        larguras = [larg_indice] + [(1 - larg_indice) / n] * n
        t = ax.table(cellText=cel, colLabels=cols, rowLabels=[str(i) for i in df.index], loc="upper left",
                     cellLoc="right", colWidths=larguras[1:], bbox=[larg_indice, 0, 1 - larg_indice, 1])
        t.auto_set_font_size(False)
        t.set_fontsize(7)
        for (r, c), cell in t.get_celld().items():
            cell.set_edgecolor("#dddddd")
            if r == 0:
                cell.set_facecolor("#f1f4f8")
                cell.set_text_props(weight="bold", color="#333333")
                cell.set_text_props(fontsize=6)
            if c == -1:
                cell.set_text_props(ha="left", color="#333333")
        self.y -= alt + 0.03

    def fechar(self):
        self.pdf.savefig(self.fig)
        plt.close(self.fig)


# ------------------------------------------------------------------ gráficos
def _estilo(ax, x="Semana epidemiológica", y="Casos"):
    ax.set_xlabel(x, color=CINZA)
    ax.set_ylabel(y, color=CINZA)
    ax.grid(axis="y", color="#eeeeee")
    ax.tick_params(colors=CINZA, labelsize=7)
    ax.set_ylim(bottom=0)


def _lista_pt(itens):
    return " e ".join(itens) if len(itens) <= 2 else ", ".join(itens[:-1]) + " e " + itens[-1]


def _mapa(ax, geojson, nomes_poligono, valores, cor, titulo):
    """Mapa coroplético dos bairros do DS VII (valores: casos por BAIRRO)."""
    ax.set_title(titulo)
    ax.axis("off")
    if not geojson:
        ax.text(0.5, 0.5, "Mapa indisponível (ds7.geojson não encontrado)", ha="center")
        return
    nums = {nm: (None if valores.get(nm) is None else valores.get(nm)) for nm in nomes_poligono}
    zmax = max([v for v in nums.values() if v is not None and v == v] + [1])

    def _area(anel):
        return abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(anel, anel[1:] + anel[:1]))) / 2

    def _polys(g):
        return [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
    areas = [max(_area([c[:2] for c in poly[0]]) for poly in _polys(f["geometry"])) for f in geojson["features"]]
    grande = [a > 0.04 * sum(areas) for a in areas]
    claro = _mistura("#ffffff", cor, 0.12)
    chave = []
    for f, nm, gr in zip(geojson["features"], nomes_poligono, grande):
        v = nums.get(nm)
        val = 0 if v is None or v != v else float(v)
        cor_b = "#eeeeee" if val == 0 else _mistura(claro, cor, val / zmax)
        g = f["geometry"]
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        maior, xs_c, ys_c = 0, 0, 0
        for p in polys:
            anel = [c[:2] for c in p[0]]
            ax.add_patch(Polygon(anel, closed=True, facecolor=cor_b, edgecolor="white", linewidth=1))
            if len(anel) > maior:
                maior = len(anel)
                xs_c = sum(c[0] for c in anel) / len(anel)
                ys_c = sum(c[1] for c in anel) / len(anel)
        rot = _fmt(val)
        if not gr:  # bairro pequeno: número no mapa e nome na legenda ao lado
            chave.append((nm, rot))
        ax.text(xs_c, ys_c, f"{_nome_bairro(nm)}\n{rot}" if gr else f"({len(chave)})", ha="center", va="center",
                fontsize=6 if gr else 5.5,
                color="white" if val / zmax > 0.55 else "#1a1a1a")
    ax.autoscale_view()
    ax.set_aspect("equal", anchor="W")
    for i, (nm, rot) in enumerate(chave, start=1):
        ax.text(1.03, 0.95 - i * 0.05, f"({i}) {_nome_bairro(nm)}: {rot}", transform=ax.transAxes, fontsize=6.5,
                color="#222222")
    # legenda de cores
    for i, t in enumerate([0, 0.25, 0.5, 0.75, 1]):
        ax.add_patch(Rectangle((0.02 + i * 0.06, 0.02), 0.06, 0.02, transform=ax.transAxes,
                               facecolor=_mistura(claro, cor, t), edgecolor="none"))
    ax.text(0.02, 0.045, "0", transform=ax.transAxes, fontsize=6)
    ax.text(0.32, 0.045, _fmt(zmax), transform=ax.transAxes, fontsize=6, ha="right")


# ------------------------------------------------------------------ PDF
def gerar_pdf(ctx: dict) -> bytes:
    buf = io.BytesIO()
    cor1 = ctx["cor_primaria"]
    with PdfPages(buf) as pdf:
        pg_n = 1
        # -------------------------------------------- página 1: capa, destaques e resumo
        p = _Pagina(pdf, ctx, pg_n)
        topo = 0.965
        faixa = None
        if ctx.get("faixa"):
            try:
                faixa = plt.imread(ctx["faixa"])
            except Exception:  # noqa: BLE001  (sem a faixa, segue sem ela)
                faixa = None
        if faixa is not None:
            alt = 0.88 * A4[0] * faixa.shape[0] / faixa.shape[1] / A4[1]
            ax = p.fig.add_axes([0.06, topo - alt, 0.88, alt])
            ax.imshow(faixa, aspect="auto")
            ax.axis("off")
            topo -= alt + 0.008
        alt_capa = 0.13 if faixa is None else 0.105
        base = topo - alt_capa
        p.fig.add_artist(FancyBboxPatch((0.06, base), 0.88, alt_capa, boxstyle="round,pad=0,rounding_size=0.01",
                                        transform=p.fig.transFigure, color=cor1))
        p.fig.text(0.09, topo - 0.025, f"{ctx['nome_app'].upper()} · {ctx['instituicao'].upper()}", fontsize=7,
                   color="white", alpha=0.9)
        p.fig.text(0.09, base + alt_capa * 0.46, ctx["titulo"], fontsize=18, weight="bold", color="white")
        p.fig.text(0.09, base + 0.023, f"{' · '.join(ctx['agravos'])}  |  {ctx['periodo']}", fontsize=8.5,
                   color="white")
        p.fig.text(0.91, topo - 0.025, f"{ctx['edicao']}\nPublicado em {ctx['data_pub']}\nDados de {ctx['data_dados']}",
                   fontsize=7, color="white", ha="right", va="top")
        p.y = base - 0.025
        p.secao("Destaques", cor1)
        # cartões
        n = len(ctx["cards"])
        w = (p.larg - 0.015 * (n - 1)) / max(n, 1)
        for i, (rot, val, det, c) in enumerate(ctx["cards"]):
            x = p.esq + i * (w + 0.015)
            p.fig.add_artist(Rectangle((x, p.y - 0.075), w, 0.075, transform=p.fig.transFigure, color="#f6f8fb"))
            p.fig.add_artist(Rectangle((x, p.y - 0.004), w, 0.004, transform=p.fig.transFigure, color=c))
            p.fig.text(x + 0.01, p.y - 0.02, textwrap.fill(rot.upper(), 24), fontsize=5.8, color=CINZA, va="top")
            p.fig.text(x + 0.01, p.y - 0.052, val, fontsize=15, weight="bold", color="#1a1a1a")
            p.fig.text(x + 0.01, p.y - 0.067, _sem_html(det), fontsize=6.3, color=CINZA)
        p.y -= 0.095
        for item in ctx["destaques"]:
            linhas = textwrap.wrap(_sem_html(item), 100)
            for j, linha in enumerate(linhas):
                p.fig.text(p.esq + (0 if j == 0 else 0.015), p.y - 0.01, ("• " if j == 0 else "") + linha,
                           fontsize=8.3, color="#222222")
                p.y -= 0.016
            p.y -= 0.004
        p.y -= 0.01
        p.secao("1. Cenário geral", cor1)
        p.tabela(ctx["tab"], f"Tabela 1. Resumo por agravo, SE 1 a {ctx['se']} de {ctx['ano']}")
        p.paragrafo("Hospitalizações e óbitos referem-se ao ano inteiro, entre os casos prováveis. "
                    "“—”: sem informação no banco (o banco de zika não tem o campo de hospitalização).", 7, largura=150,
                    cor=CINZA)
        if ctx.get("tab_e") is not None:
            p.tabela(ctx["tab_e"], f"Tabela 1.1. Encerramento das investigações, notificações da SE 1 a {ctx['se']} "
                                   f"de {ctx['ano']}")
            p.paragrafo(ctx["nota_encerramento"], 7, largura=150, cor=CINZA)
        p.fechar()

        # -------------------------------------------- página 2: cenário geral (gráficos e mapa)
        pg_n += 1
        p = _Pagina(pdf, ctx, pg_n)
        p.secao("1. Cenário geral (continuação)", cor1)
        ax = p.eixo(0.26)
        for ag in ctx["agravos"]:
            y = ctx["res"][ag]["m_prov"].loc[ctx["ano"], :ctx["se"]]
            ax.plot(y.index, y.values, color=ctx["cores"][ag], lw=1.8, label=ag)
        ax.set_title(f"Figura 1.1. Casos prováveis por semana, {ctx['ano']}")
        ax.legend(loc="upper right")
        _estilo(ax)
        ax = p.eixo(0.25)
        anual = ctx["anual"]
        k = len(anual.columns)
        larg = 0.8 / max(k, 1)
        for i, ag in enumerate(anual.columns):
            ax.bar([a + (i - (k - 1) / 2) * larg for a in anual.index], anual[ag].fillna(0), width=larg * 0.95,
                   color=ctx["cores"][ag], label=ag)
        ax.set_xticks(list(anual.index))
        ax.set_title(f"Figura 1.2. Casos prováveis por ano, {ctx['ano_ini']} a {ctx['ano']}")
        ax.legend(loc="upper left")
        _estilo(ax, x="Ano")
        if ctx.get("mapa_total") is not None:
            ax = p.eixo(0.38, esq=p.esq, larg=0.5)
            _mapa(ax, ctx["geojson"], ctx["nomes_poligono"], ctx["mapa_total"], cor1,
                  f"Figura 1.3. Distribuição espacial dos casos prováveis de "
                  f"{_lista_pt([a.lower() for a in ctx['agravos']])} por bairro, DS VII, "
                  f"{ctx['ano']}")
        p.fechar()

        # -------------------------------------------- páginas por agravo
        for n, ag in enumerate(ctx["agravos"], start=2):
            r, cor = ctx["res"][ag], ctx["cores"][ag]
            m = r["m_prov"].loc[ctx["ano_ini"]:ctx["ano"]]
            se, ano = ctx["se"], ctx["ano"]
            # página A
            pg_n += 1
            p = _Pagina(pdf, ctx, pg_n)
            p.secao(f"{n}. {ag}", cor)
            p.paragrafo(ctx["textos"][ag])
            sem_prov = r.get("esconder", False)
            rot = r.get("rotulo", "casos prováveis")
            if not sem_prov:
                if r["q3"] is not None:
                    canal = r["m_prov"].loc[r["anos_ref"]]
                    q1, med, q3 = canal.quantile(0.25), canal.median(), canal.quantile(0.75)
                    ax = p.eixo(0.28)
                    ax.fill_between(q1.index, q1.values, q3.values, color=cor, alpha=0.12, lw=0,
                                    label="Zona esperada (1º a 3º quartil)")
                    ax.plot(q3.index, q3.values, color="#c62828", lw=1, ls=":", label="Limite superior")
                    ax.plot(med.index, med.values, color="#666666", lw=1.1, ls="--", label="Mediana")
                    y = r["m_prov"].loc[ano, :se]
                    ax.plot(y.index, y.values, color=cor, lw=2, marker="o", ms=2.5, label=str(ano))
                    ax.set_title(f"Figura {n}.1. Diagrama de controle de {ag.lower()}"
                                 f"{' (casos notificados)' if r.get('usa_notif') else ''}, {ano} "
                                 f"(referência: {', '.join(map(str, r['anos_ref']))})")
                    ax.legend(loc="upper right", ncol=2)
                    _estilo(ax)
                ax = p.eixo(0.23)
                for a in m.index:
                    if a != ano:
                        ax.plot(m.columns, m.loc[a].values, color="#bdbdbd", lw=0.8)
                ax.plot([], [], color="#bdbdbd", lw=0.8, label="Anos anteriores")
                y = m.loc[ano, :se]
                ax.plot(y.index, y.values, color=cor, lw=2.2, label=str(ano))
                ax.set_title(f"Figura {n}.2. {ano} comparado aos anos anteriores")
                ax.legend(loc="upper right")
                _estilo(ax)
                ax = p.eixo(min(0.22, p.y - 0.05))
                serie = [(a, s, m.loc[a, s]) for a in m.index for s in m.columns
                         if not (a == ano and s > se) and (s < 53 or m.loc[a, s] > 0)]
                vals = [v for _, _, v in serie]
                ax.bar(range(len(vals)), vals, width=1, color="#d6e6fb")
                mm = [sum(vals[max(0, i - 3):i + 1]) / len(vals[max(0, i - 3):i + 1]) for i in range(len(vals))]
                ax.plot(range(len(vals)), mm, color=cor, lw=1.4, label="Média móvel de 4 semanas")
                ini = [i for i, (_, s, _) in enumerate(serie) if s == 1]
                ax.set_xticks(ini)
                ax.set_xticklabels([str(serie[i][0]) for i in ini])
                ax.set_title(f"Figura {n}.3. Série histórica de {rot}, {ctx['ano_ini']} a {ano}")
                ax.legend(loc="upper right")
                _estilo(ax, x="Ano")

                p.fechar()

            # página B (sem casos prováveis: continua na mesma página, logo depois do texto)
            if not sem_prov:
                pg_n += 1
                p = _Pagina(pdf, ctx, pg_n)
                p.secao(f"{n}. {ag} (continuação)", cor)
            pv = ctx["piramides"].get(ag)
            if pv is not None and len(pv):
                ax = p.eixo(0.30, larg=0.38, avancar=False)
                if "Feminino" in pv:
                    ax.barh(pv.index, -pv["Feminino"], color="#ee7fac", label="Feminino")
                if "Masculino" in pv:
                    ax.barh(pv.index, pv["Masculino"], color="#257de0", label="Masculino")
                lim = max(float(pv.max().max()), 1) * 1.1
                ax.set_xlim(-lim, lim)
                ax.xaxis.set_major_locator(MaxNLocator(nbins=5, integer=True, symmetric=True))
                ax.set_xticks(ax.get_xticks())
                ax.set_xticklabels([_fmt(abs(t)) for t in ax.get_xticks()])
                ax.set_xlim(-lim, lim)
                ax.set_title(f"Figura {n}.4. Faixa etária e sexo, {ano}")
                ax.legend(loc="lower right")
                ax.tick_params(colors=CINZA, labelsize=6.5)
                ax.grid(axis="x", color="#eeeeee")
            cls = ctx["classificacao"].get(ag)
            if cls is not None and len(cls):
                com_piramide = pv is not None and len(pv)
                ax = p.eixo(0.30, esq=0.56 if com_piramide else p.esq + 0.04, larg=0.36 if com_piramide else 0.5,
                            avancar=False)
                baixo = [0] * len(cls)
                for nome, c in ctx["cores_classif"].items():
                    if nome in cls:
                        ax.bar(cls.index, cls[nome], bottom=baixo, color=c, label=nome, edgecolor="white", lw=0.5)
                        baixo = [b + v for b, v in zip(baixo, cls[nome])]
                ax.set_xticks(list(cls.index))
                ax.tick_params(axis="x", rotation=45)
                ax.set_title(f"Figura {n}.5. Classificação final")
                ax.legend(loc="upper left", fontsize=6)
                _estilo(ax, x="Ano", y="Notificações")
            p.y -= 0.30
            e = r.get("enc_grafico")
            if e is not None and len(e):
                ax = p.eixo(0.23)
                ax.bar(e.index, e["ENCERRADOS"], color=cor, label="Encerradas", width=0.85)
                ax.bar(e.index, e["SEM_ENCERRAMENTO"], bottom=e["ENCERRADOS"], color="#c8c8c8",
                       label="Sem encerramento", width=0.85)
                ax.set_title(f"Figura {n}.6. Notificações encerradas e sem encerramento, por semana de notificação, "
                             f"{ano}")
                ax.legend(loc="upper right")
                _estilo(ax, y="Notificações")
            vb = ctx["mapas"].get(ag)
            if vb is not None and len(vb):
                ax = p.eixo(min(0.40, p.y - 0.05), esq=p.esq, larg=0.5)
                _mapa(ax, ctx["geojson"], ctx["nomes_poligono"], vb, cor,
                      f"Figura {n}.7. Distribuição espacial dos {rot} de {ag.lower()} por bairro, "
                      f"DS VII, {ano}")
            p.fechar()

            tb = ctx["tabelas_bairro"].get(ag)
            if tb is not None and len(tb):
                pg_n += 1
                p = _Pagina(pdf, ctx, pg_n)
                p.secao(f"{n}. {ag} (continuação)", cor)
                p.tabela(tb, f"Tabela {n}. {rot.capitalize()} de {ag.lower()} por bairro de residência", larg_indice=0.24)
                p.fechar()

        # -------------------------------------------- notas técnicas
        pg_n += 1
        p = _Pagina(pdf, ctx, pg_n)
        p.secao("Notas técnicas", cor1)
        for nota in ctx["notas"]:
            p.paragrafo(nota, 8, largura=110)
        if ctx.get("expediente"):
            p.y -= 0.02
            p.secao("Expediente", cor1)
            for cargo, nomes in ctx["expediente"]:
                p.fig.text(p.esq, p.y - 0.01, cargo, fontsize=8, weight="bold", color="#222222")
                p.y -= 0.016
                for nome in nomes:
                    p.fig.text(p.esq, p.y - 0.01, nome, fontsize=8.5, color="#222222")
                    p.y -= 0.016
                p.y -= 0.008
        p.fechar()
    return buf.getvalue()
