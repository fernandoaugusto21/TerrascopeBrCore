[English](README.md) | Português (Brasil)

# TerrascopeBrCore

Código compartilhado e camadas brasileiras comuns para os plugins do
[Terrascope](https://github.com/fernandoaugusto21/Terrascope)
[TerrascopeBr](https://github.com/fernandoaugusto21/TerrascopeBr) (aba BRASIL) e TerrascopeRmsp (aba GRANDE SP).
Ele registra camadas e um provedor de clima, mas nenhuma aba: instale-o por meio de um desses plugins.

## O que ele oferece

| Entry point | Nome | O que é |
|---|---|---|
| `terrascope.layers` | `br_ufs`, `br_municipios` | Contornos dos estados e dos municípios do IBGE, com detalhe conforme o zoom; fora da legenda, a não ser quando um download falha |
| `terrascope.layers` | `br_inmet_alerts` | Avisos meteorológicos ativos do INMET |
| `terrascope.layers` | `br_global_rain`, `br_global_temp` | Chuva global e temperaturas das cidades recortadas no Brasil, um rótulo por município a partir do zoom 32 |
| `terrascope.weather_providers` | `br` | Clima das cidades de todos os municípios: previsão do INMET (CPTEC/INPE como reserva) e a estação do INMET mais próxima |

Para os plugins construídos sobre ele:

- `terrascope_br_core.base`: `SourceLayer`, chaves da legenda, textos curtos de erro;
- `terrascope_br_core.net`: `get()` HTTP com intervalo entre requisições e `SourceError`;
- `terrascope_br_core.store`: arquivos de cache; `Store("<folder>")` dá a um plugin a sua própria pasta de cache;
- `terrascope_br_core.geo`: anéis de contornos e o seu desenho em braille;
- `terrascope_br_core._i18n`: `translator(domain, locale_dir)` para o catálogo gettext próprio de um plugin;
- `terrascope_br_core.sources.weather_providers`: `municipality_at()`, os leitores do INMET e do CPTEC, e o
  `FederalProvider`.

## Chuva e temperatura globais

Estas duas camadas reaproveitam o código do core (`terrascope.layers.weather`): a busca e a paleta do RainViewer, e a
camada de temperatura das cidades com o seu posicionamento de rótulos. Mudanças feitas no código de clima do core
chegam a esta aba.

- **A chuva** é desenhada só dentro do contorno do Brasil, a partir do mapa de estados do IBGE que a `br_ufs` mantém no
  seu cache. A camada não baixa esse mapa por conta própria: enquanto a `br_ufs` não o buscar, a legenda diz que está
  aguardando. A camada guarda a sua própria cópia do quadro mais recente do RainViewer; então, enquanto a aba CLIMA e
  esta camada mostram chuva, os quadros mais recentes são baixados duas vezes. Compartilhar o armazenamento de quadros
  do core evitaria isso; essa é uma mudança no core e não é feita aqui.
- **As cores da chuva** são os níveis do RainViewer do core, em dBZ. Não são as cores do IAG-USP: o radar Chuva Online
  do TerrascopeRmsp tem a sua própria barra de cores em dBZ e é desenhado por cima da chuva global onde os dois cobrem a
  mesma célula.
- **A temperatura** rotula só as cidades do Brasil da lista de localidades do Natural Earth. As cores são relativas à
  cidade mais fria e à mais quente lidas até o momento, como na aba CLIMA, e não a uma escala fixa.
- Cada camada tem a sua própria chave: a tecla (J, M, V) ou a escolha `on | off` (`ligado | desligado`) na sua linha da
  legenda. A aba liga a camada inteira.
- As abas BRASIL e GRANDE SP ocultam os nomes de capitais e cidades do mapa base (`place_names: false`), porque os
  rótulos de temperatura ocupam o lugar deles, como faz a aba CLIMA.

## Avisos meteorológicos

A camada do INMET desenha a área de cada aviso ativo, preenchida com a cor do próprio aviso (`aviso_cor`), e um
marcador `!` no meio do retângulo da área. A legenda tem uma entrada por cor presente nos dados, rotulada com a sua
gravidade. Um aviso que aparece nas duas listas da API (hoje e próximos dias) é desenhado uma vez só. Avisos sem área
ficam de fora. A API informa os horários de início e fim sem fuso horário; eles são mostrados como chegam.
A partir do zoom 32, o aviso cobre os municípios da própria lista no lugar dessa área, cuja borda corta municípios: são
os contornos do IBGE dos municípios listados, unidos, sem linha entre dois deles. Um clique dentro seleciona o aviso. Os
contornos são os arquivos que a camada de municípios guarda no cache; enquanto os dos estados visíveis não foram lidos,
ou quando o aviso não tem uma lista utilizável, vale a área.

Um aviso cuja área cobre a vista inteira, como num zoom alto dentro de um aviso do estado todo, não é preenchido: a
legenda o nomeia, numa linha `vista inteira: <gravidade>, <evento>` na cor dele, e o marcador `!`, quando está na
vista, continua abrindo a caixa de informações.
A camada tem a sua própria escolha `on | off` (`ligado | desligado`) na linha do título da legenda, e a tecla `V` também
a alterna: desligada, ela não desenha nem baixa nada, e a linha do título continua na legenda.

## Clima das cidades no Brasil

Este pacote registra um provedor de clima (entry point do core `terrascope.weather_providers`), usado para todas as
cidades que o core rotula com o seu clima, em qualquer aba. O TerrascopeRmsp acrescenta o CGE para o município de São
Paulo, na frente dele:

| Onde | Condições atuais | Previsão |
|---|---|---|
| município de São Paulo, com o TerrascopeRmsp | CGE (centro de gerenciamento de emergências climáticas da prefeitura), estação da subprefeitura do lugar (a da Sé por padrão), os campos que faltam pelo Open-Meteo | previsão estendida do CGE: hoje e mais dois dias, com madrugada, manhã, tarde e noite |
| qualquer município do Brasil (São Paulo também, sem o TerrascopeRmsp) | a estação automática do INMET mais próxima, a até 50 km e com no máximo 3 h (veja abaixo); senão, Open-Meteo | INMET pelo código do IBGE (5 dias); CPTEC/INPE (7 dias) quando o INMET falha |
| fora do Brasil | Open-Meteo | Open-Meteo |

A caixa de informações mostra a FONTE (por exemplo `Open-Meteo · previsão INMET`), e o título da previsão termina com o
provedor da previsão. As previsões do INMET não têm valores por hora: a caixa de previsão mostra os períodos do dia
delas no lugar do gráfico por hora (manhã, tarde, noite, nos primeiros dias), cada um com o seu ícone. O INMET também
informa o nascer e o pôr do sol, a faixa de umidade do dia, as suas palavras para o vento (`Fracos SW-W`) e a tendência
da máxima; as linhas de chuva e vento mostram a faixa de umidade e essas palavras, já que o INMET não dá mm nem km/h. O
core mescla os provedores campo a campo (Terrascope 0.21.0), então o Open-Meteo preenche o que falta ao INMET.

O município de uma cidade é encontrado nos contornos do IBGE: o estado, no arquivo nacional de estados; depois o
município, no arquivo `minima` próprio desse estado (`mun-<state>-minima.geojson`, baixado na primeira vez e mantido
por 30 dias). O id do CPTEC de um município é buscado pelo nome uma vez e guardado em `cptec/cptec_ids.json`.

### Estações do INMET e a chave das estações (token)

As condições atuais de um município (fora da capital quando o TerrascopeRmsp está instalado) vêm da estação automática
do INMET mais próxima: a sua temperatura, o vento, a rajada, a umidade, a pressão, a sensação térmica, a chuva da hora e
o horário da leitura (de hora em hora, em UTC no INMET, mostrado no horário de São Paulo). As estações não leem o céu, então as palavras das condições vêm do período em curso da previsão
de hoje do INMET. A caixa de informações dá o nome da estação, por exemplo `INMET A701 · previsão INMET`.

- **Sem chave** (o padrão), a leitura vem do serviço de previsão do INMET, que responde com a estação mais próxima de um
  município do IBGE e a sua leitura mais recente (`apiprevmet3.inmet.gov.br/estacao/proxima/<code>`).
- **Com chave**, ela vem da API de estações do INMET (`apitempo.inmet.gov.br/token/estacao/...`), da estação
  automática mais próxima do próprio local (lista de estações do INMET, mantida por um dia).
- Uma estação a mais de 50 km ou uma leitura com mais de 3 h não é usada: o próximo provedor do core (Open-Meteo)
  responde pelas condições atuais, sem erro na tela.
- Uma chave que o INMET recusa (HTTP 401 ou 403, ou o texto `CHAVE INVÁLIDA!`, que o INMET envia com HTTP 200) não é
  enviada de novo naquela execução (depois de um HTTP 401 ou 403, que um firewall também pode enviar, ela é tentada de
  novo após 30 minutos); a resposta sem chave entra no lugar. A resposta sem chave também entra no lugar quando a com
  chave falha ou não tem uma leitura recente próxima o bastante. Uma cidade atualiza o seu clima a cada 15 minutos:
  sem chave, isso é uma requisição por município; com chave, as cidades que compartilham uma estação compartilham a
  resposta dela por 10 minutos.
- O horário mostrado é o do próprio local (por estado: Acre, Amazonas, Rondônia, Roraima, Mato Grosso e Mato Grosso do
  Sul estão atrás de São Paulo), e as palavras das condições vêm do período da previsão de hoje em curso lá; o INMET
  não tem período de madrugada, então da meia-noite às 6 h valem as palavras da manhã de hoje.

Como obter uma chave. O INMET não publica uma página de cadastro; o endereço do manual da API
(`portal.inmet.gov.br/manual/manual-de-uso-da-api-estações`) respondeu HTTP 404 em 21/11/2026. O canal usado por
outros projetos é um e-mail para o setor de cadastro do INMET:

1. Escreva para `cadastro.act@inmet.gov.br` (o endereço vem de projetos de terceiros, não de uma página do INMET; peça
   ao INMET que confirme o canal na resposta). Diga quem você é (nome e, se houver, instituição), que quer uma chave
   (token) para a API de dados das estações `apitempo.inmet.gov.br`, para quê (por exemplo: um app de terminal
   gratuito e não comercial que mostra a leitura mais recente da estação automática mais próxima) e com que
   frequência ele consulta (uma requisição por estação a cada 10 minutos, mais ou menos). Outros projetos recomendam
   usar um endereço institucional.
2. Aguarde a resposta. O INMET não publica prazo nem limite de requisições; terceiros relatam que uma requisição pode
   cobrir no máximo 6 meses de dados.
3. Coloque a chave em um destes lugares (a variável de ambiente tem prioridade):
   - PowerShell, para a janela atual: `$env:TERRASCOPE_BR_INMET_TOKEN = "your key"`; para todas as janelas novas:
     `[Environment]::SetEnvironmentVariable("TERRASCOPE_BR_INMET_TOKEN", "your key", "User")`;
   - ou o arquivo `br\inmet_token.txt` na pasta de configuração do Terrascope (`terrascope --show-paths` mostra a
     pasta): a primeira linha que não estiver em branco nem for um comentário `#` é a chave.
4. Confira: `python -m terrascope_br_core inmet-token` diz de onde vem a chave e se o INMET a aceita.

### Um rótulo por município

Abaixo do zoom 32, a camada de temperatura rotula as cidades do Natural Earth, como faz o core (5 delas na região
metropolitana de São Paulo). A partir do zoom 32 (onde os contornos passam a ser um arquivo por estado), ela rotula os
municípios dos estados visíveis: um ponto dentro do contorno de cada município, do mesmo arquivo `minima` que os
provedores leem, de modo que um clique consulta os provedores sobre exatamente aquele município. A cidade de São Paulo
é rotulada na Sé (`municipalities.LABEL_POINTS`): o centro do contorno, muito comprido, fica 9 km ao sul do centro da
cidade. Os nomes vêm da lista de localidades do IBGE.

Onde os rótulos se sobreporiam, a regra do core mantém o primeiro: os municípios com uma cidade do Natural Earth vêm
primeiro, pela população dessa cidade, e depois os outros, pela área. Só os municípios rotulados (no máximo o
`layers.weather.cities.max_labels` do core) são buscados, no máximo `max_concurrent_requests` por vez, e cada host de
origem é consultado no máximo uma vez por segundo. Os arquivos dos estados são lidos na thread de atualização da
camada; até ficarem prontos, as cidades do Natural Earth permanecem.

## Contornos do IBGE por zoom

Os contornos do IBGE acompanham o zoom para que o detalhe corresponda aos pontos braille, até 256, e ficam no arquivo
mais fino além disso:

| Zoom | Contornos de estados e municípios | 1 ponto (108 x 58 células) |
|---|---|---|
| até 32 | arquivos nacionais, qualidade `minima` (municípios a partir do zoom 8) | 2,1 km ou mais |
| de 32 a 128 | um arquivo por estado visível, `intermediaria` (um vértice a cada 1,2 km na Grande São Paulo) | de 2,1 km a 530 m |
| 128 ou mais perto | um arquivo por estado visível, `maxima` (um vértice a cada 250 m, o arquivo mais fino do IBGE) | 530 m ou menos |

Uma vista aproximada nunca pede um arquivo nacional: a malha nacional de municípios (3,6 MB) é baixada e desenhada só
nas vistas amplas. Os arquivos por estado são baixados na primeira vez em que uma vista mostra aquele estado naquele
nível (São Paulo: 1,0 MB `intermediaria`, 4,9 MB `maxima`; Minas Gerais `maxima`: 8,8 MB), lidos em segundo plano e
mantidos por 30 dias. Enquanto um nível novo carrega, os contornos anteriores continuam na tela. Os retângulos dos
estados vêm do arquivo nacional de estados (cerca de 100 kB), que a aba lê na sua vista inicial; uma vista sobre o
mar ou sobre um país vizinho não desenha nenhum contorno do IBGE. Offline, os arquivos em cache de um nível novo são
lidos de uma vez, o que pode travar a tela por até um segundo nos estados maiores.

A partir do zoom 16, o core desenha a costa a partir do Natural Earth 1:10m (`map.zoom.detail_min`), de modo que ela
coincide com os contornos do IBGE no litoral.

## Instalação

Ele precisa do Terrascope 1.1 ou mais novo, o primeiro core com a API de plugins (`terrascope.api`), que está na
branch `main` do fork do Terrascope, não na versão do Terrascope publicada no PyPI. Instale esse core antes:

```sh
pip install "terrascope @ git+https://github.com/fernandoaugusto21/Terrascope@main"
pip install "terrascope-br-core @ git+https://github.com/fernandoaugusto21/TerrascopeBrCore@main"
python -m terrascope_br_core   # checks the core's plugin API and that the layers and the provider are registered
```

## Desenvolvimento

```sh
pip install -e ".[dev]"
python -m pytest -q
```

As traduções estão em `src/terrascope_br_core/locale` (domínio `terrascope_br_core`). As fontes de dados e os seus
termos estão em `docs/data-terms.md`.

## Licença

MIT. Os dados vêm das suas fontes, sob os termos delas (veja `docs/data-terms.md`).
