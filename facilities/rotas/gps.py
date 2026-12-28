"""GPS na leitura do QR (decisões do dono, 27/10/2026).

* O app manda, junto com a leitura, a posição do celular naquele instante
  (``{'lat', 'lng', 'precisao'}``) ou o motivo de não ter (``{'erro':
  'negado' | 'indisponivel'}``). Não há rastreio: só no momento do QR.
* O servidor compara com a posição do local (marcada pela gestão NO local)
  e guarda só a SITUAÇÃO, a distância e a precisão — nunca a coordenada da
  pessoa.
* Fora do local: a leitura é ACEITA e fica marcada; o supervisor do local
  recebe UM aviso por pessoa e dia. Dentro de galpão o GPS erra de 50 a 200 m:
  a precisão informada pelo celular entra a favor da pessoa (até 500 m).
* Sem GPS (negado, desligado, sem resposta): aceita e marca "sem GPS".

PRESENÇA (decisão do dono, 27/12/2026) — vale para a CHEGADA pelo QR da
entrada e para o "Estou no posto", não para a execução do checklist:

* Abrir o link ou o QR nunca registra presença: só o envio explícito.
* O envio só CONFIRMA com a posição do celular: latitude e longitude reais,
  dentro do raio da operação (a mesma régua de ``avaliar``).
* Sem posição (negada, desligada, sem resposta), com posição imprecisa
  (margem de erro acima de ``PRECISAO_MAX_M``) ou de fora do raio: nada é
  confirmado. A pessoa lê o motivo e o que fazer (``para_confirmar``).
* A operação sem posição marcada não tem raio para conferir: a presença é
  aceita com a posição real do celular e fica marcada "operação sem posição
  marcada" — nunca "no local".
* O caminho sem localização que já existia — a gestão libera a chegada —
  continua, escrito na tela como "sem localização".
"""
import math
from datetime import datetime, timedelta

from facilities import nomes, tempo
from facilities.extensions import db

RAIO_PADRAO_M = 300
RAIO_MIN_M, RAIO_MAX_M = 50, 5000
FOLGA_MAX_M = 500             # a precisão do celular conta a favor até aqui

DENTRO = 'dentro'
FORA = 'fora'
SEM_GPS = 'sem_gps'
SEM_REFERENCIA = 'sem_referencia'
SITUACOES = {DENTRO: 'No local', FORA: 'Fora do local', SEM_GPS: 'Sem localização',
             SEM_REFERENCIA: 'Operação sem posição marcada'}
# Para confirmar presença, a margem de erro que o celular informa não pode
# passar da folga que a régua já dá a favor da pessoa (``FOLGA_MAX_M``):
# acima disso a posição é de antena de celular, não do aparelho.
PRECISAO_MAX_M = FOLGA_MAX_M
IMPRECISO = 'impreciso'       # só motivo de recusa: nunca é gravado
# Como a tela escreve a chegada que a gestão liberou sem a leitura do QR.
SEM_LOCALIZACAO = 'Sem localização'


def distancia_m(lat1, lng1, lat2, lng2):
    """Distância em metros entre dois pontos (fórmula de haversine)."""
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _numero(v, minimo, maximo):
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return n if minimo <= n <= maximo and not math.isnan(n) else None


def ler(bruto):
    """O que o app mandou → (lat, lng, precisão) ou None."""
    if not isinstance(bruto, dict):
        return None
    lat = _numero(bruto.get('lat'), -90, 90)
    lng = _numero(bruto.get('lng'), -180, 180)
    if lat is None or lng is None:
        return None
    precisao = _numero(bruto.get('precisao'), 0, 100000)
    return lat, lng, precisao


def raio_do_local(local):
    return local.raio_gps_m or RAIO_PADRAO_M


def avaliar(local, bruto):
    """→ (situação, distância em metros ou None, precisão em metros ou None)."""
    pos = ler(bruto)
    if pos is None:
        return SEM_GPS, None, None
    lat, lng, precisao = pos
    prec = int(round(precisao)) if precisao is not None else None
    if local is None or local.latitude is None or local.longitude is None:
        return SEM_REFERENCIA, None, prec
    d = distancia_m(float(local.latitude), float(local.longitude), lat, lng)
    folga = min(precisao or 0, FOLGA_MAX_M)
    situacao = DENTRO if d - folga <= raio_do_local(local) else FORA
    return situacao, int(round(d)), prec


def gravar(registro, local, bruto):
    """Grava a situação no registro (execução ou chegada) e devolve ela."""
    situacao, dist, prec = avaliar(local, bruto)
    registro.gps_situacao, registro.gps_distancia_m, registro.gps_precisao_m = \
        situacao, dist, prec
    return situacao


def _distancia(m):
    return f'{m / 1000:.1f} km'.replace('.', ',') if m >= 1000 else f'{m} m'


def para_confirmar(local, bruto, o_que='A presença'):
    """A posição do celular serve para CONFIRMAR presença?

    → ``(situação, distância, precisão, recusa)``. ``recusa`` é None quando
    serve (``DENTRO``, ou ``SEM_REFERENCIA`` na operação sem posição marcada);
    senão é ``{'gps': 'sem_gps' | 'impreciso' | 'fora', 'texto': motivo + o
    que fazer}`` — pronto para a tela de quem está no posto."""
    situacao, dist, prec = avaliar(local, bruto)
    nome = getattr(local, 'name', None) or 'a operação'
    if situacao == SEM_GPS:
        negado = isinstance(bruto, dict) and str(bruto.get('erro') or '') == 'negado'
        if negado:
            motivo = 'o celular não deixou o aplicativo ver a localização'
            acao = ('Nas configurações do aparelho, permita a localização para o Trino '
                    'Facilities e tente de novo.')
        else:
            motivo = 'o celular não informou a localização'
            acao = ('Ligue a localização (GPS) do aparelho, espere alguns segundos e tente '
                    'de novo.')
        return situacao, dist, prec, {
            'gps': SEM_GPS, 'texto': f'{o_que} não foi confirmada: {motivo}. {acao}'}
    if prec is not None and prec > PRECISAO_MAX_M:
        return IMPRECISO, dist, prec, {
            'gps': IMPRECISO,
            'texto': (f'{o_que} não foi confirmada: a localização do celular veio imprecisa '
                      f'(margem de erro de {_distancia(prec)}; o limite é '
                      f'{_distancia(PRECISAO_MAX_M)}). Vá para perto de uma janela ou de uma '
                      'área aberta, espere alguns segundos e tente de novo.')}
    if situacao == FORA:
        return situacao, dist, prec, {
            'gps': FORA,
            'texto': (f'{o_que} não foi confirmada: o celular está a {_distancia(dist)} de '
                      f'{nome}, fora do raio de {_distancia(raio_do_local(local))}. Tente de '
                      'novo de dentro da operação.')}
    return situacao, dist, prec, None


def texto(situacao, distancia=None):
    if situacao == FORA and distancia is not None:
        return f'Fora do local ({_km(distancia)})'
    if situacao == DENTRO and distancia is not None:
        return f'No local ({_km(distancia)})'
    return SITUACOES.get(situacao, '')


def _km(m):
    return f'{m / 1000:.1f} km'.replace('.', ',') if m >= 1000 else f'a {m} m'


def marcar_posicao(local, dados, autor, agora_utc=None):
    """A gestão, no local, marca a posição dele pelo celular."""
    from facilities.cadastros.servico import CadastroInvalido
    pos = ler({'lat': dados.get('lat'), 'lng': dados.get('lng'),
               'precisao': dados.get('precisao')})
    if pos is None:
        raise CadastroInvalido('Não chegou a posição do celular. Ligue a localização e toque '
                               'de novo, de dentro do local.')
    lat, lng, _prec = pos
    local.latitude, local.longitude = round(lat, 6), round(lng, 6)
    local.posicao_marcada_em = agora_utc or datetime.utcnow()
    local.posicao_marcada_por = getattr(autor, 'id', None)
    raio = str(dados.get('raio') or '').strip()
    if raio:
        if not raio.isdigit() or not RAIO_MIN_M <= int(raio) <= RAIO_MAX_M:
            raise CadastroInvalido(f'O raio vai de {RAIO_MIN_M} a {RAIO_MAX_M} metros.')
        local.raio_gps_m = int(raio)
    return local


def avisar_fora(user, local, onde, agora_utc=None):
    """Um aviso por pessoa, local e dia para quem supervisiona o local
    (supervisor; sem supervisor, o coordenador)."""
    from facilities.core.hierarquia import carteira
    from facilities.core.models import Notification, User
    from facilities.core.rotas import avisar as avisar_no_sino
    agora_utc = agora_utc or datetime.utcnow()
    titulo = f'Leitura fora do local: {user.name}'[:150]
    # O dia (local) da leitura vai na mensagem: é a chave do "um por dia",
    # também para a leitura que chega depois, guardada sem sinal.
    # O "onde" não repete o nome da operação, que já vem antes dele
    # (``nomes.sem_repetir``); o começo da frase fica como era, porque é a
    # chave do "um por dia" na consulta abaixo.
    onde = nomes.sem_repetir(local.name, onde) or onde
    mensagem = f'{tempo.local(agora_utc).strftime("%d/%m")} · {local.name} · {onde}'[:300]
    prefixo = mensagem.split(' · ', 2)[0] + f' · {local.name} · '
    destinos = set()
    for papeis in (('supervisor',), ('pleno',)):
        for u in User.query.filter(User.role.in_(papeis), User.is_active.is_(True),
                                   User.is_deleted.is_(False)):
            cart = carteira(u)
            if cart is not None and local.id in cart:
                destinos.add(u.id)
        if destinos:
            break
    ja = {uid for (uid,) in db.session.query(Notification.user_id).filter(
        Notification.notification_type == 'gps_fora', Notification.title == titulo,
        Notification.message.like(prefixo.replace('%', r'\%') + '%'),
        Notification.created_at >= datetime.utcnow() - timedelta(days=40))}
    return avisar_no_sino(destinos - ja, titulo, mensagem,
                          f'/rotas/locais/{local.id}/dia', tipo='gps_fora',
                          client_id=local.id)
