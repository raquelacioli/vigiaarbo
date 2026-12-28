"""
VigiaArbo: leitura dos bancos do SINAN e geração das contagens do boletim.

Lê os bancos exportados do SINAN Online (.dbf, .xls, .xlsx, .ods) e gera tabelas só com
CONTAGENS, sem nenhum dado de identificação (nome, endereço, nascimento, nº de notificação).

O jeito normal de atualizar é pelo próprio boletim (área "Atualizar dados"), que usa as
funções deste arquivo. Também dá para rodar pelo terminal, dentro da pasta vigiaarbo:

    python agregar.py PASTA_COM_OS_BANCOS            # junta com o que já existe
    python agregar.py PASTA_COM_OS_BANCOS --refazer  # recria tudo só com a pasta

Cada banco do SINAN é de um agravo e um ano (NU_ANO). Ao enviar um banco, as contagens
daquele agravo e ano são substituídas; as dos outros anos ficam.
As tabelas ficam em dados/ e são as únicas que o boletim (app.py) lê.
"""
from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

PASTA_SAIDA = Path(__file__).resolve().parent / "dados"

# Município de residência: Recife (código IBGE de 6 dígitos usado pelo SINAN)
COD_RECIFE = "261160"

# Bairros do DS VII. Nomes em maiúsculas, sem acento e sem hífen.
BAIRROS_DSVII = [
    "CORREGO DO JENIPAPO", "NOVA DESCOBERTA", "PASSARINHO", "MACAXEIRA", "VASCO DA GAMA",
    "GUABIRABA", "MORRO DA CONCEICAO", "BREJO DE BEBERIBE", "BREJO DA GUABIRABA", "MANGABEIRA",
    "BOLA NA REDE", "ALTO JOSE DO PINHO", "ALTO JOSE BONIFACIO",
    "PAU FERRO",
]

# Opcional: códigos (ID_UNIDADE) das unidades notificadoras do DS VII.
# Se preenchido e o filtro for "unidade", usa esta lista em vez dos bairros.
UNIDADES_DSVII: list[str] = []

AGRAVOS = {"A90": "Dengue", "A920": "Chikungunya", "A928": "Zika"}

# Supressão de números pequenos na tabela por bairro (evita identificação indireta)

TABELAS = ["casos_semana", "casos_bairro_ano", "indicadores_ano", "perfil_ano", "encerramento_semana"]

# Tamanho da série histórica guardada: os 5 anos de banco mais recentes (ex.: 2022 a 2026).
# Quando entra um ano novo (2027), o mais antigo (2022) sai sozinho.
ANOS_GUARDADOS = 5

# Prazo para encerrar a investigação (dengue, chikungunya e zika: 60 dias após a notificação)
PRAZO_ENCERRAMENTO_DIAS = 60

COLUNAS_USADAS = [
    "NU_ANO", "NU_NOTIFIC", "ID_AGRAVO", "ID_MUNICIP", "DT_NOTIFIC", "SEM_NOT", "DT_SIN_PRI", "SEM_PRI",
    "ID_MN_RESI", "NM_BAIRRO", "ID_UNIDADE", "CLASSI_FIN",
    "EVOLUCAO", "HOSPITALIZ", "NU_IDADE_N", "CS_SEXO", "DT_ENCERRA",
]

FAIXAS = [(0, 1, "< 1"), (1, 5, "1 a 4"), (5, 10, "5 a 9"), (10, 15, "10 a 14"), (15, 20, "15 a 19"),
          (20, 30, "20 a 29"), (30, 40, "30 a 39"), (40, 50, "40 a 49"), (50, 60, "50 a 59"),
          (60, 70, "60 a 69"), (70, 80, "70 a 79"), (80, 200, "80 ou mais")]


# ----------------------------------------------------------------------------
# Leitura
# ----------------------------------------------------------------------------
def _sem_acento(txt) -> str:
    if not isinstance(txt, str):
        return ""
    return "".join(c for c in unicodedata.normalize("NFD", txt) if unicodedata.category(c) != "Mn")


def _ler_arquivo(caminho: Path) -> list[tuple[str, pd.DataFrame]]:
    ext = caminho.suffix.lower()
    if ext == ".dbf":
        try:  # dbfread lida com campos memo e funciona mesmo sem o .dbt ao lado
            from dbfread import DBF
            tabela = DBF(str(caminho), encoding="latin1", char_decode_errors="replace",
                         ignore_missing_memofile=True)
            return [(caminho.stem, pd.DataFrame(iter(tabela)).astype(str).replace({"None": pd.NA}))]
        except ImportError:
            from simpledbf import Dbf5
            return [(caminho.stem, Dbf5(str(caminho), codec="latin1").to_dataframe())]
    engine = "odf" if ext in (".ods", ".odf") else ("openpyxl" if ext == ".xlsx" else None)
    abas = pd.read_excel(caminho, engine=engine, sheet_name=None, dtype=str)
    return list(abas.items())


def nome_padrao(txt) -> str:
    """Nome de bairro em maiúsculas, sem acento, sem hífen e sem espaços duplos."""
    return " ".join(_sem_acento(txt).upper().replace("-", " ").split())


def _agravo_pelo_nome(nome: str) -> str:
    n = _sem_acento(nome).upper()
    if "CHIK" in n:
        return "A920"
    if "ZIK" in n:
        return "A928"
    if "DENG" in n:
        return "A90"
    return ""


def listar_bancos(pasta: Path) -> list[Path]:
    return sorted(p for p in Path(pasta).rglob("*")
                  if p.suffix.lower() in (".xls", ".xlsx", ".ods", ".odf", ".dbf"))


def ler_arquivos(arquivos: list[Path], nomes: list[str] | None = None) -> tuple[pd.DataFrame, list[str]]:
    """Lê os bancos e devolve (dados, mensagens). `nomes` são os nomes originais, para mensagens e para
    reconhecer o agravo pelo nome do arquivo quando faltar ID_AGRAVO."""
    nomes = nomes or [Path(a).name for a in arquivos]
    partes, msgs = [], []
    for arq, nome in zip(arquivos, nomes):
        try:
            for nome_aba, df in _ler_arquivo(Path(arq)):
                if df.empty:
                    continue
                # Cabeçalho do TabWin vem como "NU_NOTIFIC,C,7"
                df.columns = df.columns.astype(str).str.strip().str.upper().str.split(",").str[0]
                for c in COLUNAS_USADAS:
                    if c not in df.columns:
                        df[c] = pd.NA
                df = df[COLUNAS_USADAS].copy()
                if df["ID_AGRAVO"].isna().all():
                    df["ID_AGRAVO"] = _agravo_pelo_nome(f"{nome} {nome_aba}")
                partes.append(df)
                msgs.append(f"ok: {nome} [{nome_aba}], {len(df)} linhas")
        except Exception as e:  # noqa: BLE001
            msgs.append(f"ERRO: {nome}: {e}")
    if not partes:
        raise ValueError("Nenhum banco pôde ser lido. " + " | ".join(msgs))
    return pd.concat(partes, ignore_index=True), msgs


# ----------------------------------------------------------------------------
# Semana epidemiológica (calendário do MS: semana começa no domingo; a SE 1 é a
# que contém o primeiro sábado do ano com ao menos 4 dias em janeiro)
# ----------------------------------------------------------------------------
def _inicio_se1(ano: int) -> date:
    primeiro = date(ano, 1, 1)
    domingo = primeiro - timedelta(days=(primeiro.weekday() + 1) % 7)
    return domingo if (primeiro - domingo).days <= 3 else domingo + timedelta(days=7)


def semana_epi(d) -> int | None:
    if pd.isna(d):
        return None
    d = pd.Timestamp(d).date()
    ano = d.year + 1
    while _inicio_se1(ano) > d:
        ano -= 1
    return ano * 100 + (d - _inicio_se1(ano)).days // 7 + 1


def _se_aaaass(sem, data) -> pd.Series:
    """Usa SEM_PRI/SEM_NOT (AAAASS) quando vem preenchido; senão calcula pela data."""
    s = pd.to_numeric(sem, errors="coerce")
    ok = s.between(190001, 210053)
    calc = pd.to_datetime(data, errors="coerce", dayfirst=True, format="mixed").map(semana_epi)
    return s.where(ok, pd.to_numeric(calc, errors="coerce"))


# ----------------------------------------------------------------------------
# Tratamento
# ----------------------------------------------------------------------------
def classificar(agravo: str, classi) -> str:
    c = pd.to_numeric(classi, errors="coerce")
    if pd.isna(c):
        return "Em investigação"
    c = int(c)
    if c == 5:
        return "Descartado"
    if c == 8:
        return "Inconclusivo"
    if c in (10, 11, 12, 13):
        return "Confirmado"
    if agravo == "A928":  # Zika (SINAN Net): 1 confirmado, 2 descartado
        return {1: "Confirmado", 2: "Descartado"}.get(c, "Em investigação")
    return "Em investigação"


def tratar(df: pd.DataFrame, filtro: str = "bairro") -> pd.DataFrame:
    df = df.copy()
    df["ID_AGRAVO"] = df["ID_AGRAVO"].astype(str).str.upper().str.replace(".", "", regex=False).str.strip()
    df = df[df["ID_AGRAVO"].isin(AGRAVOS)]

    # Remove notificações repetidas (mesmo nº, município notificador e agravo)
    def _txt(s):
        return s.astype(str).str.replace(r"\.0$", "", regex=True).str.strip()
    for c in ("NU_NOTIFIC", "ID_MUNICIP", "ID_MN_RESI", "ID_UNIDADE"):
        df[c] = _txt(df[c])
    df = df.drop_duplicates(["NU_NOTIFIC", "ID_MUNICIP", "ID_AGRAVO"], keep="last")

    # Território DS VII
    if filtro == "unidade" and UNIDADES_DSVII:
        df = df[df["ID_UNIDADE"].isin([str(u) for u in UNIDADES_DSVII])]
    else:
        tem_mun = df["ID_MN_RESI"].str.fullmatch(r"\d{6,7}")
        df = df[~tem_mun | df["ID_MN_RESI"].str[:6].eq(COD_RECIFE)]
        df["BAIRRO"] = df["NM_BAIRRO"].map(nome_padrao)
        df = df[df["BAIRRO"].isin(BAIRROS_DSVII)]
    if "BAIRRO" not in df:
        df["BAIRRO"] = df["NM_BAIRRO"].map(nome_padrao)

    df["SE_SINTOMAS"] = _se_aaaass(df["SEM_PRI"], df["DT_SIN_PRI"])
    df["SE_NOTIFICACAO"] = _se_aaaass(df["SEM_NOT"], df["DT_NOTIFIC"])
    df["AGRAVO"] = df["ID_AGRAVO"].map(AGRAVOS)
    # Ano do banco (ano da notificação): define o que é substituído numa atualização
    ano_banco = pd.to_numeric(df["NU_ANO"], errors="coerce")
    ano_banco = ano_banco.where(ano_banco.between(1990, 2100), df["SE_NOTIFICACAO"] // 100)
    df["ANO_BANCO"] = ano_banco
    df["CLASSIFICACAO"] = [classificar(a, c) for a, c in zip(df["ID_AGRAVO"], df["CLASSI_FIN"])]

    num = lambda c: pd.to_numeric(df[c], errors="coerce")
    classi = num("CLASSI_FIN")
    df["GRAVE"] = df["ID_AGRAVO"].eq("A90") & classi.isin([11, 12])   # sinais de alarme ou grave
    df["OBITO"] = num("EVOLUCAO").eq(2)                                # óbito pelo agravo
    df["OBITO_INVEST"] = num("EVOLUCAO").eq(4)                         # óbito em investigação
    # Hospitalização: 1 sim, 2 não. Campo vazio fica sem informação (o banco de zika não tem esse campo).
    hosp = num("HOSPITALIZ")
    df["HOSPITALIZADO"] = hosp.eq(1).astype(float).where(hosp.notna())
    # Encerramento da investigação (DT_ENCERRA preenchida) e se foi em até 60 dias da notificação
    dt_enc = pd.to_datetime(df["DT_ENCERRA"], errors="coerce", dayfirst=True, format="mixed")
    dt_not = pd.to_datetime(df["DT_NOTIFIC"], errors="coerce", dayfirst=True, format="mixed")
    df["ENCERRADO"] = dt_enc.notna()
    df["ENC_OPORTUNO"] = df["ENCERRADO"] & ((dt_enc - dt_not).dt.days <= PRAZO_ENCERRAMENTO_DIAS)
    # NU_IDADE_N do SINAN: 4xxx = anos; 3xxx, 2xxx, 1xxx = meses, dias, horas (menor de 1 ano)
    idade = num("NU_IDADE_N")
    anos = idade.where(idade >= 4000) - 4000
    anos = anos.where(~idade.between(1000, 3999), 0)
    df["FAIXA_ETARIA"] = pd.cut(anos, bins=[f[0] for f in FAIXAS] + [200], right=False,
                                labels=[f[2] for f in FAIXAS]).astype(str).replace("nan", "Ignorada")
    df["SEXO"] = df["CS_SEXO"].astype(str).str.upper().str[0].map({"M": "Masculino", "F": "Feminino"}).fillna("Ignorado")

    # Daqui para frente só ficam colunas sem identificação
    df = df.dropna(subset=["ANO_BANCO"])
    df["ANO_BANCO"] = df["ANO_BANCO"].astype(int)
    return df[["AGRAVO", "ANO_BANCO", "SE_SINTOMAS", "SE_NOTIFICACAO", "BAIRRO", "CLASSIFICACAO",
               "GRAVE", "OBITO", "OBITO_INVEST", "HOSPITALIZADO", "FAIXA_ETARIA", "SEXO",
               "ENCERRADO", "ENC_OPORTUNO"]]


def agregar(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Gera as tabelas de contagem. A semanal vai por semana epidemiológica; as anuais vão pelo
    ano da notificação (ANO), que é o ano do banco."""
    semanais = []
    for ref, col in (("Início dos sintomas", "SE_SINTOMAS"), ("Notificação", "SE_NOTIFICACAO")):
        d = df.dropna(subset=[col]).copy()
        d["ANO"] = (d[col] // 100).astype(int)
        d["SEMANA"] = (d[col] % 100).astype(int)
        g = (d.groupby(["AGRAVO", "ANO_BANCO", "ANO", "SEMANA", "CLASSIFICACAO"]).size()
               .rename("CASOS").reset_index())
        g.insert(1, "REFERENCIA", ref)
        semanais.append(g)
    semana = pd.concat(semanais, ignore_index=True)

    d = df.rename(columns={"ANO_BANCO": "ANO"}).copy()
    d["PROVAVEL"] = d["CLASSIFICACAO"] != "Descartado"
    bairro = (d.groupby(["AGRAVO", "ANO", "BAIRRO"])
                .agg(NOTIFICADOS=("CLASSIFICACAO", "size"), PROVAVEIS=("PROVAVEL", "sum"))
                .reset_index())
    # Número exato de casos por bairro (sem supressão de valores pequenos, decisão da vigilância do DS VII)
    for c in ("NOTIFICADOS", "PROVAVEIS"):
        bairro[c] = bairro[c].astype("Int64")

    # Indicadores anuais (gravidade, hospitalização e óbitos). Só por ano, sem semana nem
    # bairro, para que um óbito ou internação não possa ser associado a uma pessoa.
    p = d[d["PROVAVEL"]]
    indic = (p.groupby(["AGRAVO", "ANO"])
               .agg(GRAVES=("GRAVE", "sum"), HOSPITALIZADOS=("HOSPITALIZADO", lambda s: s.sum(min_count=1)),
                    OBITOS=("OBITO", "sum"), OBITOS_INVESTIGACAO=("OBITO_INVEST", "sum"))
               .reset_index())

    # Perfil das notificações por ano: faixa etária e sexo (sem local nem data). PROVAVEL separa os casos
    # prováveis; as notificações todas servem para agravos sem casos prováveis (ex.: zika toda descartada).
    perfil = (d.groupby(["AGRAVO", "ANO", "FAIXA_ETARIA", "SEXO", "PROVAVEL"]).size().rename("CASOS")
                .reset_index())

    # Encerramento das investigações por semana de notificação (todas as notificações)
    e = df.dropna(subset=["SE_NOTIFICACAO"]).copy()
    e["ANO"] = (e["SE_NOTIFICACAO"] // 100).astype(int)
    e["SEMANA"] = (e["SE_NOTIFICACAO"] % 100).astype(int)
    e["SEM_ENC"] = ~e["ENCERRADO"]
    encerr = (e.groupby(["AGRAVO", "ANO_BANCO", "ANO", "SEMANA"])
                .agg(NOTIFICADOS=("ENCERRADO", "size"), ENCERRADOS=("ENCERRADO", "sum"),
                     SEM_ENCERRAMENTO=("SEM_ENC", "sum"), ENCERRADOS_OPORTUNO=("ENC_OPORTUNO", "sum"))
                .reset_index())
    return dict(zip(TABELAS, (semana, bairro, indic, perfil, encerr)))


def resumo(df: pd.DataFrame) -> pd.DataFrame:
    """Notificações do DS VII por agravo e ano do banco (para conferência)."""
    return df.groupby(["AGRAVO", "ANO_BANCO"]).size().rename("Notificações DS VII").reset_index() \
             .rename(columns={"AGRAVO": "Agravo", "ANO_BANCO": "Ano"})


def carregar_tabelas(pasta: Path = PASTA_SAIDA) -> dict[str, pd.DataFrame]:
    out = {}
    for nome in TABELAS:
        caminho = Path(pasta) / f"{nome}.csv"
        out[nome] = pd.read_csv(caminho) if caminho.exists() else pd.DataFrame()
    return out


def mesclar(antigas: dict[str, pd.DataFrame], novas: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Substitui, em cada tabela, os agravos e anos que vieram nos bancos novos e mantém o resto."""
    chaves = set(map(tuple, novas["casos_semana"][["AGRAVO", "ANO_BANCO"]].drop_duplicates().values))
    out = {}
    for nome in TABELAS:
        velha, nova = antigas.get(nome, pd.DataFrame()), novas[nome]
        if velha.empty:
            out[nome] = nova
            continue
        col_ano = "ANO_BANCO" if "ANO_BANCO" in nova else "ANO"
        if col_ano not in velha:  # tabela antiga, de antes desta versão
            out[nome] = nova
            continue
        fica = ~pd.Series([(a, int(y)) in chaves for a, y in zip(velha["AGRAVO"], velha[col_ano])], index=velha.index)
        out[nome] = pd.concat([velha[fica], nova], ignore_index=True)
    return out


def manter_ultimos_anos(tabelas: dict[str, pd.DataFrame], info: dict | None = None,
                        n: int = ANOS_GUARDADOS) -> tuple[dict[str, pd.DataFrame], dict | None, list[int]]:
    """Mantém só os n anos de banco mais recentes. Devolve (tabelas, info, anos removidos)."""
    sem = tabelas.get("casos_semana", pd.DataFrame())
    if sem.empty or "ANO_BANCO" not in sem:
        return tabelas, info, []
    anos = sorted(int(a) for a in sem["ANO_BANCO"].unique())
    if len(anos) <= n:
        return tabelas, info, []
    corte = max(anos) - n + 1
    removidos = [a for a in anos if a < corte]
    out = {}
    for nome, t in tabelas.items():
        col = "ANO_BANCO" if "ANO_BANCO" in t else ("ANO" if "ANO" in t else None)
        out[nome] = t[t[col] >= corte].reset_index(drop=True) if col and not t.empty else t
    if info and isinstance(info.get("bancos"), dict):
        info = dict(info, bancos={k: v for k, v in info["bancos"].items() if int(k.split()[-1]) >= corte})
    return out, info, removidos


def serie_em_zip(pasta: Path = PASTA_SAIDA) -> bytes:
    """Cópia da série (só contagens) num .zip, para guardar no computador e reenviar quando preciso."""
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for nome in TABELAS + ["atualizacao"]:
            arq = Path(pasta) / (f"{nome}.csv" if nome != "atualizacao" else "atualizacao.json")
            if arq.exists():
                z.write(arq, arq.name)
    return buf.getvalue()


def serie_de_zip(conteudo: bytes) -> tuple[dict[str, pd.DataFrame], dict]:
    """Lê a cópia da série gerada por serie_em_zip."""
    import io
    import zipfile
    with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
        nomes = set(z.namelist())
        if "casos_semana.csv" not in nomes:
            raise ValueError("Este .zip não é uma cópia da série do VigiaArbo.")
        tabelas = {n: (pd.read_csv(z.open(f"{n}.csv")) if f"{n}.csv" in nomes else pd.DataFrame()) for n in TABELAS}
        info = json.loads(z.read("atualizacao.json").decode("utf-8")) if "atualizacao.json" in nomes else {}
    return tabelas, info


def salvar_tabelas(tabelas: dict[str, pd.DataFrame], pasta: Path = PASTA_SAIDA, info: dict | None = None) -> list[Path]:
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    caminhos = []
    for nome in TABELAS:
        t = tabelas[nome]
        ordem = [c for c in ("AGRAVO", "REFERENCIA", "ANO_BANCO", "ANO", "SEMANA") if c in t]
        t.sort_values(ordem).to_csv(pasta / f"{nome}.csv", index=False)
        caminhos.append(pasta / f"{nome}.csv")
    if info is not None:
        (pasta / "atualizacao.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
        caminhos.append(pasta / "atualizacao.json")
    return caminhos


def info_atualizacao(res: pd.DataFrame, antiga: dict | None = None) -> dict:
    """Registro de quando cada banco (agravo e ano) foi atualizado."""
    from datetime import datetime
    agora = datetime.now().strftime("%d/%m/%Y %H:%M")
    bancos = dict((antiga or {}).get("bancos", {})) if isinstance((antiga or {}).get("bancos"), dict) else {}
    for _, r in res.iterrows():
        bancos[f"{r['Agravo']} {r['Ano']}"] = {"notificacoes": int(r["Notificações DS VII"]), "atualizado_em": agora}
    return {"atualizado_em": agora, "bancos": dict(sorted(bancos.items()))}


def ler_info(pasta: Path = PASTA_SAIDA) -> dict:
    caminho = Path(pasta) / "atualizacao.json"
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def processar(arquivos: list[Path], nomes: list[str] | None = None, filtro: str = "bairro"):
    """Lê, trata e agrega. Devolve (tabelas novas, resumo, mensagens). Nada de identificável sai daqui."""
    bruto, msgs = ler_arquivos(arquivos, nomes)
    df = tratar(bruto, filtro)
    del bruto
    return agregar(df), resumo(df), msgs


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pasta", type=Path, help="pasta com os bancos do SINAN")
    ap.add_argument("--refazer", action="store_true", help="apaga as contagens atuais e recria só com a pasta")
    ap.add_argument("--filtro", choices=["bairro", "unidade"], default="bairro",
                    help="território DS VII pelo bairro de residência (padrão) ou pela unidade notificadora")
    args = ap.parse_args()

    arquivos = listar_bancos(args.pasta)
    if not arquivos:
        sys.exit(f"Nenhum banco .dbf/.xls/.xlsx/.ods encontrado em {args.pasta}")
    novas, res, msgs = processar(arquivos, filtro=args.filtro)
    print("\n".join(msgs))
    tabelas = novas if args.refazer else mesclar(carregar_tabelas(), novas)
    info = info_atualizacao(res, None if args.refazer else ler_info())
    tabelas, info, removidos = manter_ultimos_anos(tabelas, info)
    salvar_tabelas(tabelas, info=info)
    if removidos:
        print(f"Anos retirados da série (mais antigos que {ANOS_GUARDADOS} anos): {removidos}")
    print("\n" + res.to_string(index=False))
    print(f"\nTabelas salvas em {PASTA_SAIDA} (sem dados de identificação).")


if __name__ == "__main__":
    main()
