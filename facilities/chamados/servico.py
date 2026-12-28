"""As regras do chamado — quem pode o quê, as transições, o prazo e os avisos.

Fica fora das rotas de propósito: cada regra se testa sem subir tela, e a
Passagem de Turno abre chamado (a partir de uma ocorrência) pela MESMA porta
que a tela de chamados usa.

Quem pode o quê (sempre dentro da carteira de operações da pessoa):

* abrir, comentar e anexar — quem age no módulo (encarregado, técnico,
  gestor, administrador);
* atribuir, mudar prioridade e cancelar — supervisor, gestor e
  administrador (R3, 05/11/2026: o supervisor distribui);
* iniciar, pôr em espera, retomar e resolver — o responsável, o
  supervisor, o gestor e o administrador;
* ser o responsável — quem resolve no posto (a pessoa da rota de hoje e o
  encarregado da operação) e técnico, supervisor, coordenador e gerente que
  cuidam dela (``tecnicos_do_contrato``);
* confirmar ("ficou bom") ou reabrir ("não ficou") — quem pediu, o gestor e
  o administrador;
* a diretoria lê tudo e não altera nada.

Pedido repetido não estraga nada: o celular do posto repete POST quando a
rede oscila, e o duplo clique é o normal de quem está de luva. Por isso a
ação trava o chamado antes de conferir o estado (``chamado_para_alterar``),
o reenvio da mesma ação vira "já feito" (``_reenvio``) e abrir o mesmo
chamado duas vezes devolve o primeiro (``abrir_sem_duplicar``).

Nenhum chamado nasce "de ninguém" (teste 360, 27/12/2026). Ao abrir, o
responsável é escolhido pela REGRA DO DONO (``facilities.responsavel``: quem
resolve para o cliente é quem está na rota ou o encarregado —
``responsavel_automatico``). Sem nenhum dos dois, o chamado fica numa FILA de
atendimento (``Chamado.fila``), a tela e o aviso dizem "Chamado não
atribuído" com o motivo e o que fazer, e quem distribui é avisado para
atribuir. Quem abre à mão sem responsável automático ESCOLHE a fila.

URGENTE sem dono (28/12/2026) tem nome próprio — "Chamado urgente não
atribuído" — na criação, na trilha, no aviso, na lista e no detalhe, em toda
origem; e o chamado que VIRA urgente (ou é reaberto urgente) sem responsável
passa pela mesma regra (``garantir_dono_do_urgente``).
"""
from collections import namedtuple
from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError

from facilities.extensions import db
from facilities.core.acesso import allowed_client_ids_or_none
from facilities.core.models import MODULO_CHAMADOS, Client, Notification, User
from facilities import nomes
from facilities.chamados.models import (
    ABERTO, AGUARDANDO, CANCELADO, CATEGORIAS, EM_ATENDIMENTO, FECHADO, FILA_DA_CATEGORIA,
    FILA_PADRAO, FILAS, ORIGEM_MANUAL, ORIGEM_OCORRENCIA, ORIGEM_PREVENTIVA,
    PRAZO_POR_PRIORIDADE, PRIORIDADES, RESOLVIDO, STATUS_EM_ABERTO, Chamado, ChamadoEvento)
from facilities.textos import plural

TIPO_AVISO = 'chamado'
TITULO_MAX = 200

# A mesma ação, da mesma pessoa, com o mesmo texto, dentro desta janela, é o
# MESMO pedido chegando duas vezes (duplo clique, rede que repete o POST).
JANELA_REENVIO = timedelta(minutes=2)

URGENTE = 'urgente'
ALERTA_SEM_DONO = 'Chamado não atribuído'
ALERTA_URGENTE_SEM_DONO = 'Chamado urgente não atribuído'


def alerta_sem_dono(ch):
    """O nome do alerta do chamado sem responsável (o urgente tem o dele)."""
    return ALERTA_URGENTE_SEM_DONO if ch.prioridade == URGENTE else ALERTA_SEM_DONO


# Que passo da trilha cada ação grava — é por ele que se reconhece o reenvio.
EVENTO_DA_ACAO = {
    'comentar': 'comentario', 'iniciar': 'iniciado', 'aguardar': 'aguardando',
    'retomar': 'retomado', 'resolver': 'resolvido', 'confirmar': 'fechado',
    'reabrir': 'reaberto', 'cancelar': 'cancelado',
}
# Ações em que o texto é o conteúdo: dois comentários DIFERENTES seguidos são
# dois comentários; o mesmo texto de novo, em segundos, é o duplo clique.
ACOES_COM_TEXTO = ('comentar', 'aguardar', 'resolver', 'reabrir', 'cancelar')

# O que a tela diz depois de cada ação — no celular, o cartão de ações fica
# abaixo do cabeçalho, e sem a frase a pessoa não sabe se o toque valeu.
CONFIRMACAO = {
    'comentar': 'Comentário registrado.',
    'iniciar': 'Atendimento iniciado.',
    'aguardar': 'Chamado posto em espera.',
    'retomar': 'Atendimento retomado.',
    'resolver': 'Chamado marcado como resolvido.',
    'confirmar': 'Chamado fechado. Obrigado por confirmar.',
    'reabrir': 'Chamado reaberto.',
    'cancelar': 'Chamado cancelado.',
}

# O que ``executar`` devolve à rota: a frase da tela, se algo foi gravado
# (pedido repetido e "nada mudou" não gravam — e não recebem anexo) e o tom.
Feito = namedtuple('Feito', 'mensagem gravou categoria')


class RecusaChamado(Exception):
    """Pedido recusado por regra (a mensagem vai para a tela)."""

    def __init__(self, mensagem, status=400):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status = status


# ── Quem pode o quê ─────────────────────────────────────────────────────

def _na_carteira(user, client_id):
    permitidos = allowed_client_ids_or_none(user)
    return permitidos is None or client_id in permitidos


def e_gestor(user):
    return user.e_gestao()


def distribui(user):
    """Quem distribui o chamado (atribui, muda prioridade, cancela e atende
    qualquer um): a gestão e o supervisor (R3)."""
    return user.e_gestao() or user.e_supervisor()


def pode_ver(user, ch):
    return user.can_view(MODULO_CHAMADOS) and _na_carteira(user, ch.client_id)


def pode_agir(user, ch):
    return user.can_access(MODULO_CHAMADOS) and _na_carteira(user, ch.client_id)


def pode_gerir(user, ch):
    return pode_agir(user, ch) and distribui(user)


def pode_atender(user, ch):
    return pode_agir(user, ch) and (distribui(user) or ch.responsavel_id == user.id)


def pode_confirmar(user, ch):
    return pode_agir(user, ch) and (e_gestor(user) or ch.solicitante_id == user.id)


def acoes_disponiveis(user, ch):
    """As ações que a tela oferece a esta pessoa, neste momento do chamado."""
    acoes = []
    if not pode_agir(user, ch):
        return acoes
    if ch.status not in (FECHADO, CANCELADO):
        acoes.append('comentar')
    if pode_gerir(user, ch) and ch.status in STATUS_EM_ABERTO:
        acoes += ['atribuir', 'prioridade', 'cancelar']
    if pode_atender(user, ch):
        if ch.status == ABERTO:
            acoes.append('iniciar')
        if ch.status == EM_ATENDIMENTO:
            acoes += ['aguardar', 'resolver']
        if ch.status == AGUARDANDO:
            acoes += ['retomar', 'resolver']
    if pode_confirmar(user, ch) and ch.status == RESOLVIDO:
        acoes += ['confirmar', 'reabrir']
    return acoes


# ── Pessoas envolvidas ──────────────────────────────────────────────────

def _ativos(q):
    return q.filter(User.is_active.is_(True), User.is_deleted.is_(False))


# Quem pode ser o responsável por um chamado (R3: o supervisor também).
PERFIS_QUE_RECEBEM = ('tecnico', 'supervisor', 'pleno', 'gerente')
# Quem é a gestão da operação nos avisos (chamado novo, insumo, cobrança...).
PERFIS_GESTORES = ('pleno', 'gerente')


def _consegue_atender(client_id):
    """O filtro "esta pessoa consegue atender um chamado desta operação?":
    age no módulo e tem a operação na carteira — as conferências de acesso de
    sempre (``can_access`` e ``_na_carteira``), só reunidas."""
    return lambda u: u.can_access(MODULO_CHAMADOS) and _na_carteira(u, client_id)


def responsavel_automatico(client_id, ponto=None, agora=None):
    """Quem recebe o chamado SOZINHO ao abrir → ``responsavel.QuemResolve``
    (``.user`` é a pessoa ou None; ``.regra`` diz por que é ela).

    A ordem é a REGRA DO DONO (27/12/2026), que mora em
    ``facilities.responsavel.quem_resolve`` e não se repete aqui:

    1. a pessoa da ROTA da operação hoje (com ``ponto``, a escalada nele
       primeiro) — "na rota hoje";
    2. sem ela, o ENCARREGADO ativo ligado à operação — "encarregado da
       operação";
    3. sem nenhum dos dois, ninguém: o chamado fica na fila, "não atribuído".

    Só entra quem consegue atender (``_consegue_atender``). Gerente,
    coordenador e supervisor não entram por esta regra: eles são avisados
    para atribuir (``avisados_de_chamado_novo``)."""
    from facilities import responsavel
    return responsavel.quem_resolve(client_id, agora_utc=agora, ponto=ponto,
                                    serve=_consegue_atender(client_id))


def fila_do_chamado(fila, categoria):
    """A fila de atendimento do chamado: a escolhida no formulário, se for
    uma das ``FILAS``; senão a da categoria (``FILA_DA_CATEGORIA``; a padrão
    é ``FILA_PADRAO``). Nunca devolve vazio."""
    if fila in FILAS:
        return fila
    return FILA_DA_CATEGORIA.get(categoria, FILA_PADRAO)


def _escalados_na_rota(client_id):
    """Quem está na escala de uma rota ativa da operação, valendo hoje (só
    leitura de ``rotas.models``) — as pessoas da rota que podem receber um
    chamado na atribuição à mão."""
    from facilities import tempo
    from facilities.rotas.models import Rota, RotaEscala
    hoje = tempo.hoje()
    ids = {uid for (uid,) in db.session.query(RotaEscala.user_id)
           .join(Rota, Rota.id == RotaEscala.rota_id)
           .filter(Rota.client_id == client_id, Rota.is_active.is_(True),
                   RotaEscala.user_id.isnot(None),
                   RotaEscala.is_active.is_(True), RotaEscala.data_inicio <= hoje,
                   db.or_(RotaEscala.data_fim.is_(None), RotaEscala.data_fim >= hoje))}
    return _ativos(User.query.filter(User.id.in_(ids))).all() if ids else []


def pessoas_do_contrato(client_id, papeis):
    """Quem cuida do local (``hierarquia.quem_ve_o_local``: vínculo, gerente
    pelo cliente, a cadeia acima e o volante com "todos" sob a gestão do
    local), ativo, nos papéis dados — em ordem de nome."""
    from facilities.core.hierarquia import quem_ve_o_local
    ids = quem_ve_o_local(client_id)
    if not ids:
        return []
    pessoas = _ativos(User.query.filter(User.role.in_(papeis), User.id.in_(ids))).all()
    return sorted(pessoas, key=lambda u: u.name.lower())


def tecnicos_do_contrato(client_id):
    """Quem pode receber um chamado: técnicos, supervisores e a gestão da
    operação — e o gestor regional com "todas as operações" (vê e recebe
    chamado de qualquer uma, mas não é avisado de todas:
    ``gestores_do_contrato``).

    Desde 27/12/2026 (regra do dono: quem resolve é quem está na rota ou o
    encarregado) entram também os ENCARREGADOS ligados à operação e as
    PESSOAS DA ROTA dela (quem está na escala de uma rota ativa) — só os que
    conseguem atender (``_consegue_atender``: a regra de acesso é a mesma)."""
    from facilities import responsavel
    cuidam = pessoas_do_contrato(client_id, PERFIS_QUE_RECEBEM)
    ids = {u.id for u in cuidam}
    regionais = [u for u in _ativos(User.query.filter(
        User.role.in_([p for p in PERFIS_QUE_RECEBEM if p in PERFIS_GESTORES]),
        User.all_clients.is_(True))) if u.id not in ids]
    ids |= {u.id for u in regionais}
    serve = _consegue_atender(client_id)
    do_posto = []
    for u in list(responsavel.encarregados_da_operacao(client_id)) + _escalados_na_rota(client_id):
        if u.id not in ids and serve(u):
            ids.add(u.id)
            do_posto.append(u)
    return sorted(cuidam + regionais + do_posto, key=lambda u: u.name.lower())


def gestores_do_contrato(client_id):
    """A gestão do local: o gestor responsável cadastrado e os gerentes e
    coordenadores que cuidam dele (R4: o gerente pelo cliente e o
    coordenador pela cadeia contam, não só quem tem o vínculo direto) —
    nunca "todos os administradores", nem o gestor que só tem "todos os
    contratos" (o regional, a diretoria): aviso que chega a quem não cuida
    do contrato ensina a ignorar aviso. É a mesma conta da Passagem de Turno.

    O responsável cadastrado no contrato só entra se AINDA é gestor (ou
    administrador), está ativo e tem o contrato na carteira: a tela de
    contratos aceita qualquer gestor, e quem mudou de papel, saiu da empresa
    ou perdeu o contrato receberia título e local de um chamado que não
    consegue abrir (o link dá 403).
    """
    ids = {u.id for u in pessoas_do_contrato(client_id, PERFIS_GESTORES)}
    c = db.session.get(Client, client_id)
    resp = db.session.get(User, c.responsible_user_id) \
        if c is not None and c.responsible_user_id else None
    if (resp is not None and resp.is_active and not resp.is_deleted
            and e_gestor(resp) and _na_carteira(resp, client_id)):
        ids.add(resp.id)
    return ids


def avisados_de_chamado_novo(client_id):
    """Quem recebe "Novo chamado": a gestão do local e os supervisores que
    cuidam dele (regra A, 05/11/2026: o supervisor distribui, então precisa
    saber que chegou chamado)."""
    return gestores_do_contrato(client_id) | {
        u.id for u in pessoas_do_contrato(client_id, ('supervisor',))}


def responsavel_ativo(user_id, client_id):
    """O responsável ainda pode atender este local? (ativo, não excluído e
    com o local na carteira) — D7: desativar não transfere nada sozinho."""
    u = db.session.get(User, user_id) if user_id else None
    return (u is not None and u.is_active and not u.is_deleted
            and u.can_view(MODULO_CHAMADOS) and _na_carteira(u, client_id))


def quem_atende(ch):
    """A quem vão os avisos de quem atende (prazo, reabertura): o
    responsável, se ainda pode atender; senão quem cuida da operação e
    distribui — a gestão E os supervisores (``avisados_de_chamado_novo``).

    Desativar o responsável não transfere o chamado (D7): sem esta volta, o
    "vence em breve" ia só a ele, o ``_avisar`` o filtrava e ninguém sabia.
    Só a gestão recebia; a operação que só tem supervisor ficava sem aviso
    de prazo (teste 360, 27/12/2026).
    """
    if responsavel_ativo(ch.responsavel_id, ch.client_id):
        return {ch.responsavel_id}
    return avisados_de_chamado_novo(ch.client_id)


def sem_responsavel(ch):
    """O chamado está em aberto SEM responsável que possa atender? Vale para
    o que nunca teve responsável e para o que está no nome de quem foi
    desativado ou perdeu a operação (D7: desativar não transfere nada) — a
    tela trata os dois como "não atribuído"."""
    return ch.em_aberto and not responsavel_ativo(ch.responsavel_id, ch.client_id)


def _avisar(user_ids, ch, titulo, mensagem, exceto=None):
    """Grava o aviso (sino) para cada pessoa — e devolve quem foi avisado.

    Só recebe quem ABRE o chamado hoje: ativo, com o módulo e com o contrato
    na carteira (``pode_ver``). O solicitante que foi transferido de
    contrato, o técnico desligado, o gestor que perdeu o contrato: todos
    continuariam lendo comentário e título de um contrato que já não é deles.
    A conferência fica AQUI, e não em cada chamador, para nenhum aviso novo
    esquecê-la.
    """
    avisados = set()
    for u in _quem_recebe(user_ids, ch.client_id, exceto):
        db.session.add(Notification(user_id=u.id, notification_type=TIPO_AVISO,
                                    title=f'{ch.numero} · {titulo}'[:150],
                                    message=mensagem, link=f'/chamados/{ch.id}',
                                    status='unread'))
        avisados.add(u.id)
    return avisados


def _quem_recebe(user_ids, client_id, exceto=None):
    """De ``user_ids``, quem recebe um aviso de chamado deste local HOJE:
    ativo, com o módulo e com o local na carteira (a conta do ``pode_ver``),
    menos ``exceto`` (quem fez a ação). É a régua única do ``_avisar`` e da
    lista que a tela mostra ANTES de salvar (``quem_sera_avisado``): o que a
    tela promete é o que o aviso faz."""
    ids = {u for u in user_ids if u and u != exceto}
    if not ids:
        return []
    return [u for u in _ativos(User.query.filter(User.id.in_(ids)))
            if u.can_view(MODULO_CHAMADOS) and _na_carteira(u, client_id)]


def quem_sera_avisado(client_id, autor):
    """Quem recebe "Novo chamado" se ``autor`` abrir um chamado neste local
    agora (teste 360, 26/12/2026: a tela diz antes de salvar).

    → ``(pessoas, autor_cuida)``: as pessoas em ordem de nome (o autor não
    recebe aviso do que ele mesmo abriu) e se o próprio autor é da gestão ou
    da supervisão do local — "ninguém além de você" é diferente de "ninguém
    cuida deste local"."""
    ids = avisados_de_chamado_novo(client_id)
    pessoas = sorted(_quem_recebe(ids, client_id, exceto=autor.id),
                     key=lambda u: (u.name or '').lower())
    return pessoas, autor.id in ids


# O alerta ao administrador de que um chamado nasceu sem ninguém avisado.
TIPO_SEM_AVISO = 'chamado_sem_aviso'


def alertar_administradores(ch, contrato, exceto=None,
                            porque='não há gestor nem supervisor ativo ligado a esta operação',
                            assunto='Aberto sem ninguém avisado',
                            o_que='foi aberto e ninguém recebeu o aviso', uma_vez=False):
    """Chamado aberto sem NINGUÉM avisado (teste 360, 26/12/2026): os
    administradores ativos ficam sabendo, no sino — é quem pode ligar um
    gestor ou um supervisor à operação. ``exceto``: quem abriu (a tela já
    disse a ele). Devolve os ids avisados.

    ``assunto`` e ``o_que``: o mesmo alerta serve ao prazo que venceu e ao
    lembrete de confirmação que não acharam destinatário. ``uma_vez``: não
    repete o alerta que o administrador já recebeu deste chamado, com este
    assunto (a rotina passa a cada 15 minutos)."""
    titulo = f'{ch.numero} · {assunto}'[:150]
    link = f'/chamados/{ch.id}'
    ja = set()
    if uma_vez:
        ja = {uid for (uid,) in db.session.query(Notification.user_id).filter(
            Notification.notification_type == TIPO_SEM_AVISO, Notification.link == link,
            Notification.title == titulo)}
    admins = _ativos(User.query.filter(User.role == 'master')).all()
    avisados = set()
    for a in admins:
        if a.id == exceto or a.id in ja:
            continue
        db.session.add(Notification(
            user_id=a.id, notification_type=TIPO_SEM_AVISO, title=titulo,
            message=(f'{nomes.hierarquia(contrato)}: o chamado "{ch.titulo}" {o_que}, porque '
                     f'{porque}. Abra o chamado para dar andamento e ligue um gestor ou um '
                     'supervisor à operação em Pessoas e acessos.'),
            link=link, status='unread'))
        avisados.add(a.id)
    return avisados


def _evento(ch, tipo, por, texto=None):
    db.session.add(ChamadoEvento(chamado=ch, tipo=tipo, texto=texto,
                                 created_by=por.id if por else None))


# ── Abrir ───────────────────────────────────────────────────────────────

def regua_do_contrato(client_id):
    """A régua de prazo (D9): a do cliente do local, se ele tiver uma; senão
    a padrão (``PRAZO_POR_PRIORIDADE``). Prioridade sem valor no cliente
    também cai na padrão."""
    import json
    regua = dict(PRAZO_POR_PRIORIDADE)
    c = db.session.get(Client, client_id) if client_id else None
    contratante = getattr(c, 'contratante', None)
    if contratante is not None and contratante.prazos_chamado_json:
        try:
            for prioridade, horas in json.loads(contratante.prazos_chamado_json).items():
                if prioridade in regua and int(horas) > 0:
                    regua[prioridade] = timedelta(hours=int(horas))
        except (ValueError, TypeError, AttributeError):
            pass
    return regua


def em_palavras(prazo):
    """O prazo da régua como a tela escreve: "4 h", "3 dias", "1 dia"."""
    horas = int(prazo.total_seconds() // 3600)
    if horas and horas % 24 == 0 and horas >= 48:
        return plural(horas // 24, 'dia', 'dias')
    return f'{horas} h'


def regua_para_a_tela(client_id):
    """A régua de prazo EFETIVA da operação, com a origem de cada valor, para
    o formulário "Abrir chamado" dizer o prazo que vai valer — e de onde ele
    vem — em vez de uma régua fixa escrita na tela.

    → ``{'cliente': nome ou None, 'do_cliente': bool, 'itens': [{'prioridade',
    'rotulo', 'prazo', 'origem': 'cliente' | 'padrao', 'origem_rotulo'}],
    'texto': a linha pronta}``. O valor é o de ``regua_do_contrato`` (a mesma
    conta que grava o prazo); a origem é "cliente" quando ele difere do padrão
    do sistema por decisão do cliente."""
    regua = regua_do_contrato(client_id)
    c = db.session.get(Client, client_id) if client_id else None
    contratante = getattr(c, 'contratante', None)
    nome = contratante.nome if contratante is not None else None
    proprios = _prazos_do_cliente(contratante)
    itens = []
    for prioridade, rotulo in PRIORIDADES.items():
        do_cliente = prioridade in proprios
        itens.append({
            'prioridade': prioridade, 'rotulo': rotulo, 'prazo': em_palavras(regua[prioridade]),
            'origem': 'cliente' if do_cliente else 'padrao',
            'origem_rotulo': (f'régua do cliente {nome}' if do_cliente else 'padrão do sistema')})
    algum = any(i['origem'] == 'cliente' for i in itens)
    todos = all(i['origem'] == 'cliente' for i in itens)
    if todos:
        texto = ' · '.join(f"{i['rotulo'].lower()} {i['prazo']}" for i in itens)
        origem = f'régua do cliente {nome}'
    elif algum:
        texto = ' · '.join(
            f"{i['rotulo'].lower()} {i['prazo']} ({'cliente' if i['origem'] == 'cliente' else 'padrão'})"
            for i in itens)
        origem = f'régua do cliente {nome}; o que ele não definiu segue o padrão do sistema'
    else:
        texto = ' · '.join(f"{i['rotulo'].lower()} {i['prazo']}" for i in itens)
        origem = 'padrão do sistema'
    return {'cliente': nome, 'do_cliente': algum, 'itens': itens, 'origem': origem,
            'texto': f'Prazo para resolver: {texto}. Origem: {origem}.'}


def _prazos_do_cliente(contratante):
    """As prioridades que o cliente definiu na régua dele (``{prioridade:
    horas}``, só os valores válidos — os mesmos que ``regua_do_contrato``
    aceita)."""
    import json
    saida = {}
    if contratante is None or not contratante.prazos_chamado_json:
        return saida
    try:
        for prioridade, horas in json.loads(contratante.prazos_chamado_json).items():
            if prioridade in PRAZO_POR_PRIORIDADE and int(horas) > 0:
                saida[prioridade] = int(horas)
    except (ValueError, TypeError, AttributeError):
        pass
    return saida


def foto_de_conclusao_exigida(ch):
    """Por que este chamado só se conclui COM a foto do serviço feito — ou
    ``None`` (o padrão: a foto é opcional). A regra é do cliente do local,
    por tipo de chamado e por área (teste 360-2;
    ``cadastros.servico.foto_de_conclusao_de``)."""
    from facilities.cadastros.servico import foto_de_conclusao_de
    c = db.session.get(Client, ch.client_id) if ch.client_id else None
    regra = foto_de_conclusao_de(getattr(c, 'contratante', None))
    if ch.categoria in regra['tipos']:
        return f'o tipo "{CATEGORIAS.get(ch.categoria, ch.categoria)}"'
    if ch.area_id and ch.area_id in regra['areas']:
        return f'a área "{ch.area.nome if ch.area else ch.area_id}"'
    return None


def msg_falta_a_foto(motivo):
    return (f'Falta a foto do serviço feito: neste cliente, {motivo} só se conclui com foto. '
            'Anexe a foto (JPG, PNG ou WebP) e toque em concluir de novo — nada foi gravado.')


def prazo_para(prioridade, a_partir=None, client_id=None):
    return (a_partir or datetime.utcnow()) + regua_do_contrato(client_id)[prioridade]


def _pausar(ch, agora):
    """Entrou em "Aguardando": o relógio do prazo para (D8)."""
    ch.pausado_desde = agora


def _retomar_relogio(ch, agora):
    """Saiu de "Aguardando": o tempo parado empurra o prazo para frente."""
    if ch.pausado_desde is None:
        return
    parado = max(timedelta(0), agora - ch.pausado_desde)
    ch.pausa_total_seg = (ch.pausa_total_seg or 0) + int(parado.total_seconds())
    if ch.prazo is not None:
        ch.prazo = ch.prazo + parado
        _prazo_mudou(ch, agora)
    ch.pausado_desde = None


def _prazo_mudou(ch, agora):
    """O prazo andou para frente: os avisos de prazo valem de novo."""
    if ch.prazo is not None and ch.prazo > agora:
        ch.aviso_vencendo_em = None
        ch.aviso_vencido_em = None


def _travar_contrato(client_id):
    """Põe em fila quem abre chamado no MESMO contrato, até o commit.

    É o que deixa a conferência "já abri este?" valer com dois pedidos ao
    mesmo tempo: o segundo só olha depois que o primeiro gravou. ``NO KEY``
    não segura quem só grava registro filho do contrato (passagem, ocorrência,
    pendência). No SQLite (testes) a cláusula é ignorada.
    """
    db.session.execute(db.select(Client.id).where(Client.id == client_id)
                       .with_for_update(key_share=True))


def abrir(user, client_id, titulo, descricao='', local='', categoria='outro',
          prioridade='media', area_id=None, origem=ORIGEM_MANUAL, origem_id=None, fila=None):
    """Abre o chamado, escolhe o responsável, grava a trilha e avisa.

    * **Responsável automático** (toda origem): ``responsavel_automatico`` —
      a pessoa da rota de hoje ou o encarregado da operação. Achou: o chamado
      nasce com ``responsavel_id`` e a trilha diz que foi automático e por
      qual regra.
    * **Fila**: todo chamado guarda a ``fila`` (``fila_do_chamado``). Sem
      responsável automático, é nela que o chamado espera — "não atribuído".
      Quem abre À MÃO (``origem`` manual) sem responsável automático tem de
      ESCOLHER a fila: sem ``fila`` válida, o pedido é recusado (400). As
      outras origens (rota, checklist, visita, passagem…) não têm formulário
      e recebem a fila da categoria.
    * **Avisos**: o responsável automático recebe "atribuído a você"; os
      outros que cuidam da operação (``avisados_de_chamado_novo``) recebem
      "Novo chamado" dizendo quem é o responsável — ou que o chamado NÃO foi
      atribuído, com a fila, para atribuírem. Ninguém recebe os dois.

    O commit é de quem chama.
    """
    from facilities.passagem.models import DiarioArea
    try:
        client_id = int(client_id)
    except (TypeError, ValueError):
        raise RecusaChamado('Escolha a operação.')
    if not user.can_access(MODULO_CHAMADOS):
        raise RecusaChamado('Seu perfil pode consultar, mas não abrir chamado.', 403)
    if not _na_carteira(user, client_id):
        raise RecusaChamado('Esta operação não está entre as suas operações.', 403)
    contrato = db.session.get(Client, client_id)
    if contrato is None or not contrato.is_active or contrato.is_deleted:
        raise RecusaChamado('Operação inexistente ou inativa.')
    titulo = (titulo or '').strip()
    if not titulo:
        raise RecusaChamado('Diga em uma linha qual é o problema.')
    if prioridade not in PRIORIDADES:
        raise RecusaChamado('Prioridade inválida.')
    if categoria not in CATEGORIAS:
        categoria = 'outro'
    area = None
    ponto = None
    local = (local or '').strip()
    if str(area_id or '').startswith('ponto:'):
        # A área da operação que tem QR ("Banheiro 01"): o chamado guarda o
        # nome dela em "Onde?", na frente do que a pessoa escreveu ali. A
        # coluna ``area_id`` continua sendo só a área da Passagem (teste 360-3).
        from facilities.cadastros.models import PontoInspecao
        try:
            ponto = db.session.get(PontoInspecao, int(str(area_id)[len('ponto:'):]))
        except (TypeError, ValueError):
            ponto = None
        if ponto is None or ponto.client_id != client_id or not ponto.is_active:
            raise RecusaChamado('A área escolhida não é desta operação.')
        # Quem já escreveu o nome da área em "Onde?" não o vê repetido — sem
        # ligar para maiúscula, acento ou espaço a mais (``nomes.chave``).
        if nomes.chave(ponto.nome) not in nomes.chave(local):
            local = f'{ponto.nome} — {local}' if local else ponto.nome
    elif area_id not in (None, ''):
        try:
            area = db.session.get(DiarioArea, int(area_id))
        except (TypeError, ValueError):
            area = None
        if area is None or area.client_id != client_id:
            raise RecusaChamado('A área escolhida não é desta operação.')
    agora = datetime.utcnow()
    quem = responsavel_automatico(client_id, ponto=ponto, agora=agora)
    if not quem.atribuido and origem == ORIGEM_MANUAL and fila not in FILAS:
        # Nada nasce "de ninguém" em silêncio: sem responsável automático,
        # quem abre escolhe a fila em que o chamado espera.
        raise RecusaChamado(MSG_ESCOLHA_A_FILA)
    ch = Chamado(client_id=client_id, area_id=area.id if area else None,
                 titulo=titulo[:TITULO_MAX], descricao=(descricao or '').strip() or None,
                 local=local[:200] or None, categoria=categoria,
                 prioridade=prioridade, status=ABERTO, solicitante_id=user.id,
                 responsavel_id=quem.user_id, fila=fila_do_chamado(fila, categoria),
                 prazo=prazo_para(prioridade, agora, client_id), origem=origem,
                 origem_id=origem_id, aberto_em=agora)
    db.session.add(ch)
    db.session.flush()
    _evento(ch, 'aberto', user, f'Prioridade {PRIORIDADES[prioridade].lower()}.')
    avisados, cuidam = _trilha_e_avisos_da_abertura(ch, contrato, quem, autor=user)
    # Para a tela dizer a verdade (D3): sem ninguém avisado, ela não promete —
    # e diz com quem o chamado ficou (ou que não foi atribuído).
    ch.atribuicao = quem
    ch.avisados_na_abertura = avisados
    # Quem abriu é da gestão ou da supervisão da operação? Então "ninguém mais
    # foi avisado" não é chamado perdido: quem cuida dela é quem abriu.
    ch.autor_cuida_do_local = user.id in cuidam
    # Ninguém da GESTÃO avisado e quem abriu não cuida da operação: o chamado
    # ficaria sem a gestão saber — mesmo que o responsável automático tenha
    # recebido o dele. O administrador recebe o alerta (teste 360, 26/12/2026).
    ch.administradores_alertados = set()
    if not (avisados & cuidam) and not ch.autor_cuida_do_local:
        ch.administradores_alertados = alertar_sem_gestao(
            ch, contrato, avisados, _texto_do_responsavel(quem), exceto=user.id)
    return ch


def alertar_sem_gestao(ch, contrato, avisados, responsavel, exceto=None, **extra):
    """A abertura não chegou à gestão da operação (nem gestor nem supervisor
    ficou sabendo): o alerta ao administrador diz se ninguém recebeu o aviso ou
    só o responsável (``responsavel``: "Nome (regra)"). → quem foi alertado."""
    if avisados:
        extra.update(assunto='Aberto sem a gestão avisada',
                     o_que=f'foi aberto e só o responsável ({responsavel}) recebeu o aviso')
    else:
        extra['assunto'] = assunto_sem_aviso(ch)
    return alertar_administradores(ch, contrato, exceto=exceto, **extra)


def assunto_sem_aviso(ch):
    """O assunto do alerta ao administrador quando a abertura não avisou
    ninguém: o urgente sem dono leva o nome do alerta dele."""
    if ch.prioridade == URGENTE and ch.responsavel_id is None:
        return ALERTA_URGENTE_SEM_DONO
    return 'Aberto sem ninguém avisado'


def urgente_no_celular(ch, contrato, avisados):
    """Urgente não espera alguém abrir o sino: vai também para o celular de
    quem o sino avisou (só sai depois de o chamado ser gravado)."""
    if ch.prioridade != URGENTE or not avisados:
        return
    from facilities.core import push
    titulo = ALERTA_URGENTE_SEM_DONO if ch.responsavel_id is None else 'Urgente'
    push.avisar_ao_gravar(avisados, f'{titulo}: {ch.numero}',
                          nomes.juntar(nomes.hierarquia(contrato), ch.titulo),
                          f'/chamados/{ch.id}', marca=f'novo-{ch.id}')


def garantir_dono_do_urgente(ch, por, agora, ponto=None):
    """O chamado que VIRA urgente (mudança de prioridade) ou é reaberto
    urgente sem ninguém que possa atender passa pela mesma regra da abertura:
    a pessoa da rota ou o encarregado; sem os dois, a fila, o alerta
    "Chamado urgente não atribuído" e o aviso à gestão.

    → o ``QuemResolve`` usado, ou ``None`` (não é urgente, ou já tem quem
    atenda). ``por``: quem fez a ação (não recebe aviso dela)."""
    if ch.prioridade != URGENTE or not sem_responsavel(ch):
        return None
    quem = responsavel_automatico(ch.client_id, ponto=ponto, agora=agora)
    ch.fila = ch.fila or fila_do_chamado(None, ch.categoria)
    resumo = nomes.juntar(nomes.hierarquia(ch.contrato), onde_do_chamado(ch))
    cuidam = avisados_de_chamado_novo(ch.client_id)
    if quem.atribuido:
        ch.responsavel = quem.user
        ch.responsavel_id = quem.user_id
        _evento(ch, 'atribuido_auto', None,
                f'Atribuído automaticamente a {_texto_do_responsavel(quem)}: o chamado é '
                'urgente e estava sem responsável.')
        avisados = _avisar([quem.user_id], ch, f'Chamado urgente atribuído a você: {ch.titulo}',
                           f'{resumo}. Atribuição automática ({quem.regra}). '
                           f'Prazo: {_prazo_txt(ch)}.', exceto=por.id)
        avisados |= _avisar(cuidam - {quem.user_id}, ch, f'Chamado urgente atribuído: {ch.titulo}',
                            f'{resumo}. Responsável: {_texto_do_responsavel(quem)}, por '
                            'atribuição automática.', exceto=por.id)
    else:
        rotulo = FILAS[ch.fila]
        _evento(ch, 'sem_responsavel', None,
                f'{ALERTA_URGENTE_SEM_DONO}: está na fila {rotulo}. Motivo: {quem.motivo}.')
        avisados = _avisar(cuidam, ch, f'{ALERTA_URGENTE_SEM_DONO}: {ch.titulo}',
                           f'{resumo}. Está na fila {rotulo}. Motivo: {quem.motivo}. Atribua a '
                           'alguém da equipe.', exceto=por.id)
    # A mesma régua da abertura: ninguém da gestão soube (e quem fez a ação não
    # é dela) → o administrador é alertado.
    if not (avisados & cuidam) and por.id not in cuidam:
        assunto, o_que = (
            ('Urgente sem a gestão avisada', 'é urgente e a gestão não recebeu o aviso; o '
             f'responsável é {_texto_do_responsavel(quem)}') if quem.atribuido else
            (ALERTA_URGENTE_SEM_DONO, 'é urgente, está sem responsável e ninguém recebeu o aviso'))
        alertar_administradores(ch, ch.contrato, exceto=por.id, assunto=assunto, o_que=o_que,
                                uma_vez=True)
    urgente_no_celular(ch, ch.contrato, avisados)
    return quem


def _recado_do_urgente(quem):
    """O que a tela acrescenta quando ``garantir_dono_do_urgente`` agiu."""
    if quem.atribuido:
        return f' Responsável automático: {_texto_do_responsavel(quem)}.'
    return (f' {ALERTA_URGENTE_SEM_DONO}: {quem.motivo}. Atribua o chamado a alguém da equipe. '
            f'Para o próximo já nascer com responsável: {quem.acao[0].lower()}{quem.acao[1:]}')


MSG_ESCOLHA_A_FILA = (
    'Esta operação não tem ninguém escalado na rota hoje nem encarregado ativo para receber '
    'o chamado. Escolha a fila de atendimento (Manutenção, Limpeza, Segurança ou Gestão) e '
    'salve de novo: o chamado fica nela, marcado como não atribuído, até alguém da gestão '
    'ou da supervisão atribuir. Nada foi gravado.')


def onde_do_chamado(ch):
    """O "onde" do chamado numa linha, sem repetir nome: o que foi gravado em
    ``chamados.local`` passa pela regra única na SAÍDA (o registro antigo
    guardava "Banheiro 01 · Banheiro 01")."""
    return nomes.juntar(ch.local) if ch.local else ''


def _texto_do_responsavel(quem):
    """ "Ana Souza (encarregado da operação)" — o nome e a regra que escolheu. """
    return f'{quem.nome} ({quem.regra})' if quem.regra else quem.nome


def _trilha_e_avisos_da_abertura(ch, contrato, quem, autor=None, resumo=None):
    """A trilha e os avisos de um chamado que acabou de nascer, iguais para
    toda origem (a tela "Abrir chamado", a rota, o checklist, a preventiva).

    ``quem``: o resultado de ``responsavel_automatico`` (com ``.user`` None,
    o chamado nasce não atribuído, na fila). ``autor``: quem abriu (não
    recebe aviso do que ele mesmo fez). ``resumo``: o começo da mensagem do
    aviso (a preventiva diz o vencimento); sem ele, operação, prioridade e
    onde. → ``(ids avisados, ids de quem cuida da operação)``."""
    exceto = autor.id if autor is not None else None
    cuidam = avisados_de_chamado_novo(ch.client_id)
    resumo = resumo or nomes.juntar(
        nomes.hierarquia(contrato), f'prioridade {ch.prioridade_rotulo.lower()}',
        onde_do_chamado(ch))
    avisados = set()
    if quem.atribuido:
        _evento(ch, 'atribuido_auto', None,
                f'Atribuído automaticamente a {_texto_do_responsavel(quem)}.')
        # O responsável automático recebe "atribuído a você" — e só esse.
        avisados |= _avisar([quem.user_id], ch, f'Chamado atribuído a você: {ch.titulo}',
                            f'{resumo}. Atribuição automática ({quem.regra}). '
                            f'Prazo: {_prazo_txt(ch)}.', exceto=exceto)
        avisados |= _avisar(cuidam - {quem.user_id}, ch, f'Novo chamado: {ch.titulo}',
                            f'{resumo}. Responsável: {_texto_do_responsavel(quem)}, por '
                            'atribuição automática. Troque o responsável se outra pessoa '
                            'for atender.', exceto=exceto)
    else:
        alerta = alerta_sem_dono(ch)
        _evento(ch, 'sem_responsavel', None,
                f'{alerta}: ficou na fila {ch.fila_rotulo}. Motivo: '
                f'{quem.motivo}.')
        titulo = alerta if ch.prioridade == URGENTE else 'Novo chamado'
        avisados |= _avisar(cuidam, ch, f'{titulo}: {ch.titulo}',
                            f'{resumo}. {alerta} — fila {ch.fila_rotulo}. '
                            f'Motivo: {quem.motivo}. Atribua a alguém da equipe.',
                            exceto=exceto)
    urgente_no_celular(ch, contrato, avisados)
    return avisados, cuidam


def abrir_sem_duplicar(user, client_id, titulo, **campos):
    """A porta da tela "Abrir chamado": ``abrir`` à prova de duplo envio.

    O mesmo chamado (mesma pessoa, mesma operação, mesmo título) aberto de
    novo dentro de ``JANELA_REENVIO`` é o formulário enviado duas vezes —
    devolve o primeiro, sem segunda OS e sem segundo aviso a ninguém.
    → ``(chamado, criado)``. O commit é de quem chama.
    """
    try:
        cid = int(client_id)
    except (TypeError, ValueError):
        cid = None
    texto = (titulo or '').strip()[:TITULO_MAX]
    if cid is not None and texto and user.can_access(MODULO_CHAMADOS) \
            and _na_carteira(user, cid):
        _travar_contrato(cid)
        igual = (Chamado.query
                 .filter(Chamado.client_id == cid, Chamado.solicitante_id == user.id,
                         Chamado.origem == ORIGEM_MANUAL, Chamado.titulo == texto,
                         Chamado.status != CANCELADO,
                         Chamado.aberto_em >= datetime.utcnow() - JANELA_REENVIO)
                 .order_by(Chamado.id.desc()).first())
        if igual is not None:
            return igual, False
    return abrir(user, client_id, titulo, **campos), True


def _chamado_vivo_da_ocorrencia(ocorrencia_id):
    return (Chamado.query
            .filter(Chamado.origem == ORIGEM_OCORRENCIA, Chamado.origem_id == ocorrencia_id,
                    Chamado.status != CANCELADO)
            .order_by(Chamado.id.desc()).first())


def chamados_das_ocorrencias(ocorrencia_ids):
    """``{ocorrencia_id: chamado}`` das ocorrências que JÁ viraram chamado.

    Para o painel da Passagem trocar "Abrir chamado" por "Ver OS-00012": o
    gestor relê a lista todo dia e precisa saber, sem clicar, o que já está
    com a manutenção. Chamado cancelado não conta — a ocorrência volta a
    poder virar chamado (a mesma regra de ``abrir_de_ocorrencia``).
    """
    ids = {i for i in (ocorrencia_ids or []) if i}
    if not ids:
        return {}
    return {ch.origem_id: ch for ch in
            Chamado.query.filter(Chamado.origem == ORIGEM_OCORRENCIA,
                                 Chamado.origem_id.in_(ids),
                                 Chamado.status != CANCELADO)
            .order_by(Chamado.id)}


def abrir_de_ocorrencia(user, ocorrencia):
    """A ocorrência da passagem vira chamado — uma vez só.

    Idempotente por (origem, origem_id): o botão fica numa lista que o gestor
    relê todo dia, e o segundo clique devolve o chamado do primeiro. Vale
    também para dois cliques AO MESMO TEMPO (duas abas, a gestora e o
    encarregado): a consulta sozinha deixava os dois passarem, e quem segura
    é o índice único ``uq_chamados_origem_viva`` — o segundo INSERT esbarra
    nele e recebe o chamado do primeiro.

    Chamado CANCELADO não prende a ocorrência: "vamos esperar a reforma" não
    pode deixá-la para sempre apontando para uma OS morta.

    Ocorrência de passagem ainda em rascunho é recusada: só o turno ENCERRADO
    é registro entregue (é o que o painel mostra); o rascunho ainda é do
    encarregado.
    → ``(chamado, criado)``
    """
    from facilities.passagem.analitico import TURNO_ENCERRADO
    from facilities.passagem.models import DiarioConfiguracao, DiarioTurno, OCORRENCIA_CRITICA
    existente = _chamado_vivo_da_ocorrencia(ocorrencia.id)
    if existente is not None:
        return existente, False
    t = db.session.get(DiarioTurno, ocorrencia.turno_id) if ocorrencia.turno_id else None
    if t is not None and t.status != TURNO_ENCERRADO:
        raise RecusaChamado('Esta ocorrência é de uma passagem de turno que ainda não foi '
                            'encerrada. Encerre a passagem e depois abra o chamado.', 409)
    cfg = db.session.get(DiarioConfiguracao, t.configuracao_id) if t else None
    area_id = cfg.area_id if cfg is not None else None
    tipo = (ocorrencia.tipo or 'Ocorrência').strip()
    descricao = (ocorrencia.descricao or '').strip()
    titulo = f'{tipo}: {descricao}' if descricao else tipo
    prioridade = 'alta' if (ocorrencia.gravidade or '') == OCORRENCIA_CRITICA else 'media'
    texto = descricao
    if ocorrencia.referencia:
        texto = f'{texto}\n\nReferência: {ocorrencia.referencia}'.strip()
    texto = f'{texto}\n\nAberto a partir da ocorrência registrada na passagem de turno.'.strip()
    try:
        # SAVEPOINT: se o índice recusar, desfaz só este chamado (evento e
        # avisos juntos), e o resto do pedido de quem chamou continua de pé.
        with db.session.begin_nested():
            ch = abrir(user, ocorrencia.client_id, titulo, descricao=texto,
                       categoria='outro', prioridade=prioridade, area_id=area_id,
                       origem=ORIGEM_OCORRENCIA, origem_id=ocorrencia.id)
    except IntegrityError:
        existente = _chamado_vivo_da_ocorrencia(ocorrencia.id)
        if existente is None:
            raise
        return existente, False
    return ch, True


# ── Transições ──────────────────────────────────────────────────────────

def _exigir(cond, mensagem, status=403):
    if not cond:
        raise RecusaChamado(mensagem, status)


def chamado_para_alterar(chamado_id):
    """O chamado TRAVADO até o commit (``SELECT … FOR NO KEY UPDATE``).

    Duas pessoas agindo no mesmo chamado ao mesmo tempo — o duplo clique em
    "Marcar como resolvido", a gestora cancelando enquanto o encarregado
    comenta — fazem fila aqui: o segundo pedido só lê o chamado depois que o
    primeiro gravou, e ``executar`` confere a ação contra o estado NOVO. Sem
    a trava, os dois liam "em atendimento" e os dois gravavam (e um
    "resolver" atrasado ressuscitava chamado cancelado). ``populate_existing``
    relê mesmo que o chamado já esteja na sessão. No SQLite (testes) a
    cláusula é ignorada — lá as escritas já são em fila.
    """
    return db.session.get(Chamado, chamado_id, with_for_update={'key_share': True},
                          populate_existing=True)


def _reenvio(user, ch, acao, texto):
    """O mesmo pedido chegando de novo (duplo clique, rede que repete o POST,
    "voltar" e reenviar)?

    É reenvio quando o ÚLTIMO passo da trilha é esta mesma ação, desta mesma
    pessoa, com o mesmo texto, há menos de ``JANELA_REENVIO``. Aí nada se
    grava — nem segundo evento, nem segundo aviso, nem segunda foto — e a
    tela confirma como se fosse o primeiro: para quem tocou, foi.
    """
    tipo = EVENTO_DA_ACAO.get(acao)
    if tipo is None or ch.id is None:
        return False
    ultimo = (ChamadoEvento.query.filter_by(chamado_id=ch.id)
              .order_by(ChamadoEvento.id.desc()).first())
    if ultimo is None or ultimo.tipo != tipo or ultimo.created_by != user.id:
        return False
    if datetime.utcnow() - ultimo.created_at > JANELA_REENVIO:
        return False
    return acao not in ACOES_COM_TEXTO or (ultimo.texto or '') == texto


def executar(user, ch, acao, form):
    """Aplica uma ação da tela ao chamado. O commit é de quem chama.

    Quem chama deve ter carregado o chamado com ``chamado_para_alterar``: a
    conferência abaixo só vale contra o estado de AGORA. → ``Feito``.
    """
    texto = (form.get('texto') or '').strip()
    if _reenvio(user, ch, acao, texto):
        return Feito(CONFIRMACAO[acao], False, 'success')
    _exigir(acao in acoes_disponiveis(user, ch),
            'Esta ação não está disponível para você neste momento do chamado '
            f'(situação atual: {ch.status_rotulo.lower()}).')
    agora = datetime.utcnow()
    mensagem = CONFIRMACAO.get(acao)
    tom = 'success'

    if acao == 'comentar':
        _exigir(texto, 'Escreva o comentário.', 400)
        _evento(ch, 'comentario', user, texto)
        interessados = {ch.solicitante_id, ch.responsavel_id} | gestores_do_contrato(ch.client_id)
        _avisar(interessados, ch, 'Novo comentário', texto[:300], exceto=user.id)

    elif acao == 'atribuir':
        candidatos = {u.id: u for u in tecnicos_do_contrato(ch.client_id)}
        # Sem ninguém para receber, a troca não acontece em silêncio: a
        # recusa diz o motivo e o que fazer (a tela bloqueia com a mesma frase).
        _exigir(candidatos, MSG_NINGUEM_PARA_ATRIBUIR, 400)
        try:
            rid = int(form.get('responsavel_id'))
        except (TypeError, ValueError):
            raise RecusaChamado('Escolha quem vai atender.', 400)
        _exigir(rid in candidatos, 'Essa pessoa não atende esta operação.', 400)
        nome = candidatos[rid].name
        if rid == ch.responsavel_id:
            # A lista "Trocar responsável" já abre com o atual escolhido:
            # salvar sem mexer gravava "Responsável: Caio (antes: Caio)" e um
            # segundo "atribuído a você".
            return Feito(f'{nome} já é o responsável por este chamado.', False, 'info')
        anterior = ch.responsavel
        ch.responsavel_id = rid
        _evento(ch, 'atribuido', user,
                f'Responsável: {nome}' + (f' (antes: {anterior.name})' if anterior else ''))
        avisados = _avisar([rid], ch, f'Chamado atribuído a você: {ch.titulo}',
                           f'Prioridade {ch.prioridade_rotulo.lower()} · prazo {_prazo_txt(ch)}.',
                           exceto=user.id)
        if anterior is not None:
            # Quem perdeu o chamado precisa saber — senão continua achando
            # que é dele e vai ao local à toa.
            _avisar([anterior.id], ch, f'Chamado passou para {nome}: {ch.titulo}',
                    'Você não é mais o responsável por este chamado.', exceto=user.id)
        mensagem = (f'Chamado atribuído a {nome}, que já recebeu o aviso.' if rid in avisados
                    else f'Chamado atribuído a {nome}.')

    elif acao == 'prioridade':
        nova = form.get('prioridade')
        _exigir(nova in PRIORIDADES, 'Prioridade inválida.', 400)
        if nova == ch.prioridade:
            return Feito('A prioridade já era essa; nada mudou.', False, 'info')
        # O prazo acompanha a prioridade, contado da ABERTURA: subir para
        # urgente um chamado de três dias o põe atrasado na hora — e é
        # verdade, ele está.
        ch.prioridade = nova
        # As pausas já encerradas continuam valendo (D8).
        ch.prazo = prazo_para(nova, ch.aberto_em, ch.client_id) + \
            timedelta(seconds=ch.pausa_total_seg or 0)
        _prazo_mudou(ch, agora)
        _evento(ch, 'prioridade', user,
                f'Prioridade {PRIORIDADES[nova].lower()}' + (f' — {texto}' if texto else ''))
        # Quem atende precisa saber que a régua mudou: o urgente que ninguém
        # avisou fica na fila do "média" até estourar.
        atrasado = ' — já está atrasado' if ch.atrasado(agora) else ''
        # Virou urgente sem ninguém que possa atender? Vale a regra da abertura.
        quem = garantir_dono_do_urgente(ch, user, agora, ponto=_ponto_do_chamado(ch))
        # Quem pediu também: o prazo que lhe foi prometido mudou. (Quem acabou
        # de receber o urgente já tem o aviso de "atribuído a você".)
        _avisar([None if quem and quem.atribuido else ch.responsavel_id, ch.solicitante_id],
                ch, f'Prioridade mudou: {ch.titulo}',
                f'Agora {PRIORIDADES[nova].lower()} · prazo {_prazo_txt(ch)}{atrasado}.'
                + (f' Motivo: {texto[:200]}' if texto else ''), exceto=user.id)
        mensagem = (f'Prioridade alterada para {PRIORIDADES[nova].lower()}. '
                    f'Novo prazo: {_prazo_txt(ch)}.')
        if quem is not None:
            mensagem += _recado_do_urgente(quem)
            tom = 'success' if quem.atribuido else 'warning'

    elif acao == 'iniciar':
        if ch.responsavel_id is None:
            ch.responsavel_id = user.id
        ch.status = EM_ATENDIMENTO
        ch.iniciado_em = ch.iniciado_em or agora
        _evento(ch, 'iniciado', user, texto or None)

    elif acao == 'aguardar':
        _exigir(texto, 'Diga o que está faltando (peça, terceiro, acesso…).', 400)
        ch.status = AGUARDANDO
        ch.motivo_espera = texto[:300]
        _pausar(ch, agora)
        _evento(ch, 'aguardando', user, texto + ' — o prazo fica parado enquanto espera.')

    elif acao == 'retomar':
        ch.status = EM_ATENDIMENTO
        ch.motivo_espera = None
        _retomar_relogio(ch, agora)
        _evento(ch, 'retomado', user, (texto + ' — ' if texto else '') +
                f'novo prazo: {_prazo_txt(ch)}.')

    elif acao == 'resolver':
        _exigir(texto, 'Descreva o que foi feito.', 400)
        _retomar_relogio(ch, agora)
        ch.status = RESOLVIDO
        ch.solucao = texto
        ch.resolvido_em = agora
        ch.motivo_espera = None
        if ch.responsavel_id is None:
            ch.responsavel_id = user.id
        _evento(ch, 'resolvido', user, texto)
        avisados = _avisar([ch.solicitante_id], ch, f'Chamado resolvido: {ch.titulo}',
                           'Confira no local e confirme — ou reabra se não ficou bom.',
                           exceto=user.id)
        if avisados:
            from facilities.core import push
            push.avisar_ao_gravar(avisados, f'Resolvido: {ch.numero}',
                                  f'{ch.titulo} — confira e confirme.', f'/chamados/{ch.id}',
                                  marca=f'resolvido-{ch.id}')
            mensagem = 'Chamado marcado como resolvido. Quem pediu foi avisado para conferir.'

    elif acao == 'confirmar':
        ch.status = FECHADO
        ch.fechado_em = agora
        _evento(ch, 'fechado', user, texto or 'Solução confirmada.')
        # O técnico fica sabendo que o serviço foi aceito — e que não volta.
        _avisar([ch.responsavel_id], ch, f'Chamado fechado: {ch.titulo}',
                f'{user.name} confirmou que ficou bom.', exceto=user.id)

    elif acao == 'reabrir':
        _exigir(texto, 'Diga o que ainda não ficou bom.', 400)
        ch.status = EM_ATENDIMENTO
        ch.resolvido_em = None
        # Reaberto é serviço refeito: prazo novo pela régua e os avisos de
        # prazo valem de novo (antes o reaberto atrasado não avisava ninguém).
        ch.prazo = prazo_para(ch.prioridade, agora, ch.client_id)
        ch.aviso_vencendo_em = None
        ch.aviso_vencido_em = None
        _evento(ch, 'reaberto', user, f'{texto} — novo prazo: {_prazo_txt(ch)}.')
        _avisar(quem_atende(ch), ch, f'Chamado reaberto: {ch.titulo}', texto[:300],
                exceto=user.id)
        quem = garantir_dono_do_urgente(ch, user, agora, ponto=_ponto_do_chamado(ch))
        if quem is not None:
            mensagem += _recado_do_urgente(quem)
            tom = 'success' if quem.atribuido else 'warning'

    elif acao == 'cancelar':
        _exigir(texto, 'Diga por que o chamado está sendo cancelado.', 400)
        _retomar_relogio(ch, agora)
        ch.status = CANCELADO
        ch.cancelado_em = agora
        _evento(ch, 'cancelado', user, texto)
        _avisar([ch.solicitante_id, ch.responsavel_id], ch,
                f'Chamado cancelado: {ch.titulo}', texto[:300], exceto=user.id)

    else:  # pragma: no cover - acoes_disponiveis já barra
        raise RecusaChamado('Ação desconhecida.', 400)
    return Feito(mensagem, True, tom)


def _ponto_do_chamado(ch):
    """O ponto (área com QR) do chamado, quando o sistema o guarda: o da
    ordem preventiva (o do plano)."""
    from facilities.preventiva.servico import ordem_do_chamado
    ciclo = ordem_do_chamado(ch)
    return ciclo.plano.ponto if ciclo is not None else None


# N9: trocar ou atribuir responsável sem ninguém disponível. A mesma frase
# na tela (que bloqueia a ação) e na recusa do servidor.
MSG_NINGUEM_PARA_ATRIBUIR = (
    'Não há ninguém disponível para receber este chamado: nenhuma pessoa ativa (encarregado, '
    'técnico, supervisor, coordenador ou gerente) está ligada a esta operação. Ligue alguém '
    'à operação em Pessoas e acessos e atribua de novo. O responsável não foi trocado.')

# O chamado sem prazo: o motivo e o que fazer (a tela nunca mostra "—" mudo).
MOTIVO_SEM_PRAZO = ('este chamado não tem prazo gravado (ordem antiga, ou aberta por uma '
                    'rotina que não definiu prazo)')
ACAO_SEM_PRAZO = ('Mude a prioridade do chamado (em "Mudar prioridade"): o prazo é calculado '
                  'pela régua da operação a partir da abertura.')


def _prazo_txt(ch):
    from facilities import tempo
    return tempo.fmt(ch.prazo) if ch.prazo else 'sem prazo definido'


def fila_de(ch):
    """A fila do chamado → ``(chave, rótulo)``. O chamado antigo, de antes
    de a fila existir, mostra a da categoria dele (nada é regravado)."""
    chave = ch.fila if ch.fila in FILAS else fila_do_chamado(None, ch.categoria)
    return chave, FILAS[chave]


def _proximo_passo(ch):
    """O que acontece agora com o chamado, em uma frase (N6)."""
    resp = ch.responsavel.name if ch.responsavel else 'o responsável'
    if ch.status == ABERTO:
        return f'Aguardando {resp} iniciar o atendimento.'
    if ch.status == EM_ATENDIMENTO:
        return f'Em atendimento: {resp} resolve e registra o que foi feito.'
    if ch.status == AGUARDANDO:
        return ('Em espera' + (f' ({ch.motivo_espera})' if ch.motivo_espera else '')
                + ': o prazo está parado. Retomar o atendimento quando o que falta chegar.')
    if ch.status == RESOLVIDO:
        quem = ch.solicitante_nome or 'quem pediu'
        return f'{quem} confere no local e confirma — ou reabre, se não ficou bom.'
    if ch.status == FECHADO:
        return 'Nenhum: o chamado está fechado.'
    return 'Nenhum: o chamado foi cancelado.'


def acompanhamento_do_chamado(ch, agora=None, memo=None):
    """Responsável + previsão + próximo passo do chamado, no formato único
    de ``facilities.responsavel.acompanhamento`` (N6) — nenhum dos três fica
    em branco.

    O responsável que a tela mostra:

    * gravado e ativo, de quem RESOLVE (técnico, supervisor, encarregado,
      ASG): é ele;
    * gravado e ativo, da GESTÃO (gerente, coordenador, administrador): a
      regra do dono (``responsavel.exibir``) — aparece quem resolve no posto
      (a pessoa da rota ou o encarregado) e a gestão vai em "Acompanha"; sem
      ninguém no posto, "Não atribuído — está com a gestão: Fulano";
    * ninguém gravado, ou gravado que não pode mais atender (desativado,
      perdeu a operação): "Não atribuído", com o motivo e o que fazer — e a
      sugestão de quem a regra indica. O chamado NÃO aparece no nome de quem
      não foi atribuído de fato (essa pessoa não recebeu aviso nem tem as
      ações do responsável).

    ``memo``: um dicionário de quem monta uma lista, para a regra ser
    consultada uma vez por operação, e não uma por chamado."""
    from facilities import responsavel
    agora = agora or datetime.utcnow()
    memo = memo if memo is not None else {}
    gravado = ch.responsavel
    previsao = responsavel.previsao(ch.prazo, agora, MOTIVO_SEM_PRAZO, ACAO_SEM_PRAZO)
    # "Vencida" é a régua do chamado: o prazo só estoura com o relógio
    # andando (em "Aguardando" ele está parado; resolvido não vence mais).
    previsao['vencida'] = ch.atrasado(agora)
    if not ch.em_aberto:
        # Resolvido, fechado ou cancelado: quem atendeu é quem está gravado —
        # a regra de "quem está na rota hoje" não reescreve o que já passou.
        if gravado is not None:
            quem = {'id': gravado.id, 'nome': gravado.name, 'papel': responsavel.PAPEL_ATRIBUIDO,
                    'regra': None, 'rotulo': gravado.name, 'atribuido': True,
                    'motivo': None, 'acao': None, 'acompanha': None}
        else:
            quem = {'id': None, 'nome': None, 'papel': None, 'regra': None,
                    'rotulo': responsavel.NAO_ATRIBUIDO, 'atribuido': False,
                    'motivo': 'o chamado saiu de "em aberto" sem ninguém atribuído',
                    'acao': 'Nada a fazer agora: o chamado não está mais em aberto.',
                    'acompanha': None}
        return {'responsavel': quem, 'previsao': previsao, 'proximo_passo': _proximo_passo(ch)}
    chave = ('ativo', ch.responsavel_id, ch.client_id)
    if chave not in memo:
        memo[chave] = responsavel_ativo(ch.responsavel_id, ch.client_id)
    if memo[chave]:
        chave = ('exibir', ch.responsavel_id, ch.client_id)
        if chave not in memo:
            memo[chave] = responsavel.exibir(gravado, ch.client_id, agora)
        quem = dict(memo[chave])
    else:
        chave = ('regra', ch.client_id)
        if chave not in memo:
            memo[chave] = responsavel_automatico(ch.client_id, agora=agora)
        sugestao = memo[chave]
        if gravado is not None:
            motivo = (f'o responsável gravado, {gravado.name}, está inativo ou não cuida mais '
                      'desta operação')
        else:
            motivo = 'ninguém foi atribuído a este chamado'
        if sugestao.atribuido:
            acao = (f'Atribua o chamado — pela regra, a {_texto_do_responsavel(sugestao)} — '
                    'para a pessoa receber o aviso e poder atender.')
        else:
            acao = ('Atribua o chamado a alguém da equipe. Para o próximo já nascer com '
                    f'responsável: {sugestao.acao[0].lower()}{sugestao.acao[1:]}')
        quem = {'id': None, 'nome': None, 'papel': None, 'regra': None,
                'rotulo': responsavel.NAO_ATRIBUIDO, 'atribuido': False,
                'motivo': motivo, 'acao': acao, 'acompanha': None}
    passo = _proximo_passo(ch)
    if not quem['atribuido']:
        passo = 'Atribuir um responsável: ' + quem['acao']
    elif ch.origem == ORIGEM_PREVENTIVA and ch.atrasado(agora):
        passo = (f'{quem["nome"]} faz o checklist no aplicativo, lendo o QR do ponto: a '
                 'preventiva está vencida.')
    return {'responsavel': quem, 'previsao': previsao, 'proximo_passo': passo}


# ── Números ─────────────────────────────────────────────────────────────

def indicadores(client_ids, dias=30, agora=None, so_reais=False):
    """O resumo do topo da tela de chamados, para a carteira dada.

    * agora: em aberto, atrasados, aguardando confirmação e SEM RESPONSÁVEL
      (em aberto sem ninguém que possa atender — ``sem_responsavel``);
    * nos últimos ``dias``: resolvidos, % resolvidos dentro do prazo e o
      tempo médio da abertura à solução (em horas).

    O "% no prazo" só mede o que TINHA prazo: o chamado sem prazo não cumpriu
    nem estourou nada, e ficava contado como "no prazo" — agora sai do
    numerador e do denominador (``resolvidos_sem_prazo`` diz quantos são).
    Sem nenhum resolvido com prazo, o percentual é ``None`` ("Sem dados").

    ``so_reais``: quando a conta SOMA várias operações, as de teste e de
    estresse ficam fora (``facilities.de_teste``); ``de_teste_em_aberto`` diz
    quantos chamados em aberto ficaram de fora por isso. A tela de UMA
    operação (o filtro) não tira nada.
    """
    agora = agora or datetime.utcnow()
    base = Chamado.query
    if client_ids is not None:
        base = base.filter(Chamado.client_id.in_(client_ids or [-1]))
    de_teste_em_aberto = 0
    if so_reais:
        from facilities import de_teste
        fora = de_teste.ids_de_teste()
        if fora:
            de_teste_em_aberto = base.filter(Chamado.client_id.in_(fora),
                                             Chamado.status.in_(STATUS_EM_ABERTO)).count()
            base = base.filter(Chamado.client_id.notin_(fora))
    abertos = base.filter(Chamado.status.in_(STATUS_EM_ABERTO)).all()
    atrasados = [c for c in abertos if c.atrasado(agora)]
    aguardando = sum(1 for c in abertos if c.status == AGUARDANDO)
    aguardando_conf = base.filter(Chamado.status == RESOLVIDO).count()
    pode = {}
    sem_dono = 0
    for c in abertos:
        chave = (c.responsavel_id, c.client_id)
        if chave not in pode:
            pode[chave] = responsavel_ativo(*chave)
        sem_dono += not pode[chave]
    desde = agora - timedelta(days=dias)
    resolvidos = base.filter(Chamado.resolvido_em.isnot(None),
                             Chamado.resolvido_em >= desde).all()
    com_prazo = [c for c in resolvidos if c.prazo is not None]
    no_prazo = [c for c in com_prazo if c.resolvido_em <= c.prazo]
    horas = [(c.resolvido_em - c.aberto_em).total_seconds() / 3600 for c in resolvidos]
    return {
        'em_aberto': len(abertos),
        'atrasados': len(atrasados),
        'aguardando': aguardando,
        'aguardando_confirmacao': aguardando_conf,
        'sem_responsavel': sem_dono,
        'resolvidos': len(resolvidos),
        'resolvidos_com_prazo': len(com_prazo),
        'resolvidos_sem_prazo': len(resolvidos) - len(com_prazo),
        'pct_no_prazo': round(100.0 * len(no_prazo) / len(com_prazo), 1) if com_prazo else None,
        'horas_medias': round(sum(horas) / len(horas), 1) if horas else None,
        'dias': dias,
        'de_teste_em_aberto': de_teste_em_aberto,
    }


# ── Avisos de prazo (Fase 5) ─────────────────────────────────────────────

ANTECEDENCIA_MAX = timedelta(hours=2)
ANTECEDENCIA_MIN = timedelta(minutes=30)
# Venceu há mais que isto (chamado antigo, agendador parado): marca como
# avisado sem disparar — senão o primeiro rodar despeja um aviso por chamado
# velho de uma vez.
VENCIDO_HA_MUITO = timedelta(hours=24)


def _antecedencia(ch):
    """Quanto antes avisar: um quarto do prazo, entre 30 min e 2 h."""
    total = (ch.prazo - ch.aberto_em) if ch.prazo and ch.aberto_em else ANTECEDENCIA_MAX
    return min(ANTECEDENCIA_MAX, max(ANTECEDENCIA_MIN, total / 4))


def _prazo_sem_destinatario(ch, assunto, o_que):
    """O aviso de prazo não achou ninguém (sem responsável ativo e sem gestão
    nem supervisão na operação): o administrador é alertado — uma vez por
    chamado e por assunto — e o aviso NÃO é dado como entregue: quando alguém
    passar a cuidar da operação, a próxima passada da rotina avisa."""
    alertar_administradores(
        ch, ch.contrato, assunto=assunto, o_que=o_que, uma_vez=True,
        porque='o chamado não tem responsável ativo e não há gestor nem supervisor ativo '
               'ligado a esta operação')


def avisar_prazos(agora=None):
    """Vence em breve: avisa quem atende (``quem_atende``: o responsável, ou
    quem cuida da operação — gestão e supervisão — se ele não pode mais
    atender ou o chamado não tem responsável). Venceu: quem atende e a
    gestão. Cada aviso uma vez só; em "Aguardando" o relógio está parado
    (D8). Aviso que não achou NINGUÉM não é marcado como entregue: o
    administrador é alertado (``_prazo_sem_destinatario``) e a rotina tenta
    de novo na próxima passada."""
    from facilities import tempo
    from facilities.core import push
    from facilities.chamados.models import STATUS_CONTA_PRAZO
    from facilities.preventiva.servico import escalar_vencidas
    agora = agora or datetime.utcnow()
    # A ordem preventiva vencida tem a escalada dela (responsável pela regra e
    # aviso à gestão), e não este "Prazo vencido": um aviso só.
    n = escalar_vencidas(agora)
    for ch in Chamado.query.filter(Chamado.status.in_(STATUS_CONTA_PRAZO),
                                   Chamado.prazo.isnot(None),
                                   Chamado.aviso_vencido_em.is_(None)).all():
        if ch.origem == ORIGEM_PREVENTIVA and agora > ch.prazo:
            continue
        link = f'/chamados/{ch.id}'
        quem = quem_atende(ch)
        if agora - ch.prazo > VENCIDO_HA_MUITO:
            ch.aviso_vencido_em = agora
            ch.aviso_vencendo_em = ch.aviso_vencendo_em or agora
        elif agora > ch.prazo:
            todos = quem | gestores_do_contrato(ch.client_id)
            # O push vai só a quem o sino aceitou (ativo, com a operação na carteira).
            avisados = _avisar(todos, ch, f'Prazo vencido: {ch.titulo}',
                               f'{ch.numero} venceu às {tempo.fmt(ch.prazo, "%d/%m %H:%M")}.')
            if not avisados:
                _prazo_sem_destinatario(
                    ch, 'Prazo vencido sem ninguém avisado',
                    f'venceu às {tempo.fmt(ch.prazo, "%d/%m %H:%M")} e ninguém recebeu o aviso')
                continue
            push.avisar_ao_gravar(avisados, f'Prazo vencido: {ch.numero}', ch.titulo, link,
                                  marca=f'prazo-{ch.id}')
            ch.aviso_vencido_em = agora
            ch.aviso_vencendo_em = ch.aviso_vencendo_em or agora
            n += 1
        elif ch.aviso_vencendo_em is None and ch.prazo - agora <= _antecedencia(ch):
            avisados = _avisar(quem, ch, f'Vence às {tempo.fmt(ch.prazo, "%H:%M")}: {ch.titulo}',
                               f'{ch.numero} · prioridade {ch.prioridade_rotulo.lower()}.')
            if not avisados:
                _prazo_sem_destinatario(
                    ch, 'Prazo perto de vencer sem ninguém avisado',
                    f'vence às {tempo.fmt(ch.prazo, "%d/%m %H:%M")} e ninguém recebeu o aviso')
                continue
            push.avisar_ao_gravar(avisados, f'Vence às {tempo.fmt(ch.prazo, "%H:%M")}: {ch.numero}',
                                  ch.titulo, link, marca=f'prazo-{ch.id}')
            ch.aviso_vencendo_em = agora
            n += 1
    return n


# Decisão do dono (18/10/2026): o chamado resolvido NÃO fecha sozinho — só
# quem abriu é lembrado de conferir e confirmar.
LEMBRAR_CONFIRMACAO_APOS = timedelta(hours=24)


def lembrar_confirmacao(agora=None):
    """A parte do agendador: resolvido há mais de 24 h sem confirmação → um
    lembrete (sino e celular) para quem abriu. Uma vez por resolução: se
    reabrir e resolver de novo, lembra de novo.

    Quem abriu não recebe mais aviso desta operação (saiu, foi desativado,
    perdeu a operação)? O lembrete vai à gestão dela, que também confirma
    (``pode_confirmar``). Sem ninguém para lembrar, a trilha NÃO diz que o
    lembrete foi enviado: o administrador é alertado (uma vez) e a rotina
    tenta de novo na próxima passada."""
    from facilities.core import push
    agora = agora or datetime.utcnow()
    n = 0
    for ch in Chamado.query.filter(Chamado.status == RESOLVIDO,
                                   Chamado.resolvido_em <= agora - LEMBRAR_CONFIRMACAO_APOS).all():
        ja = ChamadoEvento.query.filter(ChamadoEvento.chamado_id == ch.id,
                                        ChamadoEvento.tipo == 'lembrete',
                                        ChamadoEvento.created_at >= ch.resolvido_em).first()
        if ja is not None:
            continue
        texto = 'Lembrete para quem abriu conferir e confirmar.'
        avisados = _avisar([ch.solicitante_id], ch, f'Falta confirmar: {ch.titulo}',
                           'O chamado foi resolvido. Confira no local e confirme — '
                           'ou reabra se não ficou bom.')
        if not avisados:
            texto = ('Lembrete para a gestão da operação conferir e confirmar: quem abriu não '
                     'recebe mais os avisos desta operação.')
            avisados = _avisar(gestores_do_contrato(ch.client_id), ch,
                               f'Falta confirmar: {ch.titulo}',
                               'O chamado foi resolvido e quem abriu não recebe mais os avisos '
                               'desta operação. Confira e confirme — ou reabra se não ficou bom.')
        if not avisados:
            alertar_administradores(
                ch, ch.contrato, assunto='Resolvido sem ninguém para confirmar', uma_vez=True,
                o_que='está resolvido há mais de um dia e ninguém foi lembrado de confirmar',
                porque='quem abriu não recebe mais os avisos desta operação e não há gestor '
                       'ativo ligado a ela')
            continue
        push.avisar_ao_gravar(avisados, f'Falta confirmar: {ch.numero}', ch.titulo,
                              f'/chamados/{ch.id}', marca=f'resolvido-{ch.id}')
        db.session.add(ChamadoEvento(chamado_id=ch.id, tipo='lembrete', created_at=agora,
                                     texto=texto))
        n += 1
    return n
