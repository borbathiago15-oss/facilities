"""API das telas novas das pessoas e das operações do administrador (Fase 6a
da migração para React). Na tela, "Operações" (Cliente › Contrato › Operação);
nos nomes internos, ``locais``/``contratos`` como sempre.

As telas, nos mesmos endereços das antigas, abaixo de ``/novo``:
``/novo/admin/usuarios`` (cadastrar, editar, ativar/desativar, "Gerar senha
temporária" e "Desligar a segunda etapa") e ``/novo/admin/contratos`` (os
locais: cadastrar e editar). Só o administrador, como as antigas
(``admin_required`` na página, na leitura e nos envios).

Os dados vêm da MESMA função que monta a tela antiga
(``core.admin.contexto_usuarios`` e ``contexto_contratos``); os envios vão
ao mesmo caminho abaixo de ``/api/v1`` e chamam a MESMA ação (``acao_*``),
com o mesmo recado, a mesma recusa (400) e o endereço de volta já na tela
nova.

A senha temporária (cadastrar e "Gerar senha temporária") aparece uma vez
só, como a chave da integração: a leitura nunca a traz (nem o hash); o
texto vai só na resposta do envio que a cria (``no-store``, sem recado na
sessão) e a tela o guarda só no estado do componente.

"Gerar senha temporária" e "Desligar a segunda etapa" pedem a senha do
próprio administrador (``senha_atual``), conferida na MESMA ação das duas
telas; a errada conta no bloqueio da conta dele e, no limite, a sessão cai
(a resposta é a de ``conta._derrubada``: o recado fica para o login).
"""
from flask import jsonify, url_for
from flask_login import current_user, login_required

from facilities import dinheiro, tempo
from facilities.core import admin as adm
from facilities.core import ver_como
from facilities.core.acesso import ID_MAXIMO, admin_required
from facilities.core.hierarquia import (alcance, cadeia_acima,
                                        superiores_por_perfil_para_a_tela)
from facilities.telas import _casca, api, bp
from facilities.telas.cadastros import (_contrato_de, _contratos_para_escolher, _dados, _feito,
                                        _pessoas_das_operacoes, _recados, _selo_de_teste,
                                        _sem_cache, nova)
from facilities.telas.conta import _derrubada


@bp.get('/novo/admin/usuarios')
@bp.get('/novo/admin/contratos')
@login_required
@admin_required
def admin_cadastros():
    return _casca()


# ── Pessoas ──────────────────────────────────────────────────────────────

def _pessoa(u):
    return {
        'id': u.id, 'nome': u.name, 'email': u.email, 'perfil': u.role,
        'perfil_rotulo': u.perfil_rotulo, 'ativo': bool(u.is_active),
        # Convidada que ainda não criou a senha (teste 360-3): já pode ser
        # responsável, superior e vista pelo "Ver como".
        'convite_pendente': bool(u.convite_pendente),
        'todos_os_locais': bool(u.all_clients), 'superior_id': u.superior_id,
        'cliente_id': u.cliente_id, 'locais': [c.id for c in u.clients],
        # Os nomes, para a lista dizer em quais locais a pessoa está sem
        # abrir o formulário (teste 360, 26/12/2026).
        'locais_nomes': sorted(c.name for c in u.clients),
        'permissoes': [p for p in u.permissions], 'segunda_etapa': bool(u.totp_ativo),
        # A própria conta: sem "Gerar senha temporária" (a ação recusa), o
        # caminho é "Trocar senha".
        'propria': u.id == current_user.id,
        # "Ver como" (teste 360, 26/12/2026): a equipe ativa, fora o próprio
        # administrador e outro administrador. O cliente entra desde o teste
        # 360-2, somente para ver (``ver_como_so_ver``: a tela não oferece o
        # "ver e testar envios").
        'pode_ver_como': ver_como.pode_ser_vista(current_user, u) is None,
        'ver_como_so_ver': ver_como.so_para_ver(u),
        'alcance': alcance(u),
        'cadeia': [{'nome': p.name, 'perfil': p.perfil_rotulo}
                   for p in reversed(cadeia_acima(u))],
    }


@api.get('/admin/usuarios')
@login_required
@admin_required
def api_admin_usuarios():
    c = adm.contexto_usuarios()
    return _sem_cache({
        'pessoas': [_pessoa(u) for u in c['pessoas']],
        'locais': [{'id': x.id, 'nome': x.name, 'ativo': bool(x.is_active)}
                   for x in c['contratos']],
        'perfis': [[k, v] for k, v in c['perfis'].items()],
        'permissoes': [[k, v] for k, v in c['permissoes'].items()],
        # ``papel``: o encarregado só é superior de ASG — a tela o oferece só
        # quando o perfil escolhido é esse (teste de estresse).
        # ``pendente`` (teste de estresse 3): quem ainda não aceitou o convite
        # já pode ser o superior — a lista diz isso, como a do convite.
        'superiores': [{'id': s.id, 'nome': s.name, 'perfil': s.perfil_rotulo,
                        'papel': s.role, 'pendente': bool(s.convite_pendente)}
                       for s in c['superiores']],
        # Teste de estresse 4: a quem cada perfil pode responder — a MESMA
        # tabela que o servidor confere (``hierarquia.SUPERIORES_POR_PERFIL``).
        # A tela oferece em "Superior direto" só quem o envio aceita.
        'superiores_por_perfil': superiores_por_perfil_para_a_tela(),
        'clientes': [{'id': k.id, 'nome': k.nome} for k in c['clientes']],
        # O registro do "Ver como": quem viu como quem, quando e como saiu.
        'ver_como': [_registro_do_ver_como(r) for r in ver_como.ultimos()],
    })


# ── Ver como ─────────────────────────────────────────────────────────────

def _registro_do_ver_como(r):
    quando = '%d/%m/%Y às %H:%M'
    return {
        'id': r.id, 'admin': r.admin.name, 'pessoa': r.pessoa.name,
        'perfil': ver_como.rotulo_do_perfil(r.perfil),
        'inicio': tempo.fmt(r.iniciado_em, quando),
        'fim': tempo.fmt(r.encerrado_em, quando) if r.encerrado_em else None,
        'como_terminou': ver_como.MOTIVOS.get(r.motivo_fim, r.motivo_fim) if r.motivo_fim else None,
        'agir': bool(r.pode_agir), 'envios': r.envios or 0,
    }


@api.post('/admin/usuarios/<int:uid>/ver-como')
@login_required
@admin_required
def api_ver_como_entrar(uid):
    """O administrador passa a ver o sistema como a pessoa. ``agir`` = "ver
    e testar envios"; sem ele, "só ver". O destino é a porta de entrada do
    perfil dela (o aplicativo de campo ou o Início)."""
    from facilities.campo.rotas import destino_depois_do_login
    from facilities.core.models import User
    from facilities.extensions import db
    # Id que não cabe na coluna é pessoa que não existe (nunca erro 500).
    pessoa = db.session.get(User, uid) if 0 < uid <= ID_MAXIMO else None
    admin = current_user._get_current_object()
    motivo = ver_como.pode_ser_vista(admin, pessoa)
    if motivo:
        resp = jsonify({'error': motivo, 'recados': [{'tipo': 'danger', 'texto': motivo}]})
        resp.headers['Cache-Control'] = 'no-store'
        return resp, 404 if pessoa is None or pessoa.is_deleted else 400
    r = ver_como.iniciar(admin, pessoa, agir=_dados().get('agir') in ('1', 'true', 'on'))
    return _sem_cache({'destino': destino_depois_do_login(pessoa), 'registro': r.id,
                       'recados': []})


@api.post('/ver-como/sair')
@login_required
def api_ver_como_sair():
    """Volta ao Administrador. Vale de qualquer tela do modo (quem pede é,
    neste pedido, a pessoa assumida); fora do modo não faz nada."""
    from facilities.extensions import db
    from facilities.telas.estreia import url_nova
    estava = ver_como.encerrar('voltou') is not None
    db.session.commit()
    return _sem_cache({'destino': url_nova('admin.usuarios' if estava else 'core.inicio'),
                       'recados': []})


def _com_senha(feito, texto, destino):
    """A resposta do envio que cria a senha temporária: o texto vai só aqui."""
    corpo = {'recados': _recados(), 'destino': nova(destino)}
    if feito is not None:
        u, senha = feito
        corpo['senha'] = {'texto': texto(u, senha), 'senha': senha}
    elif any(r['tipo'] == 'danger' for r in corpo['recados']):
        erro = next(r['texto'] for r in corpo['recados'] if r['tipo'] == 'danger')
        resp = jsonify({**corpo, 'error': erro})
        resp.headers['Cache-Control'] = 'no-store'
        return resp, 400
    resp = jsonify(corpo)
    resp.headers['Cache-Control'] = 'no-store'
    return resp


@api.post('/admin/usuarios')
@login_required
@admin_required
def api_admin_criar_usuario():
    return _com_senha(adm.acao_criar_usuario(_dados()), adm._texto_da_senha_nova,
                      url_for('admin.usuarios'))


@api.post('/admin/usuarios/<int:uid>')
@login_required
@admin_required
def api_admin_editar_usuario(uid):
    return _feito(adm.acao_editar_usuario(uid, _dados()))


@api.post('/admin/usuarios/<int:uid>/nova-senha')
@login_required
@admin_required
def api_admin_nova_senha(uid):
    feito, derrubou = adm.acao_nova_senha(uid, _dados())
    if derrubou:
        return _derrubada(url_for('auth.login'))
    return _com_senha(feito, adm._texto_da_senha_gerada, url_for('admin.usuarios'))


@api.post('/admin/usuarios/<int:uid>/desligar-codigo')
@login_required
@admin_required
def api_admin_desligar_codigo(uid):
    destino, derrubou = adm.acao_desligar_codigo(uid, _dados())
    if derrubou:
        return _derrubada(destino)
    return _feito(destino)


# ── Operações (os ``locais``) ────────────────────────────────────────────

def _local(c, pessoas=None):
    r = c.responsavel
    return {
        'id': c.id, 'nome': c.name, 'centro_de_custo': c.cost_center or '',
        'endereco': c.endereco or '', 'responsavel_id': c.responsible_user_id,
        'valor_cobertura': dinheiro.para_o_campo(c.valor_cobertura),
        'responsavel': r.name if r else None,
        # O gestor responsável que saiu (desativado ou excluído) não responde
        # mais: a lista avisa, em vez de mostrar o nome como se valesse.
        'responsavel_ativo': bool(r is not None and r.is_active and not r.is_deleted),
        'cliente_id': c.contratante_id,
        'cliente': c.contratante.nome if c.contratante else None,
        # Cliente › Contrato › Operação: o contrato da operação (ou nenhum,
        # na operação sem cliente) e a marca de teste (fora dos indicadores).
        **_contrato_de(c), **_selo_de_teste(c),
        # Pela fonte única da contagem (a mesma da tela de Equipes).
        'pessoas': (pessoas or {}).get(c.id, 0),
        'estado_id': c.estado_id, 'estado': c.estado.sigla if c.estado else None,
        'ativo': bool(c.is_active),
        'links': {'estrutura': nova(url_for('cadastros.local', cid=c.id)),
                  'passagem': nova(url_for('diario_operacional.configuracao',
                                           client_id=c.id))},
    }


@api.get('/admin/contratos')
@login_required
@admin_required
def api_admin_contratos():
    c = adm.contexto_contratos()
    pessoas = _pessoas_das_operacoes(x.id for x in c['contratos'])
    return _sem_cache({
        'locais': [_local(x, pessoas) for x in c['contratos']],
        # ``pendente``: convidado que ainda não aceitou — já pode ser o
        # gestor responsável do local (teste 360-3).
        'gestores': [{'id': g.id, 'nome': g.name,
                      **({'pendente': True} if g.convite_pendente else {})}
                     for g in c['gestores']],
        # Com os contratos ativos de cada cliente: o campo "Contrato" do
        # formulário da operação oferece os do cliente escolhido.
        'clientes': [{'id': k.id, 'nome': k.nome, 'ativo': bool(k.is_active),
                      **_contratos_para_escolher(k)}
                     for k in c['clientes']],
        'estados': [{'id': e.id, 'nome': e.nome, 'ativo': bool(e.is_active)}
                    for e in c['estados']],
        'links': {'empresas': nova(url_for('cadastros.empresas')),
                  'clientes': nova(url_for('cadastros.clientes')),
                  'estados': nova(url_for('cadastros.estados'))},
    })


@api.post('/admin/contratos')
@login_required
@admin_required
def api_admin_criar_contrato():
    return _feito(adm.acao_criar_contrato(_dados()))


@api.post('/admin/contratos/<int:cid>')
@login_required
@admin_required
def api_admin_editar_contrato(cid):
    return _feito(adm.acao_editar_contrato(cid, _dados()))
