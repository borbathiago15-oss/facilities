"""Teste de estresse 4: apaga os 3 clientes VAZIOS criados no teste.

O que muda no schema: NADA nas tabelas do sistema — nenhuma coluna, índice ou
tabela do sistema é criada, alterada ou removida. É uma migração de DADOS, e
só de três linhas possíveis, escolhidas pelo nome exato:

* ``[ESTRESSE-4] Mu Transportes``
* ``[ESTRESSE-4] Nu Varejo``
* ``[ESTRESSE-4] Xi Condomínios``

O sistema não tem "apagar cliente" na tela nem na API (cliente se desativa; as
chaves estrangeiras são RESTRICT), então a exclusão pedida pelo dono do
produto vai pelo caminho da casa para apagar linha: migração com quarentena.

Para CADA um dos três nomes, e só para eles:

1. **Conferir que está vazio.** Conta as linhas de TODA tabela que tem chave
   estrangeira para ``contratantes`` (lidas do banco na hora, não de uma
   lista escrita aqui: hoje são os locais — ``clients.contratante_id`` —, as
   contas do portal — ``users.cliente_id`` — e os convites —
   ``convites.cliente_id``). Rota, parada, checklist, área, chamado, equipe e
   tudo o mais pendura no LOCAL: cliente sem local não tem nada disso. O
   gerente responsável (``gerente_id``) e a logomarca (``logo_key``) são
   dados DO cliente, não vínculos: vão com a linha para a quarentena.
2. **Vazio → quarentena e exclusão.** A linha vai inteira para
   ``_quarentena_b7e4d2a9c1f3_contratantes`` (a única tabela que esta
   migração cria, e só se houver o que guardar) e sai de ``contratantes``. A
   trilha dos cadastros ganha um evento "Apagado" com a linha como era.
3. **Não vazio → NÃO apaga.** Fica como está, e o motivo (quantas linhas de
   qual tabela apontam para ele) sai no log do deploy e no sino dos
   administradores.

No fim, a migração CONFERE o que fez — os apagados não podem mais existir, os
mantidos têm de continuar lá, e nenhum outro cliente pode ter sumido (a conta
de linhas de ``contratantes`` bate) — e falha, desfazendo tudo, se não bater.
Os administradores recebem um aviso no sino com o resultado, cliente a
cliente. Banco sem esses nomes (desenvolvimento, CI): não faz nada.

A volta (``downgrade``) devolve da quarentena as linhas apagadas, com o mesmo
id. A quarentena fica (regra da casa: limpar é decisão humana).

Revision ID: b7e4d2a9c1f3
Revises: a9c4e7f1b2d6
Create Date: 2026-12-27 17:30:00.000000

"""
import json
import logging
from datetime import date, datetime, time

from alembic import op
import sqlalchemy as sa

from facilities.core.quarentena import quarentenar, restaurar_da_quarentena


# revision identifiers, used by Alembic.
revision = 'b7e4d2a9c1f3'
down_revision = 'a9c4e7f1b2d6'
branch_labels = None
depends_on = None

TABELA = 'contratantes'
# Exatamente estes três, pelo nome exato. Nenhum outro cliente é tocado.
NOMES = (
    '[ESTRESSE-4] Mu Transportes',
    '[ESTRESSE-4] Nu Varejo',
    '[ESTRESSE-4] Xi Condomínios',
)
# Como a tela chama cada tabela que pode prender um cliente.
ROTULOS = {
    ('clients', 'contratante_id'): ('local', 'locais'),
    ('users', 'cliente_id'): ('conta do portal do cliente', 'contas do portal do cliente'),
    ('convites', 'cliente_id'): ('convite', 'convites'),
}
log = logging.getLogger('alembic.runtime.migration')


def _os_tres(bind):
    """As linhas de ``contratantes`` com um dos três nomes (0 a 3 por empresa)."""
    marcas = ', '.join(f':n{i}' for i in range(len(NOMES)))
    return bind.execute(
        sa.text(f'SELECT * FROM {TABELA} WHERE nome IN ({marcas}) ORDER BY id'),
        {f'n{i}': nome for i, nome in enumerate(NOMES)}).mappings().all()


def _vinculos(bind, cliente_id):
    """``[(tabela, coluna, linhas)]``: o que aponta para o cliente, em TODA
    tabela com chave estrangeira para ``contratantes`` (lidas do banco)."""
    insp = sa.inspect(bind)
    achados = []
    for tabela in sorted(insp.get_table_names()):
        if tabela.startswith('_quarentena_'):
            continue
        for fk in insp.get_foreign_keys(tabela):
            if fk.get('referred_table') != TABELA:
                continue
            for coluna in fk['constrained_columns']:
                n = bind.execute(
                    sa.text(f'SELECT COUNT(*) FROM "{tabela}" WHERE "{coluna}" = :c'),
                    {'c': cliente_id}).scalar() or 0
                if n:
                    achados.append((tabela, coluna, int(n)))
    return achados


def _em_palavras(vinculos):
    partes = []
    for tabela, coluna, n in vinculos:
        um, varios = ROTULOS.get((tabela, coluna), (f'linha em {tabela}.{coluna}',
                                                    f'linhas em {tabela}.{coluna}'))
        partes.append(f'{n} {um if n == 1 else varios}')
    return ', '.join(partes)


def _para_json(linha):
    return {k: (v.isoformat() if isinstance(v, (datetime, date, time)) else v)
            for k, v in dict(linha).items()}


def _avisar_os_administradores(bind, titulo, texto):
    """O resultado no sino de cada administrador ativo (só acrescenta)."""
    insp = sa.inspect(bind)
    if 'notifications' not in insp.get_table_names():
        return
    admins = [r[0] for r in bind.execute(sa.text(
        "SELECT id FROM users WHERE role = 'master' AND is_active = :sim "
        'AND is_deleted = :nao'), {'sim': True, 'nao': False})]
    for uid in admins:
        bind.execute(sa.text(
            'INSERT INTO notifications (user_id, notification_type, title, message, status, '
            'created_at) VALUES (:u, :tipo, :titulo, :texto, :status, :agora)'),
            {'u': uid, 'tipo': 'geral', 'titulo': titulo[:150], 'texto': texto,
             'status': 'unread', 'agora': datetime.utcnow()})


def upgrade():
    bind = op.get_bind()
    achados = _os_tres(bind)
    if not achados:
        log.info('estresse 4: nenhum dos 3 clientes de teste existe neste banco; nada a fazer.')
        return
    antes = bind.execute(sa.text(f'SELECT COUNT(*) FROM {TABELA}')).scalar()
    vazios, mantidos = [], []
    for linha in achados:
        vinculos = _vinculos(bind, linha['id'])
        (mantidos if vinculos else vazios).append((linha, vinculos))

    apagados = [linha['id'] for linha, _ in vazios]
    if apagados:
        # A regra da casa: a cópia primeiro, o DELETE depois.
        quarentenar(op, TABELA, apagados, revisao=revision)
        marcas = ', '.join(f':i{n}' for n in range(len(apagados)))
        ids = {f'i{n}': i for n, i in enumerate(apagados)}
        # O DELETE repete a condição: só sai a linha com um dos três nomes.
        nomes = ', '.join(f':n{n}' for n in range(len(NOMES)))
        bind.execute(sa.text(
            f'DELETE FROM {TABELA} WHERE id IN ({marcas}) AND nome IN ({nomes})'),
            dict(ids, **{f'n{n}': nome for n, nome in enumerate(NOMES)}))
        # A trilha dos cadastros: quem olha o histórico vê o que saiu e como era.
        for linha, _ in vazios:
            bind.execute(sa.text(
                'INSERT INTO cadastro_eventos (entidade, entidade_id, client_id, acao, '
                'antes_json, depois_json, user_id, criado_em) VALUES '
                "('contratante', :id, NULL, 'apagado', :antes, :depois, NULL, :agora)"),
                {'id': linha['id'], 'antes': json.dumps(_para_json(linha), ensure_ascii=False),
                 'depois': json.dumps({'nome': None, 'is_active': False}, ensure_ascii=False),
                 'agora': datetime.utcnow()})

    # A conferência, antes de dar a migração por feita: o que saiu não existe
    # mais, o que ficou continua lá, e nenhum outro cliente sumiu.
    depois = bind.execute(sa.text(f'SELECT COUNT(*) FROM {TABELA}')).scalar()
    restam = {linha['id'] for linha in _os_tres(bind)}
    if restam != {linha['id'] for linha, _ in mantidos} or depois != antes - len(apagados):
        raise RuntimeError(
            'estresse 4: a exclusão dos clientes de teste não conferiu '
            f'(antes {antes}, depois {depois}, apagados {sorted(apagados)}, '
            f'restam {sorted(restam)}). Nada foi gravado.')

    linhas = [f'"{linha["nome"]}" (id {linha["id"]}): apagado — estava vazio.'
              for linha, _ in vazios]
    linhas += [f'"{linha["nome"]}" (id {linha["id"]}): NÃO apagado — tem {_em_palavras(v)}.'
               for linha, v in mantidos]
    faltam = [nome for nome in NOMES if nome not in {linha['nome'] for linha in achados}]
    linhas += [f'"{nome}": não existe neste banco.' for nome in faltam]
    for texto in linhas:
        log.info('estresse 4: %s', texto)
    _avisar_os_administradores(
        bind, 'Clientes de teste do estresse 4: resultado da limpeza',
        'Limpeza dos 3 clientes criados no teste de estresse 4 (só os vazios saem; a linha '
        'apagada fica guardada em quarentena e na trilha dos cadastros):\n' + '\n'.join(linhas))


def downgrade():
    # Devolve o que saiu, com o mesmo id. A quarentena fica; a trilha e o
    # aviso no sino também (só se acrescenta).
    restaurar_da_quarentena(op, TABELA, revisao=revision)
