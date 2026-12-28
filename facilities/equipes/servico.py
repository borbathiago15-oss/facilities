"""As regras da equipe do posto (Fase 6). O commit é de quem chama.

* Funcionário: do local; login opcional (o usuário precisa atender o local e
  não pode estar ligado a outro funcionário).
* Escala: a mesma pessoa nunca fica em dois postos ao mesmo tempo — conta
  dia da semana, horário do posto (inclusive o que vira o dia) e período.
* Presença: o supervisor (ou a gestão) lança, no dia, quem veio, faltou ou
  atrasou. Só "veio / faltou / atrasou" (F6-2): nada de horário de entrada e
  saída, que é ponto eletrônico e é do RH (D36). Vale para hoje e os 7 dias
  anteriores (o lançamento esquecido).
* Cobertura: só para falta, sempre com motivo. Se o posto tem rota, as
  tarefas do dia de quem faltou passam para quem cobriu; os pedidos de
  presença aleatória (D48) de quem faltou ficam dispensados.
* A equipe do dia sai TAMBÉM das rotas (teste de estresse, 27/12/2026): quem
  está escalado numa rota que trabalha no dia é da equipe do dia, mesmo sem
  escala de posto lançada. Antes a tela do supervisor lia só a escala de
  posto e ficava vazia com o ASG escalado na rota. A escala de posto, quando
  existe, vale no lugar da linha da rota (não aparece a mesma pessoa duas
  vezes). A presença de uma linha da rota cria, na hora de lançar, o
  funcionário (do login) e o posto (da rota) — nenhuma escala paralela.
* Uma pessoa = um registro; um login = um registro (teste de estresse 4,
  ``equipe_do_local``). A tela "Equipe" do local lia só o cadastro de
  funcionários: com a equipe inteira escalada nas rotas ela dizia "Nenhum
  funcionário ainda", e quem cadastrava a pessoa à mão criava um segundo
  registro dela (o funcionário sem login + o login da rota). Agora a equipe
  do local é o cadastro MAIS quem está nas rotas dele, juntando por login e,
  para quem ainda não tem o login ligado, pelo nome; o servidor não aceita o
  mesmo login em dois cadastros nem a mesma pessoa cadastrada duas vezes no
  local (homônimos de verdade se distinguem pela matrícula).
"""
import calendar
import unicodedata
from datetime import date, datetime, timedelta

from facilities import dinheiro, nomes, tempo
from facilities.extensions import db
from facilities.core.models import PERFIS_DE_GESTAO, User
from facilities.equipes.models import (CAUSAS_DE_COBERTURA, FALTOU, SITUACOES_PRESENCA, Cobertura,
                                       EscalaTrabalho, Funcionario, Posto, Presenca)

PERFIS_QUE_LANCAM = ('supervisor',) + tuple(PERFIS_DE_GESTAO) + ('master',)
# Quem ABRE a equipe do dia. O encarregado vê a mesma tela do supervisor, nos
# locais da carteira dele (os dele e os de quem responde a ele) — teste de
# estresse 2: ele não tinha visão da equipe. Lançar a presença continua com
# o supervisor e a gestão (``PERFIS_QUE_LANCAM``).
PERFIS_QUE_VEEM_A_EQUIPE = PERFIS_QUE_LANCAM + ('encarregado',)
DIAS_PARA_TRAS = 7
DISPENSADA = 'dispensada'     # pedido de presença de quem faltou (status da Fase 4B)


class RegraDaEquipe(ValueError):
    def __init__(self, mensagem, codigo=400):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.codigo = codigo


def _id(dados, campo):
    bruto = str(dados.get(campo) or '').strip()
    return int(bruto) if bruto.isdigit() else 0


def _texto(dados, campo, maximo):
    return (dados.get(campo) or '').strip()[:maximo] or None


def _data(bruto, rotulo, obrigatoria=True):
    if not bruto:
        if obrigatoria:
            raise RegraDaEquipe(f'Informe {rotulo}.')
        return None
    try:
        return datetime.strptime(str(bruto), '%Y-%m-%d').date()
    except ValueError:
        raise RegraDaEquipe(f'{rotulo[0].upper()}{rotulo[1:]}: data inválida.')


# ── Funcionários e postos ─────────────────────────────────────────────────

def logins_possiveis(local_id):
    """Quem pode ser ligado a um funcionário do local: as pessoas do campo
    que atendem o local."""
    from facilities.rotas.servico import pessoas_escalaveis
    return pessoas_escalaveis(local_id)


def mesmo_nome(nome):
    """A chave de "é a mesma pessoa?": o nome sem acento, sem caixa e sem
    espaço sobrando ("  José  da Silva " = "jose da silva")."""
    cru = unicodedata.normalize('NFKD', nome or '')
    return ' '.join(''.join(c for c in cru if not unicodedata.combining(c)).lower().split())


def _mesma_pessoa(a, b):
    """Dois cadastros do mesmo local são a mesma pessoa? O mesmo nome, e nada
    que os distinga: duas matrículas diferentes ou dois logins diferentes são
    duas pessoas (homônimos)."""
    if mesmo_nome(a.nome) != mesmo_nome(b.nome):
        return False
    if a.matricula and b.matricula and a.matricula != b.matricula:
        return False
    return not (a.user_id and b.user_id and a.user_id != b.user_id)


def salvar_funcionario(local, func, dados, autor):
    nome = _texto(dados, 'nome', 120)
    if not nome:
        raise RegraDaEquipe('Informe o nome do funcionário.')
    matricula = _texto(dados, 'matricula', 30)
    if matricula:
        outro = Funcionario.query.filter_by(client_id=local.id, matricula=matricula,
                                            is_active=True).first()
        if outro is not None and (func is None or outro.id != func.id):
            raise RegraDaEquipe(f'A matrícula {matricula} já é de {outro.nome} nesta operação.')
    # Teste de estresse 4: a mesma pessoa não entra duas vezes na equipe do
    # local. Vale para o cadastro novo e para quem troca o nome; o cadastro
    # que já existia repetido continua editável (é por ele que se conserta).
    chave = mesmo_nome(nome)
    if func is None or mesmo_nome(func.nome) != chave:
        for outro in Funcionario.query.filter_by(client_id=local.id, is_active=True):
            if (func is not None and outro.id == func.id) or mesmo_nome(outro.nome) != chave:
                continue
            if matricula and outro.matricula and matricula != outro.matricula:
                continue                    # homônimos, cada um com a sua matrícula
            raise RegraDaEquipe(
                f'{outro.nome} já está na equipe desta operação. Se é a mesma pessoa, edite o '
                'cadastro que já existe (é nele que se liga o login). Se é outra pessoa com '
                'o mesmo nome, informe a matrícula das duas para distinguir.')
    uid = _id(dados, 'user_id') or None
    if uid:
        if uid not in {u.id for u in logins_possiveis(local.id)}:
            raise RegraDaEquipe('O login escolhido não atende esta operação.')
        outro = Funcionario.query.filter_by(user_id=uid).first()
        if outro is not None and (func is None or outro.id != func.id):
            raise RegraDaEquipe(f'Este login já está ligado a {outro.nome} '
                                f'({outro.local.name}).')
    func = func or Funcionario(client_id=local.id, criado_por=autor.id if autor else None)
    func.nome, func.funcao, func.matricula, func.user_id = (
        nome, _texto(dados, 'funcao', 80), matricula, uid)
    if func.id is None:
        db.session.add(func)
    db.session.flush()
    return func


def salvar_posto(local, posto, dados):
    from facilities.rotas.models import Rota
    from facilities.rotas.servico import RegraDaRota, _hora
    nome = _texto(dados, 'nome', 120)
    if not nome:
        raise RegraDaEquipe('Dê um nome ao posto (ex.: Limpeza 2º andar — manhã).')
    outro = Posto.query.filter(Posto.client_id == local.id,
                               db.func.lower(Posto.nome) == nome.lower()).first()
    if outro is not None and (posto is None or outro.id != posto.id):
        raise RegraDaEquipe('Já existe um posto com este nome nesta operação.')
    try:
        inicio = _hora(dados.get('hora_inicio'), 'Início')
        fim = _hora(dados.get('hora_fim'), 'Fim')
    except RegraDaRota as erro:
        raise RegraDaEquipe(erro.mensagem)
    if inicio == fim:
        raise RegraDaEquipe('O horário do posto precisa ter duração.')
    rota = None
    if _id(dados, 'rota_id'):
        rota = db.session.get(Rota, _id(dados, 'rota_id'))
        if rota is None or rota.client_id != local.id:
            raise RegraDaEquipe('Escolha uma rota desta operação.')
    if posto is not None and (posto.hora_inicio, posto.hora_fim) != (inicio, fim):
        # O horário novo pode fazer escalas que já existem se sobreporem.
        for e in EscalaTrabalho.query.filter_by(posto_id=posto.id, is_active=True):
            _conferir_sobreposicao(e.funcionario_id, e.dias_semana, inicio, fim,
                                   e.data_inicio, e.data_fim, ignorar=e.id)
    posto = posto or Posto(client_id=local.id)
    posto.nome, posto.hora_inicio, posto.hora_fim = nome, inicio, fim
    posto.rota_id = rota.id if rota else None
    if posto.id is None:
        db.session.add(posto)
    db.session.flush()
    return posto


# ── Escala ────────────────────────────────────────────────────────────────

SEMANA_MIN = 7 * 24 * 60


def _minutos(h):
    return h.hour * 60 + h.minute


def intervalos_semanais(dias, inicio, fim):
    """Os trechos da semana (em minutos desde segunda 00:00) ocupados pelo
    posto nos ``dias``. Turno que vira o dia passa para o dia seguinte."""
    trechos = []
    dur = (_minutos(fim) - _minutos(inicio)) % (24 * 60)
    for d in dias:
        ini = (int(d) - 1) * 24 * 60 + _minutos(inicio)
        trechos.append((ini, ini + dur))
    return trechos


def _cruzam(a, b):
    """Dois trechos semanais se cruzam? (O domingo à noite encosta na segunda.)"""
    for desloc in (-SEMANA_MIN, 0, SEMANA_MIN):
        if a[0] < b[1] + desloc and b[0] + desloc < a[1]:
            return True
    return False


def se_sobrepoem(dias_a, ini_a, fim_a, dias_b, ini_b, fim_b):
    return any(_cruzam(x, y) for x in intervalos_semanais(dias_a, ini_a, fim_a)
               for y in intervalos_semanais(dias_b, ini_b, fim_b))


def _periodos_cruzam(ini_a, fim_a, ini_b, fim_b):
    # Um dia de folga nas pontas: o turno da noite do último dia invade o seguinte.
    ate_a = fim_a + timedelta(days=1) if fim_a else date.max
    ate_b = fim_b + timedelta(days=1) if fim_b else date.max
    return ini_a <= ate_b and ini_b <= ate_a


def _conferir_sobreposicao(funcionario_id, dias, inicio, fim, data_ini, data_fim, ignorar=None):
    for e in (EscalaTrabalho.query.filter_by(funcionario_id=funcionario_id, is_active=True)
              .all()):
        if e.id == ignorar or not e.posto.is_active:
            continue
        if not _periodos_cruzam(data_ini, data_fim, e.data_inicio, e.data_fim):
            continue
        if se_sobrepoem(dias, inicio, fim, e.dias_semana, e.posto.hora_inicio,
                        e.posto.hora_fim):
            raise RegraDaEquipe(
                f'{e.funcionario.nome} já está escalado(a) em "{e.posto.nome}" '
                f'({e.posto.hora_inicio.strftime("%H:%M")} às '
                f'{e.posto.hora_fim.strftime("%H:%M")}) nesses dias. Uma pessoa não fica '
                'em dois postos ao mesmo tempo.', 409)


def _dias(bruto):
    dias = ''.join(sorted({d for d in str(bruto or '') if d in '1234567'}))
    if not dias:
        raise RegraDaEquipe('Escolha pelo menos um dia da semana.')
    return dias


def salvar_escala(local, dados, autor):
    func = db.session.get(Funcionario, _id(dados, 'funcionario_id'))
    if func is None or func.client_id != local.id or not func.is_active:
        raise RegraDaEquipe('Escolha um funcionário ativo desta operação.')
    posto = db.session.get(Posto, _id(dados, 'posto_id'))
    if posto is None or posto.client_id != local.id or not posto.is_active:
        raise RegraDaEquipe('Escolha um posto ativo desta operação.')
    dias = _dias(dados.get('dias_semana') or ''.join(
        d for d in '1234567' if dados.get(f'dia_{d}')))
    inicio = _data(dados.get('data_inicio') or tempo.hoje().isoformat(), 'o começo da escala')
    fim = _data(dados.get('data_fim'), 'o fim da escala', obrigatoria=False)
    if fim is not None and fim < inicio:
        raise RegraDaEquipe('O fim da escala é antes do começo.')
    _conferir_sobreposicao(func.id, dias, posto.hora_inicio, posto.hora_fim, inicio, fim)
    e = EscalaTrabalho(client_id=local.id, funcionario_id=func.id, posto_id=posto.id,
                       dias_semana=dias, data_inicio=inicio, data_fim=fim,
                       criado_por=autor.id if autor else None)
    db.session.add(e)
    db.session.flush()
    return e


def encerrar_escala(escala, fim):
    """A escala termina em ``fim`` (o histórico de presença fica)."""
    if fim < escala.data_inicio:
        # Nunca valeu: some da lista, mas a linha fica (desligada).
        escala.is_active = False
        escala.data_fim = escala.data_inicio
    else:
        escala.data_fim = fim
    db.session.flush()
    return escala


def vale_no_dia(escala, dia):
    return (escala.is_active and str(dia.isoweekday()) in escala.dias_semana
            and escala.data_inicio <= dia and (escala.data_fim is None or dia <= escala.data_fim)
            and escala.funcionario.is_active and escala.posto.is_active)


def _linha_da_escala(e, presenca):
    return {'escala': e, 'rota': None, 'pessoa': None, 'funcionario': e.funcionario,
            'posto': e.posto, 'presenca': presenca, 'client_id': e.client_id,
            'local': e.posto.local, 'nome': e.funcionario.nome,
            'funcao': e.funcionario.funcao, 'posto_nome': e.posto.nome,
            'inicio': e.posto.hora_inicio, 'fim': e.posto.hora_fim}


def rotulo_da_rota(nome):
    """O nome da rota como "posto" de quem está escalado nela: "Rota Manhã".
    A rota que já se chama "Rota Banheiros" não vira "Rota Rota Banheiros"
    (teste 360: o prefixo era posto sem olhar o nome)."""
    nome = (nome or '').strip()
    primeira = nomes.chave(nome).split()[:1]
    return nome if primeira in (['rota'], ['rotas']) else f'Rota {nome}'


def _linha_da_rota(rota, pessoa, funcionario, posto, presenca):
    """A linha de quem está escalado NA ROTA (sem escala de posto): o posto é
    a própria rota, com o horário dela."""
    return {'escala': None, 'rota': rota, 'pessoa': pessoa, 'funcionario': funcionario,
            'posto': posto, 'presenca': presenca, 'client_id': rota.client_id,
            'local': rota.local, 'nome': pessoa.name if pessoa is not None else funcionario.nome,
            'funcao': (funcionario.funcao if funcionario is not None else None)
            or (pessoa.perfil_rotulo if pessoa is not None else ''),
            'posto_nome': rotulo_da_rota(rota.nome),
            'inicio': rota.hora_inicio, 'fim': rota.hora_fim}


def _postos_das_rotas(rota_ids):
    """{rota_id: o posto ativo ligado à rota} — o mais antigo, se houver mais
    de um. É onde a presença da linha da rota fica guardada."""
    saida = {}
    if rota_ids:
        for p in (Posto.query.filter(Posto.rota_id.in_(list(rota_ids)),
                                     Posto.is_active.is_(True)).order_by(Posto.id)):
            saida.setdefault(p.rota_id, p)
    return saida


def chave_do_escalado(user_id, funcionario_id):
    """Quem está escalado, de um jeito só: pelo login ou, sem acesso próprio
    (ASG), pelo cadastro da equipe."""
    return ('u', user_id) if user_id else ('f', funcionario_id)


def _da_escala(rota, chave):
    """``(login, funcionário)`` da linha da escala com essa chave; o
    funcionário só vem para quem não tem acesso próprio."""
    for e in rota.escalas:
        quem = e.quem
        if quem is not None and chave_do_escalado(*quem) == chave:
            if quem[0] is None:
                return None, e.funcionario
            return (e.pessoa if e.pessoa is not None else e.funcionario.usuario), None
    return None, None


def _com_escala_de_posto(validas):
    """As pessoas que já têm escala de posto: ``{(local, chave)}``."""
    saida = set()
    for e in validas:
        saida.add((e.client_id, ('f', e.funcionario_id)))
        if e.funcionario.user_id:
            saida.add((e.client_id, ('u', e.funcionario.user_id)))
    return saida


def escalados_pelas_rotas(client_ids, dia, validas=()):
    """[(rota, pessoa, funcionario)]: quem está escalado nas rotas que
    trabalham em ``dia`` (a mesma conta do agendador: dia da semana, feriado,
    escala da rota), menos o que a escala de posto já mostra — a rota que tem
    posto com escala no dia, e a pessoa que já tem escala de posto no local.
    ``pessoa`` é o login; para o ASG sem acesso próprio ela é None e vem o
    ``funcionario``."""
    from facilities.rotas import servico as rotas
    com_posto = {e.posto.rota_id for e in validas if e.posto.rota_id}
    com_escala = _com_escala_de_posto(validas)
    saida = []
    for rota in rotas._rotas_do_dia(dia, client_ids):
        quem = rotas.escalado_quem(rota, dia)
        if quem is None or rota.id in com_posto:
            continue
        chave = chave_do_escalado(*quem)
        if (rota.client_id, chave) in com_escala:
            continue
        pessoa, funcionario = _da_escala(rota, chave)
        saida.append((rota, pessoa, funcionario))
    return saida


def escalados_do_dia(client_ids, dia):
    """A equipe de ``dia`` nos locais pedidos, com a presença já lançada (se
    houver): as escalas de posto que valem no dia e quem está escalado nas
    rotas do dia (teste de estresse: a escala do dia sai das rotas)."""
    escalas = (EscalaTrabalho.query
               .filter(EscalaTrabalho.client_id.in_(list(client_ids) or [-1]),
                       EscalaTrabalho.is_active.is_(True))
               .all())
    validas = [e for e in escalas if vale_no_dia(e, dia)]
    presencas = {(p.funcionario_id, p.posto_id): p for p in Presenca.query.filter(
        Presenca.client_id.in_(list(client_ids) or [-1]), Presenca.data == dia)}
    linhas = [_linha_da_escala(e, presencas.get((e.funcionario_id, e.posto_id)))
              for e in validas]
    pares = escalados_pelas_rotas(client_ids, dia, validas)
    if pares:
        funcs = {f.user_id: f for f in Funcionario.query.filter(
            Funcionario.user_id.in_([p.id for _, p, _f in pares if p is not None] or [-1]))}
        postos = _postos_das_rotas({rota.id for rota, _, _f in pares})
        for rota, pessoa, sem_login in pares:
            func = sem_login if pessoa is None else funcs.get(pessoa.id)
            posto = postos.get(rota.id)
            presenca = (presencas.get((func.id, posto.id))
                        if func is not None and posto is not None else None)
            linhas.append(_linha_da_rota(rota, pessoa, func, posto, presenca))
    linhas.sort(key=lambda x: (x['local'].name, x['inicio'], x['posto_nome'], x['nome']))
    return _uma_pessoa_por_registro(linhas)


def chave_da_pessoa(linha):
    """Quem é a pessoa da linha, para juntar as linhas dela: o login
    (``u<id>``) quando há — o da rota ou o ligado ao funcionário — e, sem
    login, o cadastro de funcionário (``f<id>``)."""
    uid = _login_da_linha(linha)
    return f'u{uid}' if uid else f"f{linha['funcionario'].id}"


def _login_da_linha(linha):
    """O login de quem está na linha: o escalado na rota, o ligado ao
    funcionário ou o de mesmo nome que a rota trouxe (``login_da_rota``)."""
    pessoa, func = linha.get('pessoa') or linha.get('login_da_rota'), linha.get('funcionario')
    if pessoa is not None:
        return pessoa.id
    return func.user_id if func is not None else None


def _uma_pessoa_por_registro(linhas):
    """A equipe do dia sem a mesma pessoa duas vezes (teste de estresse 4).

    * O funcionário SEM login na escala de posto e o login de mesmo nome
      escalado numa rota do mesmo local são a mesma pessoa: fica a linha do
      posto, que passa a dizer a rota (``tambem_na_rota``). A linha da rota
      sai — como já saía quando o login estava ligado ao funcionário.
    * A mesma pessoa em dois turnos do local (duas rotas, ou dois postos)
      continua com a presença de cada turno, mas as linhas dela ficam JUNTAS
      e a segunda vem marcada (``continua``): a tela escreve o nome uma vez.

    Devolve as linhas na ordem da tela, cada uma com ``pessoa_chave`` e
    ``continua``."""
    sem_login = {}      # (local, nome) → as linhas de posto de quem não tem login
    for linha in linhas:
        func = linha['funcionario']
        if linha['escala'] is not None and func is not None and not func.user_id:
            sem_login.setdefault((linha['client_id'], mesmo_nome(func.nome)), []).append(linha)
    ficam = []
    for linha in linhas:
        if linha['escala'] is None and linha['funcionario'] is None:
            mesmas = sem_login.get((linha['client_id'], mesmo_nome(linha['pessoa'].name)), [])
            if len({x['funcionario'].id for x in mesmas}) == 1:
                for x in mesmas:
                    x.setdefault('tambem_na_rota', []).append(linha['rota'])
                    x['login_da_rota'] = linha['pessoa']
                continue
        ficam.append(linha)
    saida, vistos = [], {}
    for linha in ficam:
        chave = (linha['client_id'], chave_da_pessoa(linha))
        linha['pessoa_chave'] = chave[1]
        if chave in vistos:
            # Logo depois da última linha da mesma pessoa.
            linha['continua'] = True
            saida.insert(vistos[chave] + 1, linha)
            for outra, posicao in vistos.items():
                if posicao > vistos[chave]:
                    vistos[outra] = posicao + 1
            vistos[chave] += 1
        else:
            linha['continua'] = False
            vistos[chave] = len(saida)
            saida.append(linha)
    return saida


def pessoas_do_dia(linhas):
    """Quantas PESSOAS há nas linhas de um local (não quantas linhas)."""
    return len({x.get('pessoa_chave') or chave_da_pessoa(x) for x in linhas})


def equipe_do_local(local, hoje=None):
    """A equipe do local, UMA PESSOA = UM REGISTRO (teste de estresse 4): o
    cadastro de funcionários do local mais quem está escalado nas rotas dele.

    Cada registro: ``{'chave', 'funcionario', 'pessoa', 'nome', 'funcao',
    'rotas', 'origem', 'outro_local', 'ligar', 'repetidos'}``.

    * ``origem='cadastro'`` — funcionário do local (com ou sem login);
    * ``origem='outro_local'`` — o login escalado numa rota daqui tem o
      cadastro de funcionário em OUTRO local (um login é um cadastro só);
    * ``origem='rota'`` — o login está escalado numa rota daqui e ainda não
      tem cadastro (ele nasce no primeiro lançamento de presença);
    * ``rotas`` — as rotas ativas do local em que a pessoa está: pela escala
      da rota ("Quem faz") ou pelo posto dela que tem rota;
    * ``ligar`` — o login escalado na rota que tem o MESMO NOME do
      funcionário sem login: é a mesma pessoa, falta ligar (um toque);
    * ``repetidos`` — os outros cadastros da mesma pessoa no local (o legado
      de antes desta regra): aparecem dentro do registro dela, não ao lado.

    Só leitura."""
    return equipes_dos_locais([local.id], hoje)[local.id]


def pessoas_na_equipe(registros):
    """Quantas pessoas há nos registros de UMA equipe (``equipe_do_local``):
    a conta que a tela "Equipe" escreve e que ``contar_pessoas`` devolve."""
    return sum(1 for r in registros if conta_como_pessoa(r))


def conta_como_pessoa(registro):
    """O registro da equipe (``equipe_do_local``) conta em "pessoas da
    equipe"? Conta quem está ATIVO: o funcionário não desligado e quem está
    numa rota ativa da operação sem cadastro ainda (esse só entra na equipe
    com o login ativo e não excluído). O cadastro desligado continua na
    lista, com o selo "desligado", e fica fora da conta."""
    f = registro['funcionario']
    return f is None or bool(f.is_active)


def contar_pessoas(client_ids, hoje=None):
    """Quantas PESSOAS há na equipe de cada operação → ``{client_id: n}``.

    A FONTE ÚNICA da contagem de pessoas (teste de persona, 27/12/2026: o
    número de pessoas do cadastro não batia com o da tela de Equipes). É a
    mesma lista que a tela "Equipe" mostra (``equipe_do_local``), contada
    pela mesma regra (``conta_como_pessoa``):

    * entra o funcionário ATIVO da operação e quem está escalado numa rota
      ATIVA dela (escala da rota em vigor), mesmo sem cadastro;
    * a mesma pessoa conta UMA vez: o cadastro e o login dela são um
      registro só, e os cadastros repetidos do legado ficam dentro dele;
    * não entra o funcionário desligado, o login inativo ou excluído, a
      rota desativada nem a escala encerrada.

    Toda tela que escreve "N pessoas" de uma operação (Equipes, Cadastros,
    carteira do gerente) chama esta função — ninguém conta por fora. A
    operação pedida que não tem ninguém vem com 0. Só leitura."""
    return {cid: pessoas_na_equipe(registros)
            for cid, registros in equipes_dos_locais(client_ids, hoje).items()}


def equipes_dos_locais(local_ids, hoje=None):
    """``{local_id: registros}`` — a equipe de várias operações de uma vez
    (as mesmas consultas para uma ou para cem: é o que ``equipe_do_local`` e
    ``contar_pessoas`` usam). Os registros são os de ``equipe_do_local``."""
    from facilities.rotas.models import Rota, RotaEscala
    hoje = hoje or tempo.hoje()
    ids = list(dict.fromkeys(i for i in (local_ids or []) if i))
    if not ids:
        return {}
    funcs = {i: [] for i in ids}
    for f in (Funcionario.query.filter(Funcionario.client_id.in_(ids))
              .order_by(Funcionario.is_active.desc(), Funcionario.nome, Funcionario.id)):
        funcs[f.client_id].append(f)
    # Quem está nas rotas ativas de cada local, pela escala da rota vigente.
    rotas_do_login, pessoas = {i: {} for i in ids}, {i: {} for i in ids}
    rotas_sem_login = {i: {} for i in ids}
    for escala, rota in (db.session.query(RotaEscala, Rota)
                         .join(Rota, Rota.id == RotaEscala.rota_id)
                         .filter(Rota.client_id.in_(ids), Rota.is_active.is_(True),
                                 RotaEscala.is_active.is_(True),
                                 db.or_(RotaEscala.data_fim.is_(None),
                                        RotaEscala.data_fim >= hoje))
                         .order_by(Rota.nome)):
        pessoa = escala.pessoa
        if escala.user_id is None and escala.funcionario is not None:
            # Sem acesso próprio (ASG): a rota entra no cadastro dele. Se o
            # login foi ligado depois, ele é tratado como o login da rota.
            pessoa = escala.funcionario.usuario
            if pessoa is None:
                nas_rotas = rotas_sem_login[rota.client_id].setdefault(
                    escala.funcionario_id, [])
                if rota.nome not in nas_rotas:
                    nas_rotas.append(rota.nome)
                continue
        if pessoa is None or not pessoa.is_active or pessoa.is_deleted:
            continue
        pessoas[rota.client_id][pessoa.id] = pessoa
        if rota.nome not in rotas_do_login[rota.client_id].setdefault(pessoa.id, []):
            rotas_do_login[rota.client_id][pessoa.id].append(rota.nome)
    # … e pelo posto que tem rota (quem não tem login faz a rota pelo posto).
    rotas_do_func = {i: {k: list(v) for k, v in rotas_sem_login[i].items()} for i in ids}
    for e in (EscalaTrabalho.query.filter(EscalaTrabalho.client_id.in_(ids),
                                          EscalaTrabalho.is_active.is_(True))
              .filter(db.or_(EscalaTrabalho.data_fim.is_(None),
                             EscalaTrabalho.data_fim >= hoje))):
        rota = e.posto.rota if e.posto is not None else None
        do_func = rotas_do_func[e.client_id].setdefault(e.funcionario_id, [])
        if rota is not None and rota.is_active and rota.nome not in do_func:
            do_func.append(rota.nome)
    # O cadastro de funcionário de cada login das rotas (um login = um cadastro).
    logins = {uid for por_local in pessoas.values() for uid in por_local}
    cadastro_do_login = {f.user_id: f for f in Funcionario.query.filter(
        Funcionario.user_id.in_(list(logins) or [-1]))}
    return {i: _montar_equipe(funcs[i], pessoas[i], rotas_do_login[i], rotas_do_func[i],
                              cadastro_do_login) for i in ids}


def _montar_equipe(funcs, pessoas, rotas_do_login, rotas_do_func, cadastro_do_login):
    """Os registros da equipe de UM local, a partir do que já foi lido."""
    def registro(func=None, pessoa=None, origem='cadastro'):
        login = pessoa or (func.usuario if func is not None else None)
        nomes = list(rotas_do_func.get(func.id, [])) if func is not None else []
        for nome in rotas_do_login.get(login.id, []) if login is not None else []:
            if nome not in nomes:
                nomes.append(nome)
        return {'chave': f'f{func.id}' if func is not None else f'u{pessoa.id}',
                'funcionario': func, 'pessoa': login,
                'nome': func.nome if func is not None else pessoa.name,
                'funcao': (func.funcao if func is not None else None)
                or (login.perfil_rotulo if login is not None else ''),
                'rotas': sorted(nomes), 'origem': origem, 'outro_local': None,
                'ligar': None, 'repetidos': []}

    # 1. O cadastro do local, juntando os registros repetidos da mesma pessoa.
    #    O principal é o ativo com login; depois o ativo; depois o desligado.
    registros = []
    for f in sorted(funcs, key=lambda x: (not x.is_active, not x.user_id, x.nome.lower(), x.id)):
        dono = next((r for r in registros if _mesma_pessoa(r['funcionario'], f)
                     and all(_mesma_pessoa(x, f) for x in r['repetidos'])), None)
        if dono is None:
            registros.append(registro(func=f))
        else:
            dono['repetidos'].append(f)
            for nome in rotas_do_func.get(f.id, []):
                if nome not in dono['rotas']:
                    dono['rotas'] = sorted(dono['rotas'] + [nome])
    # 2. Quem está nas rotas e não tem o cadastro aqui.
    com_login = {r['pessoa'].id for r in registros if r['pessoa'] is not None}
    com_login |= {x.user_id for r in registros for x in r['repetidos'] if x.user_id}
    de_fora = {uid: cadastro_do_login[uid] for uid in pessoas
               if uid not in com_login and uid in cadastro_do_login}
    for uid, pessoa in sorted(pessoas.items(), key=lambda x: (x[1].name or '').lower()):
        if uid in com_login:
            continue
        if uid in de_fora:
            r = registro(func=de_fora[uid], pessoa=pessoa, origem='outro_local')
            r['outro_local'] = de_fora[uid].local.name
            registros.append(r)
            continue
        iguais = [r for r in registros if r['origem'] == 'cadastro' and r['pessoa'] is None
                  and r['funcionario'].is_active and r['ligar'] is None
                  and mesmo_nome(r['nome']) == mesmo_nome(pessoa.name)]
        if len(iguais) == 1:
            # O mesmo nome, e o cadastro ainda sem login: é a mesma pessoa.
            iguais[0]['ligar'] = pessoa
            iguais[0]['rotas'] = sorted(set(iguais[0]['rotas']) | set(rotas_do_login[uid]))
        else:
            registros.append(registro(pessoa=pessoa, origem='rota'))
    registros.sort(key=lambda r: (not (r['funcionario'] is None or r['funcionario'].is_active),
                                  mesmo_nome(r['nome']), r['chave']))
    return registros


def tambem_do_local(locais, linhas):
    """Quem é do local e NÃO está na escala do dia — ``{local_id: [{'nome',
    'papel', 'detalhe', 'tipo'}]}`` (teste de estresse 2):

    * o ENCARREGADO ligado ao local, mesmo sem rota e sem posto: a equipe do
      dia saía só das escalas, e quem lidera o local sem estar numa rota não
      aparecia;
    * o CONTATO DO CLIENTE (o gestor do portal ligado ao local): não é
      escalado, mas é de quem o supervisor precisa saber o nome.

    Ninguém aqui tem presença para lançar: é só quem é."""
    from facilities.cadastros.montagem import ROTULO_DO_CONTATO, contatos_dos_locais
    from facilities.core.models import User, user_clients
    ids = [c.id for c in locais]
    if not ids:
        return {}
    na_escala = {}
    for linha in linhas:
        uid = _login_da_linha(linha)
        if uid:
            na_escala.setdefault(linha['client_id'], set()).add(uid)
    saida = {}
    encarregados = (db.session.query(user_clients.c.client_id, User)
                    .join(User, User.id == user_clients.c.user_id)
                    .filter(user_clients.c.client_id.in_(ids), User.role == 'encarregado',
                            User.is_active.is_(True), User.is_deleted.is_(False))
                    .order_by(User.name).all())
    for cid, u in encarregados:
        if u.id in na_escala.get(cid, ()):
            continue
        saida.setdefault(cid, []).append({
            'nome': u.name, 'papel': u.perfil_rotulo, 'tipo': 'encarregado',
            'detalhe': 'sem rota nem posto neste dia'})
    for cid, contas in contatos_dos_locais(locais).items():
        for u in contas:
            saida.setdefault(cid, []).append({
                'nome': u.name, 'papel': ROTULO_DO_CONTATO, 'tipo': 'contato',
                'detalhe': 'entra pelo portal do cliente'
                           + (' (convite ainda não aceito)' if u.convite_pendente else '')})
    return saida


# ── Presença e cobertura ──────────────────────────────────────────────────

def _pode_lancar(user, client_id):
    from facilities.core.acesso import allowed_client_ids_or_none
    if user._effective_role() not in PERFIS_QUE_LANCAM:
        raise RegraDaEquipe('A presença é lançada pelo supervisor ou pela gestão.', 403)
    permitidos = allowed_client_ids_or_none(user)
    if permitidos is not None and client_id not in permitidos:
        raise RegraDaEquipe('Esta operação não está entre as suas operações.', 403)


def _dia_permitido(dia):
    hoje = tempo.hoje()
    if dia > hoje:
        raise RegraDaEquipe('Presença só se lança no dia (ou depois), não antes.')
    if dia < hoje - timedelta(days=DIAS_PARA_TRAS):
        raise RegraDaEquipe(f'Só dá para lançar presença dos últimos {DIAS_PARA_TRAS} dias.')


def registrar_presenca(user, escala, dia, situacao, observacao='', agora_utc=None):
    agora_utc = agora_utc or datetime.utcnow()
    _pode_lancar(user, escala.client_id)
    _dia_permitido(dia)
    if not vale_no_dia(escala, dia):
        raise RegraDaEquipe(f'{escala.funcionario.nome} não está escalado(a) neste posto '
                            f'em {dia.strftime("%d/%m")}.')
    if situacao not in SITUACOES_PRESENCA:
        raise RegraDaEquipe('Escolha: veio, faltou ou atrasou.')
    return _gravar_presenca(user, escala.client_id, escala.funcionario_id, escala.posto_id,
                            dia, situacao, observacao, agora_utc)


def _gravar_presenca(user, client_id, funcionario_id, posto_id, dia, situacao, observacao,
                     agora_utc):
    p = Presenca.query.filter_by(funcionario_id=funcionario_id, posto_id=posto_id,
                                 data=dia).first()
    if p is not None and p.cobertura is not None and situacao != FALTOU:
        raise RegraDaEquipe(f'A falta já tem cobertura ({p.cobertura.funcionario.nome}). '
                            'Peça à gestão para corrigir.', 409)
    if p is None:
        p = Presenca(client_id=client_id, funcionario_id=funcionario_id,
                     posto_id=posto_id, data=dia, situacao=situacao,
                     registrada_por=user.id, registrada_em=agora_utc)
        db.session.add(p)
    p.situacao = situacao
    p.observacao = (observacao or '').strip()[:300] or None
    p.registrada_por, p.registrada_em = user.id, agora_utc
    db.session.flush()
    if situacao == FALTOU:
        _dispensar_pedidos_de_presenca(p)
    return p


def funcionario_da_pessoa(pessoa, local_id, autor):
    """O funcionário do login — criado na hora se a pessoa só existia como
    usuário escalado na rota (um usuário é, no máximo, um funcionário).

    Teste de estresse 4: se o local já tem UM cadastro ativo, sem login, com
    o mesmo nome da pessoa, é ela — o login é ligado a esse cadastro em vez
    de nascer um segundo registro da mesma pessoa. Com dois ou mais cadastros
    de mesmo nome não dá para saber qual: nasce o do login, como antes."""
    f = Funcionario.query.filter_by(user_id=pessoa.id).first()
    if f is None:
        chave = mesmo_nome(pessoa.name)
        iguais = [x for x in Funcionario.query.filter_by(client_id=local_id, is_active=True,
                                                         user_id=None)
                  if chave and mesmo_nome(x.nome) == chave]
        if len(iguais) == 1:
            iguais[0].user_id = pessoa.id
            db.session.flush()
            return iguais[0]
        f = Funcionario(client_id=local_id, nome=(pessoa.name or pessoa.email)[:120],
                        funcao=pessoa.perfil_rotulo[:80], user_id=pessoa.id,
                        criado_por=autor.id if autor else None)
        db.session.add(f)
        db.session.flush()
    return f


def posto_da_rota(rota):
    """O posto onde a presença da rota fica guardada: o que já está ligado a
    ela ou, se não há, um posto novo com o nome e o horário da rota."""
    posto = _postos_das_rotas([rota.id]).get(rota.id)
    if posto is None:
        nome = rota.nome[:120]
        if Posto.query.filter(Posto.client_id == rota.client_id,
                              db.func.lower(Posto.nome) == nome.lower()).first() is not None:
            nome = f'{rota.nome[:100]} (rota {rota.id})'
        posto = Posto(client_id=rota.client_id, nome=nome, hora_inicio=rota.hora_inicio,
                      hora_fim=rota.hora_fim, rota_id=rota.id)
        db.session.add(posto)
        db.session.flush()
    return posto


def registrar_presenca_da_rota(user, rota, pessoa, dia, situacao, observacao='',
                               agora_utc=None):
    """A presença de quem está escalado NA ROTA no dia, sem escala de posto
    (teste de estresse). ``pessoa``: o login ou, para o ASG sem acesso
    próprio, o ``Funcionario``. Mesmas regras da presença do posto; o
    funcionário e o posto que a guardam nascem aqui, se ainda não existem."""
    from facilities.rotas import servico as rotas
    agora_utc = agora_utc or datetime.utcnow()
    _pode_lancar(user, rota.client_id)
    _dia_permitido(dia)
    sem_login = isinstance(pessoa, Funcionario)
    nome = pessoa.nome if sem_login else pessoa.name
    esperado = (None, pessoa.id) if sem_login else (pessoa.id, None)
    quem = rotas.escalado_quem(rota, dia) if rotas._rotas_do_dia(dia, rota_ids=[rota.id]) \
        else None
    if quem is None or chave_do_escalado(*quem) != chave_do_escalado(*esperado):
        raise RegraDaEquipe(f'{nome} não está escalado(a) na rota {rota.nome} '
                            f'em {dia.strftime("%d/%m")}.')
    if situacao not in SITUACOES_PRESENCA:
        raise RegraDaEquipe('Escolha: veio, faltou ou atrasou.')
    func = pessoa if sem_login else funcionario_da_pessoa(pessoa, rota.client_id, user)
    posto = posto_da_rota(rota)
    return _gravar_presenca(user, rota.client_id, func.id, posto.id, dia, situacao,
                            observacao, agora_utc)


def _dispensar_pedidos_de_presenca(presenca):
    """Quem faltou não recebe (nem "deixa sem resposta") o pedido de presença
    aleatória da rota do posto naquele dia."""
    from facilities.rotas.models import PRESENCA_PENDENTE, ConfirmacaoPresenca
    uid = presenca.funcionario.user_id
    if not uid or not presenca.posto.rota_id:
        return 0
    n = 0
    for c in ConfirmacaoPresenca.query.filter_by(rota_id=presenca.posto.rota_id, user_id=uid,
                                                 data=presenca.data,
                                                 status=PRESENCA_PENDENTE):
        c.status = DISPENSADA
        n += 1
    return n


def _e_do_local(funcionario, local_id):
    """O funcionário é deste local — pelo cadastro ou, quando o cadastro dele
    nasceu de outra rota, porque o login dele atende o local."""
    if funcionario.client_id == local_id:
        return True
    return bool(funcionario.user_id) and funcionario.user_id in {
        u.id for u in logins_possiveis(local_id)}


# Quem cobre uma falta pelo login, sem cadastro de funcionário: o pessoal do
# posto. O supervisor lança a presença — não entra na lista de quem cobre.
PERFIS_QUE_COBREM = ('encarregado', 'asg', 'tecnico')


def _logins_que_cobrem(local_id):
    return [u for u in logins_possiveis(local_id)
            if u._effective_role() in PERFIS_QUE_COBREM]


def cobridores(local_id):
    """Quem pode cobrir uma falta no local: os funcionários ativos e, sem
    cadastro de funcionário ainda, o pessoal do posto que atende o local (os
    mesmos que a rota escala). → ``[(chave, nome)]``; a chave é o id do
    funcionário ou ``"u<id do login>"``."""
    com_cadastro = {uid for (uid,) in db.session.query(Funcionario.user_id).filter(
        Funcionario.user_id.isnot(None))}
    saida = [(f.id, f.nome) for f in funcionarios_ativos(local_id)]
    saida += [(f'u{u.id}', u.name) for u in _logins_que_cobrem(local_id)
              if u.id not in com_cadastro]
    return sorted(saida, key=lambda x: x[1].lower())


# Ninguém para cobrir (teste de persona): a tela não oferece um seletor vazio
# e o servidor recusa com o motivo e o que fazer — a mesma frase nos dois.
MSG_SEM_QUEM_CUBRA = (
    'Não há ninguém disponível para cobrir esta falta: nesta operação não há outra pessoa '
    'ativa na equipe, ou as outras também estão com falta neste dia. Cadastre quem vai '
    'cobrir em Equipe (Rotina das operações) ou ligue a pessoa a esta operação em Pessoas '
    'e acessos. Enquanto isso, a falta fica sem cobertura e as tarefas da rota continuam '
    'no nome de quem faltou.')


def quem_pode_cobrir(presenca):
    """Quem pode cobrir ESTA falta → ``[(chave, nome)]``: os cobridores da
    operação (``cobridores``) menos quem faltou e menos quem também está com
    falta no mesmo dia. Lista vazia = ninguém disponível
    (``MSG_SEM_QUEM_CUBRA``)."""
    com_falta = {fid for (fid,) in db.session.query(Presenca.funcionario_id).filter(
        Presenca.client_id == presenca.client_id, Presenca.data == presenca.data,
        Presenca.situacao == FALTOU)}
    com_falta.add(presenca.funcionario_id)
    return [(chave, nome) for chave, nome in cobridores(presenca.client_id)
            if chave not in com_falta]


def funcionario_que_cobre(dados, local_id, autor):
    """O ``funcionario_id`` do envio da cobertura; quando veio ``user_id``
    (pessoa do campo sem cadastro de funcionário), cria o cadastro dela."""
    uid = _id(dados, 'user_id')
    if uid and not _id(dados, 'funcionario_id'):
        pessoa = next((u for u in _logins_que_cobrem(local_id) if u.id == uid), None)
        if pessoa is None:
            raise RegraDaEquipe('Escolha um funcionário ativo desta operação para cobrir.')
        return funcionario_da_pessoa(pessoa, local_id, autor).id
    return _id(dados, 'funcionario_id')


def registrar_cobertura(user, presenca, dados, agora_utc=None):
    agora_utc = agora_utc or datetime.utcnow()
    _pode_lancar(user, presenca.client_id)
    _dia_permitido(presenca.data)
    if presenca.situacao != FALTOU:
        raise RegraDaEquipe('Cobertura só para falta.')
    if presenca.cobertura is not None:
        raise RegraDaEquipe(f'Esta falta já foi coberta por {presenca.cobertura.funcionario.nome}.',
                            409)
    if not quem_pode_cobrir(presenca):
        raise RegraDaEquipe(MSG_SEM_QUEM_CUBRA, 409)
    motivo = (dados.get('motivo') or '').strip()[:300]
    if len(motivo) < 3:
        raise RegraDaEquipe('Diga o motivo da cobertura (ex.: atestado, folga trocada).')
    # Causa e valor são opcionais: quem está no posto não fica travado. O que
    # não vier aparece no painel como lacuna, não como zero.
    causa = str(dados.get('causa') or '').strip() or None
    if causa is not None and causa not in CAUSAS_DE_COBERTURA:
        raise RegraDaEquipe('Escolha a causa da falta na lista.')
    try:
        custo = dinheiro.ler_valor(dados.get('custo'), 'Valor da cobertura')
    except dinheiro.ValorInvalido as erro:
        raise RegraDaEquipe(str(erro))
    quem = db.session.get(Funcionario, _id(dados, 'funcionario_id'))
    if quem is None or not quem.is_active or not _e_do_local(quem, presenca.client_id):
        raise RegraDaEquipe('Escolha um funcionário ativo desta operação para cobrir.')
    if quem.id == presenca.funcionario_id:
        raise RegraDaEquipe('Quem faltou não cobre a própria falta.')
    faltou_tambem = Presenca.query.filter_by(funcionario_id=quem.id, data=presenca.data,
                                             situacao=FALTOU).first()
    if faltou_tambem is not None:
        raise RegraDaEquipe(f'{quem.nome} também está com falta neste dia.')
    c = Cobertura(presenca_id=presenca.id, client_id=presenca.client_id,
                  funcionario_id=quem.id, motivo=motivo, causa=causa, custo=custo,
                  registrada_por=user.id, registrada_em=agora_utc)
    db.session.add(c)
    db.session.flush()
    passadas = reescalar_rota(presenca, quem, agora_utc)
    return c, passadas


def reescalar_rota(presenca, quem_cobre, agora_utc=None):
    """As tarefas ainda previstas do dia, de quem faltou, vão para quem cobre.
    Devolve quantas passaram. Sem login, quem cobre não recebe aviso no
    celular: as tarefas ficam no nome dele (qualquer um do local faz)."""
    from facilities.rotas import presenca as pedidos
    from facilities.rotas.models import PREVISTA, TarefaDia
    rota = presenca.posto.rota
    if rota is None:
        return 0
    de, para = presenca.funcionario.user_id, quem_cobre.user_id
    q = TarefaDia.query.filter(TarefaDia.rota_id == rota.id, TarefaDia.data == presenca.data,
                               TarefaDia.status == PREVISTA)
    if de:
        q = q.filter(TarefaDia.user_id == de)
    else:
        q = q.filter(TarefaDia.user_id.is_(None),
                     db.or_(TarefaDia.funcionario_id == presenca.funcionario_id,
                            TarefaDia.funcionario_id.is_(None)))
    n = 0
    for t in q.all():
        t.user_id = para
        t.funcionario_id = quem_cobre.id
        t.avisada_em = None
        n += 1
    if para:
        pedidos.gerar(rota, presenca.data, para, agora_utc)
    return n


def substitutos_do_dia(rota_ids, dia):
    """{(rota_id, chave de quem faltou): (user_id, funcionario_id) de quem
    cobriu} do dia, numa consulta só (o agendador gera muitas rotas de uma
    vez). A chave é a de ``chave_do_escalado``."""
    if not rota_ids:
        return {}
    from sqlalchemy.orm import aliased
    falta = aliased(Funcionario)
    cobre = aliased(Funcionario)
    linhas = (db.session.query(Posto.rota_id, falta.user_id, falta.id, cobre.user_id, cobre.id)
              .select_from(Cobertura)
              .join(Presenca, Presenca.id == Cobertura.presenca_id)
              .join(Posto, Posto.id == Presenca.posto_id)
              .join(falta, falta.id == Presenca.funcionario_id)
              .join(cobre, cobre.id == Cobertura.funcionario_id)
              .filter(Posto.rota_id.in_(list(rota_ids)), Presenca.data == dia)
              .order_by(Cobertura.id).all())
    saida = {}
    for rota_id, login, faltou, login_cobre, cobriu in linhas:
        saida.setdefault((rota_id, chave_do_escalado(login, faltou)), (login_cobre, cobriu))
    return saida


def substituto(rota, dia, user_id):
    """Para o agendador da rota: se ``user_id`` faltou e alguém cobriu, a
    tarefa nasce com quem cobriu."""
    if not user_id:
        return user_id
    c = (Cobertura.query.join(Presenca, Presenca.id == Cobertura.presenca_id)
         .join(Posto, Posto.id == Presenca.posto_id)
         .join(Funcionario, Funcionario.id == Presenca.funcionario_id)
         .filter(Posto.rota_id == rota.id, Presenca.data == dia,
                 Funcionario.user_id == user_id).first())
    return c.funcionario.user_id if c is not None else user_id


# ── Conferência do mês ────────────────────────────────────────────────────

def mes(local_id, ano, mes_):
    """A grade do mês: uma linha por escala, uma coluna por dia, com o que
    estava previsto e o que foi lançado. Quem está escalado só na rota (sem
    escala de posto) também tem linha — a mesma conta da equipe do dia.

    Cada presença aparece e conta UMA vez (teste 360, 27/12/2026). A pessoa
    que teve a escala encerrada e relançada no mesmo posto tem duas linhas
    no mês, e a presença era procurada por (pessoa, posto, dia) nas duas: a
    falta do dia 10 saía "F" duas vezes e "Faltas" contava 2. Agora a
    presença é da linha em que o dia estava PREVISTO; a lançada num dia que
    nenhuma linha previa fica na primeira linha da pessoa naquele posto. A
    escala que não previu nenhum dia do mês e não tem presença (a que "nunca
    valeu") não vira linha."""
    dias = [date(ano, mes_, d) for d in range(1, calendar.monthrange(ano, mes_)[1] + 1)]
    escalas = (EscalaTrabalho.query.filter_by(client_id=local_id)
               .filter(EscalaTrabalho.data_inicio <= dias[-1])
               .filter(db.or_(EscalaTrabalho.data_fim.is_(None),
                              EscalaTrabalho.data_fim >= dias[0])).all())
    presencas = {(p.funcionario_id, p.posto_id, p.data): p for p in Presenca.query.filter(
        Presenca.client_id == local_id, Presenca.data >= dias[0], Presenca.data <= dias[-1])}
    hoje = tempo.hoje()
    brutas = [{'escala': e, 'rota': None, 'nome': e.funcionario.nome,
               'posto_nome': e.posto.nome, 'chave': (e.funcionario_id, e.posto_id),
               'previstos': {d for d in dias
                             if e.is_active and str(d.isoweekday()) in e.dias_semana
                             and e.data_inicio <= d and (e.data_fim is None or d <= e.data_fim)}}
              for e in sorted(escalas, key=lambda x: (x.funcionario.nome, x.posto.nome,
                                                      x.data_inicio, x.id))]
    brutas += _linhas_das_rotas_no_mes(local_id, dias, escalas)

    def da_linha(linha, d):
        return presencas.get(linha['chave'] + (d,)) if linha['chave'] else None

    # De que linha é cada presença: primeiro a que previa o dia; depois, para
    # a que sobrou, a primeira linha da mesma pessoa no mesmo posto.
    dona = {}
    for so_previstos in (True, False):
        for n, linha in enumerate(brutas):
            for d in (sorted(linha['previstos']) if so_previstos else dias):
                p = da_linha(linha, d)
                if p is not None:
                    dona.setdefault(p.id, n)

    linhas, totais = [], {'previstos': 0, 'lancados': 0, 'faltas': 0, 'cobertas': 0}
    for n, linha in enumerate(brutas):
        celulas, da_vez = [], dict(totais)
        for d in dias:
            previsto = d in linha['previstos']
            p = da_linha(linha, d)
            if p is not None and dona.get(p.id) != n:
                p = None
            if previsto and d <= hoje:
                da_vez['previstos'] += 1
                if p is not None:
                    da_vez['lancados'] += 1
            if p is not None and p.situacao == FALTOU:
                da_vez['faltas'] += 1
                if p.cobertura is not None:
                    da_vez['cobertas'] += 1
            celulas.append({'dia': d, 'previsto': previsto, 'presenca': p,
                            'pendente': previsto and p is None and d <= hoje})
        if not linha['previstos'] and not any(c['presenca'] is not None for c in celulas):
            continue
        totais = da_vez
        linhas.append({'escala': linha['escala'], 'rota': linha['rota'], 'nome': linha['nome'],
                       'posto_nome': linha['posto_nome'], 'celulas': celulas})
    return {'dias': dias, 'linhas': linhas, 'totais': totais}


def _linhas_das_rotas_no_mes(local_id, dias, escalas):
    """As linhas (ainda sem as células) de quem está escalado só na rota, dia
    a dia do mês, pela mesma régua de ``escalados_pelas_rotas`` (a escala de
    posto do dia vale no lugar da rota). Rota desativada não entra."""
    from sqlalchemy.orm import selectinload
    from facilities.rotas import feriados, servico as rotas
    from facilities.rotas.models import Rota, RotaEscala
    do_local = (Rota.query.filter_by(client_id=local_id, is_active=True)
                .options(selectinload(Rota.escalas).selectinload(RotaEscala.pessoa))
                .order_by(Rota.hora_inicio, Rota.nome).all())
    if not do_local:
        return []
    feriados_do_mes = {d for d in dias if feriados.locais_em_feriado([local_id], d)}
    previstos = {}       # (rota, chave da pessoa) → os dias em que a rota a escala
    for d in dias:
        validas = [e for e in escalas if vale_no_dia(e, d)]
        com_posto = {e.posto.rota_id for e in validas if e.posto.rota_id}
        com_escala = _com_escala_de_posto(validas)
        for rota in do_local:
            if str(d.isoweekday()) not in rota.dias_semana or rota.id in com_posto:
                continue
            if d in feriados_do_mes and not rota.funciona_em_feriado:
                continue
            quem = rotas.escalado_quem(rota, d)
            if quem is None:
                continue
            chave = chave_do_escalado(*quem)
            if (local_id, chave) not in com_escala:
                previstos.setdefault((rota.id, chave), set()).add(d)
    if not previstos:
        return []
    por_id = {r.id: r for r in do_local}
    funcs = {f.user_id: f for f in Funcionario.query.filter(
        Funcionario.user_id.in_([c[1] for _, c in previstos if c[0] == 'u'] or [-1]))}
    postos = _postos_das_rotas({rid for rid, _ in previstos})
    linhas = []
    for (rid, chave), dias_previstos in previstos.items():
        rota = por_id[rid]
        pessoa, sem_login = _da_escala(rota, chave)
        func = sem_login if pessoa is None else funcs.get(pessoa.id)
        posto = postos.get(rid)
        linhas.append({'escala': None, 'rota': rota,
                       'nome': pessoa.name if pessoa is not None else func.nome,
                       'posto_nome': rotulo_da_rota(rota.nome),
                       'chave': ((func.id, posto.id)
                                 if func is not None and posto is not None else None),
                       'previstos': dias_previstos})
    return sorted(linhas, key=lambda x: (x['nome'], x['posto_nome']))


def funcionarios_ativos(local_id):
    return (Funcionario.query.filter_by(client_id=local_id, is_active=True)
            .order_by(Funcionario.nome).all())


def usuario_de(uid):
    return db.session.get(User, uid) if uid else None
