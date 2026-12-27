# Publicar o Trino Facilities no Railway

> **ATENÇÃO (06/11/2026):** a imagem passou a EXIGIR `FIELD_ENCRYPTION_KEY`.
> Antes de publicar esta versão num projeto que já está no ar, ponha a chave
> no `web` **e** no `agendador` (ordem completa em
> `docs/SEGURANCA_DADOS.md` › "Primeira vez em produção"). Sem isso o deploy
> do `web` falha no boot e o `agendador` para de rodar. Todos os cliques no
> painel, em um lugar só: `docs/CONFIG-MANUAL.md`.

Guia do primeiro deploy (decisão D2, 18/10/2026: Railway, plano Hobby, anexos
num volume do Railway). **O Railway é o ambiente de TESTES e de
aperfeiçoamento**; a produção virá depois, com o banco migrado (ver "Migrar
para a produção", no fim). Tudo é feito no painel do Railway, a partir do
repositório do GitHub; nenhum segredo passa pelo repositório.

## O desenho

| Serviço | O que é | Como é configurado |
|---|---|---|
| **Postgres** | o banco (template do Railway, com volume próprio) | *Create › Database › PostgreSQL* |
| **web** | o site, o aplicativo de campo e o portal; migra o banco ao subir | repositório + `railway/web.json` (referência) + volume em `/data` |
| **agendador** | **reforço** da rotina automática (tarefas do dia, perdidas, presença, preventivas, visitas, avisos de prazo). Desde o teste 360-2 o `web` já roda a rotina sozinho a cada 5 minutos; este serviço garante a rodada se o `web` estiver reiniciando | repositório + `railway/agendador.json` (Cron `*/5 * * * *`) |
| **backup** | cópia diária do banco (o plano Hobby não faz backup automático) | imagem `postgres` + Cron diário + volume em `/backup` |

Onde os dados ficam, e o que apaga:

* Banco: no volume do serviço **Postgres**. Deploy, reinício e troca de
  versão do app não tocam nele.
* Fotos e anexos: no volume do serviço **web**, montado em `/data`. Por isso o
  web roda com **1 réplica** (um volume só se liga a um serviço).
* Apagam dados: excluir o serviço Postgres ou o web, excluir um volume,
  "Wipe volume", excluir o projeto. Ninguém além do dono deve ter acesso de
  administrador ao projeto.

## Passo a passo

1. **Projeto:** railway.com › *New Project* › *Deploy from GitHub repo* ›
   `borbathiago15-oss/facilities`, branch `main`. Renomeie o serviço para
   `web`.
2. **Banco:** *Create › Database › PostgreSQL*. Mantenha o nome `Postgres`.
3. **Volume dos anexos:** no `web`, *Settings › Volumes › Add volume*, ponto de
   montagem `/data`.
3b. **Redis:** *Create › Database › Redis*. Mantenha o nome `Redis`. É só
   para os limites de acesso; não guarda dado da operação.
4. **Variáveis do `web`** (*Variables › Raw Editor*):

   ```
   DATABASE_URL=${{Postgres.DATABASE_URL}}
   SECRET_KEY=${{secret(64)}}
   FIELD_ENCRYPTION_KEY=<a chave gerada no seu computador; cópia no cofre>
   STORAGE_BACKEND=local
   UPLOAD_FOLDER=/data/uploads
   RATELIMIT_STORAGE_URI=${{Redis.REDIS_URL}}
   PROXY_HOPS=1
   WEB_CONCURRENCY=4
   DIRECT_DATABASE_URL=${{Postgres.DATABASE_URL}}
   CLIENTE_EXTERNO_LIBERADO=0
   ```

   * `WEB_CONCURRENCY=4` (4 processos × 8 threads, `GUNICORN_THREADS`) e
     `DIRECT_DATABASE_URL` (o agendador e as migrações com limites de tempo
     próprios): ver `docs/BANCO_E_POOLER.md`, que também traz o passo manual
     dos tempos limite no banco (`ALTER ROLE`).

   * `${{secret(64)}}` faz o Railway sortear a chave uma vez e guardar. **Não
     troque depois**: trocar derruba todas as sessões (ninguém perde dado).
   * **Obrigatória — cifra dos campos sensíveis:** `FIELD_ENCRYPTION_KEY`
     cifra no banco e-mails, telefones, endereços, o segredo da segunda etapa
     e as chaves do aviso no celular. **Sem ela o `web` e o `agendador` não
     sobem** (desde 06/11/2026). Ordem: gerar a chave no seu computador
     (`flask --app facilities chaves gerar`) → cópia no cofre offline → a
     MESMA chave nas *Variables* do `web` e do `agendador` (passo 6) →
     deploy → `flask --app facilities chaves girar` uma vez (cifra o que já
     existe) → `chaves conferir`. Detalhes e a saída de emergência
     (`CIFRA_OPCIONAL=1`): `docs/SEGURANCA_DADOS.md`.
   * **Não** defina `RAILWAY_RUN_UID`. O contêiner começa como root só para
     acertar o dono do volume e larga o privilégio sozinho
     (`docker-entrypoint.sh`); o app nunca roda como root e o código fica só
     leitura (auditoria SEC-008).
   * `RATELIMIT_STORAGE_URI`: os limites de acesso (login, código, QR
     público, API) precisam de um lugar comum aos workers; sem Redis cada
     limite vale `WEB_CONCURRENCY` vezes e zera a cada deploy. Crie o Redis
     no passo 3b. Enquanto ele não existir, o site sobe com um aviso no log;
     com `RATELIMIT_EXIGIR_COMPARTILHADO=1` ele se recusa a subir sem Redis.
   * `CLIENTE_EXTERNO_LIBERADO=0` até o jurídico entregar os termos (Grupo C).
5. **Configuração do `web`:** *Settings › Deploy*: *Healthcheck Path*
   `/healthz` (o processo de pé, sem olhar o banco; o `/readyz` olha o banco
   e serve para um monitor externo — ver `docs/BANCO_E_POOLER.md`); *Replicas* 1. *Networking › Generate Domain* (endereço
   `…up.railway.app`; o domínio próprio pode vir depois em *Custom Domain*).
   Não precisa de *Pre-deploy Command*: a imagem migra o banco ao subir.
6. **Agendador:** *Create › GitHub Repo* › o mesmo repositório, nome
   `agendador`. Em *Variables*, só:

   ```
   DATABASE_URL=${{Postgres.DATABASE_URL}}
   DIRECT_DATABASE_URL=${{Postgres.DATABASE_URL}}
   SECRET_KEY=${{web.SECRET_KEY}}
   FIELD_ENCRYPTION_KEY=${{web.FIELD_ENCRYPTION_KEY}}
   STORAGE_BACKEND=local
   ```

   Em *Settings › Deploy*: *Custom Start Command*
   `flask --app facilities agendador rodar` e *Cron Schedule* `*/5 * * * *`.
   Sem volume e sem domínio. (Ele só mexe no banco; rodar duas vezes não
   duplica nada.)

   **A rotina não depende mais só deste serviço** (teste 360-2): o `web` a
   roda sozinho a cada 5 minutos, em segundo plano (`docker-entrypoint.sh`),
   sem nenhuma variável nova. Se este serviço não existir, estiver parado ou
   com variável faltando, as tarefas de rota, as ordens preventivas e as
   visitas continuam abrindo. Para desligar a rotina do `web` (e deixar só o
   Cron): `AGENDADOR_NO_WEB=0` nas variáveis do `web`.

   **Como conferir se está rodando:** em *Preventivas* ou *Visitas*, o quadro
   "Quando abre" diz a hora da última passada, quem a chamou ("pelo servidor
   do sistema", "pelo serviço agendador" ou pelo botão) e o erro, se houve.
   Rotina parada há mais de 30 minutos vira alerta, com o botão "Rodar a
   rotina agora". No Railway: *web › Deployments › View Logs*, procurar por
   `Rodada (web):`; e *agendador › Deployments*, uma rodada a cada 5 minutos.

   **Se o quadro mostrar erro na rotina**, o que conferir no Railway (só quem
   tem acesso ao painel consegue):
   * `agendador › Variables`: `DATABASE_URL`, `DIRECT_DATABASE_URL` e
     `SECRET_KEY` precisam existir e apontar para o mesmo Postgres do `web`
     (`${{Postgres.DATABASE_URL}}` e `${{web.SECRET_KEY}}`);
   * com cifra de campos ligada no `web` (`FIELD_ENCRYPTION_KEY`), a mesma
     variável tem de estar no `agendador`;
   * `agendador › Settings › Deploy`: *Custom Start Command*
     `flask --app facilities agendador rodar` e *Cron Schedule* `*/5 * * * *`;
   * o serviço não pode estar pausado/removido (plano ou limite de uso).
7. **Primeiro administrador (sem terminal):** nas variáveis do `web`, acrescente

   ```
   ADMIN_INICIAL_EMAIL=voce@grupotrino.com.br
   ADMIN_INICIAL_NOME=Seu nome
   ```

   e faça o deploy. Ao subir, o site cria o administrador **só se ainda não
   houver nenhum ativo** (a variável pode ficar; depois do primeiro, ela não
   faz nada). A senha temporária aparece **uma vez** no *Deploy Log*, na
   linha `admin-inicial: administrador ... Senha temporária: ...`. Se
   preferir não ver a senha no log, defina também `ADMIN_INICIAL_SENHA` (8+
   caracteres) — ela vale só para o primeiro login.

   No primeiro login o sistema pede a troca da senha e, em seguida, leva à
   tela *Segurança da conta*: a segunda etapa (código do aplicativo
   autenticador — Google Authenticator, Microsoft Authenticator ou similar)
   é **obrigatória** para administrador, gerente, coordenador e diretoria;
   sem ela nenhuma outra tela abre. Tenha o aplicativo instalado no celular
   antes do primeiro acesso. Depois, apague `ADMIN_INICIAL_SENHA` se tiver
   usado.

   Alternativa com terminal (`railway ssh --service web`):
   `flask --app facilities criar-admin --email ... --nome "..."` — também
   serve para gerar uma senha nova quando o administrador perder a dele.
8. **Avisos no celular (opcional, recomendado):** no mesmo `railway ssh`,
   `flask --app facilities push chaves` e cole as três linhas
   (`VAPID_PRIVATE_KEY`, `VAPID_PUBLIC_KEY`, `VAPID_SUBJECT`) nas variáveis do
   `web` **e** do `agendador` (volte ao passo 6 e acrescente lá também: é o
   agendador que manda o aviso da hora da tarefa). Sem elas, o aviso da
   tarefa não chega por canal nenhum; os demais ficam no sino.
8b. **Biblioteca de checklists e rotas prontas:** entre como administrador,
   abra *Cadastros › Biblioteca de checklists* e clique **Instalar na
   biblioteca** (ou `flask --app facilities semear-checklists` no
   `railway ssh`). Sem isso a biblioteca nasce vazia e "Usar uma rota
   pronta" não tem o que oferecer.
9. **Backup diário:** *Create › Docker Image* › `postgres:17` (use a MESMA
   versão principal do Postgres do projeto, ou maior — veja em *Postgres ›
   Settings*). Nome `backup`. Volume em `/backup`. Variável
   `DATABASE_URL=${{Postgres.DATABASE_URL}}`. *Cron Schedule* `30 6 * * *`
   (03:30 em Brasília) e *Custom Start Command*:

   ```
   sh -c 'pg_dump "$DATABASE_URL" -Fc -f /backup/facilities-$(date +%F).dump && find /backup -name "*.dump" -mtime +14 -delete && ls -lh /backup'
   ```

   Ficam as cópias dos últimos 14 dias. **Atenção:** elas estão no mesmo
   Railway; uma vez por mês, baixe a mais recente para fora
   (`railway ssh --service backup` e `cat /backup/<arquivo> > ...`, ou
   *Volume › Download*, se o painel oferecer) e guarde no drive da empresa.
   Restaurar: `pg_restore --clean --no-owner -d "$DATABASE_URL" arquivo.dump`.
   **Opcional — backup cifrado:** o arquivo acima sai aberto. Para cifrá-lo
   (gpg AES-256, que já vem na imagem do Postgres), use o comando da seção
   "Backup cifrado" do `docs/SEGURANCA_DADOS.md`.
9b. **Backup das fotos e documentos.** O `pg_dump` **não** leva os anexos:
   eles estão no volume `/data/uploads`, que só o `web` enxerga. Perder o
   volume perde todas as fotos. Duas saídas, da melhor para a mais simples:
   * **Recomendado para produção:** guardar os anexos direto no Cloudflare R2
     em vez do volume (`STORAGE_BACKEND=r2` + `R2_ENDPOINT`,
     `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET`). O bucket fica
     fora do Railway, com versionamento ligado no painel da Cloudflare.
   * **Com o volume:** mantenha `STORAGE_BACKEND=local` e acrescente nas
     variáveis do `web` as quatro `R2_*` de um bucket de cópia **e**
     `ANEXOS_ESPELHO_R2=1`. Uma vez por dia o próprio `web` copia para o
     bucket o que ainda não está lá (`flask anexos espelhar`; o intervalo é
     `ANEXOS_ESPELHO_INTERVALO`, em segundos). Para forçar agora:
     `railway ssh --service web` e `flask --app facilities anexos espelhar`.
   Restaurar os anexos: copiar a árvore do bucket de volta para
   `/data/uploads` (ou trocar para `STORAGE_BACKEND=r2`, que lê do bucket).
9b2. **Arquivo das fotos antigas (opcional).** A tela *Administração do
   sistema › Armazenamento de fotos* tira do volume as fotos com mais de 60
   dias. O destino vem do ambiente do `web`:
   * **Para testar o caminho:** `ARQUIVO_FOTOS_PASTA=/data/arquivo-fotos`
     (dentro do volume, ao lado de `/data/uploads`; fora do volume ela some
     no próximo deploy e o sistema recusa). No mesmo disco **não libera
     espaço**: só prova que copiar, conferir e abrir funciona.
   * **Para liberar espaço:** um bucket do R2 **separado** do principal:
     `ARQUIVO_R2_ENDPOINT`, `ARQUIVO_R2_ACCESS_KEY_ID`,
     `ARQUIVO_R2_SECRET_ACCESS_KEY`, `ARQUIVO_R2_BUCKET`.
   * Com o volume, o `agendador` não enxerga as fotos: acrescente
     `ARQUIVO_FOTOS_NO_WEB=1` no `web` para o próprio site andar com o lote a
     cada 5 minutos.
   Detalhes e o que o sistema recusa: `docs/ARQUIVO_FOTOS.md`.
9c. **E-mail dos convites (opcional).** O assistente "Novo contrato"
   convida as pessoas por link. Sem servidor de e-mail, a tela abre o
   WhatsApp ou o e-mail do próprio aparelho com o texto pronto — funciona
   sem configurar nada. Para o convite sair sozinho por e-mail, acrescente
   no `web`: `SMTP_HOST`, `SMTP_PORT` (587), `SMTP_USUARIO`, `SMTP_SENHA` e
   `SMTP_REMETENTE` (ex.: `Trino Facilities <nao-responda@grupotrino.com.br>`);
   `SMTP_SSL=1` se o provedor usar a porta 465.
10. **Conferir:**
    * abrir o domínio → tela de login;
    * entrar com o administrador, trocar a senha, ativar a segunda etapa;
    * cadastrar empresa, cliente, local e um ponto; abrir um chamado com foto;
      fazer um deploy de novo (*Redeploy*) e conferir que a foto continua lá;
    * em *agendador › Deployments*, ver uma rodada a cada 5 minutos com
      "N tarefa(s) gerada(s)"; e, em *Preventivas*, o quadro "Quando abre"
      dizendo que a rotina passou há poucos minutos, sem erro.

## Enquanto for ambiente de testes

* Use dados de teste ou de um local piloto. Cadastrar colaboradores reais
  (nome, presença, fotos) já é tratamento de dado pessoal (LGPD): avise as
  pessoas antes.
* A presença aleatória pode ficar ligada numa rota de teste, para ver o fluxo;
  nas rotas com gente de verdade, siga a regra abaixo.
* O backup diário custa quase nada e protege o que for testado; mantenha.

## Antes do piloto (decisões que não são de infraestrutura)

* **Presença aleatória (D48):** toda rota nasce com 2 confirmações por turno.
  Até RH e jurídico validarem e os colaboradores serem avisados, deixe
  **0** em cada rota (desliga).
* **Portal do cliente:** `CLIENTE_EXTERNO_LIBERADO=0` até os termos.
* **Nome de quem fez o checklist no portal:** interruptor do cliente
  desligado (padrão) até a D25.

## Atualizar

Cada merge no `main` faz o Railway publicar de novo o `web` e o `agendador`.
O `web` aplica as migrações ao subir (`docker-entrypoint.sh`); o banco e as
fotos continuam nos volumes. Migração nova só entra com o ok do dono (regra do
repositório).

## Custo

Plano Hobby: assinatura mínima mensal + uso. Quatro serviços, dois deles
(agendador e backup) só existem durante a rodada. Acompanhe *Usage* nas
primeiras semanas.

## Migrar para a produção (depois)

O sistema não depende do Railway: é a mesma imagem Docker, um Postgres e a
pasta dos anexos. Para levar o que foi feito nos testes para a produção:

1. **Congelar:** avisar os usuários e parar o `web` e o `agendador` no
   Railway (ninguém grava durante a cópia).
2. **Banco:** `pg_dump "$DATABASE_URL" -Fc -f facilities.dump` (o próprio
   serviço `backup` já gera esse arquivo) e, no destino,
   `pg_restore --no-owner -d "$NOVO_DATABASE_URL" facilities.dump`. O
   Postgres do destino precisa ser da MESMA versão principal ou mais nova. A
   versão das migrações vai junto (tabela `alembic_version`): ao subir, o app
   só aplica o que faltar.
3. **Anexos:** copiar a pasta `/data/uploads` do volume para o destino,
   mantendo os caminhos (os registros guardam o caminho relativo, ex.
   `execucoes/12/ab3f….jpg`). Para o Cloudflare R2: a mesma árvore vira as
   chaves do bucket (`rclone copy /data/uploads r2:<bucket>`), e o app passa a
   usar `STORAGE_BACKEND=r2` + as variáveis `R2_*`.
4. **Variáveis:** a `FIELD_ENCRYPTION_KEY` tem de ser a MESMA (sem ela os campos cifrados não
   abrem: ninguém entra). Banco fora da rede interna: a conexão ganha
   `sslmode=require` sozinha (`DATABASE_SSLMODE` muda). `SECRET_KEY` nova só derruba as sessões (todos entram de
   novo). Mantenha as MESMAS chaves `VAPID_*`, senão os celulares precisam
   aceitar os avisos de novo. Os códigos da segunda etapa vão no banco e
   continuam valendo.
5. **Conferir:** `flask --app facilities db current` igual à última revisão,
   login, uma foto antiga abrindo, uma rodada do agendador.
6. **Recomeçar do zero em vez de migrar** também é uma opção válida: subir a
   produção vazia e cadastrar só o que é real, deixando o Railway como
   ambiente de testes permanente.

