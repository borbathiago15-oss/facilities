# Trino Facilities

Sistema de facilities do Grupo Trino: **passagem de turno** e **chamados /
ordens de serviço** para os contratos de limpeza e conservação, portaria e
segurança e manutenção predial. Login próprio, funciona no celular (app
instalável, com fila para quando não há sinal).

A Passagem de Turno veio do Trino Intelligence, com os mesmos nomes internos
(tabelas `diario_operacional_*`, `client_id`, perfis `master`/`pleno`) — o que
permite trazer correções de lá para cá sem tradução. O Trino Intelligence
continua com a sua própria Passagem; os dois sistemas são independentes.

## As palavras da tela (uma língua só)

A hierarquia do cadastro é **Cliente › Contrato › Operação** (definição do
dono do produto, 27/12/2026):

| Na tela | O que é | Onde mora |
|---|---|---|
| **Cliente** | quem contrata (ex.: Grupo GL) | tabela `contratantes` |
| **Contrato** | agrupa as operações do cliente; todo cliente nasce com um contrato de mesmo nome e pode ter outros | tabela `contratos` |
| **Operação** | a frente de serviço dentro do contrato (ex.: Armazém 1, Swap) — o que a tela já chamou de "local" | tabela `clients` (`contrato_id`) |

"Local" fica só para o lugar físico ("Leia o QR do local"). Os nomes internos
herdados (`client_id`, `clients`, `diario_operacional_*`) não mudam.

Regras que valem para todas as telas, cada uma com uma fonte só:

* **Nomes** de setor, ambiente, área e operação saem de `facilities/nomes.py`
  (no React, `frontend/src/nomes.ts`): nada de nome repetido ou colado.
* **Contagem, plural e "Sem dados"** saem de `facilities/textos.py` /
  `frontend/src/textos.ts`: ausência de dado não é zero.
* **"Hoje", "ontem", "amanhã"** saem de `tempo.dia_relativo` /
  `frontend/src/datas.ts`; **data inválida** é recusada com o motivo
  (`tempo.ler_dia`), nunca trocada por hoje.
* **Quem resolve para o cliente** (o responsável de atraso, cobrança e
  chamado) é quem está na rota da operação no dia ou, sem ele, o encarregado
  — `facilities/responsavel.py`. Sem nenhum dos dois, a tela mostra "Não
  atribuído" com o motivo e o que fazer.
* **Cliente e operação de teste** (marcados no cadastro, ou com nome
  começando por `[ESTRESSE` / `[TESTE`) ficam fora de todo indicador —
  `facilities/de_teste.py`.
* **Listas longas** têm busca (`frontend/src/Busca.tsx`).

## O que tem

| Módulo | O que faz |
|---|---|
| Passagem de Turno | checklist da rotina, pendências que atravessam turnos (contadas por área), ocorrências, tarefas da gestão para o turno, correção de passagem, painel, relatório mensal em PDF, modelos prontos por serviço |
| Chamados | abrir (com fotos), atribuir a um técnico, prazo pela prioridade (régua própria por cliente, se ele tiver), em espera com o prazo parado, resolver (foto do serviço), confirmar ou reabrir, trilha completa, números de prazo, aviso no sino e no celular antes e no vencimento |
| Preventiva | plano por ponto/equipamento (checklist, a cada N dias, quantos dias antes abrir, responsável); o agendador abre a ordem de serviço sozinho, sem duplicar; o técnico faz o checklist no aplicativo pelo QR e a ordem fica resolvida |
| Demandas | painel único do que espera alguém — chamados, preventivas, visitas de supervisão, pedidos de insumo, avisos do público e cobranças do cliente —, pela carteira, com o atrasado primeiro |
| Portal do cliente (`/cliente`) | o cliente vê os locais dele: nota e indicadores, chamados (situação, prazo, solução e fotos), as fotos dos checklists e as visitas de supervisão — sem custo nem comentário interno; abre cobrança com a data que escolhe (mínimo 24 h), a coordenação responde e só o cliente encerra ou reabre. Desligado por padrão (`CLIENTE_EXTERNO_LIBERADO`); segunda etapa obrigatória |
| Equipe do posto | funcionários do local (com ou sem login), postos com horário e rota, escala sem sobreposição; no aplicativo, o supervisor lança quem veio, faltou ou atrasou e quem cobriu a falta (com motivo) — as tarefas da rota passam para quem cobriu; conferência do mês no site |
| Materiais | catálogo do grupo (preço opcional), estoque por local (entrada, saída, ajuste pela gestão), consumo no aplicativo e na OS, saldo negativo só com o gestor do contrato, pedido de insumo do posto ao gestor (a compra é em outro sistema), custo operacional por local, cliente e estado — nunca alimenta o DRE |
| Painel | nota por local (média com pesos iguais de aderência à rota, ocorrências no prazo, visitas conformes e chamados no prazo; faixas crítica, atenção e boa) e o que está atrasado; o supervisor vê os locais dele, a gestão e a diretoria por cliente |
| Relatórios | relatório mensal do cliente por local (nota, rotinas por ambiente, chamados, correções, avisos, visitas, cobranças e fotos), em tela, PDF e Excel; a gestão escolhe as fotos e libera, o cliente vê no portal |
| Integração | API só de leitura `/api/integracao/v1` para o Trino Intelligence, com chave de servidor por local e registro de cada acesso (ver `docs/INTEGRACAO.md`) |
| Visitas de supervisão | programadas por local, com checklist; abrem sozinhas na data e avisam o supervisor; feitas no aplicativo com as fotos que o checklist pede (antes, depois, por item) e até 5 livres; o não conforme abre um chamado para a gestão, com as fotos |
| Cadastros | empresas do grupo, clientes (gerente e centro de custo), estados, locais (subcentro), e em cada local setores, ambientes, equipamentos e pontos com QR; etiquetas em PDF; histórico de alterações |
| Rotas e checklists | checklists com versão (biblioteca da Trino copiada por local, com modelos prontos de limpeza), cada pergunta com "como fazer" e foto de referência, POP/FIT anexado com resumo, rotas do local e turno com horários e/ou frequência (vários pontos de uma vez), escala, agendador das tarefas do dia, roteiro numerado no celular, execução pelo QR com fotos, não conformidades que viram chamado, acompanhamento com aderência à rota |
| Aplicativo de campo (`/app/`) | instalável no celular; meu turno, leitor de QR, execução também sem internet, avisos no celular, confirmação de presença, avisos do público |
| QR público | qualquer pessoa no local abre uma ocorrência pelo QR, sem login, e acompanha até resolver |
| Núcleo | pessoas, perfis e cadeia (superior direto), carteira que sobe pela cadeia, segunda etapa do login, avisos, troca obrigatória de senha, bloqueio por tentativas |

Perfis (a cadeia, de cima para baixo): **Gerente** (os clientes dele) ›
**Coordenador** (age como gestor nos seus locais; monta locais só nos
clientes da carteira dele) › **Supervisor** (acompanha, faz checklist,
distribui chamados — atribui, muda a prioridade, cancela, pode ser o
responsável — e responde cobrança do cliente) › **Encarregado** e
**Técnico de manutenção** › **ASG** (o mesmo acesso do encarregado; perfil
separado desde 27/12/2026 — pode responder a um encarregado). Fora da cadeia: **Administrador** (tudo) e
**Diretoria** (lê tudo, sempre todos os locais). **Cliente**: criado, mas
sem login até a liberação do cliente externo. Quem está acima vê tudo o que
os de baixo veem.

Regras de permissão do dono (05/11/2026, leva L3):

* "Acesso a todos os locais" abre o grupo inteiro só para gerente e
  coordenador. No supervisor, encarregado e técnico vale os locais da gestão
  logo acima na cadeia (sem gestão acima, nada a mais).
* Segunda etapa do login obrigatória: administrador, gerente, coordenador,
  diretoria, supervisor e cliente (`docs/SEGURANCA_DADOS.md`).
* Quem cuida do local — o gerente pelo cliente, o coordenador e o supervisor
  pela cadeia — recebe os avisos dele (chamado novo, insumo, cobrança,
  visita, prazo) e aparece para receber chamado; o supervisor também recebe
  "Novo chamado". Sem ninguém para avisar, a tela diz isso.
* "Configurar a passagem" é da gestão; o encarregado só configura se o
  gerente ou o coordenador dele autorizar, pessoa a pessoa, em Convites ›
  "Quem pode configurar a passagem de turno" (o administrador também, em
  Pessoas e acessos).
* Desativar quem é responsável não transfere nada sozinho: a ordem
  preventiva nasce sem responsável e os avisos de prazo e de reabertura vão
  à gestão do local até ela escolher outra pessoa.

Do teste 360 de 26/12/2026:

* **Etiqueta do QR**: o endereço é um só, `/cadastros/locais/<local>/etiquetas.pdf`
  (`?ponto=<id>` para uma etiqueta); `/cadastros/qr/ponto/<id>/etiqueta.pdf`
  leva a ele. Em Estrutura e QR, cada ponto mostra o código da etiqueta e o
  botão "Copiar link" (o link público do QR).
* **Pessoa em vários locais**: o administrador marca os locais ao cadastrar e
  ao editar; a gestão, em "Novo contrato" › equipe, muda os locais de quem já
  trabalha no local e inclui quem já tem acesso.
* **Quem será avisado**: ao abrir um chamado, a tela mostra antes de salvar
  quem recebe o aviso. Chamado (ou ordem preventiva) que nasce sem ninguém
  para avisar gera um aviso ao administrador.
* **Quando abre**: Preventivas e Visitas mostram o dia em que a ordem e a
  visita abrem (a partir da 0h, na passada da rotina, a cada 5 minutos) e se
  a rotina parou. "Abrir agora" (gestão e supervisor) abre na hora, sem mudar
  a data do plano; na data, a rotina encontra o que já está aberto e não
  duplica.
* **Prévia do relatório**: "Ver como o cliente vê" mostra o relatório como o
  portal entrega, sem liberar nada — vale também para o mês em andamento. A
  liberação real tem bloco próprio e pede confirmação.
* **Ver como** (`core/ver_como.py`): em Pessoas e acessos, o administrador vê
  o sistema como alguém da equipe, sem senha temporária — "só ver" (os envios
  ficam bloqueados) ou "ver e testar envios" (o envio fica em nome da pessoa).
  Uma faixa em toda tela mostra o modo e o "Voltar ao Administrador"; cada
  entrada fica em `ver_como_registros` e aparece no fim da tela de Pessoas. A
  senha, a segunda etapa e as sessões da pessoa não mudam. Fora: outro
  administrador e o cliente (para o cliente, a prévia do relatório).
* **Nova demanda**: em Demandas, o botão abre um chamado (a demanda que se
  cria à mão) e a tela explica de onde nascem as outras.

Do teste de estresse de 27/12/2026:

* **Equipe de hoje**: a escala do dia sai das rotas — quem está escalado numa
  rota do local aparece na equipe de hoje mesmo sem posto cadastrado. O
  supervisor tem uma tela só por cliente, com todos os locais dele.
* **Relatório mensal**: a nota do mês em andamento conta só o que já venceu;
  o que ainda vai vencer aparece à parte, com a projeção do mês. Cliente com
  tarefa programada aparece como "em andamento", não "sem movimento".
* **SLA do aviso do QR** (`rotas/sla.py`): prazo por cliente e categoria
  (Cadastros › Clientes; 0 = sem prazo; sem definição vale o padrão do
  sistema — 30 min para limpeza e reposição, 1 h para vazamento, 4 h para
  algo quebrado, 2 h para "outro"). Todo aviso nasce com responsável: o
  escalado no ponto ou, sem ele, a supervisão do local (depois coordenador e
  gerente). Prazo estourado gera um aviso, uma vez, a quem responde e a quem
  acompanha. Relatórios › "Cumprimento do SLA" mostra por cliente e
  categoria, com Excel.
* **Passagem no local novo**: o local já nasce com o modelo padrão de limpeza
  e conservação; no local antigo sem modelo, a tela bloqueada tem o botão que
  o cria.
* **Equipe por cliente**: no convite e em "Quem já trabalha aqui", os locais
  listados são os do cliente do local; os de outros clientes ficam à parte.
  A conta do portal do cliente aparece na equipe, marcada.
* **Centro de custo**: o código não se repete entre clientes nem entre
  locais; a tela diz com quem ele já está.
* **Encarregado e ASG** são perfis separados (o ASG com o mesmo acesso que o
  encarregado tinha; pode responder a um encarregado). Quem já estava
  cadastrado continua como Encarregado até alguém trocar em Pessoas.
* **Checklist da área**: o sugerido segue o tipo da área, pela primeira
  palavra do nome ("Escritório do armazém" é escritório).
* **Estados**: os 27 aparecem no cadastro do local; o escolhido entra "em
  uso" sozinho.
* **Etiqueta do QR**: traz "Cliente: …" e "Local: …" por extenso.
* **Aviso do QR em Chamados**: a lista de chamados mostra também os avisos do
  público em aberto dos mesmos locais, com o link de onde se atende (não
  viram chamado em paralelo).
* **Textos**: o histórico de cadastros fala o nome do campo e o valor em
  palavras (não o nome da coluna); as recusas não citam nome de campo.

Do teste de estresse 4 (27/12/2026):

* **Checklist antigo, divergente**: a linha de rota que ficou com um checklist
  diferente do que o ponto pede (montada antes de o sistema ler o ambiente,
  ou escolhida à mão) aparece marcada na rota e na lista de rotas, com o que
  ela tem e o que o ponto pede. A gestão acerta em um toque — a linha ou
  todas as da rota. Não há troca automática: a linha não guarda quando nasceu
  nem quem escolheu, e trocar sozinho reescreveria escolha de gente. O que já
  foi feito continua com o checklist com que foi feito.
* **Equipe do local**: a lista de funcionários mostra também quem está nas
  rotas, uma pessoa por linha — o cadastro de funcionário e o login de mesmo
  nome são a mesma pessoa (um toque liga os dois), e o cadastro repetido de
  antes aparece dentro do registro dela. O servidor recusa a mesma pessoa e o
  mesmo login duas vezes; homônimos se distinguem pela matrícula.
* **Madrugada**: a hora de uma parada vem com a data completa (dd/mm/aaaa) na
  madrugada (00:00 a 05:59), quando o dia não é o de hoje e em todo turno que
  atravessa a meia-noite ("das 22:00 de 27/12/2026 às 06:00 de 28/12/2026").
  A regra é uma só: `tempo.data_se_ambigua`.
* **Rotas ao vivo**: cada fato da rota (última parada, o que está devendo, a
  próxima) na linha dele, e cada número com o rótulo dele.
* **Aviso pelo QR**: uma frase só, com um nome só — "3 avisos pelo QR em
  aberto: 1 fora do prazo e 2 no prazo ou sem prazo" — e dizendo que o fora
  do prazo é o mesmo de "Atrasado agora". As contas não mudaram.
* **Superior por perfil** (`hierarquia.SUPERIORES_POR_PERFIL`): o gerente não
  responde a ninguém; o coordenador, a gerente; o supervisor, a gerente ou
  coordenador; encarregado e técnico, a gerente, coordenador ou supervisor; o
  ASG, a esses ou ao encarregado (nunca ao técnico). O servidor confere em
  Pessoas e acessos, no convite e na conta que nasce do convite; as telas
  recebem a mesma tabela e só oferecem quem o servidor aceita.
* **Clientes do teste**: a migração `b7e4d2a9c1f3` apaga os três clientes
  criados no teste, pelo nome exato e só os que estão vazios (sem local,
  conta do portal ou convite), com quarentena, registro na trilha dos
  cadastros ("Apagado") e o resultado no sino dos administradores.

## Rodar localmente

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
export SECRET_KEY=desenvolvimento SESSION_COOKIE_SECURE=0
flask --app facilities db upgrade         # cria/atualiza o schema (SQLite em instance/)
flask --app facilities criar-admin        # mostra uma senha temporária
flask --app facilities run                # http://127.0.0.1:5000
```

Sem `DATABASE_URL`, usa SQLite em `instance/facilities.db`. O schema vem das
migrações também aqui — o boot não cria tabela nenhuma —, então rode
`flask --app facilities db upgrade` antes do primeiro uso e depois de cada
`git pull` que trouxer migração nova. Coluna nova no modelo: gere a migração
(`flask --app facilities db migrate -m "..."`) sobre um banco que esteja em
dia com `db upgrade`, e prove ida, volta e ida num Postgres antes do PR.

Primeiros passos na tela: cadastre um contrato, as pessoas, e em
**Passagem de Turno → Configurar** use "Começar com um modelo pronto".

**Telas (React):** `cd frontend && npm ci && npm run build` — é preciso
compilar: as telas do sistema são as de React, em `/novo/...` (sem a
compilação, `/novo/` responde 503 dizendo o que falta). As telas antigas
saíram na Fase 6b.2; os endereços antigos continuam atendendo, só como
redirecionamento para `/novo`. No servidor ficaram o login, o aceite do
convite, as páginas de erro e o QR público. Arquitetura, fases e regras:
`docs/REACT.md`.

## Testes

```bash
pytest -q                                                        # SQLite
TEST_DATABASE_URL=postgresql://.../facilities_testes pytest -q   # Postgres (zera o banco!)
python scripts/ensaio_migracoes_postgres.py postgresql://.../facilities_ensaio_test
pip install -r requirements-e2e.txt && pytest -q e2e             # navegador (celular e PC)
cd frontend && npm run tipos && npm test                          # telas (React)
```

O ensaio das migrações semeia dado em todas as tabelas novas e prova que
cada migração faz ida, volta e ida sem perder linha (a volta guarda tudo em
quarentena, `_quarentena_<revisão>_<tabela>`). Os testes de navegador (`e2e/`)
usam Playwright e Chromium; sem eles, são pulados.

A suíte em Postgres APAGA todas as tabelas do banco no começo. Por isso ela
se recusa a rodar se o nome do banco não tiver "test" (`facilities_testes`,
`facilities_test`...) — nunca aponte para o banco de produção.

## Produção

Passo a passo do Railway (a hospedagem escolhida): `docs/DEPLOY_RAILWAY.md`.

- Banco **Postgres**; o schema vem só das migrações (`flask db upgrade`, que o
  `docker-entrypoint.sh` roda antes do gunicorn). O boot não faz DDL.
- O app **recusa subir** com configuração que perde dado ou derruba sessão:

  | Variável | Obrigatória? | O que acontece sem ela |
  |---|---|---|
  | `DATABASE_URL` | sim (a imagem Docker exige, via `EXIGIR_DATABASE_URL=1`) | não sobe — sem ela o app usaria um SQLite dentro do contêiner, que some a cada reinício |
  | `SECRET_KEY` | sim, fora do SQLite de desenvolvimento | não sobe — sem ela cada processo do gunicorn sortearia a sua, e o login e as sessões falhariam ao acaso |
  | `R2_ENDPOINT`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET` | sim, para anexos no Cloudflare R2 | não sobe, dizendo qual falta — a menos que `STORAGE_BACKEND=local` esteja escrito (anexos no disco do servidor: só com volume persistente) |

- **Cifra dos campos sensíveis (opcional, qualquer servidor):**
  `FIELD_ENCRYPTION_KEY` cifra no banco e-mails, telefones, endereços e o
  segredo da segunda etapa. Sem ela o app sobe com esses campos em texto
  aberto (e avisa no log). Ligar, trocar a chave, backup cifrado:
  `docs/SEGURANCA_DADOS.md`.

- **Agendador das rotas (a rotina automática)**: gera as tarefas do dia,
  abre as ordens preventivas e as visitas de supervisão, avisa a hora de cada
  tarefa, pede e fecha as confirmações de presença e marca as perdidas. Roda
  **a cada 5 minutos** pelo comando `flask --app facilities agendador rodar`.
  Desde o teste 360-2 ela tem **três portas**, que convivem sem duplicar nada
  (a trava do banco não deixa duas rodadas juntas):
  1. **o próprio servidor do site** (`docker-entrypoint.sh`): um laço em
     segundo plano chama a rotina a cada 5 minutos. Vem **ligado por padrão**
     — o site se basta, mesmo sem o serviço de Cron. Variáveis (todas
     opcionais): `AGENDADOR_NO_WEB=0` desliga; `AGENDADOR_INTERVALO` (segundos,
     padrão 300); `AGENDADOR_PRIMEIRA_ESPERA` (segundos depois de subir,
     padrão 45);
  2. **o serviço `agendador`** (Cron do Railway, ou o cron do servidor): é o
     reforço. Se ele parar, a rotina continua pelo site;
  3. **o botão "Rodar a rotina agora"** nas telas de Preventivas e de Visitas
     (gestão e supervisão), para não esperar a próxima passada. Quem vê todos
     os locais (o administrador) roda a rodada inteira, que fica no registro;
     quem cuida de alguns locais roda só neles (tarefas de rota, ordens
     preventivas e visitas da data) — ninguém mexe em local que não é seu.
  As telas de Preventivas e de Visitas mostram **quando a rotina passou pela
  última vez, quem a chamou e o erro**, se houve. Não há agendador por
  endereço da internet: o antigo `POST /rotas/agendador` foi desligado
  (05/11/2026) e `AGENDADOR_TOKEN` não liga nada.
- **Avisos no celular (Web Push)**: `flask --app facilities push chaves` gera
  `VAPID_PRIVATE_KEY` e `VAPID_PUBLIC_KEY`; defina também
  `VAPID_SUBJECT=mailto:...`. Sem as chaves, os avisos ficam só no sino e na
  tela do aplicativo. No iPhone, o aviso só funciona com o aplicativo
  instalado na Tela de Início (iOS 16.4 ou mais novo).
- `SESSION_COOKIE_SECURE` (padrão ligado) vale para o cookie de sessão e para
  o "Manter conectado". Aceita `1/true/yes/on` e `0/false/no/off`; qualquer
  outro valor para o boot (antes `true` desligava o Secure sem avisar). O
  mesmo vale para `RATELIMIT_ENABLED`.
- **Atrás de proxy** (Cloudflare, balanceador do PaaS), defina `PROXY_HOPS`
  com o número de proxies de confiança na frente do app (em geral `1`). Sem
  isso o IP de todo mundo é o do proxy. Não defina sem proxy: aí qualquer um
  forjaria o próprio IP pelo cabeçalho `X-Forwarded-For`.
- O limite de tentativas de login é por IP + e-mail (20 por minuto), além do
  bloqueio da conta após 5 senhas erradas. O contador padrão (`memory://`) é
  por processo: com `WEB_CONCURRENCY=4` o limite real é 4 vezes maior. Para um contador
  único entre os processos, `RATELIMIT_STORAGE_URI=redis://host:6379/0` (o
  pacote `redis` já vem na imagem). Na imagem de produção, `memory://` com
  mais de um worker gera aviso no log; com `RATELIMIT_EXIGIR_COMPARTILHADO=1`
  o app se recusa a subir sem Redis.
- Cabeçalhos: HSTS (quando o acesso é https ou o cookie é Secure),
  Permissions-Policy (câmera só do próprio sistema), nosniff, X-Frame-Options.
  Content-Security-Policy com `script-src 'self'` (Fase 9A: nenhum script
  embutido nas telas).
- `GET /healthz` responde 200 sem login, sem banco e sem carregar a pessoa
  logada (liveness). `GET /readyz` faz `SELECT 1` com 2 s de limite: 200
  pronto, 503 sem banco (readiness).
- **Banco**: pool do tamanho das threads, tempos limite curtos (conexão 5 s,
  pool 5 s, conexão perdida ~15 s) e 503 "tente de novo em instantes" quando
  o banco não responde. Processos e threads do gunicorn: `WEB_CONCURRENCY`
  (4) × `GUNICORN_THREADS` (8). Tempos limite no papel do banco (passo
  manual), pooler (Neon/Supabase) e `DIRECT_DATABASE_URL`:
  `docs/BANCO_E_POOLER.md`.
- **Telas**: só as de React (`/novo`). A chave `TELAS_NOVAS_PADRAO` não existe
  mais (Fase 6b.2); se ainda estiver no ambiente, é ignorada e pode ser
  apagada. Desfazer a 6b.2 é reverter o PR — ver `docs/REACT.md`.
- **Portal do cliente**: `CLIENTE_EXTERNO_LIBERADO=1` deixa a conta de cliente
  entrar (padrão desligado; ligar só com os termos do jurídico). O cliente
  ativa a segunda etapa no primeiro acesso, fica preso ao `/cliente` e vê só
  os locais do cliente ligado à conta. Desligar derruba as sessões abertas.
- Imagem: `docker build -t facilities .` (fuso `America/Sao_Paulo`). O
  `.dockerignore` deixa de fora `.env`, `instance/`, `.venv`, `.git` e os testes.
