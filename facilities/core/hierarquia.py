"""A cadeia de pessoas e a carteira de locais que sai dela (Fase 2).

    Gerente ── responsável por clientes (``contratantes.gerente_id``)
    └─ Coordenador
       └─ Supervisor
          └─ Encarregado · Técnico
             └─ ASG

Regras (decisões D44, D46, P9 a P12, P15):

* Cada pessoa tem UM superior direto, num nível acima (pular nível vale).
  Como o nível do superior é sempre menor, a cadeia não fecha ciclo.
* QUEM pode ser o superior é dito POR PERFIL (``SUPERIORES_POR_PERFIL``,
  teste de estresse 4): o gerente não responde a ninguém; o coordenador, só
  a gerente; o supervisor, a gerente ou coordenador; encarregado e técnico,
  a gerente, coordenador ou supervisor; o ASG, a esses ou ao encarregado
  (nunca ao técnico, que não lidera equipe). A conferência é do servidor
  (``validar_superior``) em todo caminho que grava o superior: Pessoas e
  acessos, o convite e a conta que nasce do convite.
* A carteira de uma pessoa é: os locais vinculados a ela (``user_clients``)
  + para o gerente, todos os locais dos clientes pelos quais responde
  + a carteira de cada pessoa ATIVA abaixo dela, em qualquer profundidade.
  Ou seja: quem está acima vê tudo o que os de baixo veem.
* Administrador e diretoria (``visualizador``) não têm carteira: veem tudo
  (``None``). A diretoria vê tudo SEMPRE, venha do convite ou da tela
  "Pessoas e acessos", com ou sem a caixinha (R5, 05/11/2026).
* "Acesso a todos os locais" (``all_clients``) só abre o grupo inteiro para
  a gestão (gerente e coordenador). Para supervisor, encarregado e técnico
  (R1, 05/11/2026) a caixinha vale os locais da gestão logo ACIMA dela na
  cadeia (o primeiro gerente ou coordenador subindo): o técnico volante do
  coordenador cobre todos os locais do coordenador, não os do grupo. Sem
  gestão acima, fica só com a carteira dela.
* O cliente (Fase 9B) vê os locais ativos do SEU cliente (``cliente_id``) —
  nunca "todos os locais", mesmo com a caixinha marcada por engano.

A conta é feita uma vez por requisição para quem está logado (``g``).
"""
from flask import g, has_request_context

from facilities.extensions import db
from facilities.core.models import (NIVEL_NA_CADEIA, PERFIS, PERFIS_DE_GESTAO, Client, User,
                                    user_clients)

# Quem tem cadeia de gestão própria: a gestão acima de alguém na cadeia.
GESTAO_NA_CADEIA = ('gerente', 'pleno')

# Teste de estresse 4: a quem cada perfil pode responder. A régua era só "um
# nível acima" (``NIVEL_NA_CADEIA``), e por ela o servidor aceitava o ASG
# abaixo de um técnico (nível 4 < 5) — par que tela nenhuma oferece — e as
# telas ofereciam nomes que o servidor recusava. Agora a régua é esta tabela,
# uma só para o servidor e para as telas (que a recebem pronta):
#
#   perfil da pessoa → perfis que podem ser o superior direto dela.
#
# Quem não está aqui (administrador, diretoria, cliente) fica fora da cadeia.
# Todo perfil da tabela está num nível ACIMA de quem responde a ele
# (``tests/test_teste_estresse_4.py`` confere): a cadeia não fecha ciclo.
SUPERIORES_POR_PERFIL = {
    'gerente': (),
    'pleno': ('gerente',),
    'supervisor': ('gerente', 'pleno'),
    'encarregado': ('gerente', 'pleno', 'supervisor'),
    'tecnico': ('gerente', 'pleno', 'supervisor'),
    'asg': ('gerente', 'pleno', 'supervisor', 'encarregado'),
}

# Como a recusa escreve cada perfil no meio da frase.
_NA_FRASE = {'gerente': 'gerente', 'pleno': 'coordenador', 'supervisor': 'supervisor',
             'encarregado': 'encarregado', 'tecnico': 'técnico', 'asg': 'ASG'}


class CadeiaInvalida(ValueError):
    """Superior impossível (mensagem pronta para a tela)."""


def subordinados(user_id, so_ativos=True):
    """Ids das pessoas abaixo de ``user_id``, em qualquer profundidade.

    A busca ATRAVESSA quem está desativado (o supervisor que saiu ainda liga
    o coordenador aos encarregados dele, até alguém ser reposto), mas por
    padrão só devolve os ativos.
    """
    vistos, ativos = set(), set()
    fronteira = {user_id}
    while fronteira:
        filhos = db.session.query(User.id, User.is_active).filter(
            User.superior_id.in_(fronteira), User.is_deleted.is_(False)).all()
        novos = {uid for uid, _ in filhos} - vistos - {user_id}
        ativos |= {uid for uid, ativo in filhos if ativo and uid in novos}
        vistos |= novos
        fronteira = novos
    return ativos if so_ativos else vistos


def _locais_diretos(user_ids):
    """Locais vinculados às pessoas + os dos clientes de quem é gerente."""
    if not user_ids:
        return set()
    from facilities.cadastros.models import Contratante
    ids = {cid for (cid,) in db.session.query(user_clients.c.client_id).filter(
        user_clients.c.user_id.in_(user_ids))}
    ids |= {cid for (cid,) in db.session.query(Client.id).join(
        Contratante, Client.contratante_id == Contratante.id).filter(
        Contratante.gerente_id.in_(user_ids),
        User.query.filter(User.id == Contratante.gerente_id,
                          User.role == 'gerente').exists())}
    return ids


def _carteira_da_cadeia(user_id):
    """Os locais da pessoa pela cadeia: os dela + os de quem está abaixo."""
    return _locais_diretos({user_id} | subordinados(user_id))


def _locais_da_gestao_acima(user):
    """R1: os locais da gestão logo acima da pessoa — o primeiro gerente ou
    coordenador subindo a cadeia (a leitura mais estreita da regra: o
    técnico volante do coordenador cobre os locais do coordenador, não os de
    todo o gerente)."""
    for p in cadeia_acima(user):
        if p.role in GESTAO_NA_CADEIA and not p.is_deleted:
            return _carteira_da_cadeia(p.id)
    return set()


def carteira(user):
    """``None`` = vê tudo; senão o conjunto de ids de locais que a pessoa vê."""
    papel = user._effective_role()
    if papel == 'cliente':
        from facilities.portal.servico import locais_do_cliente
        return {c.id for c in locais_do_cliente(user)}
    if papel in ('master', 'visualizador'):
        return None
    todos = bool(getattr(user, 'all_clients', False))
    if todos and papel in PERFIS_DE_GESTAO:
        return None
    if has_request_context():
        cache = g.setdefault('_carteiras', {})
        if user.id in cache:
            return cache[user.id]
    ids = _carteira_da_cadeia(user.id)
    if todos:
        ids |= _locais_da_gestao_acima(user)
    if has_request_context():
        g._carteiras[user.id] = ids
    return ids


def quem_ve_o_local(client_id):
    """Os ids de quem tem o local na carteira — a MESMA conta de ``carteira``,
    feita de baixo para cima (uma consulta, não uma carteira por pessoa).

    É a régua de "quem cuida do local" para avisos e para quem pode receber
    um chamado (R4): o gerente pelo cliente, o coordenador e o supervisor
    pela cadeia, o volante com "todos" pela gestão acima dele (R1). Fica de
    fora o "vê tudo" sem cadeia — administrador, diretoria e o gestor que só
    tem a caixinha "todos os locais": aviso de todo local da casa a quem não
    cuida dele ensina a ignorar aviso. Quem chama filtra ativos e papéis.
    """
    return quem_ve_os_locais([client_id])


def quem_ve_os_locais(client_ids):
    """``quem_ve_o_local`` para VÁRIOS locais de uma vez: os ids de quem tem
    ao menos um deles na carteira. É a régua de "quem é do cliente" no
    cadastro de equipe (teste de estresse): os locais do cliente entram
    juntos, numa conta só."""
    from facilities.cadastros.models import Contratante
    client_ids = [c for c in (client_ids or ()) if c]
    if not client_ids:
        return set()
    pessoas = {p.id: p for p in db.session.query(
        User.id, User.superior_id, User.role, User.is_active, User.is_deleted,
        User.all_clients)}
    diretos = {uid for (uid,) in db.session.query(user_clients.c.user_id).filter(
        user_clients.c.client_id.in_(client_ids))}
    for (gerente_id,) in (db.session.query(Contratante.gerente_id)
                          .join(Client, Client.contratante_id == Contratante.id)
                          .filter(Client.id.in_(client_ids)).distinct()):
        if gerente_id in pessoas and pessoas[gerente_id].role == 'gerente':
            diretos.add(gerente_id)
    veem = set()
    for uid in diretos:
        p = pessoas.get(uid)
        if p is None:
            continue
        veem.add(uid)
        # Só a pessoa ATIVA (e não excluída) leva o local para cima; a subida
        # atravessa o desativado e para no excluído (``subordinados``).
        if not p.is_active or p.is_deleted:
            continue
        vistos, atual = {uid}, p
        while atual.superior_id and atual.superior_id not in vistos:
            sup = pessoas.get(atual.superior_id)
            if sup is None:
                break
            veem.add(sup.id)
            vistos.add(sup.id)
            if sup.is_deleted:
                break
            atual = sup
    # R1: o supervisor/encarregado/técnico com "todos" vê o que a gestão
    # logo acima dele vê (``_locais_da_gestao_acima``).
    for p in pessoas.values():
        if not p.all_clients or p.role in PERFIS_DE_GESTAO or p.role in (
                'visualizador', 'cliente') or p.id in veem:
            continue
        vistos, atual = {p.id}, p
        while atual.superior_id and atual.superior_id not in vistos:
            sup = pessoas.get(atual.superior_id)
            if sup is None:
                break
            if sup.role in GESTAO_NA_CADEIA and not sup.is_deleted:
                if sup.id in veem:
                    veem.add(p.id)
                break
            vistos.add(sup.id)
            atual = sup
    return veem


def alcance(user):
    """O que a lista de pessoas diz do alcance de cada uma (R1, R5)."""
    papel = user._effective_role()
    if papel in ('master', 'visualizador') or (user.all_clients and papel in PERFIS_DE_GESTAO):
        return 'todos os locais'
    if user.all_clients and papel != 'cliente':
        return 'todos os locais da gestão acima'
    return f'{len(user.clients)} local(is) direto(s)'


def perfis_de_superior(role):
    """Os perfis que podem ser o superior direto de quem tem o perfil
    ``role``; ``None`` = o perfil fica fora da cadeia (não tem superior)."""
    return SUPERIORES_POR_PERFIL.get(role)


def _lista_na_frase(perfis):
    nomes = [_NA_FRASE[p] for p in perfis]
    return nomes[0] if len(nomes) == 1 else f"{', '.join(nomes[:-1])} ou {nomes[-1]}"


def recusa_do_superior(role, role_do_superior, nome_do_superior=''):
    """Por que quem tem o perfil ``role`` NÃO pode responder a alguém do
    perfil ``role_do_superior`` — a frase pronta para a tela; ``None`` = pode.
    É a régua única da cadeia (teste de estresse 4)."""
    permitidos = perfis_de_superior(role)
    if permitidos is None:
        return ('Administrador, diretoria e cliente ficam fora da cadeia: '
                'não têm superior.')
    if role_do_superior in permitidos:
        return None
    if not permitidos:
        return ('O superior precisa estar num nível acima, e o gerente é o topo da cadeia: '
                'não responde a ninguém. Deixe o superior em branco.')
    quem = nome_do_superior or 'A pessoa escolhida'
    rotulo_sup = PERFIS.get(role_do_superior, 'de outro perfil')
    aceita = f'{PERFIS[role]} responde a {_lista_na_frase(permitidos)}'
    nivel, nivel_sup = NIVEL_NA_CADEIA[role], NIVEL_NA_CADEIA.get(role_do_superior)
    if nivel_sup is not None and nivel_sup < nivel:
        # Está acima no desenho, mas não lidera este perfil (o técnico não
        # tem equipe: o ASG responde ao encarregado, não a ele).
        return (f'{aceita}. {quem} é {rotulo_sup}, perfil que não tem este abaixo dele: '
                f'escolha outra pessoa.')
    return (f'O superior precisa estar num nível acima (gerente › coordenador › supervisor '
            f'› encarregado e técnico › ASG): {aceita}, e {quem} é {rotulo_sup}.')


def validar_superior(user, superior_id):
    """Confere o superior escolhido para ``user`` PELO PERFIL dos dois
    (``SUPERIORES_POR_PERFIL``); devolve o id (ou None)."""
    if not superior_id:
        return None
    if perfis_de_superior(user.role) is None:
        raise CadeiaInvalida(recusa_do_superior(user.role, None))
    sup = db.session.get(User, int(superior_id))
    if sup is None or sup.is_deleted or not sup.is_active:
        raise CadeiaInvalida('Escolha um superior ativo.')
    if sup.id == user.id:
        raise CadeiaInvalida('A pessoa não pode ser superior de si mesma.')
    recusa = recusa_do_superior(user.role, sup.role, sup.name)
    if recusa:
        raise CadeiaInvalida(recusa)
    return sup.id


# Os perfis que aparecem em alguma lista de "superior": os que a tabela cita.
PERFIS_QUE_LIDERAM = tuple(sorted({p for perfis in SUPERIORES_POR_PERFIL.values()
                                   for p in perfis}, key=NIVEL_NA_CADEIA.get))


def superiores_possiveis(role=None):
    """Quem pode ser superior (gerente, coordenador, supervisor e — para o
    ASG — encarregado, ativos). Com ``role``, só quem pode ser o superior
    DESSE perfil (a mesma tabela da conferência)."""
    q = User.query.filter(User.is_deleted.is_(False), User.is_active.is_(True),
                          User.role.in_(PERFIS_QUE_LIDERAM))
    pessoas = q.order_by(User.name).all()
    if not role:
        return pessoas
    permitidos = perfis_de_superior(role) or ()
    return [p for p in pessoas if p.role in permitidos]


def superiores_por_perfil_para_a_tela():
    """A tabela como as telas a recebem: ``{perfil: [perfis do superior]}``,
    com TODOS os perfis (os de fora da cadeia com a lista vazia) — a tela
    oferece em "Superior direto"/"Responde a" só quem o servidor aceita."""
    return {perfil: list(SUPERIORES_POR_PERFIL.get(perfil, ())) for perfil in PERFIS}


def problema_ao_mudar_perfil(user, novo_role):
    """Quem já está abaixo da pessoa precisa poder continuar abaixo do perfil
    novo — pela mesma tabela do superior (teste de estresse 4: o encarregado
    que virava técnico continuava com o ASG abaixo dele)."""
    for sub in User.query.filter(User.superior_id == user.id, User.is_deleted.is_(False)):
        if novo_role not in (perfis_de_superior(sub.role) or ()):
            return (f'{sub.name} está abaixo desta pessoa na cadeia. Mude antes o superior '
                    f'dele (e de quem mais estiver abaixo) e depois troque o perfil.')
    return None


def cadeia_acima(user):
    """[superior direto, o superior dele, ...] — para mostrar na tela."""
    cadeia, vistos, atual = [], {user.id}, user.superior
    while atual is not None and atual.id not in vistos:
        cadeia.append(atual)
        vistos.add(atual.id)
        atual = atual.superior
    return cadeia
