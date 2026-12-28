"""Rotas e checklists — o dia da Ana, da Mariana e de cada posto (Fase 4A).

    Ponto (QR, Fase 1)
      │
    Modelo de checklist ── Versão publicada (não muda depois de publicada)
      │
    Rota (do LOCAL + turno) ── Itens: ponto + modelo + horários ou frequência
      │                        Escala: quem executa, em que dias
      ▼  agendador
    Tarefa do dia (uma por horário previsto) ──► Execução (QR + respostas + fotos)

Decisões que este arquivo segue (MODELO_ROTAS, R1 a R7; D49, D51 a D53):

* A rota pertence ao local e ao turno; a pessoa é ESCALADA nela. Trocar a
  pessoa não refaz a rota.
* O modelo de checklist vem de uma biblioteca da Trino (``client_id`` nulo)
  e é COPIADO para o local, que ajusta sem afetar os outros.
* Mudar o checklist publica a versão seguinte; a tarefa guarda a versão do
  dia em que foi gerada, e a execução mostra as perguntas da época.
* A execução não se edita. Correção é um registro à parte, com motivo.
* Sem sinal vale o horário do aparelho, marcado "feito sem sinal" (R4).
"""
import json
from datetime import datetime, timedelta
from types import SimpleNamespace

from facilities.extensions import db

# ── Tipos de pergunta do checklist ────────────────────────────────────────
TIPOS_DE_ITEM = {
    'sim_nao': 'Sim ou não',
    'conforme': 'Conforme ou não conforme',
    'numero': 'Número (com faixa aceitável, se quiser)',
    'texto': 'Texto curto',
    'escolha': 'Escolha de uma lista',
    'data_hora': 'Data e hora',
}

# ── Situações da tarefa do dia ────────────────────────────────────────────
PREVISTA = 'prevista'
CONCLUIDA_NO_PRAZO = 'concluida_no_prazo'
CONCLUIDA_COM_ATRASO = 'concluida_com_atraso'
NAO_REALIZADA = 'nao_realizada'
PERDIDA = 'perdida'
SITUACOES = {
    PREVISTA: 'Prevista',
    'no_horario': 'No horário',
    'atrasada': 'Atrasada',
    CONCLUIDA_NO_PRAZO: 'Concluída no prazo',
    CONCLUIDA_COM_ATRASO: 'Concluída com atraso',
    NAO_REALIZADA: 'Não realizada',
    PERDIDA: 'Perdida',
}
ENCERRADAS = (CONCLUIDA_NO_PRAZO, CONCLUIDA_COM_ATRASO, NAO_REALIZADA, PERDIDA)

TOLERANCIA_PADRAO_MIN = 15   # R3: 15 min, ajustável por rota

# Motivos de "não realizada" (R6: motivo obrigatório).
MOTIVOS_NAO_REALIZADA = {
    'interditado': 'Local interditado ou fechado',
    'falta_material': 'Falta de material',
    'equipamento': 'Equipamento quebrado',
    'acesso': 'Sem acesso ao local',
    'outro': 'Outro motivo',
}

# ── Bloco do técnico (decisões do dono, 22/10/2026) ───────────────────────
# A limpeza levou mais que o previsto (``rota_itens.tempo_previsto_min`` +
# TOLERANCIA_ATRASO_MIN): a pessoa diz o que aconteceu. 'outro' exige texto.
TOLERANCIA_ATRASO_MIN = 10
MOTIVOS_ATRASO = {
    'sujo_acima_do_normal': 'Local muito sujo / uso acima do normal',
    'faltou_material': 'Faltou material e fui buscar',
    'chamado_no_meio': 'Fui chamado para outra coisa no meio',
    'equipamento': 'Equipamento com problema',
    'tempo_curto': 'O tempo previsto está curto',
    'outro': 'Outro',
}
# Um item do checklist que NÃO foi feito (resposta 'nao_feito'): vira não
# conformidade com o motivo; 'faltou_material' com material abre pedido de
# insumo; 'equipamento' entra no chamado da execução. 'outro' exige texto.
RESPOSTA_NAO_FEITO = 'nao_feito'
MOTIVOS_NAO_FEITO = {
    'faltou_material': 'Faltou material',
    'equipamento': 'Equipamento com problema',
    'sem_acesso': 'Sem acesso (fechado, ocupado)',
    'outro': 'Outro',
}

# Troca de área (decisões do dono, 27/10/2026): o técnico vai a outra área
# antes da ordem da rota — adianta uma área da rota (a tarefa fica concluída)
# ou limpa uma área fora da rota (atividade extra). O app pergunta o motivo.
# 'outro' exige texto.
MOTIVOS_TROCA = {
    'pedido_gestao': 'Pedido da gestão',
    'pedido_cliente': 'Pedido do cliente',
    'area_mais_suja': 'Área mais suja, precisa adiantar',
    'outro': 'Outro',
}


class ChecklistModelo(db.Model):
    __tablename__ = 'checklist_modelos'
    id = db.Column(db.Integer, primary_key=True)
    # Nulo = biblioteca da Trino (só o administrador mexe); preenchido = do local.
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id', ondelete='RESTRICT'),
                          nullable=True, index=True)
    nome = db.Column(db.String(150), nullable=False)
    descricao = db.Column(db.Text)            # o procedimento (POP), mostrado no QR
    exige_foto_antes = db.Column(db.Boolean, default=False, nullable=False)
    exige_foto_depois = db.Column(db.Boolean, default=False, nullable=False)
    # De qual modelo da biblioteca este foi copiado (só para a tela dizer).
    # (Sem RESTRICT de propósito: chave para a própria tabela; o padrão do
    # banco já recusa apagar a origem de uma cópia.)
    origem_id = db.Column(db.Integer, db.ForeignKey('checklist_modelos.id'), nullable=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    local = db.relationship('Client')
    versoes = db.relationship('ChecklistVersao', backref='modelo',
                              order_by='ChecklistVersao.numero')

    @property
    def versao_atual(self):
        return self.versoes[-1] if self.versoes else None


class ChecklistDocumento(db.Model):
    """O POP ou a FIT do checklist (PDF, Excel, Word ou imagem), guardado
    para consulta. O RESUMO que o ASG lê no celular é o procedimento do
    checklist (``ChecklistModelo.descricao``), escrito pela gestão (decisão do
    dono, 18/10/2026). Trocar o documento não apaga o antigo: ele sai de uso
    (``is_active``) e fica no histórico."""
    __tablename__ = 'checklist_documentos'
    id = db.Column(db.Integer, primary_key=True)
    modelo_id = db.Column(db.Integer, db.ForeignKey('checklist_modelos.id', ondelete='RESTRICT'),
                          nullable=False, index=True)
    nome = db.Column(db.String(200), nullable=False)
    mime = db.Column(db.String(100))
    tamanho = db.Column(db.Integer)
    storage_key = db.Column(db.String(300), nullable=False)
    # O cliente só vê o documento que a gestão marcar (é know-how da Trino).
    visivel_cliente = db.Column(db.Boolean, default=False, nullable=False,
                                server_default=db.false())
    is_active = db.Column(db.Boolean, default=True, nullable=False, server_default=db.true())
    enviado_por = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'))
    enviado_em = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    modelo = db.relationship('ChecklistModelo', backref=db.backref(
        'documentos', order_by='ChecklistDocumento.id'))


class ChecklistVersao(db.Model):
    """Uma versão PUBLICADA: as perguntas daquele momento. Não se edita."""
    __tablename__ = 'checklist_versoes'
    id = db.Column(db.Integer, primary_key=True)
    modelo_id = db.Column(db.Integer, db.ForeignKey('checklist_modelos.id',
                                                    ondelete='RESTRICT'),
                          nullable=False, index=True)
    numero = db.Column(db.Integer, nullable=False)
    itens_json = db.Column(db.Text, nullable=False, default='[]')
    exige_foto_antes = db.Column(db.Boolean, default=False, nullable=False)
    exige_foto_depois = db.Column(db.Boolean, default=False, nullable=False)
    # Plano de limpeza (22/10/2026): o material usado e o EPI da atividade,
    # como a planilha do cliente lista. Ficam na VERSÃO, congelados com a
    # execução: a tela do técnico mostra o que valia no dia.
    materiais = db.Column(db.Text)
    epi = db.Column(db.Text)
    publicada_em = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    publicada_por = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                              nullable=True)

    __table_args__ = (db.UniqueConstraint('modelo_id', 'numero',
                                          name='uq_checklist_versoes_modelo_numero'),)


class Roteiro(db.Model):
    """A rota MODELO de uma operação (regra do dono, 28/12/2026): as áreas com
    QR e o checklist de cada uma, uma vez só. Cada ``Rota`` ligada a ele é um
    TURNO: com horário, responsável e registros próprios."""
    __tablename__ = 'roteiros'
    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id', ondelete='RESTRICT'),
                          nullable=False, index=True)
    nome = db.Column(db.String(150), nullable=False)
    observacoes = db.Column(db.Text)
    # De qual rota modelo (de outra operação) esta foi copiada. Só informa:
    # editar a cópia não mexe na origem.
    origem_id = db.Column(db.Integer, db.ForeignKey('roteiros.id', ondelete='RESTRICT'),
                          nullable=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False, server_default=db.true())
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    local = db.relationship('Client')
    itens = db.relationship('RoteiroItem', backref='roteiro', order_by='RoteiroItem.ordem')
    turnos = db.relationship('Rota', backref='roteiro', order_by='Rota.hora_inicio')

    __table_args__ = (db.UniqueConstraint('client_id', 'nome', name='uq_roteiros_local_nome'),)


class RoteiroItem(db.Model):
    """Uma área da rota modelo: o ponto com QR e o checklist. Os horários são
    de cada turno (``RotaItem``)."""
    __tablename__ = 'roteiro_itens'
    id = db.Column(db.Integer, primary_key=True)
    roteiro_id = db.Column(db.Integer, db.ForeignKey('roteiros.id', ondelete='RESTRICT'),
                           nullable=False, index=True)
    ponto_id = db.Column(db.Integer, db.ForeignKey('pontos_inspecao.id', ondelete='RESTRICT'),
                         nullable=False)
    modelo_id = db.Column(db.Integer, db.ForeignKey('checklist_modelos.id',
                                                    ondelete='RESTRICT'), nullable=False)
    ordem = db.Column(db.Integer, nullable=False, default=0)
    tempo_previsto_min = db.Column(db.Integer)
    is_active = db.Column(db.Boolean, default=True, nullable=False, server_default=db.true())

    ponto = db.relationship('PontoInspecao')
    modelo = db.relationship('ChecklistModelo')


class Rota(db.Model):
    """Um TURNO de uma rota modelo (``roteiro``)."""
    __tablename__ = 'rotas'
    id = db.Column(db.Integer, primary_key=True)
    roteiro_id = db.Column(db.Integer, db.ForeignKey('roteiros.id', ondelete='RESTRICT'),
                           nullable=True, index=True)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id', ondelete='RESTRICT'),
                          nullable=False, index=True)
    nome = db.Column(db.String(150), nullable=False)
    turno = db.Column(db.String(50), nullable=False)       # "1º Turno", "Noturno"...
    hora_inicio = db.Column(db.Time, nullable=False)        # hora de Brasília
    hora_fim = db.Column(db.Time, nullable=False)           # menor que o início = vira o dia
    tolerancia_min = db.Column(db.Integer, nullable=False, default=TOLERANCIA_PADRAO_MIN)
    # Dias da semana em que a rota roda: "1234567" (1 = segunda ... 7 = domingo).
    dias_semana = db.Column(db.String(7), nullable=False, default='1234567')
    # Confirmação de presença em horário aleatório (D48, Q4): quantas por
    # turno (0 desliga) e quantos minutos a pessoa tem para responder.
    # Padrão DESLIGADO: só liga depois da validação de RH e jurídico (D48;
    # decisão do dono em 21/10/2026). O server_default fica em '2' para não
    # exigir migração; linhas novas sempre passam pelo default do modelo.
    presencas_por_turno = db.Column(db.Integer, nullable=False, default=0,
                                    server_default='2')
    presenca_prazo_min = db.Column(db.Integer, nullable=False, default=10,
                                   server_default='10')
    # Plano de limpeza (22/10/2026): o intervalo (almoço, ceia) dentro do
    # turno — o agendador não põe tarefa nele — e as observações do plano
    # (ex.: a regra das gaiolas), mostradas na tela da rota.
    intervalo_inicio = db.Column(db.Time)
    intervalo_fim = db.Column(db.Time)
    observacoes = db.Column(db.Text)
    # Feriados (decisão do dono, 23/10/2026): cada rota diz se funciona em
    # feriado. Desligada, não gera tarefa no feriado nacional nem no do local
    # (``rotas/feriados.py``). Padrão: funciona (como era antes).
    funciona_em_feriado = db.Column(db.Boolean, default=True, nullable=False,
                                    server_default=db.true())
    # Quando a gestão mudou a rota pela última vez (tela). O agendador não
    # cria tarefa cujo horário já tinha passado nesse momento: mudar a rota às
    # 14h não faz nascer atrasada a tarefa das 8h (``servico.replanejar``).
    vale_a_partir = db.Column(db.DateTime)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    local = db.relationship('Client')
    itens = db.relationship('RotaItem', backref='rota', order_by='RotaItem.ordem')
    escalas = db.relationship('RotaEscala', backref='rota', order_by='RotaEscala.id')

    __table_args__ = (db.UniqueConstraint('client_id', 'nome', name='uq_rotas_local_nome'),)


class RotaItem(db.Model):
    """Uma atividade da rota: um modelo de checklist num ponto, com horário."""
    __tablename__ = 'rota_itens'
    id = db.Column(db.Integer, primary_key=True)
    rota_id = db.Column(db.Integer, db.ForeignKey('rotas.id', ondelete='RESTRICT'),
                        nullable=False, index=True)
    ponto_id = db.Column(db.Integer, db.ForeignKey('pontos_inspecao.id', ondelete='RESTRICT'),
                         nullable=False, index=True)
    modelo_id = db.Column(db.Integer, db.ForeignKey('checklist_modelos.id',
                                                    ondelete='RESTRICT'), nullable=False)
    ordem = db.Column(db.Integer, nullable=False, default=0)
    # A área da rota modelo de que esta atividade é o turno.
    roteiro_item_id = db.Column(db.Integer, db.ForeignKey('roteiro_itens.id',
                                                          ondelete='RESTRICT'),
                                nullable=True, index=True)
    # Horários fixos ("07:00,09:00,11:00") e/ou frequência (a cada N minutos,
    # do início ao fim do turno). Os dois podem conviver (R3).
    horarios = db.Column(db.String(300))
    frequencia_min = db.Column(db.Integer)
    # Minutos para executar o checklist neste ponto (1 a 480; vazio = sem
    # controle de tempo). Acima disto + TOLERANCIA_ATRASO_MIN, a execução
    # pede o motivo do atraso.
    tempo_previsto_min = db.Column(db.Integer)
    # Plano de limpeza (22/10/2026): vazio = todos os dias da rota; preenchido
    # ("12345") = só nesses dias (subconjunto dos dias da rota). E os horários
    # diferentes de um dia específico, em JSON {"6": "07:00, 09:30"}: nesse
    # dia valem SÓ estes; nos outros vale ``horarios``.
    dias_semana = db.Column(db.String(7))
    horarios_por_dia = db.Column(db.Text)
    is_active = db.Column(db.Boolean, default=True, nullable=False)

    ponto = db.relationship('PontoInspecao')
    modelo = db.relationship('ChecklistModelo')

    @property
    def horarios_por_dia_dict(self):
        try:
            d = json.loads(self.horarios_por_dia or '{}')
        except ValueError:
            return {}
        return d if isinstance(d, dict) else {}


class RotaModelo(db.Model):
    """Rota pronta da biblioteca da Trino (pedido do dono, 19/10/2026): um
    pacote por tipo de local — ambientes, checklist e horários — que a gestão
    APLICA num local (``rotas/rotas_prontas.py``). O administrador edita na
    tela; aplicar cria uma rota comum no local, que não muda se o modelo
    mudar depois."""
    __tablename__ = 'rota_modelos'
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(150), nullable=False, unique=True)
    segmento = db.Column(db.String(60), nullable=False, default='Outro')
    descricao = db.Column(db.Text)
    turno = db.Column(db.String(50), nullable=False)
    hora_inicio = db.Column(db.Time, nullable=False)
    hora_fim = db.Column(db.Time, nullable=False)
    tolerancia_min = db.Column(db.Integer, nullable=False, default=TOLERANCIA_PADRAO_MIN)
    dias_semana = db.Column(db.String(7), nullable=False, default='12345')
    is_active = db.Column(db.Boolean, default=True, nullable=False, server_default=db.true())
    atualizado_em = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    itens = db.relationship('RotaModeloItem', backref='rota_modelo',
                            order_by='RotaModeloItem.ordem', cascade='all, delete-orphan')


class RotaModeloItem(db.Model):
    """Uma linha da rota pronta: em que setor e ambiente, com qual checklist
    da biblioteca, em que horários e quantos ambientes iguais (ex.: 2
    banheiros masculinos)."""
    __tablename__ = 'rota_modelo_itens'
    id = db.Column(db.Integer, primary_key=True)
    rota_modelo_id = db.Column(db.Integer, db.ForeignKey('rota_modelos.id', ondelete='CASCADE'),
                               nullable=False, index=True)
    ordem = db.Column(db.Integer, nullable=False, default=0)
    setor = db.Column(db.String(120), nullable=False)
    ambiente = db.Column(db.String(120), nullable=False)
    checklist_id = db.Column(db.Integer, db.ForeignKey('checklist_modelos.id',
                                                       ondelete='RESTRICT'), nullable=False)
    horarios = db.Column(db.String(300), nullable=False)
    quantidade = db.Column(db.Integer, nullable=False, default=1, server_default='1')
    # Tempo previsto (minutos) que ``aplicar`` copia para cada item da rota.
    tempo_previsto_min = db.Column(db.Integer)

    checklist = db.relationship('ChecklistModelo')


class RotaEscala(db.Model):
    """Quem executa a rota, em que dias, de quando a quando."""
    __tablename__ = 'rota_escalas'
    id = db.Column(db.Integer, primary_key=True)
    rota_id = db.Column(db.Integer, db.ForeignKey('rotas.id', ondelete='RESTRICT'),
                        nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                        nullable=True, index=True)
    # Quem não tem acesso próprio (ASG): a pessoa da equipe.
    funcionario_id = db.Column(db.Integer, db.ForeignKey('funcionarios.id',
                                                         ondelete='RESTRICT'),
                               nullable=True, index=True)
    dias_semana = db.Column(db.String(7), nullable=False, default='12345')
    data_inicio = db.Column(db.Date, nullable=False)
    data_fim = db.Column(db.Date, nullable=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    pessoa = db.relationship('User')
    funcionario = db.relationship('Funcionario')

    __table_args__ = (db.CheckConstraint(
        'user_id IS NOT NULL OR funcionario_id IS NOT NULL', name='ck_rota_escalas_quem'),)

    @property
    def nome(self):
        if self.pessoa is not None:
            return self.pessoa.name
        return self.funcionario.nome if self.funcionario is not None else ''

    @property
    def quem(self):
        """``(user_id, funcionario_id)`` de quem está nesta linha da escala,
        se a pessoa ainda vale; senão None. O ASG sem acesso próprio vem só com
        o ``funcionario_id``; se o acesso dele for ligado depois, a escala já
        passa a apontar para o login."""
        if self.user_id is not None:
            p = self.pessoa
            return (p.id, self.funcionario_id) if p is not None and p.is_active else None
        f = self.funcionario
        if f is None or not f.is_active:
            return None
        u = f.usuario
        return (u.id if u is not None and u.is_active and not u.is_deleted else None, f.id)


def _autor(registro):
    if registro.assumido is not None:
        return registro.assumido.nome
    return registro.pessoa.name if registro.pessoa is not None else ''


def _quem_agiu(assumido, conta):
    """O nome de quem fez: quem operava o celular compartilhado ou a conta."""
    if assumido is not None:
        return assumido.nome
    return conta.name if conta is not None else None


class TurnoAssumido(db.Model):
    """Quem está operando o celular compartilhado do armazém (regra do dono,
    28/12/2026): a pessoa escolhe o nome e a rota/turno, sem sair do
    aplicativo. ``user_id`` é a conta já aberta no aparelho; o que for
    registrado depois aponta para esta linha."""
    __tablename__ = 'turnos_assumidos'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                        nullable=False, index=True)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id', ondelete='RESTRICT'),
                          nullable=False, index=True)
    funcionario_id = db.Column(db.Integer, db.ForeignKey('funcionarios.id',
                                                         ondelete='RESTRICT'),
                               nullable=True, index=True)
    # Quando quem assumiu tem acesso próprio e não está no cadastro da equipe.
    pessoa_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                          nullable=True)
    rota_id = db.Column(db.Integer, db.ForeignKey('rotas.id', ondelete='RESTRICT'),
                        nullable=True, index=True)
    assumido_em = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    encerrado_em = db.Column(db.DateTime, nullable=True)

    conta = db.relationship('User', foreign_keys=[user_id])
    pessoa = db.relationship('User', foreign_keys=[pessoa_id])
    funcionario = db.relationship('Funcionario')
    rota = db.relationship('Rota')
    local = db.relationship('Client')

    __table_args__ = (db.CheckConstraint(
        'funcionario_id IS NOT NULL OR pessoa_id IS NOT NULL',
        name='ck_turnos_assumidos_quem'),)

    @property
    def nome(self):
        if self.funcionario is not None:
            return self.funcionario.nome
        return self.pessoa.name if self.pessoa is not None else ''


class TarefaDia(db.Model):
    """Uma tarefa prevista: gerada pelo agendador, uma por horário."""
    __tablename__ = 'tarefas_dia'
    id = db.Column(db.Integer, primary_key=True)
    rota_id = db.Column(db.Integer, db.ForeignKey('rotas.id', ondelete='RESTRICT'),
                        nullable=False, index=True)
    rota_item_id = db.Column(db.Integer, db.ForeignKey('rota_itens.id', ondelete='RESTRICT'),
                             nullable=False)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id', ondelete='RESTRICT'),
                          nullable=False, index=True)
    ponto_id = db.Column(db.Integer, db.ForeignKey('pontos_inspecao.id', ondelete='RESTRICT'),
                         nullable=False, index=True)
    versao_id = db.Column(db.Integer, db.ForeignKey('checklist_versoes.id',
                                                    ondelete='RESTRICT'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                        nullable=True, index=True)       # a pessoa escalada (se houver)
    funcionario_id = db.Column(db.Integer, db.ForeignKey('funcionarios.id',
                                                         ondelete='RESTRICT'),
                               nullable=True, index=True)  # escalado sem acesso próprio
    data = db.Column(db.Date, nullable=False, index=True)   # o dia do TURNO, em Brasília
    previsto_para = db.Column(db.DateTime, nullable=False, index=True)   # UTC
    fim_do_turno = db.Column(db.DateTime, nullable=False)                # UTC
    tolerancia_min = db.Column(db.Integer, nullable=False, default=TOLERANCIA_PADRAO_MIN)
    status = db.Column(db.String(25), nullable=False, default=PREVISTA, index=True)
    motivo = db.Column(db.String(30))
    motivo_texto = db.Column(db.String(300))
    encerrada_em = db.Column(db.DateTime)
    encerrada_por = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                              nullable=True)
    chamado_id = db.Column(db.Integer, db.ForeignKey('chamados.id', ondelete='RESTRICT'),
                           nullable=True)
    # Quando o aviso "chegou a hora" foi mandado ao celular (Fase 4B).
    avisada_em = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    rota = db.relationship('Rota')
    item = db.relationship('RotaItem')
    ponto = db.relationship('PontoInspecao')
    versao = db.relationship('ChecklistVersao')
    pessoa = db.relationship('User', foreign_keys=[user_id])
    funcionario = db.relationship('Funcionario')

    __table_args__ = (
        # O agendador pode rodar quantas vezes quiser: um horário, uma tarefa.
        db.UniqueConstraint('rota_item_id', 'previsto_para', name='uq_tarefas_dia_item_hora'),
        db.Index('ix_tarefas_dia_local_data', 'client_id', 'data'),
    )

    @property
    def escalado_nome(self):
        """O nome de quem está escalado (com acesso próprio ou não), ou ''."""
        if self.pessoa is not None:
            return self.pessoa.name
        return self.funcionario.nome if self.funcionario is not None else ''


class Execucao(db.Model):
    """O que a pessoa fez num ponto: QR, respostas, fotos. Não se edita."""
    __tablename__ = 'execucoes'
    id = db.Column(db.Integer, primary_key=True)
    tarefa_id = db.Column(db.Integer, db.ForeignKey('tarefas_dia.id', ondelete='RESTRICT'),
                          nullable=True, index=True)     # nulo = atividade extra (D53)
    # Fase 5: o checklist de uma ordem de serviço preventiva.
    chamado_id = db.Column(db.Integer, db.ForeignKey('chamados.id', ondelete='RESTRICT'),
                           nullable=True, index=True)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id', ondelete='RESTRICT'),
                          nullable=False, index=True)
    ponto_id = db.Column(db.Integer, db.ForeignKey('pontos_inspecao.id', ondelete='RESTRICT'),
                         nullable=False, index=True)
    versao_id = db.Column(db.Integer, db.ForeignKey('checklist_versoes.id',
                                                    ondelete='RESTRICT'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                        nullable=False, index=True)
    # Celular compartilhado: quem estava operando (``TurnoAssumido``).
    assumido_id = db.Column(db.Integer, db.ForeignKey('turnos_assumidos.id',
                                                      ondelete='RESTRICT'),
                            nullable=True, index=True)
    extra = db.Column(db.Boolean, default=False, nullable=False)
    # Os horários: o QR lido, o começo e o fim (D52). Com sinal, os do
    # SERVIDOR; sem sinal, os do aparelho, com ``sem_sinal`` ligado (R4).
    lido_em = db.Column(db.DateTime, nullable=False)
    iniciada_em = db.Column(db.DateTime, nullable=False)
    concluida_em = db.Column(db.DateTime, nullable=False)
    sem_sinal = db.Column(db.Boolean, default=False, nullable=False)
    recebida_em = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    respostas_json = db.Column(db.Text, nullable=False, default='{}')
    observacao = db.Column(db.Text)
    # A marca do envio: o mesmo envio repetido (fila sem internet, clique
    # duplo, resposta perdida) devolve a mesma execução em vez de duplicar.
    envio_id = db.Column(db.String(64), nullable=False, unique=True)
    n_nao_conformes = db.Column(db.Integer, default=0, nullable=False)
    # Levou mais que o previsto: o motivo (MOTIVOS_ATRASO) e o texto de 'outro'.
    motivo_atraso = db.Column(db.String(40))
    motivo_atraso_texto = db.Column(db.String(300))
    # Troca de área (27/10/2026): por que a pessoa foi a esta área fora da
    # ordem da rota (MOTIVOS_TROCA) — tarefa adiantada ou atividade extra.
    motivo_troca = db.Column(db.String(30))
    motivo_troca_texto = db.Column(db.String(300))
    # GPS na leitura do QR (27/10/2026): só a SITUAÇÃO (``rotas.gps``), a
    # distância até o local e a precisão do celular — a coordenada da pessoa
    # não é guardada.
    gps_situacao = db.Column(db.String(20))
    gps_distancia_m = db.Column(db.Integer)
    gps_precisao_m = db.Column(db.Integer)

    tarefa = db.relationship('TarefaDia', backref='execucoes')
    assumido = db.relationship('TurnoAssumido')

    @property
    def autor_nome(self):
        """Quem fez: quem estava operando o celular compartilhado ou, sem
        isso, a conta que enviou."""
        return _autor(self)

    @property
    def adiantada(self):
        """Tarefa da rota feita antes da janela do horário (com motivo)."""
        t = self.tarefa
        return bool(t is not None and self.motivo_troca and
                    self.lido_em < t.previsto_para - timedelta(minutes=t.tolerancia_min))

    @property
    def duracao_min(self):
        """Minutos entre ler o QR e concluir (inteiro, nunca negativo)."""
        return max(0, int((self.concluida_em - self.lido_em).total_seconds() // 60))
    ponto = db.relationship('PontoInspecao')
    versao = db.relationship('ChecklistVersao')
    pessoa = db.relationship('User')
    fotos = db.relationship('ExecucaoFoto', backref='execucao', order_by='ExecucaoFoto.id')
    correcoes = db.relationship('ExecucaoCorrecao', backref='execucao',
                                order_by='ExecucaoCorrecao.id')


class ExecucaoFoto(db.Model):
    __tablename__ = 'execucao_fotos'
    id = db.Column(db.Integer, primary_key=True)
    execucao_id = db.Column(db.Integer, db.ForeignKey('execucoes.id', ondelete='RESTRICT'),
                            nullable=False, index=True)
    momento = db.Column(db.String(10), nullable=False)      # antes | depois | item
    item_codigo = db.Column(db.String(60))
    mime = db.Column(db.String(100))
    tamanho = db.Column(db.Integer)
    storage_key = db.Column(db.String(300), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class NaoConformidade(db.Model):
    """Um item do checklist que não ficou bom. Pode virar chamado (sem plano
    de ação: isso é do Intelligence, D35)."""
    __tablename__ = 'nao_conformidades'
    id = db.Column(db.Integer, primary_key=True)
    execucao_id = db.Column(db.Integer, db.ForeignKey('execucoes.id', ondelete='RESTRICT'),
                            nullable=False, index=True)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id', ondelete='RESTRICT'),
                          nullable=False, index=True)
    item_codigo = db.Column(db.String(60), nullable=False)
    item_texto = db.Column(db.String(300), nullable=False)
    resposta = db.Column(db.String(300))
    chamado_id = db.Column(db.Integer, db.ForeignKey('chamados.id', ondelete='RESTRICT'),
                           nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    execucao = db.relationship('Execucao', backref='nao_conformidades')


class ExecucaoCorrecao(db.Model):
    """Correção de uma execução: o que mudou, por quem, por quê. A execução
    original continua como estava."""
    __tablename__ = 'execucao_correcoes'
    id = db.Column(db.Integer, primary_key=True)
    execucao_id = db.Column(db.Integer, db.ForeignKey('execucoes.id', ondelete='RESTRICT'),
                            nullable=False, index=True)
    motivo = db.Column(db.String(500), nullable=False)
    respostas_antes_json = db.Column(db.Text, nullable=False)
    respostas_depois_json = db.Column(db.Text, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                        nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    autor = db.relationship('User')


class Feriado(db.Model):
    """Feriado de um LOCAL (estadual, municipal, ponto facultativo do
    cliente). Os nacionais não ficam aqui: saem de ``feriados.nacionais``,
    sempre iguais para todos."""
    __tablename__ = 'feriados'
    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id', ondelete='RESTRICT'),
                          nullable=False, index=True)
    data = db.Column(db.Date, nullable=False)
    nome = db.Column(db.String(80), nullable=False)
    criado_por = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'))
    criado_em = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (db.UniqueConstraint('client_id', 'data', name='uq_feriados_local_data'),)


class AgendadorExecucao(db.Model):
    """Cada rodada do agendador: quando, quanto gerou, se deu certo."""
    __tablename__ = 'agendador_execucoes'
    id = db.Column(db.Integer, primary_key=True)
    iniciada_em = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    concluida_em = db.Column(db.DateTime)
    origem = db.Column(db.String(20), nullable=False, default='comando')
    tarefas_geradas = db.Column(db.Integer, default=0, nullable=False)
    tarefas_perdidas = db.Column(db.Integer, default=0, nullable=False)
    ok = db.Column(db.Boolean, default=False, nullable=False)
    erro = db.Column(db.Text)


# ── Ocorrência do QR público (D47, Q1 a Q3) ───────────────────────────────
# Bloco do técnico (etapa 2): a pessoa só MARCA os itens do checklist do
# ponto ("Falta papel") sem escolher um tipo da lista — a ocorrência fica
# com este tipo e os itens marcados (``OcorrenciaPublica.itens``).
TIPO_ITENS_DO_CHECKLIST = 'itens'
# Teste 360-2: quem usou o banheiro ou a área PEDE A LIMPEZA com um toque,
# sem escolher problema nenhum. É uma ocorrência como as outras (fica aberta
# até a equipe concluir, com o mesmo acompanhamento), com tipo próprio para
# aparecer com o nome certo nas Demandas e ser contada no relatório.
TIPO_PEDIDO_DE_LIMPEZA = 'limpeza'
TIPOS_OCORRENCIA_PUBLICA = {
    'itens': 'Itens do checklist',
    'limpeza': 'Pedido de limpeza',
    'falta_papel': 'Falta papel',
    'falta_sabonete': 'Falta sabonete ou álcool',
    'sujo': 'Local sujo',
    'lixo': 'Lixeira cheia',
    'vazamento': 'Vazamento ou entupimento',
    'quebrado': 'Algo quebrado',
    'outro': 'Outro problema',
}
OCORRENCIA_ABERTA = 'aberta'
OCORRENCIA_EM_ATENDIMENTO = 'em_atendimento'
OCORRENCIA_RESOLVIDA = 'resolvida'
# Teste de estresse 2 (27/12/2026): o aviso antigo, sem prazo e sem
# responsável, que a gestão tira da fila no saneamento (``rotas/saneamento``).
# Não é "resolvido": fica gravado, fora das contas de prazo, e pode ser
# reaberto. É só um valor a mais desta coluna — o schema não muda.
OCORRENCIA_LEGADO = 'legado'
# Ciclo do cliente (28/12/2026): quem resolve (quem está na rota ou o
# encarregado) DECIDE o pedido — volta para limpar, ou diz que não será
# realizado neste momento. A segunda resposta encerra o pedido sem dizer que
# foi limpo: é mais um valor desta coluna, com o nome que o cliente lê.
OCORRENCIA_NAO_REALIZADA = 'nao_realizada'
# "Em aberto" é isto, e não "tudo o que não foi resolvido": o legado não
# espera ninguém, e o pedido recusado já teve a resposta dele.
OCORRENCIAS_EM_ABERTO = (OCORRENCIA_ABERTA, OCORRENCIA_EM_ATENDIMENTO)
SITUACOES_OCORRENCIA = {
    OCORRENCIA_ABERTA: 'Recebida',
    OCORRENCIA_EM_ATENDIMENTO: 'Em atendimento',
    OCORRENCIA_RESOLVIDA: 'Resolvida',
    OCORRENCIA_NAO_REALIZADA: 'Não será realizado neste momento',
    OCORRENCIA_LEGADO: 'Legado (encerrado sem atendimento)',
}
# A decisão de quem resolve, e o que o cliente lê em cada uma (a pessoa pode
# completar com um recado dela; sem recado, vale este texto).
DECISAO_VOLTAR = 'voltar'
DECISAO_NAO_AGORA = 'nao_agora'
DECISOES_OCORRENCIA = {
    DECISAO_VOLTAR: 'Voltar para limpar',
    DECISAO_NAO_AGORA: 'Não será realizado neste momento',
}
MENSAGEM_DA_DECISAO = {
    DECISAO_VOLTAR: 'A equipe vai voltar para limpar.',
    DECISAO_NAO_AGORA: 'O pedido não será realizado neste momento.',
}


class OcorrenciaPublica(db.Model):
    """O que qualquer pessoa no local abriu pelo QR, sem login.

    Não guarda dado de quem abriu: nem nome, nem contato. O acompanhamento é
    pelo link com o ``token`` (Q3), que só mostra a situação.
    """
    __tablename__ = 'ocorrencias_publicas'
    id = db.Column(db.Integer, primary_key=True)
    ponto_id = db.Column(db.Integer, db.ForeignKey('pontos_inspecao.id', ondelete='RESTRICT'),
                         nullable=False, index=True)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id', ondelete='RESTRICT'),
                          nullable=False, index=True)
    tipo = db.Column(db.String(20), nullable=False)
    texto = db.Column(db.String(300))
    foto_key = db.Column(db.String(300))
    foto_mime = db.Column(db.String(100))
    token = db.Column(db.String(40), nullable=False, unique=True)
    status = db.Column(db.String(20), nullable=False, default=OCORRENCIA_ABERTA, index=True)
    criada_em = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)
    prazo = db.Column(db.DateTime)                 # UTC; nulo = cliente sem prazo definido
    atendida_por = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                             nullable=True)
    atendida_em = db.Column(db.DateTime)
    resolvida_por = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                              nullable=True)
    resolvida_em = db.Column(db.DateTime)
    resolucao = db.Column(db.String(300))
    # Bloco do técnico (22/10/2026): os itens do checklist do ponto que quem
    # abriu marcou ("Falta papel", "Lixeira cheia"), como lista JSON de
    # códigos; e quem abriu, QUANDO estava logado (o cliente do portal). Sem
    # login continua anônimo: ``autor_id`` fica vazio.
    itens_json = db.Column(db.Text)
    autor_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                         nullable=True)
    # Reclamação e elogio (27/10/2026): quem cuida do ponto no dia recebe o
    # aviso como tarefa "Checar aviso" (o escalado; sem escalado, vazio e a
    # supervisão recebe). ``resumo``: os problemas marcados, com o texto da
    # época ("Lixeiras esvaziadas"), para a tela não depender do checklist
    # de hoje.
    responsavel_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                               nullable=True, index=True)
    resumo = db.Column(db.String(300))
    # Ciclo do cliente (28/12/2026): a decisão de quem resolve
    # (``DECISOES_OCORRENCIA``), quem decidiu e quando, e o recado que o
    # cliente lê no acompanhamento público (``mensagem_cliente``) — o da
    # decisão e, ao fechar, o do fechamento.
    decisao = db.Column(db.String(20))
    decisao_em = db.Column(db.DateTime)
    decisao_por = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                            nullable=True)
    mensagem_cliente = db.Column(db.String(300))
    # Celular compartilhado: quem estava operando quando o aviso foi pego,
    # decidido e concluído (cada passo pode ser de um turno).
    atendida_assumido_id = db.Column(db.Integer, db.ForeignKey('turnos_assumidos.id',
                                                               ondelete='RESTRICT'),
                                     nullable=True, index=True)
    decisao_assumido_id = db.Column(db.Integer, db.ForeignKey('turnos_assumidos.id',
                                                              ondelete='RESTRICT'),
                                    nullable=True, index=True)
    resolvida_assumido_id = db.Column(db.Integer, db.ForeignKey('turnos_assumidos.id',
                                                                ondelete='RESTRICT'),
                                      nullable=True, index=True)

    ponto = db.relationship('PontoInspecao')
    atendida_assumido = db.relationship('TurnoAssumido', foreign_keys=[atendida_assumido_id])
    decisao_assumido = db.relationship('TurnoAssumido', foreign_keys=[decisao_assumido_id])
    resolvida_assumido = db.relationship('TurnoAssumido', foreign_keys=[resolvida_assumido_id])
    quem_decidiu = db.relationship('User', foreign_keys=[decisao_por])
    quem_atendeu = db.relationship('User', foreign_keys=[atendida_por])
    quem_resolveu = db.relationship('User', foreign_keys=[resolvida_por])
    autor = db.relationship('User', foreign_keys=[autor_id])
    responsavel = db.relationship('User', foreign_keys=[responsavel_id])

    @property
    def atendeu_nome(self):
        return _quem_agiu(self.atendida_assumido, self.quem_atendeu)

    @property
    def decidiu_nome(self):
        return _quem_agiu(self.decisao_assumido, self.quem_decidiu)

    @property
    def resolveu_nome(self):
        return _quem_agiu(self.resolvida_assumido, self.quem_resolveu)

    @property
    def quem_pegou(self):
        """Quem está com o aviso, para a regra do responsável: quem operava o
        celular compartilhado quando ele foi pego (mesmo sem acesso próprio)
        ou a conta que pegou."""
        a = self.atendida_assumido
        if a is None:
            return self.quem_atendeu
        if a.funcionario is None:
            return a.pessoa
        f = a.funcionario
        return f.usuario or SimpleNamespace(id=None, name=f.nome, role='asg',
                                            is_active=f.is_active, is_deleted=False,
                                            perfil_rotulo=f.funcao or 'ASG')

    @property
    def itens(self):
        return json.loads(self.itens_json or '[]')

    @property
    def titulo(self):
        """O que foi avisado, em palavras: os problemas marcados ou o tipo."""
        if self.resumo:
            return self.resumo
        return TIPOS_OCORRENCIA_PUBLICA.get(self.tipo, self.tipo)


# ── Elogio pelo QR público (27/10/2026) ───────────────────────────────────
NOTAS_ELOGIO = (1, 2, 3, 4, 5)


class ElogioPublico(db.Model):
    """A avaliação de quem passou pelo ponto: de 1 a 5 estrelas e um
    comentário opcional. Como a ocorrência, não guarda dado de quem avaliou
    (só a conta, quando a pessoa estava logada). Não é demanda: ninguém
    precisa "resolver" um elogio."""
    __tablename__ = 'elogios_publicos'
    id = db.Column(db.Integer, primary_key=True)
    ponto_id = db.Column(db.Integer, db.ForeignKey('pontos_inspecao.id', ondelete='RESTRICT'),
                         nullable=False, index=True)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id', ondelete='RESTRICT'),
                          nullable=False, index=True)
    nota = db.Column(db.SmallInteger, nullable=False)
    texto = db.Column(db.String(300))
    criado_em = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)
    # Quem cuidava do ponto no dia (recebe o elogio no aplicativo).
    responsavel_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                               nullable=True)
    autor_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                         nullable=True)

    ponto = db.relationship('PontoInspecao')
    responsavel = db.relationship('User', foreign_keys=[responsavel_id])

    __table_args__ = (db.CheckConstraint('nota BETWEEN 1 AND 5', name='ck_elogios_nota'),)


# ── Confirmação de presença (D48, Q4) ─────────────────────────────────────
PRESENCA_PENDENTE = 'pendente'
PRESENCA_CONFIRMADA = 'confirmada'
PRESENCA_SEM_RESPOSTA = 'sem_resposta'
# O pedido venceu sem nunca ter sido enviado (o agendador atrasou): não é
# culpa de ninguém no posto — não vira "sem resposta" nem alerta o superior.
PRESENCA_NAO_ENVIADA = 'nao_enviada'


class ConfirmacaoPresenca(db.Model):
    """Um pedido de "confirme que você está no posto", num horário sorteado
    do turno, para quem está escalado na rota."""
    __tablename__ = 'confirmacoes_presenca'
    id = db.Column(db.Integer, primary_key=True)
    rota_id = db.Column(db.Integer, db.ForeignKey('rotas.id', ondelete='RESTRICT'),
                        nullable=False, index=True)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id', ondelete='RESTRICT'),
                          nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                        nullable=False, index=True)
    # Celular compartilhado: quem estava operando (``TurnoAssumido``).
    assumido_id = db.Column(db.Integer, db.ForeignKey('turnos_assumidos.id',
                                                      ondelete='RESTRICT'),
                            nullable=True, index=True)
    data = db.Column(db.Date, nullable=False, index=True)
    pedido_em = db.Column(db.DateTime, nullable=False, index=True)    # UTC
    prazo_ate = db.Column(db.DateTime, nullable=False)                # UTC
    avisado_em = db.Column(db.DateTime)
    respondida_em = db.Column(db.DateTime)
    status = db.Column(db.String(20), nullable=False, default=PRESENCA_PENDENTE, index=True)
    supervisor_avisado = db.Column(db.Boolean, default=False, nullable=False)

    rota = db.relationship('Rota')
    pessoa = db.relationship('User')
    assumido = db.relationship('TurnoAssumido')

    __table_args__ = (db.UniqueConstraint('rota_id', 'user_id', 'pedido_em',
                                          name='uq_confirmacoes_presenca_pedido'),)

    @property
    def autor_nome(self):
        return _autor(self)


# ── Chegada no local (bloco do técnico, 22/10/2026) ───────────────────────
class Chegada(db.Model):
    """A pessoa chegou ao local: leu o QR da ENTRADA (``PontoInspecao.
    entrada_do_local``). Uma por pessoa, local e dia: ler de novo no mesmo
    dia devolve a mesma. A gestão pode LIBERAR a chegada (``com_camera``
    falso) quando o QR da entrada não pôde ser lido."""
    __tablename__ = 'chegadas'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                        nullable=False, index=True)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id', ondelete='RESTRICT'),
                          nullable=False)
    ponto_id = db.Column(db.Integer, db.ForeignKey('pontos_inspecao.id', ondelete='RESTRICT'),
                         nullable=False)
    # Celular compartilhado: quem estava operando (``TurnoAssumido``).
    assumido_id = db.Column(db.Integer, db.ForeignKey('turnos_assumidos.id',
                                                      ondelete='RESTRICT'),
                            nullable=True, index=True)
    data = db.Column(db.Date, nullable=False)                 # o dia LOCAL (Brasília)
    chegou_em = db.Column(db.DateTime, nullable=False)        # UTC
    com_camera = db.Column(db.Boolean, default=True, nullable=False)
    # Quem liberou, quando não foi pela câmera (a gestão).
    liberada_por = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                             nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    # GPS na leitura do QR da entrada (27/10/2026), como na execução.
    gps_situacao = db.Column(db.String(20))
    gps_distancia_m = db.Column(db.Integer)
    gps_precisao_m = db.Column(db.Integer)

    pessoa = db.relationship('User', foreign_keys=[user_id])
    assumido = db.relationship('TurnoAssumido')
    ponto = db.relationship('PontoInspecao')
    local = db.relationship('Client')

    @property
    def autor_nome(self):
        return _autor(self)

    __table_args__ = (
        db.Index('uq_chegadas_pessoa_local_dia', 'user_id', 'client_id', 'data', unique=True,
                 postgresql_where=db.text('assumido_id IS NULL'),
                 sqlite_where=db.text('assumido_id IS NULL')),
        db.Index('uq_chegadas_assumido_dia', 'assumido_id', 'client_id', 'data', unique=True,
                 postgresql_where=db.text('assumido_id IS NOT NULL'),
                 sqlite_where=db.text('assumido_id IS NOT NULL')),
        db.Index('ix_chegadas_local_data', 'client_id', 'data'),
    )


MODELOS_EM_ORDEM_DE_LIMPEZA = (Feriado, Chegada, ConfirmacaoPresenca, ElogioPublico, OcorrenciaPublica, ExecucaoCorrecao,
                               NaoConformidade, ExecucaoFoto, Execucao, TurnoAssumido, TarefaDia,
                               RotaEscala, RotaItem, Rota, RoteiroItem, Roteiro,
                               RotaModeloItem, RotaModelo,
                               ChecklistDocumento, ChecklistVersao,
                               ChecklistModelo,
                               AgendadorExecucao)
