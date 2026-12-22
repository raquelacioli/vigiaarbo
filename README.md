# 🦟 VigiaArbo

**Boletim Epidemiológico de Arboviroses do Distrito Sanitário VII (Recife)**, em Python e Streamlit.

O VigiaArbo é um **projeto separado**, sem nenhuma ligação com o monitora-arbo. Não lê os arquivos dele e não guarda
nomes, endereços ou qualquer dado de paciente. Roda **só no seu computador**: nada é publicado e nenhum dado sai da sua
máquina.

O boletim tem:
- capa, destaques e textos automáticos;
- cenário geral;
- uma seção por agravo (dengue, chikungunya e zika), com diagrama de controle, comparação com os anos anteriores,
  mapa de calor por semana, série histórica, pirâmide etária, classificação final, **notificações encerradas e sem encerramento**, **mapa de calor dos 13 bairros
  do DS VII** e tabela de bairros;
- notas técnicas.

## Arquivos

```
vigiaarbo/
├── app.py                 o boletim (com a área 📥 Atualizar dados)
├── agregar.py             lê os bancos do SINAN e gera as contagens
├── requirements.txt       bibliotecas
├── assets/
│   ├── ds7.geojson        contorno dos 13 bairros do DS VII (também funciona na raiz, ao lado do app.py)
│   └── poligonos_ds7_numerados.png
└── dados/                 criada sozinha: as contagens (sem dados pessoais)
```

---

## Passo a passo

### 1. Colocar o VigiaArbo numa pasta própria (uma vez só)

1. Descompacte o `vigiaarbo.zip` numa pasta **fora** do monitora-arbo, por exemplo `Documentos\vigiaarbo`
   (Windows) ou `~/Documentos/vigiaarbo` (Mac).
2. Não coloque essa pasta dentro do monitora-arbo, nem o monitora-arbo dentro dela. Assim os dois nunca se misturam.

### 2. Preparar o Python (uma vez só)

1. Instale o **Python 3.11** (python.org). No Windows, marque "Add Python to PATH" na instalação.
2. Abra o terminal **dentro da pasta vigiaarbo**:
   - Windows: abra a pasta no Explorador, clique na barra de endereço, digite `cmd` e tecle Enter.
   - Mac: abra o Terminal, digite `cd ` (com espaço), arraste a pasta para a janela e tecle Enter.
3. Crie e ative um ambiente virtual só do VigiaArbo:
   ```
   python -m venv .venv
   .venv\Scripts\activate          (Windows)
   source .venv/bin/activate       (Mac)
   ```
4. Instale as bibliotecas:
   ```
   pip install -r requirements.txt
   ```

### 3. Abrir o boletim

Sempre que for usar: abra o terminal na pasta vigiaarbo, ative o ambiente (passo 2.3) e rode:

```
streamlit run app.py
```

O boletim abre no navegador em http://localhost:8501. Esse endereço só funciona no seu computador.

### 4. Colocar e atualizar os dados (pelo próprio boletim)

1. Exporte do SINAN Online o banco de cada agravo e ano. No formato DBF, use o arquivo **.dbf**
   (o `.dbt` que vem junto só tem o texto das observações e não é necessário). Também servem .xls, .xlsx e .ods.
2. No boletim, abra **📥 Atualizar dados** na barra lateral, clique em *Upload*, escolha os bancos e clique em
   **Processar e atualizar o boletim**.
3. **Primeira vez:** envie os bancos dos 5 anos anteriores e do ano atual (dengue, chikungunya e, quando tiver, zika).
   Pode mandar todos de uma vez.
4. **Depois:** envie só o banco do ano mais recente. Cada banco substitui apenas o seu agravo e ano
   (pelo `NU_ANO`). Os anos anteriores ficam guardados na pasta `dados/`.
5. Confira a tabela que aparece com quantas notificações do DS VII entraram por agravo e ano.

O banco enviado é lido numa pasta temporária e apagado logo depois. Só as contagens ficam salvas.
Guarde os bancos originais onde você já guarda hoje, fora da pasta vigiaarbo.

### 5. Configurar e apresentar

Na barra lateral você escolhe:
- os agravos;
- o ano e a semana epidemiológica de fechamento;
- a data de referência (início dos sintomas ou notificação);
- os anos do diagrama de controle (padrão: os 5 anteriores; desmarque anos epidêmicos se for o caso);
- o início da série (padrão: 5 anos antes);
- o número da edição.

Para **apresentar**, feche a barra lateral e use tela cheia (F11 no Windows, Ctrl+Cmd+F no Mac).
Para gerar **PDF**, use Ctrl+P (Cmd+P no Mac) ▸ "Salvar como PDF", com "Gráficos de plano de fundo" marcado.
A barra lateral não sai na impressão.

### 6. Usar no Streamlit Community Cloud

Se o VigiaArbo estiver publicado no Streamlit Cloud:

1. **Defina uma senha para a atualização.** No painel do app em share.streamlit.io, abra *Settings ▸ Secrets* e
   coloque:
   ```
   SENHA_BOLETIM = "uma-senha-forte"
   ```
   Com isso, a área **📥 Atualizar dados** só aceita envio de quem souber a senha. Sem ela, qualquer pessoa com o link
   poderia enviar bancos e trocar os números do boletim.
2. **As contagens não ficam guardadas para sempre.** A pasta `dados/` do Streamlit Cloud é apagada quando o app
   reinicia (por inatividade ou quando você muda o código). Depois de um reinício, envie de novo os bancos dos
   5 anos anteriores e do ano atual.
3. Ao fazer upload no app publicado, o banco é processado nos servidores do Streamlit (e apagado em seguida).
   Para que o banco nunca saia do seu computador, use o VigiaArbo localmente (passo 3).

### 7. Guardar o código no GitHub (opcional)

Se quiser versionar o VigiaArbo, crie um repositório **privado** novo chamado `vigiaarbo`, separado do monitora-arbo.
O `.gitignore` já impede que bancos (`.dbf`, `.dbt`, `.xls`, `.xlsx`, `.ods`), arquivos `.csv` e a pasta `dados/`
subam. Antes de cada commit, rode `git status` e confira que só aparecem arquivos de código.

---

## Bairros do mapa

O `ds7.geojson` não traz os nomes dos bairros. A correspondência entre polígono e bairro está em `BAIRROS_POLIGONOS`,
no início de `app.py` (veja `assets/poligonos_ds7_numerados.png`). **Bola na Rede** não tem contorno próprio: seus
casos aparecem na tabela de bairros, mas não no mapa.

## Regras usadas nos cálculos

- **Território:** residentes de Recife (`ID_MN_RESI` = 261160) nos bairros do DS VII (`BAIRROS_DSVII` em `agregar.py`,
  com Pau-Ferro).
- **Duplicidades:** removidas pela chave `NU_NOTIFIC` + `ID_MUNICIP` + `ID_AGRAVO`.
- **Semana epidemiológica:** `SEM_PRI` (sintomas) ou `SEM_NOT` (notificação). Se vier vazia, é calculada pela data,
  no calendário do Ministério da Saúde.
- **Classificação (`CLASSI_FIN`):**
  - 10, 11, 12 e 13 são Confirmado; 5 é Descartado; 8 é Inconclusivo; vazio é Em investigação.
  - Para zika, 1 é Confirmado e 2 é Descartado (confira com o seu banco).
  - **Caso provável** é todo caso, exceto os descartados.
- **Dengue grave:** `CLASSI_FIN` 11 (com sinais de alarme) e 12 (grave).
- **Óbitos:** `EVOLUCAO` 2 (pelo agravo) e 4 (em investigação). Hospitalização: `HOSPITALIZ` = 1.
- **Encerramento:** notificação *encerrada* tem `DT_ENCERRA` preenchida; *sem encerramento*, vazia. *Encerramento
  oportuno*: encerrada em até 60 dias após `DT_NOTIFIC` (`PRAZO_ENCERRAMENTO_DIAS` em `agregar.py`). Contado pela
  semana de notificação, com todas as notificações (inclusive descartadas). Para ver o encerramento de um ano, o banco
  daquele ano precisa ter sido enviado com esta versão.
- **Tabelas anuais** (bairros, mapa, perfil, hospitalizações e óbitos): pelo ano da notificação (ano do banco).
- **Diagrama de controle:** mediana e quartis dos casos prováveis por semana nos anos de referência. O 3º quartil é
  o limite superior.
- **Privacidade:**
  - nenhuma coluna de identificação sai de `agregar.py`;
  - bairros com 1 ou 2 casos no ano aparecem como "< 3";
  - óbitos e hospitalizações aparecem só por ano, sem semana nem bairro.

## Personalizar

No início de `app.py` ficam:
- o título, a instituição e as cores (`TITULO`, `INSTITUICAO`, `COR_PRIMARIA`, `COR_AGRAVO`);
- `ANOS_SERIE`, o tamanho padrão da série.

A lista de bairros fica em `BAIRROS_DSVII`, no início de `agregar.py`.
