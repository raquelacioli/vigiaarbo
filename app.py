"""
VigiaArbo: Boletim Epidemiológico de Arboviroses do DS VII (Recife), em Streamlit.

Projeto próprio, sem nenhuma ligação com o monitora-arbo. Roda só no computador local.
Os bancos do SINAN são enviados pela área "Atualizar dados", processados numa pasta
temporária e descartados; ficam salvas apenas as contagens em dados/, sem dados pessoais.

Rodar (dentro da pasta vigiaarbo):
    streamlit run app.py
"""
import base64
import hmac
import json
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

PASTA_APP = Path(__file__).resolve().parent
sys.path.insert(0, str(PASTA_APP))
import agregar as agr  # noqa: E402  (funções de leitura e agregação do SINAN, deste mesmo módulo)
import pdf_boletim  # noqa: E402

# O Streamlit Cloud pode manter na memória a versão antiga de agregar.py e pdf_boletim.py depois que os
# arquivos são trocados no GitHub. Recarrega os dois sempre que o arquivo for mais novo que o carregado.
import importlib  # noqa: E402
import os  # noqa: E402

for _mod in (agr, pdf_boletim):
    try:
        _mtime = os.path.getmtime(_mod.__file__)
        if getattr(_mod, "_vigiaarbo_mtime", None) != _mtime:
            if getattr(_mod, "_vigiaarbo_mtime", None) is not None:
                importlib.reload(_mod)
            _mod._vigiaarbo_mtime = _mtime
    except Exception:
        pass

DADOS = PASTA_APP / "dados"
ANOS_SERIE = 5
# Contorno dos 13 bairros do DS VII: em assets/ ou na mesma pasta do app.py
GEOJSON_DS7 = next((c for c in (PASTA_APP / "assets" / "ds7.geojson", PASTA_APP / "ds7.geojson") if c.exists()),
                   PASTA_APP / "assets" / "ds7.geojson")
# Faixa institucional (DS7 · Secretaria de Saúde · Vigilância Epidemiológica · SUS): em assets/ ou na mesma pasta
# do app.py. Se não existir, o boletim funciona normalmente, só sem a faixa.
FAIXA = next((c for c in (PASTA_APP / "assets" / "faixa_ds7.png", PASTA_APP / "faixa_ds7.png") if c.exists()), None)

# Expediente (aparece no fim do boletim e na última página do PDF). Para mudar um nome, edite aqui.
EXPEDIENTE = [
    ("Gerente Geral do DS VII", ["Fabiana Damo Bernart"]),
    ("Gerência Adjunta do DS VII", ["Polyana Alcantara"]),
    ("Supervisão da Atenção Básica e Vigilância em Saúde", ["Andressa Lima Cavalcante"]),
    ("Chefe de Divisão Distrital de Vigilância à Saúde", ["Fabio Diogo da Silva"]),
    ("Coordenação Vigilância Epidemiológica", ["Michele Diniz"]),
    ("Responsável pelo agravo", ["Rita de Sá", "George Wallenberg"]),
    ("Boletim produzido por", ["Raquel Acioli, Sanitarista"]),
]

# Nome de cada polígono do ds7.geojson, na ordem em que aparecem no arquivo (1 a 13).
# Veja a imagem assets/poligonos_ds7_numerados.png e escreva o nome do bairro de cada número,
# igual à lista BAIRROS_DSVII de agregar.py (maiúsculas, sem acento).
BAIRROS_POLIGONOS = {
    1: "PASSARINHO", 2: "BREJO DE BEBERIBE", 3: "ALTO JOSE BONIFACIO", 4: "BREJO DA GUABIRABA",
    5: "VASCO DA GAMA", 6: "MORRO DA CONCEICAO", 7: "ALTO JOSE DO PINHO", 8: "MANGABEIRA",
    9: "NOVA DESCOBERTA", 10: "CORREGO DO JENIPAPO", 11: "MACAXEIRA", 12: "GUABIRABA", 13: "PAU FERRO",
}  # série padrão: 5 anos anteriores + o ano do boletim

# ------------------------------------------------------------------ identidade visual
NOME_APP = "VigiaArbo"
TITULO = "Boletim Epidemiológico · Arboviroses"
INSTITUICAO = "Vigilância Epidemiológica · Distrito Sanitário VII · Recife/PE"
COR_PRIMARIA = "#0e3d7e"
COR_AGRAVO = {"Dengue": "#257de0", "Chikungunya": "#f47230", "Zika": "#00b894"}
COR_HISTORICO = "#bdbdbd"
COR_FAIXA = "rgba(37,125,224,0.12)"
COR_CLASSIF = {"Confirmado": "#257de0", "Inconclusivo": "#f2a600", "Em investigação": "#6a4ce2",
               "Descartado": "#c8c8c8"}
ESCALA_CALOR = ["#f5f9ff", "#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
FAIXAS = ["< 1", "1 a 4", "5 a 9", "10 a 14", "15 a 19", "20 a 29", "30 a 39", "40 a 49",
          "50 a 59", "60 a 69", "70 a 79", "80 ou mais"]

st.set_page_config(page_title="VigiaArbo · Boletim de Arboviroses · DS VII", page_icon="🦟", layout="wide")

st.markdown(f"""
<style>
  .block-container {{ max-width: 1180px; padding-top: 1.5rem; }}
  .capa {{ background: linear-gradient(120deg, {COR_PRIMARIA} 0%, #1b64be 100%); color: #fff;
           border-radius: 14px; padding: 28px 34px; margin-bottom: 18px; }}
  .capa .inst {{ font-size: .85rem; letter-spacing: .08em; text-transform: uppercase; opacity: .85; }}
  .capa h1 {{ color: #fff; font-size: 2.1rem; margin: 6px 0 4px 0; padding: 0; }}
  .capa .sub {{ font-size: 1.05rem; opacity: .95; }}
  .capa .ed {{ float: right; text-align: right; font-size: .9rem; opacity: .9; }}
  .secao {{ border-left: 5px solid {COR_PRIMARIA}; padding: 2px 0 2px 12px; margin: 34px 0 12px 0;
            font-size: 1.45rem; font-weight: 700; color: {COR_PRIMARIA}; }}
  .subsecao {{ font-size: 1.05rem; font-weight: 700; color: #333; margin: 16px 0 2px 0; }}
  .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin: 6px 0 8px 0; }}
  .card {{ background: #f6f8fb; border-radius: 10px; padding: 14px 16px; border-top: 4px solid var(--c, {COR_PRIMARIA}); }}
  .card .rot {{ font-size: .8rem; color: #555; text-transform: uppercase; letter-spacing: .04em; }}
  .card .val {{ font-size: 1.9rem; font-weight: 700; color: #1a1a1a; line-height: 1.2; }}
  .card .det {{ font-size: .85rem; color: #555; }}
  .up {{ color: #c62828; font-weight: 600; }} .down {{ color: #2e7d32; font-weight: 600; }}
  .destaque {{ background: #fff8e1; border-left: 5px solid #f2a600; border-radius: 8px; padding: 14px 18px; margin: 8px 0; }}
  .destaque li {{ margin-bottom: 4px; }}
  .texto {{ font-size: 1rem; line-height: 1.6; color: #222; text-align: justify; }}
  .nota {{ font-size: .85rem; color: #555; line-height: 1.5; }}
  .rodape {{ border-top: 1px solid #ddd; margin-top: 30px; padding-top: 10px; font-size: .8rem; color: #666; }}
  span[data-baseweb="tag"] {{ background-color: {COR_PRIMARIA} !important; }}
  @media print {{
    [data-testid="stSidebar"], [data-testid="stHeader"], [data-testid="stToolbar"] {{ display: none !important; }}
    .block-container {{ max-width: 100% !important; padding: 0 !important; }}
    .js-plotly-plot {{ break-inside: avoid; }}
  }}
</style>
""", unsafe_allow_html=True)


# ------------------------------------------------------------------ mapa
@st.cache_data
def geojson_bairros():
    """ds7.geojson com o nome de cada bairro (de BAIRROS_POLIGONOS) em properties.BAIRRO."""
    if not GEOJSON_DS7.exists():
        return None
    g = json.loads(GEOJSON_DS7.read_text(encoding="utf-8"))
    for i, f in enumerate(g.get("features", []), start=1):
        f["properties"] = dict(f.get("properties") or {}, BAIRRO=BAIRROS_POLIGONOS.get(i) or f"Polígono {i}", N=i)
    return g


def mapa_bairros(valores: pd.Series, titulo: str, cor: str):
    """Mapa coroplético dos bairros do DS VII (cada bairro com a cor do seu número de casos). `valores`: casos por BAIRRO (bairro ausente = 0)."""
    g = geojson_bairros()
    if g is None:
        st.info("Mapa indisponível: não encontrei assets/ds7.geojson.")
        return
    nomes = [f["properties"]["BAIRRO"] for f in g["features"]]
    z = [valores.get(nm) for nm in nomes]
    texto = ["0" if v is None or pd.isna(v) else fmt(v) for v in z]
    z = [0 if v is None or pd.isna(v) else float(v) for v in z]
    zmax = max(max(z), 1)
    claro = _mistura("#ffffff", cor, 0.12)   # mesma cor, bem clara: poucos casos
    escala = [[0, claro], [1, cor]]
    areas = [_area(f["geometry"]) for f in g["features"]]
    grande = [a > 0.04 * sum(areas) for a in areas]
    # Desenho em eixos simples (sem mapa de fundo e sem baixar nada da internet)
    fig = go.Figure()
    for f, nm, v, t, gr in zip(g["features"], nomes, z, texto, grande):
        cor_b = "#eeeeee" if v == 0 else _mistura(claro, cor, v / zmax)
        for anel in _aneis(f["geometry"]):
            xs, ys = zip(*[(c[0], c[1]) for c in anel])
            fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", fill="toself", fillcolor=cor_b,
                                     line=dict(color="white", width=1.5), showlegend=False,
                                     hoveron="fills", text=f"{nome_bairro(nm)}: {t} casos", hoverinfo="text"))
        lon, lat = _centro(f["geometry"])
        # nos bairros pequenos só o número; o nome aparece ao passar o mouse e na tabela abaixo
        fig.add_annotation(x=lon, y=lat, text=f"{nome_bairro(nm)}<br><b>{t}</b>" if gr else f"<b>{t}</b>",
                           showarrow=False, font=dict(size=11, color="#fff" if v / zmax > 0.55 else "#1a1a1a"))
    # barra de cores
    fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers", showlegend=False, hoverinfo="skip",
                             marker=dict(colorscale=escala, cmin=0, cmax=zmax, color=[0],
                                         colorbar=dict(title="Casos", thickness=12), showscale=True)))
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False, scaleanchor="x", scaleratio=1.01)
    fig.update_layout(title=dict(text=titulo, font=dict(size=15, color="#222")), height=600,
                      margin=dict(l=0, r=0, t=45, b=0), paper_bgcolor="white", plot_bgcolor="white",
                      hovermode="closest")
    mostrar(fig)
    fora = [nome_bairro(b) for b, v in valores.items() if b not in nomes and not pd.isna(v) and v > 0]
    if fora:
        st.caption(f"Fora do mapa (sem contorno no ds7.geojson): {', '.join(fora)}. Esses casos aparecem na tabela abaixo.")


def _aneis(geom):
    polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
    return [p[0] for p in polys]


def _area(geom):
    anel = max(_aneis(geom), key=len)
    return abs(sum(x0 * y1 - x1 * y0 for (x0, y0, *_), (x1, y1, *_) in zip(anel, anel[1:] + anel[:1]))) / 2


def _mistura(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


def _centro(geom):
    """Centroide do maior anel do bairro (fórmula da área do polígono)."""
    anel = max(_aneis(geom), key=len)
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip([c[:2] for c in anel], [c[:2] for c in anel[1:] + anel[:1]]):
        k = x0 * y1 - x1 * y0
        a += k
        cx += (x0 + x1) * k
        cy += (y0 + y1) * k
    if abs(a) < 1e-15:
        xs, ys = zip(*[c[:2] for c in anel])
        return sum(xs) / len(xs), sum(ys) / len(ys)
    return cx / (3 * a), cy / (3 * a)


# ------------------------------------------------------------------ dados
@st.cache_data
def carregar():
    t = agr.carregar_tabelas(DADOS)
    return (t["casos_semana"], t["casos_bairro_ano"], t["indicadores_ano"], t["perfil_ano"],
            t["encerramento_semana"], agr.ler_info(DADOS))


def segredo(nome):
    try:
        return st.secrets.get(nome)
    except Exception:  # noqa: BLE001  (sem secrets configurados)
        return None


def _igual(a, b):
    return hmac.compare_digest(str(a).encode(), str(b).encode())


def exigir_login():
    """Tela de entrada com e-mail e senha.

    O e-mail e a senha ficam só nos Secrets do Streamlit (LOGIN_EMAIL e LOGIN_SENHA), nunca no código.
    Sem esses Secrets (por exemplo, usando no próprio computador), o app abre direto.
    """
    email_ok, senha_ok = segredo("LOGIN_EMAIL"), segredo("LOGIN_SENHA")
    if not (email_ok and senha_ok) or st.session_state.get("logado"):
        return
    st.markdown("## 🦟 VigiaArbo · DS VII")
    st.caption("Acesso restrito à Vigilância Epidemiológica do Distrito Sanitário VII.")
    with st.form("login"):
        email = st.text_input("E-mail")
        senha = st.text_input("Senha", type="password")
        entrar = st.form_submit_button("Entrar", type="primary")
    if entrar:
        if _igual(email.strip().lower(), str(email_ok).strip().lower()) and _igual(senha, senha_ok):
            st.session_state["logado"] = True
            st.rerun()
        st.error("E-mail ou senha incorretos.")
    st.stop()


exigir_login()


# ------------------------------------------------------------------ série salva no GitHub (repositório privado)
# O Streamlit Cloud apaga a pasta dados/ quando o app reinicia. Para o boletim abrir sempre com os dados, a série
# (só as contagens, o mesmo conteúdo da cópia .zip) é guardada num repositório PRIVADO do GitHub, separado do
# código. Secrets usados: GITHUB_TOKEN (token com acesso só a esse repositório) e GITHUB_REPO_SERIE
# (ex.: "usuario/vigiaarbo-dados"). Sem esses Secrets, nada muda: vale só a cópia .zip.
ARQ_SERIE_NUVEM = "vigiaarbo_serie.zip"


class NuvemErro(Exception):
    pass


def _nuvem_cfg():
    tok, repo = segredo("GITHUB_TOKEN"), segredo("GITHUB_REPO_SERIE")
    if not (tok and repo):
        return None
    repo = str(repo).strip().removeprefix("https://github.com/").strip("/")
    return str(tok).strip(), repo, str(segredo("GITHUB_API_URL") or "https://api.github.com").rstrip("/")


def _nuvem_req(metodo, caminho, corpo=None, bruto=False):
    tok, repo, api = _nuvem_cfg()
    req = urllib.request.Request(
        f"{api}/repos/{repo}{caminho}", method=metodo,
        data=json.dumps(corpo).encode() if corpo is not None else None,
        headers={"Authorization": f"Bearer {tok}", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "vigiaarbo",
                 "Accept": "application/vnd.github.raw+json" if bruto else "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            dados = r.read()
            return dados if bruto else json.loads(dados or b"{}")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        if e.code == 401:
            raise NuvemErro("o token do GitHub foi recusado (pode ter vencido). Gere um novo e troque nos Secrets.")
        if e.code == 403:
            raise NuvemErro("o token do GitHub não tem permissão de escrita (Contents: Read and write) "
                            "nesse repositório.")
        raise NuvemErro(f"o GitHub respondeu com erro {e.code}.")
    except (urllib.error.URLError, TimeoutError) as e:
        raise NuvemErro(f"não consegui falar com o GitHub ({e}).")


def _nuvem_repo():
    r = _nuvem_req("GET", "")
    if r is None:
        raise NuvemErro(f"não encontrei o repositório {_nuvem_cfg()[1]}, ou o token não tem acesso a ele.")
    if not r.get("private", False):
        raise NuvemErro(f"o repositório {_nuvem_cfg()[1]} está PÚBLICO. Por segurança a série não é usada nem "
                        "salva nele. Deixe-o privado (Settings ▸ Change visibility).")
    return r


def nuvem_baixar():
    """Devolve o .zip da série salvo no repositório, ou None se ainda não houver nenhum."""
    _nuvem_repo()
    return _nuvem_req("GET", f"/contents/{ARQ_SERIE_NUVEM}", bruto=True)


def nuvem_salvar(conteudo: bytes, descricao: str):
    t, _ = agr.serie_de_zip(conteudo)
    if t["casos_semana"].empty:  # nunca troca a série salva por uma vazia
        raise NuvemErro("a série está vazia; não salvei para não apagar a que já está guardada.")
    _nuvem_repo()
    atual = _nuvem_req("GET", f"/contents/{ARQ_SERIE_NUVEM}")
    corpo = {"message": f"VigiaArbo: {descricao}", "content": base64.b64encode(conteudo).decode()}
    if atual and atual.get("sha"):
        corpo["sha"] = atual["sha"]
    _nuvem_req("PUT", f"/contents/{ARQ_SERIE_NUVEM}", corpo)


def restaurar_da_nuvem():
    """Ao abrir o app sem dados (depois de um reinício), busca a série salva no repositório."""
    if not _nuvem_cfg() or (DADOS / "casos_semana.csv").exists() or st.session_state.get("nuvem_tentou"):
        return
    st.session_state["nuvem_tentou"] = True
    try:
        with st.spinner("Buscando a série salva..."):
            z = nuvem_baixar()
        if z:
            t, i = agr.serie_de_zip(z)
            agr.salvar_tabelas(t, DADOS, i)
            st.cache_data.clear()
    except Exception as e:  # noqa: BLE001
        st.session_state["nuvem_erro_abrir"] = str(e)


restaurar_da_nuvem()
if st.session_state.get("nuvem_erro_abrir") and not (DADOS / "casos_semana.csv").exists():
    st.error(f"⚠️ Não consegui buscar a série salva no GitHub: {st.session_state['nuvem_erro_abrir']} "
             "Enquanto isso, você pode enviar a cópia da série (.zip) em 📥 Atualizar dados.")


def area_atualizacao():
    """Upload dos bancos. O banco bruto só existe numa pasta temporária durante o processamento."""
    with st.sidebar.expander("📥 Atualizar dados", expanded=False):
        # Com o login (LOGIN_EMAIL/LOGIN_SENHA) ativo, quem entrou já pode atualizar. Sem login, vale a
        # senha antiga SENHA_BOLETIM, se estiver nos Secrets.
        senha_ok = None if st.session_state.get("logado") else segredo("SENHA_BOLETIM")
        if senha_ok:
            senha = st.text_input("Senha", type="password")
            if not senha:
                return
            if not hmac.compare_digest(senha.encode(), str(senha_ok).encode()):
                st.error("Senha incorreta.")
                return
        st.caption(f"A série guarda os {agr.ANOS_GUARDADOS} anos mais recentes. Envie só o banco do ano atual: "
                   "ele substitui o mesmo agravo e ano, e o ano mais antigo sai sozinho quando entra um ano novo.")
        # A chave muda a cada atualização: assim a lista de arquivos enviados é limpa depois do Processar
        arquivos = st.file_uploader("Bancos do SINAN (.dbf, .xls, .xlsx, .ods) e/ou a cópia da série (.zip)",
                                    key=f"envio_{st.session_state.get('versao_dados', 0)}",
                                    type=["dbf", "xls", "xlsx", "ods", "zip"], accept_multiple_files=True)
        if arquivos and st.button("Processar e atualizar o boletim", type="primary"):
            try:
                with st.spinner("Processando..."):
                    tabelas, info = agr.carregar_tabelas(DADOS), agr.ler_info(DADOS)
                    # 0) se o app está sem dados, busca antes a série salva no GitHub, para não sobrescrevê-la
                    #    só com o banco novo. Se não conseguir, só segue se veio a cópia .zip.
                    if tabelas["casos_semana"].empty and _nuvem_cfg():
                        try:
                            z = nuvem_baixar()
                        except NuvemErro as e:
                            if not any(f.name.lower().endswith(".zip") for f in arquivos):
                                raise NuvemErro(f"{e} Para não perder a série salva, não atualizei. Corrija isso ou "
                                                "envie junto a cópia da série (.zip).")
                            z = None
                        if z:
                            tabelas, info = agr.serie_de_zip(z)
                    # 1) cópia da série guardada no computador (.zip), se veio
                    for f in [f for f in arquivos if f.name.lower().endswith(".zip")]:
                        t, i = agr.serie_de_zip(f.getvalue())
                        tabelas = agr.mesclar(tabelas, t) if not tabelas["casos_semana"].empty else t
                        bancos = dict(info.get("bancos", {}) if isinstance(info.get("bancos"), dict) else {})
                        bancos.update(i.get("bancos", {}) if isinstance(i.get("bancos"), dict) else {})
                        info = dict(i, bancos=bancos)
                    # 2) bancos do SINAN: lidos numa pasta temporária, apagada logo depois
                    bancos_sinan = [f for f in arquivos if not f.name.lower().endswith(".zip")]
                    res, msgs = pd.DataFrame(), []
                    if bancos_sinan:
                        with tempfile.TemporaryDirectory() as tmp:
                            caminhos = []
                            for i, f in enumerate(bancos_sinan):
                                caminho = Path(tmp) / f"banco_{i}{Path(f.name).suffix.lower()}"
                                caminho.write_bytes(f.getbuffer())
                                caminhos.append(caminho)
                            novas, res, msgs = agr.processar(caminhos, [f.name for f in bancos_sinan])
                        tabelas = agr.mesclar(tabelas, novas) if not tabelas["casos_semana"].empty else novas
                        info = agr.info_atualizacao(res, info)
                    # 3) só os 5 anos mais recentes
                    tabelas, info, removidos = agr.manter_ultimos_anos(tabelas, info)
                    agr.salvar_tabelas(tabelas, DADOS, info)
                    nuvem = None
                    if _nuvem_cfg():
                        try:
                            nomes = ", ".join(f.name for f in arquivos)
                            nuvem_salvar(agr.serie_em_zip(DADOS), f"atualização em {date.today():%d/%m/%Y} ({nomes})"[:200])
                            nuvem = "ok"
                        except Exception as e:  # noqa: BLE001
                            nuvem = str(e)
                    st.session_state["nuvem_salvou"] = nuvem
                st.session_state["ultima_atualizacao"] = (res, msgs, removidos)
                # dados novos: a configuração do boletim (ano, agravos, semana...) volta ao padrão
                st.session_state["versao_dados"] = st.session_state.get("versao_dados", 0) + 1
                st.cache_data.clear()
                st.rerun()
            except Exception as e:  # noqa: BLE001
                st.error(f"Não foi possível processar: {e}")
        if "ultima_atualizacao" in st.session_state:
            res, msgs, removidos = st.session_state["ultima_atualizacao"]
            st.success("Boletim atualizado.")
            nuvem = st.session_state.get("nuvem_salvou")
            if nuvem == "ok":
                st.success("☁️ Série salva no GitHub. O boletim vai abrir com estes dados, mesmo depois de reiniciar.")
            elif nuvem:
                st.error(f"⚠️ A série NÃO foi salva no GitHub: {nuvem} Baixe agora a cópia da série (.zip) "
                         "abaixo e guarde no seu computador.")
            if len(res):
                st.dataframe(res, hide_index=True)
            if removidos:
                st.info(f"Saíram da série os anos {', '.join(map(str, removidos))}.")
            for m in msgs:
                if m.startswith("ERRO"):
                    st.error(m)
        if (DADOS / "casos_semana.csv").exists():
            st.download_button("💾 Baixar cópia da série (.zip)", agr.serie_em_zip(DADOS),
                               file_name=f"vigiaarbo_serie_{date.today():%Y-%m-%d}.zip", mime="application/zip",
                               help="Só contagens, sem dados pessoais. Guarde no seu computador e envie de novo "
                                    "junto com o banco novo se o app tiver sido reiniciado.")
            st.caption("Depois de cada atualização, baixe a cópia da série e guarde no seu computador."
                       + (" Ela também fica salva sozinha no repositório privado do GitHub." if _nuvem_cfg() else ""))


area_atualizacao()
semana, bairro, indic, perfil, encerr, info = carregar()
if semana.empty:
    st.info("O boletim ainda não tem dados. Em **📥 Atualizar dados**, na barra lateral, envie a **cópia da série (.zip)** "
            "que você guardou e o banco do ano mais recente. Na primeira vez, envie os bancos dos últimos "
            f"{agr.ANOS_GUARDADOS} anos.")
    st.stop()
# Anos com banco enviado, por agravo. Só eles entram no boletim: um banco de 2023 traz alguns casos com início
# dos sintomas em 2022 (ou antes), mas isso não é o ano de 2022 inteiro, e entraria quase zerado nos cálculos.
if "ANO_BANCO" in semana:
    BANCOS = {(str(a), int(y)) for a, y in zip(semana["AGRAVO"], semana["ANO_BANCO"]) if pd.notna(y)}
else:  # dados antigos, sem ANO_BANCO: o ANO das tabelas de bairro é o ano do banco
    BANCOS = {(str(a), int(y)) for a, y in zip(bairro["AGRAVO"], bairro["ANO"]) if pd.notna(y)}
semana = semana[[(a, int(y)) in BANCOS for a, y in zip(semana["AGRAVO"], semana["ANO"])]]
encerr = encerr[[(a, int(y)) in BANCOS for a, y in zip(encerr["AGRAVO"], encerr["ANO"])]] if len(encerr) else encerr


def anos_com_banco(agravo, anos):
    return [a for a in anos if (agravo, a) in BANCOS]


if "ANO_BANCO" in semana:
    semana = semana.groupby(["AGRAVO", "REFERENCIA", "ANO", "SEMANA", "CLASSIFICACAO"], as_index=False)["CASOS"].sum()


def nome_bairro(b):
    pequenas = {"Da", "De", "Do", "Das", "Dos", "E", "Na", "No"}
    return " ".join(w.lower() if w in pequenas and i else w for i, w in enumerate(str(b).title().split()))


def passo_bonito(maximo, marcas=3):
    bruto = maximo / marcas
    mag = 10 ** (len(str(int(bruto))) - 1) if bruto >= 1 else 1
    for m in (1, 2, 2.5, 5, 10):
        if m * mag >= bruto:
            return m * mag
    return 10 * mag


def lista_pt(itens):
    """'a', 'a e b', 'a, b e c'."""
    itens = list(itens)
    return " e ".join(itens) if len(itens) <= 2 else ", ".join(itens[:-1]) + " e " + itens[-1]


def fmt(n):
    return f"{int(round(n)):,}".replace(",", ".")


def inicio_se(ano, se):
    """Domingo que inicia a SE (calendário do MS)."""
    primeiro = date(ano, 1, 1)
    dom = primeiro - timedelta(days=(primeiro.weekday() + 1) % 7)
    se1 = dom if (primeiro - dom).days <= 3 else dom + timedelta(days=7)
    return se1 + timedelta(weeks=se - 1)


# ------------------------------------------------------------------ barra lateral (não sai na impressão)
with st.sidebar:
    st.markdown("### 🦟 VigiaArbo")
    st.header("Configurar o boletim")
    v = st.session_state.get("versao_dados", 0)  # muda a cada atualização: os campos abaixo voltam ao padrão
    anos_disp = sorted({y for _, y in BANCOS})
    ano = int(st.selectbox("Ano do boletim", anos_disp[::-1], key=f"ano_{v}"))
    agravos_disp = [a for a in COR_AGRAVO if (a, ano) in BANCOS]
    agravos = st.multiselect("Agravos", agravos_disp, default=agravos_disp, key=f"agravos_{v}_{ano}",
                             help="Aparecem os agravos que têm banco enviado do ano escolhido.")
    if not agravos and agravos_disp:  # nada marcado: mostra todos, em vez de deixar o boletim vazio
        agravos = agravos_disp
        st.caption("Nenhum agravo marcado: o boletim mostra todos.")
    ref_sem = semana[(semana["ANO"] == ano) & (semana["REFERENCIA"] == "Início dos sintomas")]
    se_max = int(ref_sem["SEMANA"].max()) if len(ref_sem) else 52
    se = st.slider("Dados até a semana epidemiológica", 1, 53, se_max)
    referencia = st.radio("Data de referência", ["Início dos sintomas", "Notificação"])
    anos_hist = [a for a in anos_disp if a < ano and any((g, a) in BANCOS for g in agravos)]
    anos_canal = st.multiselect("Anos do diagrama de controle", anos_hist, default=anos_hist[-ANOS_SERIE:],
                                help="O canal endêmico costuma excluir anos epidêmicos.")
    opcoes_ini = anos_hist + [ano]
    ano_ini = st.selectbox("Início da série histórica", opcoes_ini,
                           index=next((i for i, a in enumerate(opcoes_ini) if a >= ano - (agr.ANOS_GUARDADOS - 1)), 0))
    edicao = st.text_input("Edição", f"Nº {se:02d}/{ano}")
    st.caption("O botão para baixar o boletim em PDF fica no fim desta barra lateral.")

if not agravos:
    st.warning(f"Não há banco de dengue, chikungunya ou zika do ano {ano}. Escolha outro ano na barra lateral "
               "ou envie o banco em 📥 Atualizar dados.")
    st.stop()

base = semana[semana["REFERENCIA"] == referencia]
provaveis = base[base["CLASSIFICACAO"] != "Descartado"]


def matriz(df, agravo, ini=None):
    """Casos por ano (linhas) e semana (colunas), só dos anos com banco enviado desse agravo."""
    d = df[df["AGRAVO"] == agravo].groupby(["ANO", "SEMANA"])["CASOS"].sum().unstack(fill_value=0)
    anos = anos_com_banco(agravo, range(ini if ini is not None else ano_ini, ano + 1))
    return d.reindex(index=anos, columns=range(1, 54), fill_value=0)


def ate_se(m, a):
    return int(m.loc[a, :se].sum()) if a in m.index else 0


def layout(fig, titulo="", y="Casos", x="Semana epidemiológica", altura=400, hover="x unified"):
    fig.update_layout(
        title=dict(text=titulo, font=dict(size=15, color="#222")), height=altura,
        font=dict(family="sans-serif", size=12, color="#333"), plot_bgcolor="white", paper_bgcolor="white",
        hovermode=hover, margin=dict(l=10, r=10, t=45 if titulo else 20, b=10),
        legend=dict(orientation="h", yanchor="top", y=-0.2, xanchor="left", x=0),
    )
    fig.update_xaxes(title=x, showgrid=False, linecolor="#ccc")
    fig.update_yaxes(title=y, gridcolor="#eee", zeroline=False, rangemode="tozero")
    return fig


def mostrar(fig):
    st.plotly_chart(fig, width="stretch", config={"displaylogo": False})


def variacao(atual, anterior):
    if not anterior:
        return "sem dados do ano anterior"
    v = (atual - anterior) / anterior * 100
    cls, seta = ("up", "▲") if v > 0 else ("down", "▼")
    return f'<span class="{cls}">{seta} {abs(v):.0f}%</span> vs. {ano - 1}'


# ------------------------------------------------------------------ capa
periodo = (f"SE 1 a {se} de {ano} ({inicio_se(ano, 1):%d/%m/%Y} a "
           f"{inicio_se(ano, se) + timedelta(days=6):%d/%m/%Y})")
if FAIXA:
    st.image(str(FAIXA), width="stretch")
st.markdown(f"""
<div class="capa">
  <div class="ed">{edicao}<br>Publicado em {date.today():%d/%m/%Y}<br>Dados de {info.get("atualizado_em", "-")[:10]}</div>
  <div class="inst">{NOME_APP} · {INSTITUICAO}</div>
  <h1>{TITULO}</h1>
  <div class="sub">{' · '.join(agravos)} &nbsp;|&nbsp; {periodo}</div>
</div>""", unsafe_allow_html=True)

# ------------------------------------------------------------------ cálculo dos indicadores
res = {}
for ag in agravos:
    m_prov = matriz(provaveis, ag, anos_disp[0])
    m_not = matriz(base, ag, anos_disp[0])
    m_conf = matriz(base[base["CLASSIFICACAO"] == "Confirmado"], ag, anos_disp[0])
    # Sem nenhum caso provável na série, mas com notificações (ex.: zika toda descartada): as análises usam os
    # casos NOTIFICADOS, com isso dito nos títulos e no texto. Dengue e chikungunya seguem com os prováveis.
    usa_notif = bool(m_prov.loc[ano_ini:ano].to_numpy().sum() == 0 and m_not.loc[ano_ini:ano].to_numpy().sum() > 0)
    m_uso = m_not if usa_notif else m_prov
    col_b = "NOTIFICADOS" if usa_notif else "PROVAVEIS"
    anos_ref = [a for a in sorted(anos_canal) if a in m_uso.index]
    canal = m_uso.loc[anos_ref]
    q3 = canal.quantile(0.75) if len(canal) >= 3 else None
    cur = m_uso.loc[ano, :se]
    acima = [int(s) for s in cur.index if q3 is not None and cur[s] > q3[s] and cur[s] > 0]
    b = bairro[(bairro["AGRAVO"] == ag) & (bairro["ANO"] == ano)].dropna(subset=[col_b])
    top = (b[b[col_b] > 0].sort_values(col_b, ascending=False).head(3)[["BAIRRO", col_b]]
           .rename(columns={col_b: "PROVAVEIS"}))
    ind = indic[(indic["AGRAVO"] == ag) & (indic["ANO"] == ano)] if not indic.empty else pd.DataFrame()

    def g(c, ind=ind):
        return int(ind[c].sum()) if len(ind) and c in ind else 0

    res[ag] = dict(
        m_prov=m_uso, usa_notif=usa_notif, col_b=col_b,
        rotulo="casos notificados" if usa_notif else "casos prováveis", notif=ate_se(m_not, ano), prov=ate_se(m_prov, ano), conf=ate_se(m_conf, ano),
        prov_ant=ate_se(m_prov, ano - 1) if ano - 1 in m_prov.index else None, acima=acima, q3=q3, top=top,
        anos_ref=anos_ref,
        graves=g("GRAVES"),
        hosp=(int(ind["HOSPITALIZADOS"].sum()) if len(ind) and "HOSPITALIZADOS" in ind
              and ind["HOSPITALIZADOS"].notna().any() else "—"), obitos=g("OBITOS"), obitos_inv=g("OBITOS_INVESTIGACAO"),
    )
    res[ag]["desc"] = res[ag]["notif"] - res[ag]["prov"]
    # encerramento das investigações: notificações do ano até a SE, pela semana de notificação
    e = (encerr[(encerr["AGRAVO"] == ag) & (encerr["ANO"] == ano) & (encerr["SEMANA"] <= se)]
         if not encerr.empty else pd.DataFrame())
    soma = lambda c, e=e: int(e[c].sum()) if len(e) else 0
    res[ag].update(enc_not=soma("NOTIFICADOS"), enc=soma("ENCERRADOS"), sem_enc=soma("SEM_ENCERRAMENTO"),
                   enc_op=soma("ENCERRADOS_OPORTUNO"), enc_sem=e)

# ------------------------------------------------------------------ destaques
PDF = dict(textos={}, mapas={}, piramides={}, classificacao={}, tabelas_bairro={}, cards=[], tab_e=None,
           mapa_total=None)
st.markdown('<div class="secao">Destaques</div>', unsafe_allow_html=True)
cards = ""
for ag in agravos:
    r = res[ag]
    cards += (f'<div class="card" style="--c:{COR_AGRAVO[ag]}"><div class="rot">{ag} · casos prováveis</div>'
              f'<div class="val">{fmt(r["prov"])}</div><div class="det">{variacao(r["prov"], r["prov_ant"])}</div></div>')
    PDF["cards"].append((f"{ag} · casos prováveis", fmt(r["prov"]), variacao(r["prov"], r["prov_ant"]), COR_AGRAVO[ag]))
tot_ob = sum(res[a]["obitos"] for a in agravos)
tot_inv = sum(res[a]["obitos_inv"] for a in agravos)
cards += (f'<div class="card" style="--c:#555"><div class="rot">Óbitos confirmados</div>'
          f'<div class="val">{fmt(tot_ob)}</div><div class="det">{fmt(tot_inv)} em investigação</div></div>')
PDF["cards"].append(("Óbitos confirmados", fmt(tot_ob), f"{fmt(tot_inv)} em investigação", "#555555"))
tot_enc_not = sum(res[a]["enc_not"] for a in agravos)
if tot_enc_not:
    tot_sem = sum(res[a]["sem_enc"] for a in agravos)
    cards += (f'<div class="card" style="--c:#6a4ce2"><div class="rot">Sem encerramento</div>'
              f'<div class="val">{fmt(tot_sem)}</div><div class="det">{tot_sem / tot_enc_not * 100:.0f}% das '
              f'{fmt(tot_enc_not)} notificações</div></div>')
    PDF["cards"].append(("Sem encerramento", fmt(tot_sem),
                         f"{tot_sem / tot_enc_not * 100:.0f}% das {fmt(tot_enc_not)} notificações", "#6a4ce2"))
st.markdown(f'<div class="cards">{cards}</div>', unsafe_allow_html=True)

itens = []
for ag in agravos:
    r = res[ag]
    frase = f"<b>{ag}:</b> {fmt(r['prov'])} casos prováveis até a SE {se}"
    if r["prov_ant"]:
        v = (r["prov"] - r["prov_ant"]) / r["prov_ant"] * 100
        frase += f", {'aumento' if v > 0 else 'redução'} de {abs(v):.0f}% em relação ao mesmo período de {ano - 1}"
    if r["acima"]:
        frase += f"; {len(r['acima'])} semana(s) acima do limite superior do diagrama de controle"
    elif r["q3"] is not None and r["m_prov"].to_numpy().sum() > 0:
        frase += "; curva dentro do esperado no diagrama de controle"
    if r["enc_not"]:
        frase += (f"; {fmt(r['sem_enc'])} notificações ainda sem encerramento "
                  f"({r['sem_enc'] / r['enc_not'] * 100:.0f}%)")
    itens.append(frase + ".")
st.markdown('<div class="destaque"><ul>' + "".join(f"<li>{i}</li>" for i in itens) + "</ul></div>",
            unsafe_allow_html=True)

# ------------------------------------------------------------------ 1. cenário geral
st.markdown('<div class="secao">1. Cenário geral</div>', unsafe_allow_html=True)
col1, col2 = st.columns(2)
with col1:
    fig = go.Figure()
    for ag in agravos:
        y = res[ag]["m_prov"].loc[ano, :se]
        fig.add_trace(go.Scatter(x=y.index, y=y.values, name=ag, mode="lines",
                                 line=dict(color=COR_AGRAVO[ag], width=2.5),
                                 hovertemplate=f"{ag}: %{{y}}<extra></extra>"))
    mostrar(layout(fig, f"Figura 1.1. Casos prováveis por semana, {ano}"))
with col2:
    anual = (provaveis[provaveis["AGRAVO"].isin(agravos) & provaveis["ANO"].between(ano_ini, ano)]
             .groupby(["ANO", "AGRAVO"])["CASOS"].sum().unstack(fill_value=0)
             .reindex([a for a in anos_disp if ano_ini <= a <= ano]))
    for _ag in anual.columns:  # ano sem banco daquele agravo fica sem barra (não é zero)
        anual.loc[[a for a in anual.index if (_ag, a) not in BANCOS], _ag] = float("nan")
    fig = go.Figure()
    for ag in [a for a in agravos if a in anual.columns]:
        fig.add_trace(go.Bar(x=anual.index, y=anual[ag], name=ag, marker_color=COR_AGRAVO[ag],
                             hovertemplate=f"{ag} %{{x}}: %{{y}}<extra></extra>"))
    fig.update_layout(barmode="group", bargap=0.25, bargroupgap=0.06)
    fig.update_xaxes(dtick=1)
    mostrar(layout(fig, f"Figura 1.2. Casos prováveis por ano, {ano_ini} a {ano}", x="Ano", hover="closest"))

tab = pd.DataFrame({
    "Notificados": [res[a]["notif"] for a in agravos],
    "Descartados": [res[a]["desc"] for a in agravos],
    "Prováveis": [res[a]["prov"] for a in agravos],
    "Confirmados": [res[a]["conf"] for a in agravos],
    f"Prováveis {ano - 1} (mesmo período)": [res[a]["prov_ant"] if res[a]["prov_ant"] is not None else "sem dados"
                                             for a in agravos],
    "Hospitalizados": [res[a]["hosp"] for a in agravos],
    "Óbitos": [res[a]["obitos"] for a in agravos],
    "Óbitos em investigação": [res[a]["obitos_inv"] for a in agravos],
}, index=agravos)
st.markdown(f'<div class="subsecao">Tabela 1. Resumo por agravo, SE 1 a {se} de {ano}</div>', unsafe_allow_html=True)
st.dataframe(tab.map(lambda v: fmt(v) if isinstance(v, (int, float)) else v), width="stretch")
st.markdown('<div class="nota">Hospitalizações e óbitos referem-se ao ano inteiro, entre os casos prováveis. '
            '“—”: sem informação no banco (o banco de zika não tem o campo de hospitalização).</div>',
            unsafe_allow_html=True)

# encerramento das investigações
if tot_enc_not:
    pct = lambda a, b: f"{a / b * 100:.1f}%".replace(".", ",") if b else "-"
    tab_e = pd.DataFrame({
        "Notificações": [fmt(res[a]["enc_not"]) for a in agravos],
        "Encerradas": [fmt(res[a]["enc"]) for a in agravos],
        "Sem encerramento": [fmt(res[a]["sem_enc"]) for a in agravos],
        "% encerradas": [pct(res[a]["enc"], res[a]["enc_not"]) for a in agravos],
        f"Encerradas em até {agr.PRAZO_ENCERRAMENTO_DIAS} dias": [fmt(res[a]["enc_op"]) for a in agravos],
        f"% encerramento oportuno": [pct(res[a]["enc_op"], res[a]["enc_not"]) for a in agravos],
    }, index=agravos)
    st.markdown(f'<div class="subsecao">Tabela 1.1. Encerramento das investigações, notificações da SE 1 a {se} '
                f'de {ano}</div>', unsafe_allow_html=True)
    st.dataframe(tab_e, width="stretch")
    PDF["tab_e"] = tab_e
    st.markdown(f'<div class="nota">Encerrada: notificação com data de encerramento (DT_ENCERRA) preenchida. '
                f'Encerramento oportuno: encerrada em até {agr.PRAZO_ENCERRAMENTO_DIAS} dias após a notificação. '
                f'As notificações mais recentes ainda estão dentro do prazo.</div>', unsafe_allow_html=True)

# mapa coroplético geral: todos os agravos selecionados somados
vg = bairro[bairro["AGRAVO"].isin(agravos) & (bairro["ANO"] == ano)]
if len(vg):
    st.markdown(f'<div class="subsecao">Onde estão os casos: distribuição espacial por bairro, DS VII, {ano}</div>', unsafe_allow_html=True)
    total = vg.groupby("BAIRRO")["PROVAVEIS"].sum(min_count=1)
    PDF["mapa_total"] = total
    mapa_bairros(total, f"Figura 1.3. Distribuição espacial dos casos prováveis de {lista_pt([a.lower() for a in agravos])} "
                        f"por bairro, DS VII, {ano}",
                 COR_PRIMARIA)
    st.markdown('<div class="nota">Quanto mais escuro, mais casos prováveis no bairro. Valores “&lt; 3” de um agravo '
                'não entram na soma.</div>', unsafe_allow_html=True)

# ------------------------------------------------------------------ uma seção por agravo
for n, ag in enumerate(agravos, start=2):
    r = res[ag]
    cor = COR_AGRAVO[ag]
    m = r["m_prov"].loc[ano_ini:ano]
    rot = r["rotulo"]
    # Sem nenhum caso (nem notificação) na série: os gráficos ficariam zerados; só ficam texto, classificação
    # e encerramento.
    sem_prov = r["esconder"] = bool(m.to_numpy().sum() == 0)
    st.markdown(f'<div class="secao" style="border-color:{cor}">{n}. {ag}</div>', unsafe_allow_html=True)

    # texto automático
    if r["prov"] == 0:
        txt = (f"Em {ano}, até a SE {se}, foram notificados <b>{fmt(r['notif'])}</b> casos de {ag.lower()} entre "
               f"residentes do Distrito Sanitário VII. <b>Não houve casos prováveis</b>: "
               + (f"todas as notificações foram descartadas. " if r["notif"] and r["desc"] == r["notif"] else
                  f"{fmt(r['desc'])} foram descartadas. "))
        if r["usa_notif"] and len(m.index) > 1:
            txt += (f"Também não houve casos prováveis de {ag.lower()} nos demais anos da série "
                    f"({', '.join(str(x) for x in m.index if x != ano)}). ")
        if r["usa_notif"]:
            txt += ("<b>Por isso, as figuras e tabelas desta seção mostram os casos notificados</b> (todos "
                    "descartados), para acompanhar a demanda de notificação. ")
    else:
        txt = (f"Em {ano}, até a SE {se}, foram notificados <b>{fmt(r['notif'])}</b> casos de {ag.lower()} entre "
               f"residentes do Distrito Sanitário VII, dos quais <b>{fmt(r['prov'])}</b> são casos prováveis "
               f"e <b>{fmt(r['conf'])}</b> foram confirmados. ")
    if r["prov_ant"]:
        v = (r["prov"] - r["prov_ant"]) / r["prov_ant"] * 100
        txt += (f"Em relação ao mesmo período de {ano - 1} ({fmt(r['prov_ant'])} casos prováveis), houve "
                f"{'aumento' if v > 0 else 'redução'} de {abs(v):.0f}%. ")
    if r["q3"] is not None and not sem_prov:
        txt += (f"No diagrama de controle{' dos casos notificados' if r['usa_notif'] else ''}, "
                f"{len(r['acima'])} semana(s) ultrapassaram o limite superior "
                f"(SE {', '.join(map(str, r['acima']))}). " if r["acima"] else
                "No diagrama de controle, a curva permaneceu abaixo do limite superior em todas as semanas. ")
    if len(r["top"]):
        lista = ", ".join(f"{nome_bairro(b)} ({fmt(v)})" for b, v in zip(r["top"]["BAIRRO"], r["top"]["PROVAVEIS"]))
        txt += f"Os bairros com mais {rot} no ano foram {lista}. "
    if ag == "Dengue" and r["graves"]:
        txt += f"Foram registrados {fmt(r['graves'])} casos de dengue com sinais de alarme ou dengue grave. "
    st.markdown(f'<div class="texto">{txt}</div>', unsafe_allow_html=True)
    PDF["textos"][ag] = txt

    # diagrama de controle
    if sem_prov:
        pass
    elif r["q3"] is not None:
        canal = r["m_prov"].loc[r["anos_ref"]]
        q1, med, q3 = canal.quantile(0.25), canal.median(), canal.quantile(0.75)
        y = r["m_prov"].loc[ano, :se]
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=q3.index, y=q3.values, mode="lines", line=dict(width=0), showlegend=False,
                                 hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=q1.index, y=q1.values, mode="lines", line=dict(width=0), fill="tonexty",
                                 fillcolor=COR_FAIXA, name="Zona esperada (1º a 3º quartil)", hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=q3.index, y=q3.values, mode="lines",
                                 line=dict(color="#c62828", width=1.2, dash="dot"),
                                 name="Limite superior", hovertemplate="Limite superior: %{y:.0f}<extra></extra>"))
        fig.add_trace(go.Scatter(x=med.index, y=med.values, mode="lines",
                                 line=dict(color="#666", width=1.4, dash="dash"),
                                 name="Mediana", hovertemplate="Mediana: %{y:.0f}<extra></extra>"))
        fig.add_trace(go.Scatter(x=y.index, y=y.values, mode="lines+markers", name=str(ano),
                                 line=dict(color=cor, width=2.6), marker=dict(size=6),
                                 hovertemplate=f"<b>{ano}: %{{y}}</b><extra></extra>"))
        mostrar(layout(fig, f"Figura {n}.1. Diagrama de controle de {ag.lower()}{' (casos notificados)' if r['usa_notif'] else ''}, {ano} "
                            f"(referência: {', '.join(map(str, r['anos_ref']))})"))
    else:
        st.info("O diagrama de controle precisa de pelo menos 3 anos anteriores com banco enviado. "
                "Confira os anos escolhidos na barra lateral.")

    if not sem_prov:
        c1, c2 = st.columns(2)
        with c1:  # anos sobrepostos
            fig = go.Figure()
            for a in m.index:
                if a == ano:
                    continue
                fig.add_trace(go.Scatter(x=m.columns, y=m.loc[a].values, name=str(a), mode="lines",
                                         line=dict(color=COR_HISTORICO, width=1), showlegend=False,
                                         hovertemplate=f"{a}: %{{y}}<extra></extra>"))
            y = m.loc[ano, :se]
            fig.add_trace(go.Scatter(x=[None], y=[None], mode="lines", line=dict(color=COR_HISTORICO),
                                     name="Anos anteriores"))
            fig.add_trace(go.Scatter(x=y.index, y=y.values, name=str(ano), mode="lines", line=dict(color=cor, width=3),
                                     hovertemplate=f"<b>{ano}: %{{y}}</b><extra></extra>"))
            mostrar(layout(fig, f"Figura {n}.2. {ano} comparado aos anos anteriores", altura=380))
        with c2:  # mapa de calor
            fig = go.Figure(go.Heatmap(z=m.values, x=m.columns, y=[str(a) for a in m.index], colorscale=ESCALA_CALOR,
                                       xgap=1, ygap=1, colorbar=dict(title="Casos", thickness=12),
                                       hovertemplate="%{y}, SE %{x}: %{z} casos<extra></extra>"))
            fig = layout(fig, f"Figura {n}.3. Intensidade por semana e ano", y="", altura=380, hover="closest")
            fig.update_yaxes(autorange="reversed", dtick=1, rangemode=None)
            mostrar(fig)

        # série contínua
        cont = m.stack().rename("CASOS").reset_index()
        cont = cont[~((cont["ANO"] == ano) & (cont["SEMANA"] > se))]
        cont = cont[(cont["SEMANA"] < 53) | (cont["CASOS"] > 0)]
        cont["ROT"] = cont["ANO"].astype(str) + "-SE" + cont["SEMANA"].astype(str).str.zfill(2)
        cont["MM4"] = cont["CASOS"].rolling(4, min_periods=1).mean()
        fig = go.Figure()
        fig.add_trace(go.Bar(x=cont["ROT"], y=cont["CASOS"], name="Casos na semana", marker_color="#d6e6fb",
                             hovertemplate="%{x}: %{y} casos<extra></extra>"))
        fig.add_trace(go.Scatter(x=cont["ROT"], y=cont["MM4"], name="Média móvel de 4 semanas", mode="lines",
                                 line=dict(color=cor, width=2), hovertemplate="Média móvel: %{y:.1f}<extra></extra>"))
        ini = cont.loc[cont["SEMANA"] == 1, "ROT"]
        fig.update_xaxes(tickmode="array", tickvals=list(ini), ticktext=[t[:4] for t in ini])
        mostrar(layout(fig, f"Figura {n}.4. Série histórica de {rot}, {ano_ini} a {ano}", x="Ano", altura=340)
                .update_layout(bargap=0))

    c3, c4 = st.columns(2)
    with c3:  # pirâmide etária
        p = perfil[(perfil["AGRAVO"] == ag) & (perfil["ANO"] == ano)] if not perfil.empty else pd.DataFrame()
        if len(p) and "PROVAVEL" in p:  # NaN: dados de antes desta versão, que só tinham os prováveis
            e_prov = p["PROVAVEL"].astype(str).isin(["True", "true", "1", "1.0", "nan", "<NA>", "None"])
            p = p if r["usa_notif"] else p[e_prov]
        elif r["usa_notif"]:
            p = pd.DataFrame()
            st.info(f"Para ver a faixa etária e o sexo dos casos notificados de {ag.lower()}, envie de novo o "
                    f"banco de {ag.lower()} em 📥 Atualizar dados.")
        if len(p):
            pv = (p.pivot_table(index="FAIXA_ETARIA", columns="SEXO", values="CASOS", aggfunc="sum")
                  .reindex(FAIXAS).fillna(0))
            PDF["piramides"][ag] = pv
            fig = go.Figure()
            for sexo, cor_s, sinal in (("Feminino", "#ee7fac", -1), ("Masculino", "#257de0", 1)):
                if sexo in pv:
                    fig.add_trace(go.Bar(y=pv.index, x=sinal * pv[sexo], name=sexo, orientation="h",
                                         marker_color=cor_s, customdata=pv[sexo],
                                         hovertemplate=f"{sexo}: %{{customdata:.0f}}<extra></extra>"))
            maior = max(float(pv.max().max()), 1)
            passo = passo_bonito(maior)
            lim = maior * 1.08
            fig.update_layout(barmode="relative", bargap=0.15)
            fig = layout(fig, f"Figura {n}.5. {rot.capitalize()} por faixa etária e sexo, {ano}",
                         y="", x="Casos (faixa etária em anos)", altura=420, hover="y unified")
            k = int(maior // passo)
            marcas = [i * passo for i in range(-k, k + 1)]
            fig.update_xaxes(range=[-lim, lim], tickvals=marcas, ticktext=[fmt(abs(v)) for v in marcas])
            mostrar(fig)
    with c4:  # classificação
        cls = (base[(base["AGRAVO"] == ag) & base["ANO"].between(ano_ini, ano)]
               .groupby(["ANO", "CLASSIFICACAO"])["CASOS"].sum().unstack(fill_value=0)
               .reindex(anos_com_banco(ag, range(ano_ini, ano + 1)), fill_value=0))
        PDF["classificacao"][ag] = cls
        fig = go.Figure()
        for nome, c in COR_CLASSIF.items():
            if nome in cls.columns:
                fig.add_trace(go.Bar(x=cls.index, y=cls[nome], name=nome,
                                     marker=dict(color=c, line=dict(color="white", width=1)),
                                     hovertemplate=f"{nome}: %{{y}}<extra></extra>"))
        fig.update_layout(barmode="stack", bargap=0.3)
        fig.update_xaxes(dtick=1)
        mostrar(layout(fig, f"Figura {n}.6. Notificações por classificação final", x="Ano",
                       y="Notificações", altura=420))

    # encerramento por semana de notificação
    e = r["enc_sem"]
    if len(e):
        e = e.groupby("SEMANA")[["ENCERRADOS", "SEM_ENCERRAMENTO"]].sum().reindex(range(1, se + 1), fill_value=0)
        r["enc_grafico"] = e
        fig = go.Figure()
        for col, nome, c in (("ENCERRADOS", "Encerradas", cor), ("SEM_ENCERRAMENTO", "Sem encerramento", "#c8c8c8")):
            fig.add_trace(go.Bar(x=e.index, y=e[col], name=nome, marker=dict(color=c, line=dict(color="white", width=0.5)),
                                 hovertemplate=f"{nome}: %{{y}}<extra></extra>"))
        fig.update_layout(barmode="stack", bargap=0.15)
        mostrar(layout(fig, f"Figura {n}.7. Notificações de {ag.lower()} encerradas e sem encerramento, "
                            f"por semana de notificação, {ano}", y="Notificações", altura=360))

    # mapa coroplético dos bairros no ano do boletim
    vb = bairro[(bairro["AGRAVO"] == ag) & (bairro["ANO"] == ano)].set_index("BAIRRO")[r["col_b"]]
    if len(vb) and vb.fillna(0).sum() > 0:
        PDF["mapas"][ag] = vb
        mapa_bairros(vb, f"Figura {n}.8. Distribuição espacial dos {rot} de {ag.lower()} por bairro, DS VII, {ano}", cor)

    # bairros (últimos 6 anos)
    bb = bairro[(bairro["AGRAVO"] == ag) & bairro["ANO"].between(max(ano_ini, ano - 5), ano)]
    tb = bb.pivot_table(index="BAIRRO", columns="ANO", values=r["col_b"], aggfunc="sum", dropna=False).fillna(0)
    if len(tb) and tb.to_numpy().sum() > 0:
        if ano in tb:
            tb = tb.loc[tb[ano].fillna(0).sort_values(ascending=False).index]
        tb.index = tb.index.map(nome_bairro)
        PDF["tabelas_bairro"][ag] = tb.rename(columns=str).apply(
            lambda col: col.map(lambda v: fmt(0 if pd.isna(v) else v)))
        st.markdown(f'<div class="subsecao">Tabela {n}. {rot.capitalize()} de {ag.lower()} por bairro de residência</div>',
                    unsafe_allow_html=True)
        st.dataframe(tb.rename(columns=str).style.format(lambda v: fmt(0 if pd.isna(v) else v))
                     .background_gradient(cmap="Blues", axis=None), width="stretch")

# ------------------------------------------------------------------ notas técnicas
bancos_txt = ("; ".join(f"{k} (atualizado em {v['atualizado_em'][:10]})" for k, v in info.get("bancos", {}).items())
              if isinstance(info.get("bancos"), dict) else "-")
NOTAS = [
    ("Fonte", "Sistema de Informação de Agravos de Notificação (SINAN Online), dados extraídos e agregados pela "
              f"Vigilância Epidemiológica do DS VII. Dados de {ano} sujeitos a alteração."),
    ("Território", "residentes de Recife nos bairros do Distrito Sanitário VII."),
    ("Caso provável", "todo caso notificado, exceto os descartados."),
    ("Semana epidemiológica", f"pela data de {referencia.lower()}, conforme calendário do Ministério da Saúde."),
    ("Diagrama de controle", "mediana e quartis dos casos prováveis por semana nos anos de referência; o 3º quartil "
                             "é o limite superior esperado."),
    ("Série histórica", f"os {agr.ANOS_GUARDADOS} anos mais recentes de banco. Bancos utilizados: {bancos_txt}."),
    ("Mapas", "mapas coropléticos: cada bairro recebe uma cor conforme o número de casos prováveis de residentes "
              "no ano. Mostram números absolutos, sem considerar a população de cada bairro."),
    ("Tabelas anuais", "bairros, perfil, hospitalizações e óbitos, pelo ano da notificação."),
    ("Privacidade", "o boletim usa apenas contagens agregadas; sem nome, endereço ou número de notificação; por bairro, só o número de casos."),
]
st.markdown('<div class="secao">Notas técnicas</div>', unsafe_allow_html=True)
st.markdown('<div class="nota">' + "<br>".join(f"<b>{t}:</b> {d.replace('<', '&lt;')}" for t, d in NOTAS) +
            '</div>', unsafe_allow_html=True)
st.markdown('<div class="secao">Expediente</div>', unsafe_allow_html=True)
st.markdown('<div class="nota">' + "<br>".join(f"<b>{c}:</b> {', '.join(n)}" for c, n in EXPEDIENTE) +
            f'</div><div class="rodape">{NOME_APP} · {INSTITUICAO} · {TITULO} · {edicao}</div>', unsafe_allow_html=True)

# ------------------------------------------------------------------ PDF
with st.sidebar:
    st.markdown("### 📄 Boletim em PDF")
    if st.button("Gerar PDF do boletim", width="stretch"):
        g = geojson_bairros()
        ctx = dict(
            nome_app=NOME_APP, titulo=TITULO, instituicao=INSTITUICAO, edicao=edicao, periodo=periodo,
            data_pub=f"{date.today():%d/%m/%Y}", data_dados=info.get("atualizado_em", "-")[:10],
            cor_primaria=COR_PRIMARIA, cores=COR_AGRAVO, cores_classif=COR_CLASSIF, agravos=agravos, ano=ano, se=se,
            ano_ini=ano_ini, anos_canal=anos_canal, res=res, destaques=itens, tab=tab, anual=anual,
            nota_encerramento=(f"Encerrada: data de encerramento (DT_ENCERRA) preenchida. Encerramento oportuno: "
                               f"em até {agr.PRAZO_ENCERRAMENTO_DIAS} dias após a notificação."),
            geojson=g, nomes_poligono=[f["properties"]["BAIRRO"] for f in g["features"]] if g else [],
            notas=[f"{t}: {d}" for t, d in NOTAS], expediente=EXPEDIENTE,
            faixa=str(FAIXA) if FAIXA else None, **PDF)
        with st.spinner("Gerando o PDF..."):
            st.session_state["pdf_boletim"] = pdf_boletim.gerar_pdf(ctx)
    if "pdf_boletim" in st.session_state:
        st.download_button("⬇️ Baixar PDF", st.session_state["pdf_boletim"], width="stretch",
                           file_name=f"VigiaArbo_boletim_{ano}_SE{se:02d}.pdf", mime="application/pdf")
