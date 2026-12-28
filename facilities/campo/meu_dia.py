"""O "Meu dia" da tela inicial de quem está no posto (teste de persona,
27/12/2026): o ASG, o encarregado e o técnico abrem o aplicativo e leem, sem
procurar:

* **o horário de hoje** — o turno e de que horas a que horas (da escala da
  rota e da escala do posto); sem escala hoje, a tela DIZ isso e qual é o
  próximo dia de trabalho;
* **o endereço da operação** — o do cadastro; sem endereço, "Endereço não
  cadastrado — peça ao supervisor";
* **quem é o supervisor** — o nome; sem supervisor, o alerta com o que fazer.

Nada aqui fica em branco: o que falta aparece com o motivo e a ação.

De onde vem o horário:

* da ROTA em que a pessoa está escalada no dia — a mesma conta do agendador
  (``rotas.servico.escalado``: dia da semana da rota e da escala, vigência,
  feriado);
* das TAREFAS de hoje que já estão no nome dela (quem cobre uma falta não
  está na escala, mas trabalha hoje) e do turno de ONTEM que ainda corre (o
  noturno, na madrugada);
* da escala do POSTO (``equipes``) em que o cadastro de funcionário dela
  está.

"Hoje" é o dia de Brasília (``tempo.hoje``). Só leitura; nenhuma coluna nova.
"""
from datetime import datetime, timedelta

from facilities import nomes, tempo
from facilities.extensions import db

# Quem tem o "Meu dia" na tela inicial: quem trabalha no posto.
PERFIS_COM_MEU_DIA = ('encarregado', 'asg', 'tecnico')
# Até quantos dias à frente a tela procura o próximo dia de trabalho.
DIAS_A_FRENTE = 14
# Quem não tem escala nenhuma vê o endereço e o supervisor das suas operações
# — até este tanto (o volante com dezenas de operações não recebe uma lista).
MAX_SEM_ESCALA = 3

SEM_ENDERECO = 'Endereço não cadastrado'
SEM_SUPERVISOR = 'Sem supervisor nesta operação'
_SEMANA = ('segunda-feira', 'terça-feira', 'quarta-feira', 'quinta-feira', 'sexta-feira',
           'sábado', 'domingo')


def _hhmm(hora):
    return hora.strftime('%H:%M')


def _linha(client_id, rotulo, turno, inicio, fim, dia, hoje, rota_id=None):
    """Um horário de trabalho, com a frase pronta. ``dia``: o dia em que o
    turno COMEÇA. O turno que vira a noite diz os dois dias — "das 22:00 de
    ontem às 06:00 de hoje" —, para ninguém ler 22h como a hora de chegar
    hoje."""
    vira = fim <= inicio
    comeca = tempo.dia_relativo(dia, hoje)
    if vira:
        texto = (f'das {_hhmm(inicio)} de {comeca} às {_hhmm(fim)} de '
                 f'{tempo.dia_relativo(dia + timedelta(days=1), hoje)}')
    else:
        texto = f'das {_hhmm(inicio)} às {_hhmm(fim)}'
    return {'local_id': client_id, 'rotulo': rotulo or '', 'turno': turno or '',
            'inicio': _hhmm(inicio), 'fim': _hhmm(fim), 'dia': dia.isoformat(),
            'de_ontem': dia < hoje, 'vira_o_dia': vira, 'texto': texto,
            '_rota_id': rota_id, '_ordem': (dia, inicio)}


def _rotas_da_pessoa(user, ids):
    """As rotas ativas (de operação ativa) em que a pessoa tem escala ativa."""
    from facilities.core.models import Client
    from facilities.rotas.models import Rota, RotaEscala
    com_escala = db.session.query(RotaEscala.rota_id).filter(
        RotaEscala.user_id == user.id, RotaEscala.is_active.is_(True))
    return (Rota.query.join(Client, Client.id == Rota.client_id)
            .filter(Rota.client_id.in_(list(ids) or [-1]), Rota.is_active.is_(True),
                    Client.is_active.is_(True), Client.is_deleted.is_(False),
                    Rota.id.in_(com_escala))
            .order_by(Rota.hora_inicio, Rota.id).all())


def _escalas_de_posto(user, ids):
    """As escalas de posto ativas do cadastro de funcionário da pessoa."""
    from facilities.equipes.models import EscalaTrabalho, Funcionario
    return (EscalaTrabalho.query
            .join(Funcionario, Funcionario.id == EscalaTrabalho.funcionario_id)
            .filter(Funcionario.user_id == user.id,
                    EscalaTrabalho.client_id.in_(list(ids) or [-1]),
                    EscalaTrabalho.is_active.is_(True))
            .order_by(EscalaTrabalho.id).all())


def _da_escala(user, rotas, postos, dia, hoje):
    """Os horários da pessoa em ``dia`` pela ESCALA (da rota e do posto)."""
    from facilities.equipes.servico import vale_no_dia
    from facilities.rotas import feriados, servico
    dia_semana = str(dia.isoweekday())
    do_dia = [r for r in rotas if dia_semana in r.dias_semana]
    # Só pergunta do feriado quando alguma rota do dia não funciona nele.
    param = {r.client_id for r in do_dia if not r.funciona_em_feriado}
    em_feriado = feriados.locais_em_feriado(param, dia) if param else set()
    linhas = [_linha(r.client_id, r.nome, r.turno, r.hora_inicio, r.hora_fim, dia, hoje, r.id)
              for r in do_dia
              if (r.funciona_em_feriado or r.client_id not in em_feriado)
              and servico.escalado(r, dia) == user.id]
    ja = {x['_rota_id'] for x in linhas}
    for e in postos:
        # O posto ligado a uma rota que já está na lista é o MESMO turno.
        if vale_no_dia(e, dia) and e.posto.rota_id not in ja:
            linhas.append(_linha(e.client_id, e.posto.nome, '', e.posto.hora_inicio,
                                 e.posto.hora_fim, dia, hoje))
    return linhas


def _das_tarefas(user, tarefas, hoje, agora_utc):
    """Os horários que saem das tarefas que JÁ estão no nome da pessoa: as de
    hoje (quem cobre uma falta trabalha hoje sem estar na escala) e as do
    turno de ontem que ainda não acabou (o noturno, na madrugada)."""
    linhas, vistas = [], set()
    for t in tarefas:
        if t.user_id != user.id or t.rota is None or (t.rota_id, t.data) in vistas:
            continue
        if t.data != hoje and not t.fim_do_turno > agora_utc:
            continue
        vistas.add((t.rota_id, t.data))
        r = t.rota
        linhas.append(_linha(t.client_id, r.nome, r.turno, r.hora_inicio, r.hora_fim, t.data,
                             hoje, r.id))
    return linhas


def horarios_de_hoje(user, ids, tarefas=(), agora_utc=None, rotas=None, postos=None):
    """Os horários de trabalho da pessoa HOJE, nas operações ``ids`` → lista
    de linhas (``_linha``), na ordem em que acontecem. ``tarefas``: as do dia
    operacional que a tela já carregou."""
    agora_utc = agora_utc or datetime.utcnow()
    hoje = tempo.local(agora_utc).date()
    rotas = _rotas_da_pessoa(user, ids) if rotas is None else rotas
    postos = _escalas_de_posto(user, ids) if postos is None else postos
    linhas = _das_tarefas(user, tarefas, hoje, agora_utc)
    ja = {(x['_rota_id'], x['dia']) for x in linhas}
    for x in _da_escala(user, rotas, postos, hoje, hoje):
        if x['_rota_id'] is None or (x['_rota_id'], x['dia']) not in ja:
            linhas.append(x)
    return sorted(linhas, key=lambda x: x['_ordem'])


def proximo_dia(user, ids, agora_utc=None, rotas=None, postos=None):
    """O próximo dia (depois de hoje, até ``DIAS_A_FRENTE``) em que a pessoa
    está em alguma escala → ``(dia, linhas)`` ou ``(None, [])``."""
    agora_utc = agora_utc or datetime.utcnow()
    hoje = tempo.local(agora_utc).date()
    rotas = _rotas_da_pessoa(user, ids) if rotas is None else rotas
    postos = _escalas_de_posto(user, ids) if postos is None else postos
    if not rotas and not postos:
        return None, []
    for n in range(1, DIAS_A_FRENTE + 1):
        dia = hoje + timedelta(days=n)
        linhas = _da_escala(user, rotas, postos, dia, hoje)
        if linhas:
            return dia, sorted(linhas, key=lambda x: x['_ordem'])
    return None, []


def supervisores_da_operacao(client_id, user=None):
    """Os supervisores ATIVOS que têm a operação na carteira (a mesma régua
    de "quem cuida da operação": ``hierarquia.quem_ve_o_local``). Primeiro o
    que está acima da pessoa na cadeia; depois, por nome."""
    from facilities.core.hierarquia import cadeia_acima, quem_ve_o_local
    from facilities.core.models import User
    ids = quem_ve_o_local(client_id)
    if not ids:
        return []
    achados = (User.query.filter(User.id.in_(ids), User.role == 'supervisor',
                                 User.is_active.is_(True), User.is_deleted.is_(False))
               .order_by(User.name, User.id).all())
    acima = {u.id for u in cadeia_acima(user)} if user is not None else set()
    return sorted(achados, key=lambda u: (u.id not in acima, u.name.lower(), u.id))


def _endereco(local, tem_supervisor):
    texto = (local.endereco or '').strip()
    if texto:
        return {'tem': True, 'texto': texto, 'acao': None}
    # Quem o auxiliar procura: o supervisor; sem supervisor, a gestão.
    return {'tem': False, 'texto': SEM_ENDERECO,
            'acao': 'peça ao supervisor' if tem_supervisor else 'peça à gestão'}


def _supervisor(local, user):
    pessoas = supervisores_da_operacao(local.id, user)
    if pessoas:
        return {'tem': True, 'nomes': [p.name for p in pessoas],
                'texto': ' e '.join(p.name for p in pessoas), 'motivo': None, 'acao': None}
    superior = getattr(user, 'superior', None)
    a_quem = (f'Avise {superior.name}, que está acima de você no sistema,'
              if superior is not None and superior.is_active and not superior.is_deleted
              else 'Avise a gestão')
    return {'tem': False, 'nomes': [], 'texto': SEM_SUPERVISOR,
            'motivo': 'não há supervisor ativo ligado a esta operação',
            'acao': f'{a_quem} para ligar um supervisor a esta operação (Pessoas e acessos).'}


def _para_a_tela(linha):
    return {k: v for k, v in linha.items() if not k.startswith('_')}


def _frase_do_proximo(dia, linhas, hoje, locais):
    """ "amanhã (28/12, segunda-feira), das 07:00 às 15:00" — e em que
    operação, quando a pessoa tem mais de uma."""
    quando = tempo.dia_relativo(dia, hoje)
    semana = _SEMANA[dia.weekday()]
    data = f'{quando} ({dia:%d/%m}, {semana})' if quando == 'amanhã' else f'{quando} ({semana})'
    horas = ' e '.join(dict.fromkeys(x['texto'] for x in linhas))
    onde = ''
    if len(locais) > 1:
        ids = list(dict.fromkeys(x['local_id'] for x in linhas))
        onde = ', em ' + ' e '.join(locais[i].name for i in ids if i in locais)
    return f'{data}, {horas}{onde}'


def montar(user, locais, tarefas=(), agora_utc=None):
    """O "Meu dia" da tela inicial → dicionário pronto para o JSON, ou None
    para quem não é do posto (a gestão e o supervisor têm as telas deles) ou
    não tem operação liberada.

    ``operacoes``: as de hoje (com ``horarios``); sem escala hoje, as do
    próximo dia de trabalho; sem escala nenhuma, as da carteira (até
    ``MAX_SEM_ESCALA``) — sempre com o endereço e o supervisor.
    """
    if user._effective_role() not in PERFIS_COM_MEU_DIA or not locais:
        return None
    agora_utc = agora_utc or datetime.utcnow()
    hoje = tempo.local(agora_utc).date()
    por_id = {c.id: c for c in locais}
    ids = list(por_id)
    rotas, postos = _rotas_da_pessoa(user, ids), _escalas_de_posto(user, ids)
    de_hoje = horarios_de_hoje(user, ids, tarefas, agora_utc, rotas, postos)
    proximo, aviso = None, None
    if de_hoje:
        mostrar = list(dict.fromkeys(x['local_id'] for x in de_hoje))
    else:
        dia, linhas = proximo_dia(user, ids, agora_utc, rotas, postos)
        if dia is not None:
            frase = _frase_do_proximo(dia, linhas, hoje, por_id)
            proximo = {'dia': dia.isoformat(), 'quando': tempo.dia_relativo(dia, hoje),
                       'texto': frase, 'horarios': [_para_a_tela(x) for x in linhas]}
            aviso = f'Você não está na escala de hoje. Seu próximo dia de trabalho: {frase}.'
            mostrar = list(dict.fromkeys(x['local_id'] for x in linhas))
        else:
            aviso = (f'Você não está em nenhuma escala nos próximos {DIAS_A_FRENTE} dias. '
                     'Fale com o supervisor para saber o seu horário.')
            mostrar = ids[:MAX_SEM_ESCALA]
    operacoes = []
    for cid in mostrar:
        local = por_id.get(cid)
        if local is None:
            continue
        supervisor = _supervisor(local, user)
        operacoes.append({
            'local_id': local.id, 'local': local.name, 'onde': nomes.hierarquia(local),
            'horarios': [_para_a_tela(x) for x in de_hoje if x['local_id'] == cid],
            'endereco': _endereco(local, supervisor['tem']),
            'supervisor': supervisor,
        })
    return {'data': hoje.isoformat(), 'tem_escala_hoje': bool(de_hoje), 'aviso': aviso,
            'proximo': proximo, 'operacoes': operacoes,
            'outras_operacoes': max(len(ids) - len(operacoes), 0) if not de_hoje and not proximo
            else 0}
