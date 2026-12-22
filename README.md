# 🦟 VigiaArbo

**Boletim Epidemiológico de Arboviroses do Distrito Sanitário VII (Recife)**, em Python e Streamlit.

O VigiaArbo é um **projeto separado**, sem nenhuma ligação com o monitora-arbo. Não lê os arquivos dele e não guarda
nomes, endereços ou qualquer dado de paciente. Roda **só no seu computador**: nada é publicado e nenhum dado sai da sua
máquina.

O boletim tem:
- capa, destaques e textos automáticos;
- cenário geral;
- uma seção por agravo (dengue, chikungunya e zika), com diagrama de controle, comparação com os anos anteriores,
  intensidade por semana e ano, série histórica, pirâmide etária, classificação final, **notificações encerradas e sem encerramento**, **mapa coroplético (distribuição espacial dos casos por bairro) dos 13 bairros
  do DS VII** e tabela de bairros;
- notas técnicas.

## Arquivos

```
vigiaarbo/
├── app.py                 o boletim (com a área 📥 Atualizar dados)
├── agregar.py             lê os bancos do SINAN e gera as contagens
├── pdf_boletim.py         gera o boletim em PDF (botão "Gerar PDF do boletim")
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
3. **Primeira vez:** envie os bancos dos últimos 5 anos, contando o ano atual (por exemplo, 2022 a 2026), de dengue,
   chikungunya e, quando tiver, zika. Pode mandar todos de uma vez.
4. **Depois:** envie só o banco do ano mais recente. Cada banco substitui apenas o seu agravo e ano
   (pelo `NU_ANO`). Os anos anteriores ficam guardados.
5. **A série fica sempre com 5 anos.** Quando chegar o primeiro banco de 2027, o boletim apaga 2022 sozinho e passa a
   mostrar 2023 a 2027. Em 2028, apaga 2023, e assim por diante. Você nunca precisa reenviar os anos antigos.
   (Para mudar a quantidade de anos, altere `ANOS_GUARDADOS = 5` no `agregar.py`.)
6. Confira a tabela que aparece com quantas notificações do DS VII entraram por agravo e ano, e quais anos saíram.
7. **Depois de cada atualização, clique em 💾 Baixar cópia da série (.zip)** e guarde o arquivo no seu computador
   (por exemplo, na pasta da vigilância, junto com os bancos). Ele tem só as contagens (números por semana, bairro,
   faixa etária etc.), sem nome, endereço ou número de notificação. É ele que traz a série de volta se o app reiniciar.

**Rotina de cada semana:** abrir *📥 Atualizar dados* ▸ enviar a **cópia da série (.zip)** mais recente **+** o banco do
ano atual ▸ *Processar* ▸ baixar a nova cópia (.zip) ▸ *Gerar PDF do boletim*. Mandar o .zip junto não atrapalha quando
os dados ainda estão no app, e garante que nada se perca se ele tiver reiniciado.

O banco enviado é lido numa pasta temporária e apagado logo depois. Só as contagens ficam salvas.
Guarde os bancos originais onde você já guarda hoje, fora da pasta vigiaarbo.

### 5. Configurar e apresentar

Na barra lateral você escolhe:
- os agravos;
- o ano e a semana epidemiológica de fechamento;
- a data de referência (início dos sintomas ou notificação);
- os anos do diagrama de controle (padrão: os 5 anteriores; desmarque anos epidêmicos se for o caso);
- o início da série (padrão: os 5 anos guardados);
- o número da edição.

Para **apresentar**, feche a barra lateral e use tela cheia (F11 no Windows, Ctrl+Cmd+F no Mac).
Para gerar o **PDF**, vá ao fim da barra lateral e clique em **📄 Gerar PDF do boletim** e depois em
**⬇️ Baixar PDF**. O PDF sai em A4 com o mesmo conteúdo do boletim (destaques, tabelas, gráficos, mapas e notas
técnicas), no ano, semana e agravos escolhidos na barra lateral. O nome do arquivo já vem com o ano e a semana,
por exemplo `VigiaArbo_boletim_2026_SE36.pdf`.

### 5.1 Publicar o PDF no site (Google Sites)

O PDF tem só contagens, sem nomes, endereços ou números de notificação. Pode ser aberto a todos.

1. **Uma vez só:** no Google Drive, crie uma pasta, por exemplo *Boletins VigiaArbo*. Clique com o botão direito ▸
   *Compartilhar* ▸ em *Acesso geral* escolha **Qualquer pessoa com o link** como **Leitor**.
2. **Uma vez só:** no Google Sites, abra a página do boletim ▸ painel da direita *Inserir* ▸ **Drive** ▸ escolha a
   **pasta** *Boletins VigiaArbo*. Assim o site mostra a lista de boletins da pasta, e cada novo PDF aparece sozinho.
   Se preferir mostrar só o boletim da semana em destaque, insira o próprio arquivo PDF em vez da pasta.
3. **A cada boletim:** arraste o PDF baixado para a pasta do Drive.
4. No Google Sites, clique em **Publicar** (canto superior direito) quando mudar algo na página.
   Com a pasta inserida, colocar um PDF novo na pasta já basta: o site mostra o arquivo novo sem publicar de novo.

Publique só o PDF. O link do app (com a área de atualização) não precisa ir para o site.

### 6. Usar no Streamlit Community Cloud

Se o VigiaArbo estiver publicado no Streamlit Cloud:

1. **Coloque o login (e-mail e senha) nos Secrets, nunca no código.** O repositório é público: tudo o que estiver
   nos arquivos do GitHub qualquer pessoa pode ler. No painel do app em share.streamlit.io, clique nos três pontinhos
   do app ▸ *Settings* ▸ *Secrets*, cole as duas linhas abaixo trocando pelo e-mail e pela senha de vocês, e salve:
   ```
   LOGIN_EMAIL = "email-da-vigilancia@exemplo.com"
   LOGIN_SENHA = "a-senha-escolhida"
   ```
   Com isso, o app abre numa tela de entrada e só mostra o boletim e a área **📥 Atualizar dados** para quem
   digitar o e-mail e a senha certos. Quem entrou já pode atualizar, sem segunda senha. Para trocar a senha,
   é só editar os Secrets. Sem esses Secrets (por exemplo, rodando no seu computador), o app abre direto.
   O público vê o boletim pelo PDF no Google Sites, não pelo app.
2. **O app esquece os dados quando reinicia, a não ser que a série fique salva no GitHub.** O Streamlit Cloud
   apaga a pasta `dados/` quando o app reinicia. Para o boletim abrir sempre com os dados, configure uma vez o
   salvamento automático num repositório **privado** (passo 6.1). Sem ele, depois de um reinício envie o .zip mais
   recente junto com o banco do ano atual.
3. Ao fazer upload no app publicado, o banco é processado nos servidores do Streamlit (e apagado em seguida).
   Para que o banco nunca saia do seu computador, use o VigiaArbo localmente (passo 3).

### 6.1 Salvar a série sozinha num repositório privado (uma vez só)

Depois de configurado, cada atualização grava a série (só as contagens, o mesmo conteúdo da cópia .zip, nunca os
bancos do SINAN) num repositório **privado** do GitHub. Quando o app reinicia, ele busca a série de lá e já abre com
os dados. O GitHub guarda cada versão, então dá para voltar a uma atualização antiga.

1. **Crie o repositório:** em github.com, clique em **+ ▸ New repository**. Nome: `vigiaarbo-dados`. Marque
   **Private**. Clique em **Create repository**. (Não coloque nada nele: o app faz isso.)
2. **Crie a chave de acesso (token):** clique na sua foto ▸ **Settings** ▸ no fim do menu da esquerda,
   **Developer settings** ▸ **Personal access tokens** ▸ **Fine-grained tokens** ▸ **Generate new token**.
   - *Token name:* `vigiaarbo-dados`
   - *Expiration:* escolha **Custom** e uma data perto de 1 ano à frente. Anote a data na agenda: quando vencer,
     o app avisa e você gera outro igual.
   - *Repository access:* **Only select repositories** ▸ escolha só o `vigiaarbo-dados`.
   - *Permissions:* em **Repository permissions**, procure **Contents** e escolha **Read and write**.
     Não precisa mexer em mais nada.
   - Clique em **Generate token** e copie o código que começa com `github_pat_`. Ele só aparece uma vez.
   O token é uma senha: não mande por e-mail, chat ou WhatsApp, e não coloque em nenhum arquivo do GitHub.
3. **Cole nos Secrets do Streamlit** (o mesmo lugar do login: três pontinhos do app ▸ *Settings* ▸ *Secrets*),
   embaixo das linhas que já estão lá, e clique em **Save**:
   ```
   GITHUB_TOKEN = "cole-aqui-o-codigo-github_pat"
   GITHUB_REPO_SERIE = "seu-usuario/vigiaarbo-dados"
   ```
4. **Primeira gravação:** abra o app, vá em **📥 Atualizar dados**, envie a cópia da série (.zip) mais recente (ou
   os bancos dos 5 anos) e clique em **Processar**. Deve aparecer "☁️ Série salva no GitHub". A partir daí, é só
   enviar o banco do ano atual.

Se aparecer **"A série NÃO foi salva no GitHub"**, o boletim foi atualizado mas não ficou guardado: baixe a cópia
(.zip) na hora e veja o motivo na mensagem (token vencido, repositório público ou sem permissão). Por segurança o app
nunca grava num repositório público e nunca troca a série salva por uma vazia. Continue guardando a cópia .zip de vez
em quando, como reserva.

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
  - por bairro aparece só o número exato de casos (sem nome, endereço ou data de cada caso);
  - óbitos e hospitalizações aparecem só por ano, sem semana nem bairro.

## Personalizar

No início de `app.py` ficam:
- o título, a instituição e as cores (`TITULO`, `INSTITUICAO`, `COR_PRIMARIA`, `COR_AGRAVO`);
- `ANOS_SERIE`, o tamanho padrão da série.

A lista de bairros fica em `BAIRROS_DSVII`, no início de `agregar.py`.
