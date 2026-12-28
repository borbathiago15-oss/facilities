"""rota modelo com turnos, celular compartilhado e quem não tem acesso próprio

Revision ID: d4a8b2c6e9f1
Revises: c3f9a1d5e7b2

O que entra:

* ``roteiros`` e ``roteiro_itens`` — a rota MODELO de uma operação (áreas com
  QR e checklist, uma vez só). Cada linha de ``rotas`` passa a ser um TURNO
  dela (``rotas.roteiro_id``) e cada atividade aponta para a área do modelo
  (``rota_itens.roteiro_item_id``);
* ``turnos_assumidos`` — quem está operando o celular compartilhado, e a
  marca disso (``assumido_id``) na execução, na chegada, na confirmação de
  presença, no chamado, no consumo de material e no pedido de insumo; no
  aviso do público, quem pegou, quem decidiu e quem concluiu
  (``atendida_/decisao_/resolvida_assumido_id``);
* ``funcionario_id`` na escala e na tarefa — escalar quem é só da equipe
  (ASG, sem acesso próprio). A escala passa a aceitar ``user_id`` vazio;
* a chegada passa a ser uma por pessoa, operação e dia TAMBÉM no aparelho
  compartilhado (dois índices parciais no lugar da restrição única).

Dados: nada é apagado nem reescrito na ida. As rotas que já existem ganham o
modelo delas; as da mesma operação com as MESMAS áreas e checklists (as
duplicadas por turno) passam a dividir um modelo só — cada uma continua com o
seu número, nome, horários, escala e histórico.

Na volta, o que só existe no desenho novo vai para a quarentena (inclusive a
escala sem acesso próprio e a segunda chegada do mesmo aparelho no dia, que o
desenho antigo não aceita) e a ida seguinte devolve.
"""
import re

from alembic import op
import sqlalchemy as sa

from facilities.core.quarentena import (nome_quarentena, quarentenar_tabela,
                                        restaurar_da_quarentena, restaurar_tabela)


revision = 'd4a8b2c6e9f1'
down_revision = 'c3f9a1d5e7b2'
branch_labels = None
depends_on = None

# pais antes dos filhos (a ordem de devolver)
TABELAS = ('roteiros', 'roteiro_itens', 'turnos_assumidos')
COM_ASSUMIDO = ('execucoes', 'chegadas', 'confirmacoes_presenca', 'chamados',
                'movimentos_estoque', 'pedidos_insumo')
# O aviso do público tem três momentos, e cada um pode ser de um turno.
DO_AVISO = ('atendida_assumido_id', 'decisao_assumido_id', 'resolvida_assumido_id')
# tabela → as colunas novas dela (para a quarentena e a devolução).
COLUNAS = {
    'rotas': ('roteiro_id',),
    'rota_itens': ('roteiro_item_id',),
    'rota_escalas': ('funcionario_id',),
    'tarefas_dia': ('funcionario_id',),
    **{tabela: ('assumido_id',) for tabela in COM_ASSUMIDO},
    'ocorrencias_publicas': DO_AVISO,
}


def _com_valor(colunas):
    """O filtro das linhas que têm algo nas colunas novas."""
    return ' OR '.join(f'{col} IS NOT NULL' for col in colunas)

# O nome do turno dentro do nome da rota ("Limpeza - 2º Turno" → "Limpeza").
_TURNO_NO_NOME = re.compile(
    r'(?<!\w)(?:(?:[1-4]\s*[ºo°.]?|primeiro|segundo|terceiro)\s*turno|turno\s*[1-4a-c]|'
    r'turno\s+da\s+(?:manh[ãa]|tarde|noite)|manh[ãa]|tarde|noite|noturno|diurno|'
    r'matutino|vespertino)(?!\w)', re.IGNORECASE)


def _nome_do_modelo(nome, turno):
    limpo = nome or ''
    if turno and turno.strip():
        limpo = re.sub(r'(?<!\w)' + re.escape(turno.strip()) + r'(?!\w)', ' ', limpo,
                       flags=re.IGNORECASE)
    limpo = _TURNO_NO_NOME.sub(' ', limpo)
    limpo = re.sub(r'\(\s*\)', ' ', limpo)
    limpo = re.sub(r'\s+', ' ', limpo).strip(' -–—·|/,:')
    return limpo or (nome or 'Rota').strip()


def _t(nome, *colunas):
    return sa.Table(nome, sa.MetaData(), sa.Column('id', sa.Integer, primary_key=True),
                    *[sa.Column(c) for c in colunas])


def _um_modelo_por_conjunto_de_areas(bind):
    """Cada rota sem modelo ganha um; as da mesma operação com as mesmas
    áreas e checklists dividem o mesmo. Só ESCREVE nas colunas novas."""
    roteiros = _t('roteiros', 'client_id', 'nome', 'observacoes', 'is_active', 'created_at')
    itens_t = _t('roteiro_itens', 'roteiro_id', 'ponto_id', 'modelo_id', 'ordem',
                 'tempo_previsto_min', 'is_active')
    rotas = bind.execute(sa.text(
        'SELECT id, client_id, nome, turno, is_active FROM rotas '
        'WHERE roteiro_id IS NULL ORDER BY client_id, id')).fetchall()
    if not rotas:
        return
    itens = {}
    for i in bind.execute(sa.text(
            'SELECT id, rota_id, ponto_id, modelo_id, ordem, tempo_previsto_min '
            'FROM rota_itens WHERE is_active ORDER BY rota_id, ordem, id')).fetchall():
        itens.setdefault(i.rota_id, []).append(i)
    grupos = {}
    for r in rotas:
        areas = tuple(sorted((i.ponto_id, i.modelo_id) for i in itens.get(r.id, [])))
        chave = (r.client_id, areas) if areas else (r.client_id, ('rota', r.id))
        grupos.setdefault(chave, []).append(r)
    usados = {}
    for r in bind.execute(sa.text('SELECT client_id, nome FROM roteiros')).fetchall():
        usados.setdefault(r.client_id, set()).add(r.nome.lower())
    for (client_id, _areas), do_grupo in grupos.items():
        # O modelo sai da rota em uso mais antiga (ou, sem nenhuma, da mais antiga).
        base_rota = sorted(do_grupo, key=lambda r: (not r.is_active, r.id))[0]
        nome_base = _nome_do_modelo(base_rota.nome, base_rota.turno)[:140]
        nomes = usados.setdefault(client_id, set())
        nome, n = nome_base, 2
        while nome.lower() in nomes:
            nome, n = f'{nome_base} ({n})', n + 1
        nomes.add(nome.lower())
        roteiro_id = bind.execute(roteiros.insert().values(
            client_id=client_id, nome=nome, observacoes=None,
            is_active=any(r.is_active for r in do_grupo),
            created_at=sa.func.now())).inserted_primary_key[0]
        areas_do_modelo = {}                  # (ponto, checklist) → [ids, na ordem]
        for ordem, i in enumerate(itens.get(base_rota.id, [])):
            item_id = bind.execute(itens_t.insert().values(
                roteiro_id=roteiro_id, ponto_id=i.ponto_id, modelo_id=i.modelo_id,
                ordem=i.ordem if i.ordem is not None else ordem,
                tempo_previsto_min=i.tempo_previsto_min,
                is_active=True)).inserted_primary_key[0]
            areas_do_modelo.setdefault((i.ponto_id, i.modelo_id), []).append(item_id)
        for r in do_grupo:
            bind.execute(sa.text('UPDATE rotas SET roteiro_id = :m WHERE id = :r'),
                         {'m': roteiro_id, 'r': r.id})
            vistas = {}
            for i in itens.get(r.id, []):
                chave = (i.ponto_id, i.modelo_id)
                k = vistas.get(chave, 0)
                vistas[chave] = k + 1
                bind.execute(sa.text(
                    'UPDATE rota_itens SET roteiro_item_id = :m WHERE id = :i'),
                    {'m': areas_do_modelo[chave][k], 'i': i.id})


def upgrade():
    op.create_table(
        'roteiros',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('client_id', sa.Integer(), nullable=False),
        sa.Column('nome', sa.String(length=150), nullable=False),
        sa.Column('observacoes', sa.Text(), nullable=True),
        sa.Column('origem_id', sa.Integer(), nullable=True),
        sa.Column('is_active', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['client_id'], ['clients.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['origem_id'], ['roteiros.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('client_id', 'nome', name='uq_roteiros_local_nome'))
    with op.batch_alter_table('roteiros', schema=None) as b:
        b.create_index(b.f('ix_roteiros_client_id'), ['client_id'], unique=False)

    op.create_table(
        'roteiro_itens',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('roteiro_id', sa.Integer(), nullable=False),
        sa.Column('ponto_id', sa.Integer(), nullable=False),
        sa.Column('modelo_id', sa.Integer(), nullable=False),
        sa.Column('ordem', sa.Integer(), nullable=False),
        sa.Column('tempo_previsto_min', sa.Integer(), nullable=True),
        sa.Column('is_active', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.ForeignKeyConstraint(['roteiro_id'], ['roteiros.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['ponto_id'], ['pontos_inspecao.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['modelo_id'], ['checklist_modelos.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'))
    with op.batch_alter_table('roteiro_itens', schema=None) as b:
        b.create_index(b.f('ix_roteiro_itens_roteiro_id'), ['roteiro_id'], unique=False)

    op.create_table(
        'turnos_assumidos',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('client_id', sa.Integer(), nullable=False),
        sa.Column('funcionario_id', sa.Integer(), nullable=True),
        sa.Column('pessoa_id', sa.Integer(), nullable=True),
        sa.Column('rota_id', sa.Integer(), nullable=True),
        sa.Column('assumido_em', sa.DateTime(), nullable=False),
        sa.Column('encerrado_em', sa.DateTime(), nullable=True),
        sa.CheckConstraint('funcionario_id IS NOT NULL OR pessoa_id IS NOT NULL',
                           name='ck_turnos_assumidos_quem'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['client_id'], ['clients.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['funcionario_id'], ['funcionarios.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['pessoa_id'], ['users.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['rota_id'], ['rotas.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'))
    with op.batch_alter_table('turnos_assumidos', schema=None) as b:
        for col in ('user_id', 'client_id', 'funcionario_id', 'rota_id'):
            b.create_index(b.f(f'ix_turnos_assumidos_{col}'), [col], unique=False)

    with op.batch_alter_table('rotas', schema=None) as b:
        b.add_column(sa.Column('roteiro_id', sa.Integer(), nullable=True))
        b.create_index(b.f('ix_rotas_roteiro_id'), ['roteiro_id'], unique=False)
        b.create_foreign_key('fk_rotas_roteiro_id', 'roteiros', ['roteiro_id'], ['id'],
                             ondelete='RESTRICT')
    with op.batch_alter_table('rota_itens', schema=None) as b:
        b.add_column(sa.Column('roteiro_item_id', sa.Integer(), nullable=True))
        b.create_index(b.f('ix_rota_itens_roteiro_item_id'), ['roteiro_item_id'], unique=False)
        b.create_foreign_key('fk_rota_itens_roteiro_item_id', 'roteiro_itens',
                             ['roteiro_item_id'], ['id'], ondelete='RESTRICT')
    with op.batch_alter_table('rota_escalas', schema=None) as b:
        b.add_column(sa.Column('funcionario_id', sa.Integer(), nullable=True))
        b.create_index(b.f('ix_rota_escalas_funcionario_id'), ['funcionario_id'], unique=False)
        b.create_foreign_key('fk_rota_escalas_funcionario_id', 'funcionarios',
                             ['funcionario_id'], ['id'], ondelete='RESTRICT')
        b.alter_column('user_id', existing_type=sa.Integer(), nullable=True)
        b.create_check_constraint('ck_rota_escalas_quem',
                                  'user_id IS NOT NULL OR funcionario_id IS NOT NULL')
    with op.batch_alter_table('tarefas_dia', schema=None) as b:
        b.add_column(sa.Column('funcionario_id', sa.Integer(), nullable=True))
        b.create_index(b.f('ix_tarefas_dia_funcionario_id'), ['funcionario_id'], unique=False)
        b.create_foreign_key('fk_tarefas_dia_funcionario_id', 'funcionarios',
                             ['funcionario_id'], ['id'], ondelete='RESTRICT')
    for tabela in COM_ASSUMIDO:
        with op.batch_alter_table(tabela, schema=None) as b:
            b.add_column(sa.Column('assumido_id', sa.Integer(), nullable=True))
            b.create_index(b.f(f'ix_{tabela}_assumido_id'), ['assumido_id'], unique=False)
            b.create_foreign_key(f'fk_{tabela}_assumido_id', 'turnos_assumidos',
                                 ['assumido_id'], ['id'], ondelete='RESTRICT')
            if tabela == 'chegadas':
                b.drop_constraint('uq_chegadas_pessoa_local_dia', type_='unique')
    with op.batch_alter_table('ocorrencias_publicas', schema=None) as b:
        for col in DO_AVISO:
            b.add_column(sa.Column(col, sa.Integer(), nullable=True))
            b.create_index(b.f(f'ix_ocorrencias_publicas_{col}'), [col], unique=False)
            b.create_foreign_key(f'fk_ocorrencias_publicas_{col}', 'turnos_assumidos',
                                 [col], ['id'], ondelete='RESTRICT')
    # Os índices parciais entram DEPOIS do lote: no SQLite o lote refaz a
    # tabela e perderia o filtro deles.
    op.create_index('uq_chegadas_pessoa_local_dia', 'chegadas',
                    ['user_id', 'client_id', 'data'], unique=True,
                    postgresql_where=sa.text('assumido_id IS NULL'),
                    sqlite_where=sa.text('assumido_id IS NULL'))
    op.create_index('uq_chegadas_assumido_dia', 'chegadas',
                    ['assumido_id', 'client_id', 'data'], unique=True,
                    postgresql_where=sa.text('assumido_id IS NOT NULL'),
                    sqlite_where=sa.text('assumido_id IS NOT NULL'))

    # O que uma volta anterior guardou volta primeiro: as tabelas, depois as
    # colunas, depois as linhas que a volta teve de tirar.
    for tabela in TABELAS:
        restaurar_tabela(op, tabela, revision)
    bind = op.get_bind()
    nomes = sa.inspect(bind).get_table_names()
    for tabela, colunas in COLUNAS.items():
        q = nome_quarentena(tabela, revision)
        if q not in nomes:
            continue
        for col in colunas:
            bind.execute(sa.text(
                f'UPDATE {tabela} SET {col} = (SELECT x.{col} FROM {q} x WHERE x.id = {tabela}.id) '
                f'WHERE id IN (SELECT id FROM {q})'))
    for tabela in ('rota_escalas', 'chegadas'):
        restaurar_da_quarentena(op, tabela, revision)
        if bind.dialect.name == 'postgresql':
            bind.execute(sa.text(
                f"SELECT setval(pg_get_serial_sequence('{tabela}', 'id'), "
                f'(SELECT COALESCE(MAX(id), 1) FROM {tabela}))'))

    _um_modelo_por_conjunto_de_areas(bind)


def downgrade():
    bind = op.get_bind()
    nomes = sa.inspect(bind).get_table_names()
    for tabela, colunas in COLUNAS.items():
        filtro = _com_valor(colunas)
        # A linha que já não tem valor na coluna nova não pode voltar com o
        # valor de uma volta antiga: só a cópia velha sai da quarentena.
        q = nome_quarentena(tabela, revision)
        if q in nomes:
            bind.execute(sa.text(
                f'DELETE FROM {q} WHERE id IN (SELECT id FROM {tabela} WHERE NOT ({filtro}))'))
        quarentenar_tabela(op, tabela, revision, onde=filtro)
    for tabela in TABELAS:
        quarentenar_tabela(op, tabela, revision)

    # O que o desenho antigo não aceita (já guardado acima).
    bind.execute(sa.text('DELETE FROM rota_escalas WHERE user_id IS NULL'))
    bind.execute(sa.text(
        'DELETE FROM chegadas WHERE assumido_id IS NOT NULL AND id NOT IN ('
        ' SELECT MIN(c.id) FROM chegadas c WHERE NOT EXISTS ('
        '   SELECT 1 FROM chegadas s WHERE s.assumido_id IS NULL AND s.user_id = c.user_id '
        '   AND s.client_id = c.client_id AND s.data = c.data)'
        ' GROUP BY c.user_id, c.client_id, c.data)'))

    op.drop_index('uq_chegadas_assumido_dia', table_name='chegadas')
    op.drop_index('uq_chegadas_pessoa_local_dia', table_name='chegadas')
    for tabela in COM_ASSUMIDO:
        with op.batch_alter_table(tabela, schema=None) as b:
            b.drop_index(b.f(f'ix_{tabela}_assumido_id'))
            b.drop_constraint(f'fk_{tabela}_assumido_id', type_='foreignkey')
            b.drop_column('assumido_id')
            if tabela == 'chegadas':
                b.create_unique_constraint('uq_chegadas_pessoa_local_dia',
                                           ['user_id', 'client_id', 'data'])
    with op.batch_alter_table('ocorrencias_publicas', schema=None) as b:
        for col in DO_AVISO:
            b.drop_index(b.f(f'ix_ocorrencias_publicas_{col}'))
            b.drop_constraint(f'fk_ocorrencias_publicas_{col}', type_='foreignkey')
            b.drop_column(col)
    with op.batch_alter_table('tarefas_dia', schema=None) as b:
        b.drop_index(b.f('ix_tarefas_dia_funcionario_id'))
        b.drop_constraint('fk_tarefas_dia_funcionario_id', type_='foreignkey')
        b.drop_column('funcionario_id')
    with op.batch_alter_table('rota_escalas', schema=None) as b:
        b.drop_constraint('ck_rota_escalas_quem', type_='check')
        b.alter_column('user_id', existing_type=sa.Integer(), nullable=False)
        b.drop_index(b.f('ix_rota_escalas_funcionario_id'))
        b.drop_constraint('fk_rota_escalas_funcionario_id', type_='foreignkey')
        b.drop_column('funcionario_id')
    with op.batch_alter_table('rota_itens', schema=None) as b:
        b.drop_index(b.f('ix_rota_itens_roteiro_item_id'))
        b.drop_constraint('fk_rota_itens_roteiro_item_id', type_='foreignkey')
        b.drop_column('roteiro_item_id')
    with op.batch_alter_table('rotas', schema=None) as b:
        b.drop_index(b.f('ix_rotas_roteiro_id'))
        b.drop_constraint('fk_rotas_roteiro_id', type_='foreignkey')
        b.drop_column('roteiro_id')

    with op.batch_alter_table('turnos_assumidos', schema=None) as b:
        for col in ('user_id', 'client_id', 'funcionario_id', 'rota_id'):
            b.drop_index(b.f(f'ix_turnos_assumidos_{col}'))
    op.drop_table('turnos_assumidos')
    with op.batch_alter_table('roteiro_itens', schema=None) as b:
        b.drop_index(b.f('ix_roteiro_itens_roteiro_id'))
    op.drop_table('roteiro_itens')
    with op.batch_alter_table('roteiros', schema=None) as b:
        b.drop_index(b.f('ix_roteiros_client_id'))
    op.drop_table('roteiros')
