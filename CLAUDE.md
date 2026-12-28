# Trino Facilities — instruções para o Claude Code

## O que é
Sistema de facilities do Grupo Trino (passagem de turno + chamados), separado
do Trino Intelligence. Repositório: borbathiago15-oss/facilities (privado).

## Regras permanentes
- **NÃO ARRISCAR PERDER DADOS.** Coluna/tabela nova → migração Alembic em
  `migrations/versions/`. Migração que apaga ou reescreve linhas → quarentena
  antes (cópia da tabela, e o `downgrade()` devolve). Nunca `try/except: pass`
  em DDL. Prove upgrade → downgrade → upgrade num Postgres antes do PR.
- **Testes nos dois bancos.** `pytest -q` (SQLite) e
  `TEST_DATABASE_URL=postgresql://... pytest -q` (Postgres, como produção).
  Rode localmente antes de qualquer push: o CI confirma, não descobre.
- **Cota de CI.** O CI roda só em PR para o main e no main. Commite à vontade;
  push quando o bloco estiver completo; um PR por tema.
- **Merge e deploy só com o ok explícito do dono do produto.** PR com migração:
  diga o que ela muda no schema e espere a confirmação.
- **Nomes internos herdados do Trino** (`diario_operacional`, `client_id`,
  `master`/`pleno`): não renomear. Eles permitem trazer correções da Passagem
  do Trino Intelligence para cá. Na tela, a língua é a do Facilities
  ("gestor", "técnico") e a hierarquia é **Cliente › Contrato › Operação**
  (decisão do dono, 27/12/2026): *cliente* é quem contrata (`contratantes`);
  *contrato* agrupa as operações do cliente (`contratos`); *operação* é a
  frente de serviço dentro do contrato — o registro `clients` ("Armazém 1",
  "Swap"), que a tela já chamou de "local". "Local" fica só para o lugar
  físico ("Onde?", "Leia o QR do local").
- **Um jeito só de escrever**: nome de setor/ambiente/área/operação sai de
  `facilities/nomes.py` (no React, `frontend/src/nomes.ts`) — nunca montado à
  mão com " · "; contagem, plural e "Sem dados" (ausência não é zero) saem de
  `facilities/textos.py` / `frontend/src/textos.ts`; "hoje/ontem/amanhã" saem
  de `tempo.dia_relativo` / `frontend/src/datas.ts`.
- **Regras com uma fonte só** (27/12/2026): o responsável que a tela mostra
  em atraso, cobrança e chamado sai de `facilities/responsavel.py` (quem está
  na rota da operação no dia; sem ele, o encarregado; sem os dois, "Não
  atribuído" com motivo e ação — a gestão acompanha, não é quem resolve);
  cliente/operação de teste ficam fora dos indicadores por
  `facilities/de_teste.py`; data vinda da tela é lida por `tempo.ler_dia` /
  `ler_mes` / `ler_ano` (inválida é recusada, nunca vira hoje); arquivo vazio
  não é guardado (`core/anexos.exigir_conteudo`); lista longa tem busca
  (`frontend/src/Busca.tsx`).
- Grava-se em UTC, exibe-se em Brasília (`facilities/tempo.py`,
  filtro `hora_local`).
- Textos de tela em português claro, para quem está no posto — não para quem
  já conhece o sistema.
