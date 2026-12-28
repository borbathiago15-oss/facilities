"""Quem resolve para o cliente — a regra única do "responsável" que a tela
mostra em atraso, cobrança e chamado (regra do dono do produto, 27/12/2026).

    "Quem resolve para o cliente é quem está na rota ou o encarregado."

A ordem, uma só para o sistema inteiro:

1. **a pessoa da rota** da operação no dia/turno que vale — quem tem tarefa
   aberta agora (no ponto, quando o assunto é de um ponto; senão na
   operação), ou quem foi escalado hoje, ou quem está na escala da rota que
   roda hoje. O ASG sem acesso próprio conta: é ele quem a tela mostra. Só
   quem precisa de um login (quem recebe o chamado ou o aviso no celular,
   o filtro ``serve``) passa ao próximo;
2. sem ela, **o encarregado** da operação (ativo e ligado a ela);
3. sem nenhum dos dois, **ninguém**: a tela mostra "Não atribuído", com o
   motivo e o que fazer. O gestor, o gerente, o coordenador e o supervisor
   NÃO entram como responsável por esta regra — eles são avisados para
   atribuir, não são quem resolve no posto.

Uma atribuição feita por uma pessoa a quem RESOLVE (o gestor que passou o
chamado ao técnico de manutenção, ao supervisor, ao encarregado) continua
valendo e é o que a tela mostra. Já o item que está no nome de alguém da
gestão (gerente, coordenador, administrador) não mostra essa pessoa como
responsável: mostra quem resolve pela regra, e a gestão aparece ao lado como
quem acompanha (``acompanha``); sem ninguém para resolver, o alerta de não
atribuído — com a gestão que está com o item.

Só leitura: nenhuma função daqui grava nada.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta

from facilities import tempo
from facilities.extensions import db

PAPEL_ROTA = 'rota'
PAPEL_ENCARREGADO = 'encarregado'
PAPEL_ATRIBUIDO = 'atribuido'

# Quem NÃO resolve no posto, mesmo com o item no nome: a gestão. (O
# supervisor e o técnico atribuídos por alguém resolvem — e ficam.)
PERFIS_DISTANTES = ('gerente', 'pleno', 'master', 'visualizador')

# O que a tela escreve ao lado do nome, para dizer POR QUE é essa pessoa.
REGRA = {
    PAPEL_ROTA: 'na rota hoje',
    PAPEL_ENCARREGADO: 'encarregado da operação',
}

NAO_ATRIBUIDO = 'Não atribuído'
MOTIVO_SEM_NINGUEM = ('não há ninguém escalado na rota desta operação hoje '
                      'nem encarregado ativo ligado a ela')
ACAO_SEM_NINGUEM = ('Escale alguém na rota (Rotina das operações) ou ligue um encarregado '
                    'à operação (Pessoas e acessos).')


@dataclass(frozen=True)
class QuemResolve:
    """O resultado da regra. ``user`` é o login da pessoa (ou None); ``papel``
    é ``'rota'``, ``'encarregado'`` ou None. ``sem_acesso``: o cadastro da
    equipe de quem está na rota e não tem login (ASG) — aí ``user`` é None."""
    user: object = None
    papel: str = None
    sem_acesso: object = None

    @property
    def atribuido(self):
        return self.user is not None or self.sem_acesso is not None

    @property
    def user_id(self):
        return self.user.id if self.user is not None else None

    @property
    def nome(self):
        if self.user is not None:
            return self.user.name
        return self.sem_acesso.nome if self.sem_acesso is not None else None

    @property
    def regra(self):
        """Por que é essa pessoa ("na rota hoje", "encarregado da operação")."""
        return REGRA.get(self.papel)

    @property
    def rotulo(self):
        """Como a tela escreve: "Ana Souza (na rota hoje)" ou "Não atribuído"."""
        return f'{self.nome} ({self.regra})' if self.atribuido else NAO_ATRIBUIDO

    @property
    def motivo(self):
        """Por que não há responsável (só quando não há)."""
        return None if self.atribuido else MOTIVO_SEM_NINGUEM

    @property
    def acao(self):
        """O que fazer para ter responsável (só quando não há)."""
        return None if self.atribuido else ACAO_SEM_NINGUEM

    @property
    def alerta(self):
        """A frase inteira do alerta de não atribuído (motivo + ação)."""
        if self.atribuido:
            return None
        return f'{NAO_ATRIBUIDO}: {MOTIVO_SEM_NINGUEM}. {ACAO_SEM_NINGUEM}'

    def para_tela(self):
        """O dicionário que as telas recebem (o mesmo formato em todo módulo)."""
        return {'id': self.user_id, 'nome': self.nome, 'papel': self.papel,
                'regra': self.regra, 'rotulo': self.rotulo, 'atribuido': self.atribuido,
                'motivo': self.motivo, 'acao': self.acao, 'acompanha': None}


SEM_NINGUEM = QuemResolve()


def _ativos(ids):
    """{id: User} dos ids dados que estão ativos e não excluídos."""
    from facilities.core.models import User
    ids = [i for i in ids if i]
    if not ids:
        return {}
    return {u.id: u for u in User.query.filter(User.id.in_(ids), User.is_active.is_(True),
                                               User.is_deleted.is_(False))}


def _primeiro(pares, serve):
    """A primeira pessoa da lista (na ordem dada) que está ativa e que
    ``serve``. Cada par é ``(user_id, funcionario_id)``; sem login, vale o
    cadastro da equipe — só quando quem chama não exige um login."""
    from facilities.equipes.models import Funcionario
    ativos = _ativos(list({u for u, _ in pares if u}))
    sem_login = {f for u, f in pares if not u and f}
    cadastros = {}
    if sem_login and serve is None:
        cadastros = {f.id: f for f in Funcionario.query.filter(
            Funcionario.id.in_(sem_login), Funcionario.is_active.is_(True))}
    for uid, fid in pares:
        if uid:
            u = ativos.get(uid)
            if u is not None and (serve is None or serve(u)):
                return u
        elif fid in cadastros:
            return cadastros[fid]
    return None


def _da_rota(client_id, agora_utc, ponto, serve):
    """A pessoa da rota, na ordem: tarefa aberta agora → escalada hoje → na
    escala da rota que roda hoje. Com ``ponto``, olha o ponto primeiro e só
    depois a operação inteira."""
    from facilities.rotas.models import PREVISTA, Rota, RotaEscala, TarefaDia
    hoje = tempo.local(agora_utc).date()
    ontem = hoje - timedelta(days=1)
    escopos = []
    if ponto is not None:
        escopos.append(TarefaDia.ponto_id == ponto.id)
    escopos.append(TarefaDia.client_id == client_id)
    for escopo in escopos:
        # 1. Quem ainda tem tarefa aberta dentro do turno (a mais próxima) —
        #    o turno da noite que começou ontem conta.
        com_alguem = db.or_(TarefaDia.user_id.isnot(None), TarefaDia.funcionario_id.isnot(None))
        abertas = (db.session.query(TarefaDia.user_id, TarefaDia.funcionario_id).filter(
            escopo, TarefaDia.status == PREVISTA, TarefaDia.data.in_([hoje, ontem]),
            TarefaDia.fim_do_turno >= agora_utc, com_alguem)
            .order_by(TarefaDia.previsto_para, TarefaDia.id).all())
        u = _primeiro([tuple(x) for x in abertas], serve)
        if u is not None:
            return u
        # 2. Quem foi escalado hoje, mesmo com a passada já feita (a última).
        do_dia = (db.session.query(TarefaDia.user_id, TarefaDia.funcionario_id).filter(
            escopo, TarefaDia.data == hoje, com_alguem)
            .order_by(TarefaDia.previsto_para.desc(), TarefaDia.id.desc()).all())
        u = _primeiro([tuple(x) for x in do_dia], serve)
        if u is not None:
            return u
    # 3. Quem está na escala de uma rota da operação que roda hoje (as
    #    tarefas do dia ainda não foram geradas, ou a rota não tem horário).
    dia_semana = str(hoje.isoweekday())
    escalas = (db.session.query(RotaEscala.user_id, RotaEscala.funcionario_id,
                                RotaEscala.dias_semana, Rota.dias_semana)
               .join(Rota, Rota.id == RotaEscala.rota_id)
               .filter(Rota.client_id == client_id, Rota.is_active.is_(True),
                       RotaEscala.is_active.is_(True), RotaEscala.data_inicio <= hoje,
                       db.or_(RotaEscala.data_fim.is_(None), RotaEscala.data_fim >= hoje))
               .order_by(RotaEscala.id).all())
    na_escala = [(uid, fid) for uid, fid, dias_da_escala, dias_da_rota in escalas
                 if dia_semana in (dias_da_escala or '') and dia_semana in (dias_da_rota or '')]
    return _primeiro(na_escala, serve)


def encarregados_da_operacao(client_id):
    """Os encarregados ativos ligados à operação, do mais antigo no cadastro
    para o mais novo (sempre a mesma ordem: o responsável não troca de mão a
    cada consulta)."""
    from facilities.core.hierarquia import quem_ve_o_local
    from facilities.core.models import User
    ids = quem_ve_o_local(client_id)
    if not ids:
        return []
    return (User.query.filter(User.id.in_(ids), User.role == PAPEL_ENCARREGADO,
                              User.is_active.is_(True), User.is_deleted.is_(False))
            .order_by(User.id).all())


def quem_resolve(client_id, agora_utc=None, ponto=None, serve=None):
    """Quem resolve para o cliente nesta operação, agora → ``QuemResolve``.

    ``ponto``: o ponto (área com QR) de que o assunto trata, se houver — a
    pessoa escalada NELE vem antes de quem está em outra rota da operação.
    ``agora_utc``: o instante (UTC ingênuo, como o banco grava); sem ele, o
    relógio. ``serve``: um filtro opcional ``pessoa → bool`` de quem chama
    (o chamado só aceita como responsável quem consegue abrir chamado): quem
    não serve é pulado, e a regra segue para o próximo da ordem.
    """
    if not client_id:
        return SEM_NINGUEM
    agora_utc = agora_utc or datetime.utcnow()
    from facilities.core.models import User
    da_rota = _da_rota(client_id, agora_utc, ponto, serve)
    if da_rota is not None:
        if isinstance(da_rota, User):
            return QuemResolve(da_rota, PAPEL_ROTA)
        return QuemResolve(papel=PAPEL_ROTA, sem_acesso=da_rota)
    for encarregado in encarregados_da_operacao(client_id):
        if serve is None or serve(encarregado):
            return QuemResolve(encarregado, PAPEL_ENCARREGADO)
    return SEM_NINGUEM


def _vale(pessoa):
    return (pessoa is not None and getattr(pessoa, 'is_active', False)
            and not getattr(pessoa, 'is_deleted', False))


def e_distante(pessoa):
    """A pessoa é da gestão (gerente, coordenador, administrador, diretoria)?
    Ela acompanha e cobra; quem resolve no posto é outro."""
    return getattr(pessoa, 'role', None) in PERFIS_DISTANTES


def exibir(pessoa_atribuida, client_id, agora_utc=None, ponto=None):
    """O responsável que a tela mostra num atraso, numa cobrança ou num
    chamado → o dicionário de ``QuemResolve.para_tela`` (com ``acompanha``).

    ``pessoa_atribuida``: quem está gravado como responsável (a pessoa da
    tarefa, o responsável do chamado), ou None.

    * gravado, ativo e de quem resolve (técnico, supervisor, encarregado,
      ASG): é ele, com ``papel`` ``'atribuido'``;
    * gravado e da GESTÃO: a tela mostra quem resolve pela regra
      (``quem_resolve``) e a gestão em ``acompanha``; sem ninguém para
      resolver, "Não atribuído" — com ``acompanha`` dizendo com quem está;
    * ninguém gravado (ou desativado): a regra; sem ninguém, o alerta.
    """
    if _vale(pessoa_atribuida) and not e_distante(pessoa_atribuida):
        return {'id': pessoa_atribuida.id, 'nome': pessoa_atribuida.name,
                'papel': PAPEL_ATRIBUIDO, 'regra': None, 'rotulo': pessoa_atribuida.name,
                'atribuido': True, 'motivo': None, 'acao': None, 'acompanha': None}
    tela = quem_resolve(client_id, agora_utc, ponto).para_tela()
    if _vale(pessoa_atribuida):
        tela['acompanha'] = {'id': pessoa_atribuida.id, 'nome': pessoa_atribuida.name,
                             'perfil': getattr(pessoa_atribuida, 'perfil_rotulo', None)
                             or 'gestão'}
    return tela


# ── Responsável, previsão e próximo passo (teste de persona, 27/12/2026) ──
#
# Todo item em atraso, toda cobrança e todo chamado mostra as três coisas —
# quem resolve, para quando e o que acontece agora —, e nenhuma fica em
# branco: sem responsável ou sem previsão, a tela diz o motivo e o que fazer.

SEM_PREVISAO = 'Sem previsão'
MOTIVO_SEM_PREVISAO = 'não há prazo definido para este item'
ACAO_SEM_PREVISAO = ('Defina o prazo de atendimento do cliente (Cadastros › Clientes › Prazos) '
                     'ou combine uma data com o responsável.')


def previsao(prazo_utc, agora_utc=None, motivo=None, acao=None):
    """A previsão (o prazo) de um item, do jeito que a tela mostra.

    ``prazo_utc``: o instante combinado (UTC ingênuo) ou None. Com prazo:
    ``texto`` "hoje às 14:00" / "27/12/2026 às 14:00" e ``vencida``. Sem
    prazo: "Sem previsão", com o motivo e o que fazer (os de quem chama, ou
    os padrões)."""
    if prazo_utc is None:
        return {'quando': None, 'texto': SEM_PREVISAO, 'tem': False, 'vencida': False,
                'motivo': motivo or MOTIVO_SEM_PREVISAO, 'acao': acao or ACAO_SEM_PREVISAO}
    agora_utc = agora_utc or datetime.utcnow()
    la = tempo.local(prazo_utc)
    dia = tempo.dia_relativo(la.date(), tempo.local(agora_utc).date())
    return {'quando': prazo_utc.isoformat(), 'texto': f'{dia} às {la.strftime("%H:%M")}',
            'tem': True, 'vencida': prazo_utc < agora_utc, 'motivo': None, 'acao': None}


def acompanhamento(pessoa_atribuida, client_id, prazo_utc, proximo_passo, ponto=None,
                   agora_utc=None, motivo_sem_prazo=None, acao_sem_prazo=None):
    """Responsável + previsão + próximo passo de um item (atraso, cobrança,
    chamado) → o dicionário que a tela recebe, igual em todo módulo::

        {'responsavel': {...exibir()...}, 'previsao': {...previsao()...},
         'proximo_passo': 'texto'}

    ``proximo_passo`` é a frase de quem chama ("Técnico vai ao local",
    "Aguardando peça"); quando o item está sem responsável, o próximo passo
    é atribuir — e é isso que a tela diz."""
    quem = exibir(pessoa_atribuida, client_id, agora_utc, ponto)
    passo = (proximo_passo or '').strip()
    if not quem['atribuido']:
        passo = 'Atribuir um responsável: ' + quem['acao']
    elif not passo:
        passo = 'Aguardando o responsável informar o andamento.'
    return {'responsavel': quem,
            'previsao': previsao(prazo_utc, agora_utc, motivo_sem_prazo, acao_sem_prazo),
            'proximo_passo': passo}
