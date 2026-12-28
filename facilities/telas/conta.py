"""API das telas novas da conta, dos avisos e do Início (Fase 6a da migração
para React).

As telas, nos mesmos endereços das antigas, abaixo de ``/novo``:

* ``/novo/`` (o Início da gestão: o que espera a pessoa hoje, o que resolver
  primeiro, os atalhos e os primeiros passos do administrador);
* ``/novo/avisos`` (os avisos da própria pessoa: abrir e "Marcar todos como
  lidos");
* ``/novo/conta/seguranca`` (a segunda etapa: ativar e desativar) e
  ``/novo/trocar-senha``.

Cada página tem a mesma porta da antiga (``login_required`` e as travas da
sessão: quem ainda precisa trocar a senha ou ativar a segunda etapa é levado
à tela disso — ver ``docs/REACT.md``). Os
dados vêm da MESMA função que monta a tela antiga (``core.rotas.contexto_*``
e ``core.auth.preparar_codigo``); os envios chamam a MESMA ação
(``acao_*``: a regra, o commit, a rotação da sessão e o recado).

O segredo da segunda etapa (o texto e o QR): nunca vem numa leitura
(``GET``). Só a resposta do ``POST`` que o prepara o traz (``no-store``,
sem recado), o mesmo segredo que a tela antiga mostra (pendente até ativar,
na linha da pessoa e nunca no cookie; ver ``auth.preparar_codigo``); a tela
nova o guarda só no estado do componente.

Os envios de senha (trocar a senha, ativar e desligar o código) contam o erro da
senha atual no MESMO contador das telas antigas (``failed_login_count``, no
banco): cinco erros, somando as duas telas, bloqueiam a conta e derrubam a
sessão. Nenhuma dessas rotas antigas tem limite do Flask-Limiter; as novas
também não.
"""
from flask import jsonify, url_for
from flask_login import current_user, login_required

from facilities import tempo
from facilities.core import auth
from facilities.core import rotas as core
from facilities.core.models import MODULO_CHAMADOS
from facilities.telas import _casca, api, bp
from facilities.telas.cadastros import _dados, _feito, _hora, _recados, _sem_cache, nova


# ── As páginas (a casca), com a porta das antigas ─────────────────────────

@bp.get('/novo/')
@login_required
def inicio():
    return _casca()


@bp.get('/novo/avisos')
@login_required
def avisos():
    return _casca()


@bp.get('/novo/conta/seguranca')
@login_required
def conta_seguranca():
    return _casca()


@bp.get('/novo/trocar-senha')
@login_required
def conta_trocar_senha():
    return _casca()


# ── O Início ──────────────────────────────────────────────────────────────

@api.get('/inicio')
@login_required
def api_inicio():
    c = core.contexto_inicio()
    u = current_user
    papel = u._effective_role()
    tipos, situacoes = c['tipos'], c['situacoes']
    admin = papel == 'master'
    return _sem_cache({
        # O recado de quem foi trazido de volta ao Início ("Acesso restrito
        # ao administrador."): a tela antiga o mostra pelo ``base.html``.
        'recados': _recados(),
        'primeiro_nome': tempo.primeiro_nome(u.name),
        'saudacao': tempo.saudacao(),
        'data': tempo.agora().strftime('%d/%m/%Y'),
        'perfil': u.perfil_rotulo,
        'locais_na_carteira': (len(u.clients) if papel not in ('master', 'visualizador')
                               and not u.all_clients
                               else None),
        'abrir_chamado': (nova(url_for('chamados.novo')) if u.can_access(MODULO_CHAMADOS)
                          else None),
        'numeros': [{**x, 'url': nova(x['url'])} for x in c['numeros']],
        'primeiro': [{'situacao': i['situacao'], 'situacao_rotulo': situacoes[i['situacao']],
                      'tipo_rotulo': tipos[i['tipo']], 'numero': i['numero'] or '',
                      'titulo': i['titulo'], 'local': i['local'],
                      'prazo': _hora(i['prazo'], '%d/%m %H:%M') if i['prazo'] else '',
                      'link': nova(i['link'])} for i in c['primeiro']],
        'fila': nova(url_for('demandas.painel')),
        'atalhos': [{**x, 'url': nova(x['url'])} for x in c['atalhos']],
        'administrador': ({
            'empresas': nova(url_for('cadastros.empresas')),
            'clientes': nova(url_for('cadastros.clientes')),
            'estados': nova(url_for('cadastros.estados')),
            'locais': nova(url_for('admin.contratos')),
            'pessoas': nova(url_for('admin.usuarios')),
        } if admin else None),
    })


# ── Os avisos ─────────────────────────────────────────────────────────────

@api.get('/avisos')
@login_required
def api_avisos():
    c = core.contexto_avisos()
    from facilities.core.models import Notification
    return _sem_cache({
        'avisos': [{'id': a.id, 'titulo': a.title, 'mensagem': a.message or '',
                    'nao_lido': a.status == 'unread', 'em': _hora(a.created_at) or ''}
                   for a in c['avisos']],
        # O "Marcar todos como lidos" da antiga aparece com qualquer não lido
        # (o número do sino), não só os 50 da lista.
        'nao_lidos': Notification.query.filter_by(user_id=current_user.id,
                                                  status='unread').count(),
        **_alertas_fixos(),
    })


def _alertas_fixos():
    """Os alertas fixos do sino (teste 360-2): demanda aberta em operação sem
    ninguém para ser avisado. Ficam no alto dos Avisos até a causa sumir —
    "Marcar todos como lidos" não os apaga — e trazem a ação que corrige:
    ligar um gestor ou um supervisor à operação."""
    from facilities.chamados import sem_aviso
    from facilities.telas.estreia import url_nova
    alertas = sem_aviso.pendencias(current_user)
    if not alertas:
        return {'fixos': [], 'quem_pode_cuidar': []}
    return {
        'fixos': [{
            'local_id': a['local'].id, 'local': a['local'].name,
            'texto': sem_aviso.frase(a),
            'chamados': [{'numero': ch.numero, 'titulo': ch.titulo,
                          'link': nova(url_for('chamados.ver', chamado_id=ch.id))}
                         for ch in a['chamados'][:sem_aviso.CHAMADOS_NO_ALERTA]],
            'mais_chamados': max(0, len(a['chamados']) - sem_aviso.CHAMADOS_NO_ALERTA),
            'ligar': url_for('api_v1.api_ligar_ao_local', cid=a['local'].id),
            'demandas': url_nova('demandas.painel', local=a['local'].id),
        } for a in alertas],
        'quem_pode_cuidar': [{'id': u.id, 'nome': u.name, 'perfil': u.perfil_rotulo}
                             for u in sem_aviso.quem_pode_cuidar()],
        'pessoas': url_nova('admin.usuarios'),
    }


@api.post('/avisos/sem-aviso/<int:cid>/ligar')
@login_required
def api_ligar_ao_local(cid):
    """A ação do alerta fixo: liga a pessoa escolhida ao local (ela passa a
    receber os avisos dele). Só do administrador, como o cadastro de Pessoas."""
    from flask import flash
    from facilities.chamados import sem_aviso
    from facilities.extensions import db
    from facilities.core.acesso import ID_MAXIMO, id_do_caminho
    from facilities.telas.cadastros import _dados
    # Número que não cabe na coluna é local/pessoa que não existe (nunca 500).
    cid = id_do_caminho(cid)
    bruto = str(_dados().get('user_id') or '')
    uid = int(bruto) if bruto.isdigit() and len(bruto) <= 10 and int(bruto) <= ID_MAXIMO else None
    try:
        local, pessoa, ja_estava = sem_aviso.ligar(current_user, cid, uid)
        db.session.commit()
    except sem_aviso.RegraDoAlerta as erro:
        db.session.rollback()
        if erro.codigo in (403, 404):
            return jsonify({'error': erro.mensagem}), erro.codigo
        flash(erro.mensagem, 'danger')
        return _feito(url_for('core.avisos'))
    if any(a['local'].id == local.id for a in sem_aviso.pendencias(current_user)):
        # Ligada, mas o aviso ainda não chegaria a ela (sem o módulo de
        # chamados, por exemplo): a tela diz, em vez de sumir com o alerta.
        flash(f'{pessoa.name} foi ligada a {local.name}, mas ainda não receberia os avisos '
              'de chamado desta operação. Confira em Pessoas se ela está ativa e tem acesso '
              'aos chamados.', 'warning')
    else:
        flash(f'{pessoa.name} agora cuida de {local.name} e passa a receber os avisos desta '
              'operação. O que estava aberto foi avisado a ela.'
              if not ja_estava else
              f'{pessoa.name} já estava ligada a {local.name}.', 'success')
    return _feito(url_for('core.avisos'))


@api.post('/avisos/<int:aviso_id>/abrir')
@login_required
def api_abrir_aviso(aviso_id):
    return _feito(core.acao_abrir_aviso(aviso_id))


@api.post('/avisos/ler-todos')
@login_required
def api_ler_todos():
    return _feito(core.acao_ler_todos())


# ── A segunda etapa ───────────────────────────────────────────────────────

def _derrubada(destino):
    """A senha atual errada bloqueou a conta e a sessão caiu: o recado fica
    guardado para a tela de login (como na antiga), e a tela nova vai até
    ela."""
    return jsonify({'destino': destino, 'error': auth.MSG_LOGIN_RECUSADO}), 400


@api.get('/conta/seguranca')
@login_required
def api_seguranca():
    # Só o estado: o segredo nunca vem numa leitura.
    dados = {'ativo': bool(current_user.totp_ativo)}
    if not dados['ativo'] and auth.exige_segunda_etapa(current_user):
        # A trava da segunda etapa trouxe a pessoa para cá (Fase 6b.1): o
        # porquê vem com a tela, no lugar do recado da tela antiga.
        from facilities import MSG_SEGUNDA_ETAPA_DA_EQUIPE, MSG_SEGUNDA_ETAPA_DO_CLIENTE
        dados['aviso'] = (MSG_SEGUNDA_ETAPA_DO_CLIENTE
                          if current_user._effective_role() == 'cliente'
                          else MSG_SEGUNDA_ETAPA_DA_EQUIPE)
    return _sem_cache(dados)


@api.post('/conta/seguranca/codigo-novo')
@login_required
def api_seguranca_codigo_novo():
    """O segredo e o QR para o aplicativo autenticador — os mesmos que a tela
    antiga mostra (o pendente desta sessão, até ativar). Só nesta resposta."""
    novo = auth.preparar_codigo()
    resp = jsonify({'novo': novo})
    resp.headers['Cache-Control'] = 'no-store'
    return resp


@api.post('/conta/seguranca/ativar')
@login_required
def api_ativar_codigo():
    destino, derrubou = auth.acao_ativar_codigo(_dados())
    if derrubou:
        return _derrubada(destino)
    return _feito(destino)


@api.post('/conta/seguranca/desativar')
@login_required
def api_desativar_codigo():
    destino, derrubou = auth.acao_desativar_codigo(_dados())
    if derrubou:
        return _derrubada(destino)
    return _feito(destino)


# ── Trocar a senha ────────────────────────────────────────────────────────

@api.get('/trocar-senha')
@login_required
def api_trocar_senha_dados():
    return _sem_cache({'primeiro_acesso': bool(current_user.must_change_password),
                       'minimo': auth.SENHA_MINIMA})


@api.post('/trocar-senha')
@login_required
def api_trocar_senha():
    resultado, destino = auth.acao_trocar_senha(_dados())
    if resultado == 'derrubou':
        return _derrubada(destino)
    return _feito(destino)


# A conta de cliente (com o portal e a segunda etapa) abre, das telas
# antigas, a segurança, a troca de senha e os avisos (``_LIVRES_DO_CLIENTE``,
# sem o desativar: no perfil dela a segunda etapa é obrigatória, e a rota
# antiga responde 403). As novas abrem o mesmo.
ENDPOINTS_DO_CLIENTE = frozenset(
    {f'telas.{n}' for n in ('avisos', 'conta_seguranca', 'conta_trocar_senha')}
    | {f'api_v1.{n}' for n in ('api_avisos', 'api_abrir_aviso', 'api_ler_todos',
                               'api_seguranca', 'api_seguranca_codigo_novo',
                               'api_ativar_codigo', 'api_trocar_senha_dados',
                               'api_trocar_senha')})
