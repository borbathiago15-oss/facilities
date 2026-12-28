"""Ensaio das migrações num Postgres de verdade: ida → volta → ida, com dados.

    python scripts/ensaio_migracoes_postgres.py postgresql://u:s@host/banco_test

O banco é ZERADO (precisa ter "test" no nome). O ensaio:

1. sobe as migrações até a de antes da cifra dos campos (``ANTES_DA_CIFRA``);
2. semeia dado em todas as tabelas das fases (``SEMENTES``), em texto aberto
   como estava em produção; sobe o resto (a cifra reescreve essas linhas,
   e o ensaio confere que nenhum campo sensível ficou aberto) e semeia
   ``SEMENTES_DEPOIS_DA_CIFRA``;
3. para cada migração, de trás para a frente: volta um passo e sobe de novo;
4. confere que a contagem de cada tabela e a "impressão digital" das linhas
   (todas as colunas, ordenadas; os campos cifrados entram DECIFRADOS, porque
   o texto cifrado muda a cada gravação) ficaram iguais — nada se perdeu nem
   mudou;
5. ``flask db check`` sem diferença;
6. ``ensaiar_passagem_unica``: as passagens repetidas semeadas antes de
   ``c85ddc846b35`` — quem fica, para onde vão os filhos, a quarentena, e a
   volta devolvendo todas as tabelas exatamente como estavam.
7. ``ensaiar_clientes_do_estresse_4``: os três clientes do teste de estresse
   4 semeados antes de ``b7e4d2a9c1f3`` — só os vazios saem, com quarentena,
   trilha e aviso; a volta devolve as linhas; a segunda ida dá o mesmo.
8. ``_conferir_contratos`` (``c3f9a1d5e7b2``, Cliente › Contrato › Operação):
   depois da ida, cada cliente tem o contrato único, toda operação com
   cliente está num contrato desse cliente e nenhum chamado em aberto ficou
   sem responsável e sem fila; o segundo contrato e a fila trocados à mão
   (``SEMENTES_DEPOIS_DA_CIFRA``) voltam iguais da volta e ida.

Sai com código 1 e diz a tabela quando algo se perde.
"""
import hashlib
import os
import subprocess
import sys

import sqlalchemy as sa

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

from facilities.core import cifra  # noqa: E402
from facilities.core.cifra_banco import CAMPOS, em_claro  # noqa: E402

# A chave da cifra dos campos SÓ deste ensaio.
CHAVE_ENSAIO = os.environ.get('FIELD_ENCRYPTION_KEY') or cifra.gerar_chave()
# Última revisão sem a cifra: as sementes entram aqui, em texto aberto.
ANTES_DA_CIFRA = 'd0f6b2c4e5a7'

# Dado de exemplo, na ordem de dependência. Cada fase acrescenta o seu.
SEMENTES = [
    "INSERT INTO users (name,email,password_hash,role,is_active,is_deleted,all_clients,"
    "must_change_password,failed_login_count,session_epoch) VALUES "
    "('Gerente','gerente@ensaio','x','pleno',true,false,false,false,0,0)",
    "INSERT INTO clients (name,cost_center,is_active,is_deleted) VALUES "
    "('GL Armazém 1','GL-01',true,false)",
    "INSERT INTO empresas (nome,is_active) VALUES ('Trino Serviços',true)",
    "INSERT INTO contratantes (empresa_id,nome,centro_custo,gerente_id,is_active) "
    "SELECT e.id,'Grupo GL','GL',u.id,true FROM empresas e, users u "
    "WHERE u.email='gerente@ensaio'",
    "UPDATE estados SET is_active=true WHERE sigla IN ('BA','MG')",
    "UPDATE clients SET contratante_id=(SELECT id FROM contratantes), "
    "estado_id=(SELECT id FROM estados WHERE sigla='BA') WHERE name='GL Armazém 1'",
    "INSERT INTO setores (client_id,nome,is_active) SELECT id,'Administrativo',true "
    "FROM clients WHERE name='GL Armazém 1'",
    "INSERT INTO ambientes (setor_id,client_id,nome,is_active) "
    "SELECT s.id,s.client_id,'Banheiro 2º andar',true FROM setores s",
    "INSERT INTO equipamentos (ambiente_id,client_id,nome,is_active) "
    "SELECT a.id,a.client_id,'Secador',true FROM ambientes a",
    "INSERT INTO pontos_inspecao (ambiente_id,client_id,equipamento_id,nome,codigo_qr,"
    "is_active) SELECT a.id,a.client_id,e.id,'Porta','QR-ENSAIO-1',true "
    "FROM ambientes a, equipamentos e",
    "INSERT INTO cadastro_eventos (entidade,entidade_id,client_id,acao,depois_json,criado_em)"
    " SELECT 'ponto',p.id,p.client_id,'criado','{}',now() FROM pontos_inspecao p",
    # Fase 2: cadeia, perfil cliente e segunda etapa.
    "UPDATE users SET role='gerente', totp_segredo='JBSWY3DPEHPK3PXP', totp_ativo=true, "
    "totp_ultimo_passo=59742556 WHERE email='gerente@ensaio'",
    "INSERT INTO users (name,email,password_hash,role,is_active,is_deleted,all_clients,"
    "must_change_password,failed_login_count,session_epoch,superior_id,totp_ativo) SELECT "
    "'Supervisor','sup@ensaio','x','supervisor',true,false,false,false,0,0,id,false "
    "FROM users WHERE email='gerente@ensaio'",
    "INSERT INTO users (name,email,password_hash,role,is_active,is_deleted,all_clients,"
    "must_change_password,failed_login_count,session_epoch,cliente_id,totp_ativo) SELECT "
    "'Cliente GL','cli@ensaio','x','cliente',true,false,false,false,0,0,id,false "
    "FROM contratantes",
    # Fase 4A: checklist, rota, escala, tarefa, execução, foto, NC, correção.
    "INSERT INTO checklist_modelos (client_id,nome,exige_foto_antes,exige_foto_depois,"
    "is_active) VALUES (NULL,'Limpeza de banheiro',false,true,true)",
    "INSERT INTO checklist_modelos (client_id,nome,exige_foto_antes,exige_foto_depois,"
    "is_active,origem_id) SELECT c.id,'Limpeza de banheiro',false,true,true,m.id "
    "FROM clients c, checklist_modelos m WHERE c.name='GL Armazém 1'",
    "INSERT INTO checklist_versoes (modelo_id,numero,itens_json,exige_foto_antes,"
    "exige_foto_depois,publicada_em) SELECT id,1,'[]',false,true,now() FROM checklist_modelos",
    "INSERT INTO rotas (client_id,nome,turno,hora_inicio,hora_fim,tolerancia_min,dias_semana,"
    "is_active) SELECT id,'Limpeza T1','1º Turno','07:00','15:00',15,'12345',true "
    "FROM clients WHERE name='GL Armazém 1'",
    "INSERT INTO rota_itens (rota_id,ponto_id,modelo_id,ordem,horarios,is_active) "
    "SELECT r.id,p.id,m.id,1,'09:00',true FROM rotas r, pontos_inspecao p, checklist_modelos m "
    "WHERE m.client_id IS NOT NULL",
    "INSERT INTO rota_escalas (rota_id,user_id,dias_semana,data_inicio,is_active) "
    "SELECT r.id,u.id,'12345','2026-10-01',true FROM rotas r, users u WHERE u.email='sup@ensaio'",
    "INSERT INTO tarefas_dia (rota_id,rota_item_id,client_id,ponto_id,versao_id,user_id,data,"
    "previsto_para,fim_do_turno,tolerancia_min,status) SELECT i.rota_id,i.id,r.client_id,"
    "i.ponto_id,v.id,u.id,'2026-10-17','2026-10-17 12:00','2026-10-17 18:00',15,"
    "'concluida_no_prazo' FROM rota_itens i JOIN rotas r ON r.id=i.rota_id "
    "JOIN checklist_versoes v ON v.modelo_id=i.modelo_id, users u WHERE u.email='sup@ensaio'",
    "INSERT INTO execucoes (tarefa_id,client_id,ponto_id,versao_id,user_id,extra,lido_em,"
    "iniciada_em,concluida_em,sem_sinal,recebida_em,respostas_json,envio_id,n_nao_conformes) "
    "SELECT t.id,t.client_id,t.ponto_id,t.versao_id,t.user_id,false,'2026-10-17 12:05',"
    "'2026-10-17 12:05','2026-10-17 12:15',true,'2026-10-17 13:00','{}','envio-ensaio-1',1 "
    "FROM tarefas_dia t",
    "INSERT INTO execucao_fotos (execucao_id,momento,mime,tamanho,storage_key,created_at) "
    "SELECT id,'depois','image/jpeg',10,'execucoes/1/x.jpg',now() FROM execucoes",
    "INSERT INTO nao_conformidades (execucao_id,client_id,item_codigo,item_texto,resposta,"
    "created_at) SELECT id,client_id,'papel','Papel reposto?','nao',now() FROM execucoes",
    "INSERT INTO execucao_correcoes (execucao_id,motivo,respostas_antes_json,"
    "respostas_depois_json,user_id,created_at) SELECT id,'erro de digitação','{}','{}',"
    "user_id,now() FROM execucoes",
    "INSERT INTO agendador_execucoes (iniciada_em,concluida_em,origem,tarefas_geradas,"
    "tarefas_perdidas,ok) VALUES (now(),now(),'comando',1,0,true)",
    # Fase 4B: QR público, presença, push e as colunas novas.
    "UPDATE contratantes SET prazos_ocorrencia_json='{\"sujo\": 30}'",
    "UPDATE rotas SET presencas_por_turno=3, presenca_prazo_min=15",
    "UPDATE tarefas_dia SET avisada_em='2026-10-17 12:00'",
    "INSERT INTO push_inscricoes (user_id,endpoint,p256dh,auth,created_at,falhas) SELECT id,"
    "'https://fcm.googleapis.com/fcm/send/x','p','a',now(),0 FROM users WHERE email='sup@ensaio'",
    "INSERT INTO ocorrencias_publicas (ponto_id,client_id,tipo,texto,token,status,criada_em) "
    "SELECT id,client_id,'sujo','piso molhado','tok-ensaio-1','aberta',now() FROM pontos_inspecao",
    "INSERT INTO confirmacoes_presenca (rota_id,client_id,user_id,data,pedido_em,prazo_ate,"
    "status,supervisor_avisado) SELECT r.id,r.client_id,u.id,'2026-10-17','2026-10-17 13:00',"
    "'2026-10-17 13:15','confirmada',false FROM rotas r, users u WHERE u.email='sup@ensaio'",
    # Fase 5: plano preventivo, ciclo, ordem, prazo parado e régua do cliente.
    "UPDATE contratantes SET prazos_chamado_json='{\"urgente\": 2, \"media\": 48}'",
    "INSERT INTO planos_preventivos (client_id,nome,ponto_id,equipamento_id,modelo_id,"
    "intervalo_dias,proxima_em,antecedencia_dias,prioridade,responsavel_id,criado_por,"
    "is_active,created_at) SELECT p.client_id,'Filtro do secador',p.id,p.equipamento_id,m.id,"
    "30,'2026-11-17',2,'media',s.id,g.id,true,now() FROM pontos_inspecao p, "
    "checklist_modelos m, users s, users g WHERE m.client_id IS NOT NULL "
    "AND s.email='sup@ensaio' AND g.email='gerente@ensaio'",
    "INSERT INTO preventiva_ordens (plano_id,vencimento,criada_em) "
    "SELECT id,'2026-10-18',now() FROM planos_preventivos",
    "INSERT INTO chamados (client_id,titulo,categoria,prioridade,status,solicitante_id,origem,"
    "origem_id,aberto_em,prazo,pausado_desde,pausa_total_seg,aviso_vencendo_em) "
    "SELECT pl.client_id,'Preventiva: Filtro do secador','equipamento','media','aguardando',"
    "pl.criado_por,'preventiva',o.id,'2026-10-16 10:00','2026-10-19 02:59',"
    "'2026-10-17 10:00',3600,'2026-10-18 01:00' FROM preventiva_ordens o "
    "JOIN planos_preventivos pl ON pl.id=o.plano_id",
    "UPDATE preventiva_ordens SET chamado_id=(SELECT max(id) FROM chamados)",
    "UPDATE execucoes SET chamado_id=(SELECT max(id) FROM chamados)",
    # Fase 6: funcionários (com e sem login), posto com rota, escala, falta
    # coberta e visita de supervisão feita.
    "INSERT INTO funcionarios (client_id,nome,funcao,matricula,user_id,is_active,created_at) "
    "SELECT c.id,'Ana Souza','ASG','123',u.id,true,now() FROM clients c, users u "
    "WHERE c.name='GL Armazém 1' AND u.email='sup@ensaio'",
    "INSERT INTO funcionarios (client_id,nome,funcao,is_active,created_at) "
    "SELECT id,'Mariana Lima','ASG',true,now() FROM clients WHERE name='GL Armazém 1'",
    "INSERT INTO postos (client_id,nome,hora_inicio,hora_fim,rota_id,is_active,created_at) "
    "SELECT r.client_id,'Limpeza T1','07:00','15:00',r.id,true,now() FROM rotas r",
    "INSERT INTO escalas (client_id,funcionario_id,posto_id,dias_semana,data_inicio,is_active,"
    "created_at) SELECT p.client_id,f.id,p.id,'12345','2026-10-01',true,now() "
    "FROM postos p, funcionarios f WHERE f.nome='Ana Souza'",
    "INSERT INTO presencas (client_id,funcionario_id,posto_id,data,situacao,registrada_por,"
    "registrada_em) SELECT e.client_id,e.funcionario_id,e.posto_id,'2026-10-16','faltou',u.id,"
    "now() FROM escalas e, users u WHERE u.email='gerente@ensaio'",
    "INSERT INTO coberturas (presenca_id,client_id,funcionario_id,motivo,registrada_por,"
    "registrada_em) SELECT p.id,p.client_id,f.id,'atestado',u.id,now() FROM presencas p, "
    "funcionarios f, users u WHERE f.nome='Mariana Lima' AND u.email='gerente@ensaio'",
    "INSERT INTO visitas_programadas (client_id,nome,modelo_id,supervisor_id,intervalo_dias,"
    "proxima_em,is_active,criado_por,created_at) SELECT m.client_id,'Visita semanal',m.id,s.id,"
    "7,'2026-10-23',true,g.id,now() FROM checklist_modelos m, users s, users g "
    "WHERE m.client_id IS NOT NULL AND s.email='sup@ensaio' AND g.email='gerente@ensaio'",
    "INSERT INTO visitas (programada_id,client_id,vencimento,supervisor_id,status,criada_em,"
    "feita_por,feita_em,versao_id,respostas_json,n_nao_conformes,chamado_id) SELECT vp.id,"
    "vp.client_id,'2026-10-16',vp.supervisor_id,'feita',now(),vp.supervisor_id,now(),v.id,"
    "'{}',1,(SELECT max(id) FROM chamados) FROM visitas_programadas vp JOIN checklist_versoes v "
    "ON v.modelo_id=vp.modelo_id",
    # Fase 7: catálogo (com e sem preço), entrada, consumo na OS, pedido.
    "UPDATE contratantes SET prazo_pedido_insumo_horas=24",
    "INSERT INTO materiais (nome,unidade,preco_unitario,is_active,created_at) VALUES "
    "('Detergente neutro 5 L','un',12.90,true,now()),('Pano de chão','un',NULL,true,now())",
    "INSERT INTO movimentos_estoque (client_id,material_id,tipo,quantidade,preco_unitario,valor,"
    "data,user_id,criado_em) SELECT c.id,m.id,'entrada',10.000,m.preco_unitario,"
    "10*m.preco_unitario,'2026-10-15',u.id,now() FROM clients c, materiais m, users u "
    "WHERE c.name='GL Armazém 1' AND u.email='gerente@ensaio'",
    "INSERT INTO movimentos_estoque (client_id,material_id,tipo,quantidade,preco_unitario,valor,"
    "data,motivo,user_id,criado_em) SELECT c.id,m.id,'consumo',-1.500,m.preco_unitario,"
    "1.5*m.preco_unitario,'2026-10-16','na OS',u.id,now() FROM clients c, materiais m, users u "
    "WHERE c.name='GL Armazém 1' AND u.email='sup@ensaio'",
    "INSERT INTO consumos (movimento_id,client_id,chamado_id,rota_id) SELECT mv.id,mv.client_id,"
    "(SELECT max(id) FROM chamados),(SELECT min(id) FROM rotas) FROM movimentos_estoque mv "
    "WHERE mv.tipo='consumo'",
    "INSERT INTO pedidos_insumo (client_id,material_id,quantidade,texto,prazo,status,user_id,"
    "criado_em) SELECT c.id,m.id,5,'acabou','2026-10-19 12:00','aberto',u.id,now() "
    "FROM clients c, materiais m, users u WHERE c.name='GL Armazém 1' "
    "AND m.nome='Pano de chão' AND u.email='sup@ensaio'",
    # Fase 8: uma chave da integração (com local) e um acesso registrado.
    "INSERT INTO integracao_chaves (nome,prefixo,hash_chave,todos_os_locais,is_active,"
    "criada_por,criada_em) SELECT 'Intelligence','abcd1234',repeat('a',64),false,true,id,now() "
    "FROM users WHERE email='gerente@ensaio'",
    "INSERT INTO integracao_chave_locais (chave_id,client_id) SELECT k.id,c.id "
    "FROM integracao_chaves k, clients c WHERE c.name='GL Armazém 1'",
    "INSERT INTO integracao_acessos (chave_id,em,rota,parametros,status,itens,ip) "
    "SELECT id,now(),'nota','ate=2026-10-17&de=2026-10-01',200,1,'10.0.0.1' "
    "FROM integracao_chaves",
    # Fase 9B: uma cobrança do cliente com a trilha, e o interruptor do nome ligado.
    "UPDATE contratantes SET mostrar_nome_executor=true",
    "INSERT INTO cobrancas (client_id,titulo,texto,prazo,status,autor_id,criada_em,"
    "respondida_em,reaberturas) SELECT c.id,'Banheiro sujo','Limpar o 2º andar',"
    "'2026-10-20 02:59','respondida',u.id,now(),now(),1 FROM clients c, users u "
    "WHERE c.name='GL Armazém 1' AND u.email='cli@ensaio'",
    "INSERT INTO cobranca_eventos (cobranca_id,tipo,texto,prazo,autor_id,created_at) "
    "SELECT b.id,'aberta',b.texto,b.prazo,b.autor_id,now() FROM cobrancas b",
    "INSERT INTO cobranca_eventos (cobranca_id,tipo,texto,prazo,autor_id,created_at) "
    "SELECT b.id,'resposta','Feito às 14h',b.prazo,u.id,now() FROM cobrancas b, users u "
    "WHERE u.email='gerente@ensaio'",
    # Fase 10: uma foto livre numa visita de supervisão.
    "INSERT INTO visita_fotos (visita_id,momento,item_codigo,mime,tamanho,storage_key,"
    "created_at) SELECT id,'livre',NULL,'image/jpeg',1234,'visitas/1/a.jpg',now() "
    "FROM visitas",
    # Relatório do cliente: um mês liberado, com fotos e recado.
    "INSERT INTO relatorios_cliente (client_id,mes,fotos_json,recado,liberado_em,liberado_por,"
    "atualizado_em) SELECT c.id,'2026-09-01','[\"execucao:1\"]','Reforço no 2º andar',now(),"
    "u.id,now() FROM clients c, users u WHERE c.name='GL Armazém 1' "
    "AND u.email='gerente@ensaio'",
    # POP/FIT: um documento guardado num checklist do local, visível ao cliente.
    "INSERT INTO checklist_documentos (modelo_id,nome,mime,tamanho,storage_key,visivel_cliente,"
    "is_active,enviado_por,enviado_em) SELECT m.id,'POP Banheiro.pdf','application/pdf',2048,"
    "'checklists/1/docs/a.pdf',true,true,u.id,now() FROM checklist_modelos m, users u "
    "WHERE m.client_id IS NOT NULL AND u.email='gerente@ensaio'",
    # Auditoria SEC-003: uma conta com o código travado no servidor.
    "UPDATE users SET totp_falhas=3, totp_bloqueio_ate='2026-10-19 12:00' "
    "WHERE email='gerente@ensaio'",
    # Rotas prontas: um modelo com uma linha apontando para um checklist da biblioteca.
    "INSERT INTO rota_modelos (nome,segmento,descricao,turno,hora_inicio,hora_fim,"
    "tolerancia_min,dias_semana,is_active,atualizado_em) VALUES ('Escritório — ensaio',"
    "'Escritório / corporativo',NULL,'Diurno','06:00','18:00',30,'12345',true,now())",
    "INSERT INTO rota_modelo_itens (rota_modelo_id,ordem,setor,ambiente,checklist_id,horarios,"
    "quantidade) SELECT r.id,0,'Sanitários','Banheiro masculino',m.id,'08:00, 10:00',2 "
    "FROM rota_modelos r, (SELECT min(id) AS id FROM checklist_modelos) m",
    # Bloco do técnico, etapa 1: o ponto vira a entrada do local, o item da
    # rota (e o da rota pronta) ganha tempo previsto, a execução tem motivo de
    # atraso, a ocorrência pública tem itens marcados e autor, e há uma
    # chegada registrada pela câmera e outra liberada pela gestão.
    "UPDATE pontos_inspecao SET entrada_do_local=true WHERE codigo_qr='QR-ENSAIO-1'",
    "UPDATE rota_itens SET tempo_previsto_min=30",
    "UPDATE rota_modelo_itens SET tempo_previsto_min=30",
    "UPDATE execucoes SET motivo_atraso='outro', motivo_atraso_texto='reunião no meio' "
    "WHERE envio_id='envio-ensaio-1'",
    "UPDATE ocorrencias_publicas SET itens_json='[\"papel\"]', autor_id=(SELECT id FROM users "
    "WHERE email='cli@ensaio') WHERE token='tok-ensaio-1'",
    "INSERT INTO chegadas (user_id,client_id,ponto_id,data,chegou_em,com_camera,created_at) "
    "SELECT u.id,p.client_id,p.id,'2026-10-17','2026-10-17 10:02',true,now() "
    "FROM users u, pontos_inspecao p WHERE u.email='sup@ensaio'",
    "INSERT INTO chegadas (user_id,client_id,ponto_id,data,chegou_em,com_camera,liberada_por,"
    "created_at) SELECT u.id,p.client_id,p.id,'2026-10-18','2026-10-18 10:30',false,g.id,now() "
    "FROM users u, users g, pontos_inspecao p WHERE u.email='sup@ensaio' "
    "AND g.email='gerente@ensaio'",
    # Plano de limpeza: o item só de segunda a sexta com sábado diferente, a
    # versão com materiais e EPI, a rota com intervalo e observações.
    "UPDATE rota_itens SET dias_semana='12345', horarios_por_dia='{\"6\": \"08:00\"}'",
    "UPDATE checklist_versoes SET materiais='Vassoura, pá, mop úmido', epi='Luva nitrílica'",
    "UPDATE rotas SET intervalo_inicio='11:00', intervalo_fim='12:00', "
    "observacoes='Manter as gaiolas conforme a identificação da câmara.'",
    # Novo contrato: a logo do cliente e dois convites (um aberto, um aceito).
    "UPDATE contratantes SET logo_key='logos/cliente-1-abc123.png'",
    "INSERT INTO convites (token_hash,nome,email,telefone,role,superior_id,locais_json,"
    "criado_por_id,criado_em,expira_em) SELECT 'hash-ensaio-1','Maria Convidada',"
    "'maria@ensaio','5571999990000','encarregado',u.id,'[' || c.id || ']',u.id,now(),"
    "now() + interval '7 days' FROM users u, clients c WHERE u.email='gerente@ensaio' "
    "AND c.name='GL Armazém 1'",
    "INSERT INTO convites (token_hash,nome,email,role,cliente_id,locais_json,criado_por_id,"
    "criado_em,expira_em,aceito_em,usuario_id) SELECT 'hash-ensaio-2','Cliente Convidado',"
    "'cli@ensaio','cliente',k.id,'[]',u.id,now(),now() + interval '7 days',now(),x.id "
    "FROM users u, users x, contratantes k WHERE u.email='gerente@ensaio' "
    "AND x.email='cli@ensaio'",
    # Ajustes de fluxo: um feriado do local, uma rota que para no feriado e
    # mudou à tarde, e um relatório liberado congelado.
    "INSERT INTO feriados (client_id,data,nome,criado_por,criado_em) SELECT c.id,'2026-07-02',"
    "'Independência da Bahia',u.id,now() FROM clients c, users u "
    "WHERE c.name='GL Armazém 1' AND u.email='gerente@ensaio'",
    "UPDATE rotas SET funciona_em_feriado=false, vale_a_partir='2026-10-23 17:00'",
    "UPDATE relatorios_cliente SET congelado_json='{\"dados\": {}, \"fotos\": []}'",
    # Reclamação e elogio pelo QR: um elogio e um aviso com responsável e resumo.
    "INSERT INTO elogios_publicos (ponto_id,client_id,nota,texto,criado_em,responsavel_id) "
    "SELECT p.id,p.client_id,5,'Impecável',now(),u.id FROM pontos_inspecao p, users u "
    "WHERE u.email='sup@ensaio'",
    "UPDATE ocorrencias_publicas SET resumo='Lixeiras esvaziadas', "
    "responsavel_id=(SELECT id FROM users WHERE email='sup@ensaio')",
    # Troca de área: uma execução adiantada a pedido do cliente.
    "UPDATE execucoes SET motivo_troca='pedido_cliente', motivo_troca_texto='Reunião às 8h'",
    # Cadastro simplificado: a área com o checklist dela.
    "UPDATE pontos_inspecao SET checklist_id=(SELECT MIN(id) FROM checklist_modelos "
    "WHERE client_id IS NOT NULL)",
    # GPS na leitura do QR: a posição do local e a situação das leituras.
    # Cifra dos campos: um endereço de local (o e-mail, o telefone, o TOTP e
    # o push já estão acima), ainda em texto aberto.
    "UPDATE clients SET endereco='Rua do Ensaio, 10' WHERE name='GL Armazém 1'",
    "UPDATE clients SET latitude=-12.977749, longitude=-38.501630, raio_gps_m=250, "
    "posicao_marcada_em=now(), posicao_marcada_por=(SELECT id FROM users "
    "WHERE email='gerente@ensaio')",
    "UPDATE execucoes SET gps_situacao='fora', gps_distancia_m=1100, gps_precisao_m=25",
    "UPDATE chegadas SET gps_situacao='sem_gps'",
    # Passagem de turno com DUPLICATAS (o estado de antes de c85ddc846b35):
    # no 1º Turno de 16/10, um rascunho velho e duas encerradas (a das 09:00
    # fica); no 2º Turno, dois rascunhos (o de maior id fica); o 3º Turno é
    # único. Filhos (pendência, ocorrência, anexo, correção, trilha) nas que
    # saem — a migração os leva para a que fica, e a volta os devolve.
    "INSERT INTO diario_operacional_areas (client_id,nome,ativo,created_by,created_at,"
    "updated_at) SELECT c.id,'Expedição',true,u.id,now(),now() FROM clients c, users u "
    "WHERE c.name='GL Armazém 1' AND u.email='sup@ensaio'",
    "INSERT INTO diario_operacional_configuracoes (client_id,area_id,nome,turnos_json,"
    "campos_json,atividades_json,tipos_ocorrencia_json,ativo,created_by,created_at,updated_at) "
    "SELECT a.client_id,a.id,'Expedição — passagem','[]','[]','[]','[]',true,a.created_by,"
    "now(),now() FROM diario_operacional_areas a",
    *[("INSERT INTO diario_operacional_turnos (client_id,configuracao_id,data_turno,turno,"
       "status,dados_json,observacao,created_by,created_at,submitted_at,updated_at) "
       f"SELECT g.client_id,g.id,'2026-10-16','{turno}','{status}','{{\"x\": \"{obs}\"}}',"
       f"'{obs}',g.created_by,'2026-10-16 08:00',{enviado},now() "
       "FROM diario_operacional_configuracoes g")
      for turno, status, obs, enviado in (
          ('1º Turno', 'aberto', 'ensaio-A-rascunho', 'NULL'),
          ('1º Turno', 'encerrado', 'ensaio-A-segunda', "'2026-10-16 10:00'"),
          ('1º Turno', 'encerrado', 'ensaio-A-primeira', "'2026-10-16 09:00'"),
          ('2º Turno', 'aberto', 'ensaio-B-velho', 'NULL'),
          ('2º Turno', 'aberto', 'ensaio-B-novo', 'NULL'),
          ('3º Turno', 'encerrado', 'ensaio-C-unico', "'2026-10-16 23:00'"))],
    "INSERT INTO diario_operacional_pendencias (client_id,turno_id,titulo,status,prioridade,"
    "created_by,created_at) SELECT t.client_id,t.id,'Pendência de '||t.observacao,'aberta',"
    "'media',t.created_by,now() FROM diario_operacional_turnos t",
    "INSERT INTO diario_operacional_ocorrencias (client_id,turno_id,tipo,descricao,gravidade,"
    "status,created_by,created_at) SELECT t.client_id,t.id,'Outros','Lâmpada','normal',"
    "'aberta',t.created_by,now() FROM diario_operacional_turnos t "
    "WHERE t.observacao='ensaio-A-segunda'",
    "INSERT INTO diario_operacional_anexos (turno_id,storage_key,nome,uploaded_by,created_at) "
    "SELECT t.id,'passagem/ensaio.jpg','ensaio.jpg',t.created_by,now() "
    "FROM diario_operacional_turnos t WHERE t.observacao='ensaio-A-rascunho'",
    "INSERT INTO diario_operacional_turno_correcoes (turno_id,motivo,antes_json,created_by,"
    "created_at) SELECT t.id,'erro de digitação','{}',t.created_by,now() "
    "FROM diario_operacional_turnos t WHERE t.observacao='ensaio-A-segunda'",
    "INSERT INTO diario_operacional_pendencia_eventos (pendencia_id,turno_id,tipo,created_by,"
    "created_at) SELECT p.id,t.id,'recebida',t.created_by,now() "
    "FROM diario_operacional_pendencias p, diario_operacional_turnos t "
    "WHERE p.titulo='Pendência de ensaio-C-unico' AND t.observacao='ensaio-A-segunda'",
    # Antes do desenho de rota modelo: a mesma limpeza cadastrada de novo para
    # o 2º turno (mesmas áreas e checklists), com escala e horários próprios.
    "INSERT INTO rotas (client_id,nome,turno,hora_inicio,hora_fim,tolerancia_min,dias_semana,"
    "is_active,presencas_por_turno,presenca_prazo_min,funciona_em_feriado) SELECT client_id,"
    "'Limpeza T2','2º Turno','14:00','22:00',15,'12345',true,0,10,true FROM rotas "
    "WHERE nome='Limpeza T1'",
    "INSERT INTO rota_itens (rota_id,ponto_id,modelo_id,ordem,horarios,is_active) "
    "SELECT r2.id,i.ponto_id,i.modelo_id,i.ordem,'16:00',true FROM rota_itens i "
    "JOIN rotas r1 ON r1.id=i.rota_id AND r1.nome='Limpeza T1', rotas r2 WHERE r2.nome='Limpeza T2'",
]

# Fases depois da cifra: o e-mail já não serve de filtro (está cifrado);
# use o id, ou um campo que não é cifrado (ex.: ``name``).
SEMENTES_DEPOIS_DA_CIFRA = [
    # Arquivo das fotos (01/11/2026): o prazo, um lote, uma foto arquivada e
    # uma que falhou.
    "INSERT INTO arquivo_fotos_ajustes (id,dias,atualizado_em,atualizado_por) "
    "SELECT 1,90,now(),u.id FROM users u WHERE u.name='Gerente'",
    "INSERT INTO arquivo_fotos_lotes (iniciado_por,iniciado_em,concluido_em,dias,corte_em,"
    "destino,situacao,previstas,arquivadas,bytes_arquivados,tentativas_com_erro,"
    "nao_arquivadas,ultimo_erro,ultima_rodada_em) SELECT u.id,now(),now(),90,"
    "now() - interval '90 days','Cloudflare R2, bucket arquivo','concluido_com_falhas',2,1,"
    "123456,3,1,'chamado_anexos #2: OSError: fora do ar',now() FROM users u "
    "WHERE u.name='Gerente'",
    "INSERT INTO fotos_arquivadas (storage_key,origem,origem_id,tamanho,sha256,arquivada_em,"
    "lote_id,removida_do_principal_em) SELECT 'chamados/1/a.jpg','chamado_anexos',1,123456,"
    "repeat('a',64),now(),l.id,now() FROM arquivo_fotos_lotes l",
    "INSERT INTO arquivo_fotos_falhas (storage_key,origem,origem_id,lote_id,tentativas,erro,em) "
    "SELECT 'chamados/1/b.jpg','chamado_anexos',2,l.id,3,'OSError: fora do ar',now() "
    "FROM arquivo_fotos_lotes l",
    # "Ver como" (26/12/2026): uma entrada encerrada, com envios, e uma em aberto.
    "INSERT INTO ver_como_registros (admin_id,pessoa_id,perfil,iniciado_em,encerrado_em,"
    "motivo_fim,pode_agir,envios) SELECT u.id,u.id,'supervisor',now() - interval '1 hour',"
    "now(),'voltou',true,3 FROM users u WHERE u.name='Gerente'",
    "INSERT INTO ver_como_registros (admin_id,pessoa_id,perfil,iniciado_em,pode_agir,envios) "
    "SELECT u.id,u.id,'encarregado',now(),false,0 FROM users u WHERE u.name='Gerente'",
    # Cliente › Contrato › Operação (27/12/2026): a migração já deu ao cliente
    # o contrato único. Aqui entra um SEGUNDO contrato, com a operação passada
    # para ele à mão, e a fila do chamado trocada — a volta e a ida têm de
    # devolver exatamente isto, e não o que a migração preencheria sozinha.
    "INSERT INTO contratos (contratante_id,nome,is_active,created_at) "
    "SELECT id,'Frio 2026',true,now() FROM contratantes WHERE nome='Grupo GL'",
    "UPDATE clients SET contrato_id=(SELECT id FROM contratos WHERE nome='Frio 2026') "
    "WHERE name='GL Armazém 1'",
    "UPDATE chamados SET fila='seguranca'",
    # Registros de teste fora dos indicadores: um cliente de teste marcado à
    # mão e uma operação de teste — a volta e a ida devolvem as duas marcas.
    "INSERT INTO contratantes (empresa_id,nome,is_active,created_at,mostrar_nome_executor,"
    "de_teste) SELECT empresa_id,'Cliente de treinamento',true,now(),false,true "
    "FROM contratantes WHERE nome='Grupo GL'",
    "INSERT INTO contratos (contratante_id,nome,is_active,created_at) "
    "SELECT id,nome,true,now() FROM contratantes WHERE nome='Cliente de treinamento'",
    "INSERT INTO clients (name,is_active,is_deleted,de_teste) "
    "VALUES ('Operação de treinamento',true,false,true)",
    # Ciclo do cliente (28/12/2026): o pedido com a decisão de quem resolve e
    # o recado que o cliente lê; e o mínimo de um material numa operação.
    "UPDATE ocorrencias_publicas SET decisao='voltar', decisao_em=now(), "
    "decisao_por=(SELECT id FROM users WHERE name='Gerente'), "
    "mensagem_cliente='A equipe vai voltar para limpar.'",
    "INSERT INTO estoques_minimos (client_id,material_id,minimo,atualizado_por,atualizado_em) "
    "SELECT c.id,m.id,5,u.id,now() FROM clients c, materiais m, users u "
    "WHERE c.name='GL Armazém 1' AND u.name='Gerente' "
    "AND m.id=(SELECT MIN(id) FROM materiais)",
    # Rota modelo e celular compartilhado (28/12/2026): a pessoa sem acesso
    # próprio escalada, assumindo o aparelho (com a chegada dela no mesmo dia
    # da chegada da conta) e marcada na execução, no chamado e na presença.
    "INSERT INTO turnos_assumidos (user_id,client_id,funcionario_id,rota_id,assumido_em) "
    "SELECT u.id,f.client_id,f.id,r.id,'2026-10-17 14:00' FROM users u, funcionarios f, rotas r "
    "WHERE u.name='Gerente' AND f.nome='Mariana Lima' AND r.nome='Limpeza T2'",
    "INSERT INTO rota_escalas (rota_id,funcionario_id,dias_semana,data_inicio,is_active) "
    "SELECT r.id,f.id,'12345','2026-10-01',true FROM rotas r, funcionarios f "
    "WHERE r.nome='Limpeza T2' AND f.nome='Mariana Lima'",
    "UPDATE tarefas_dia SET funcionario_id=(SELECT id FROM funcionarios "
    "WHERE nome='Mariana Lima')",
    "UPDATE execucoes SET assumido_id=(SELECT id FROM turnos_assumidos)",
    "UPDATE chamados SET assumido_id=(SELECT id FROM turnos_assumidos)",
    "UPDATE confirmacoes_presenca SET assumido_id=(SELECT id FROM turnos_assumidos)",
    "INSERT INTO chegadas (user_id,client_id,ponto_id,data,chegou_em,com_camera,created_at,"
    "assumido_id) SELECT user_id,client_id,ponto_id,data,'2026-10-17 14:05',true,now(),"
    "(SELECT id FROM turnos_assumidos) FROM chegadas WHERE data='2026-10-17'",
    "UPDATE movimentos_estoque SET assumido_id=(SELECT id FROM turnos_assumidos)",
    "UPDATE pedidos_insumo SET assumido_id=(SELECT id FROM turnos_assumidos)",
    "UPDATE ocorrencias_publicas SET atendida_assumido_id=(SELECT id FROM turnos_assumidos), "
    "decisao_assumido_id=(SELECT id FROM turnos_assumidos), "
    "resolvida_assumido_id=(SELECT id FROM turnos_assumidos)",
    # Prejuízo e causa (28/12/2026): a causa e o custo da cobertura e o valor
    # de referência da operação — a volta guarda e a ida devolve os três.
    "UPDATE coberturas SET causa='atestado', custo=150.50",
    "UPDATE clients SET valor_cobertura=189.90 WHERE name='GL Armazém 1'",
]


def _flask(*args, url):
    env = dict(os.environ, DATABASE_URL=url, SECRET_KEY=os.environ.get('SECRET_KEY', 'ensaio'),
               STORAGE_BACKEND='local', SESSION_COOKIE_SECURE='0',
               FIELD_ENCRYPTION_KEY=CHAVE_ENSAIO)
    r = subprocess.run([sys.executable, '-m', 'flask', '--app', 'facilities', 'db', *args],
                       cwd=RAIZ, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f'flask db {" ".join(args)} falhou:\n{r.stdout}\n{r.stderr}')
    return r.stdout + r.stderr


def _revisoes(url):
    saida = _flask('history', url=url)
    revs = []
    for linha in saida.splitlines():
        if '->' in linha:
            destino = linha.split('->', 1)[1].strip().split(' ', 1)[0].strip(',')
            revs.append(destino)
    return revs   # da mais nova para a mais velha


def _digitais(engine):
    insp = sa.inspect(engine)
    out = {}
    with engine.connect() as c:
        for t in sorted(insp.get_table_names()):
            if t.startswith('_quarentena_') or t == 'alembic_version':
                continue
            linhas = c.execute(sa.text(f'SELECT * FROM {t} ORDER BY 1')).mappings().fetchall()
            cifradas = CAMPOS.get(t, ())
            linhas = [tuple(str(cifra.decifrar(v) if k in cifradas else v)
                            for k, v in r.items()) for r in linhas]
            h = hashlib.sha256(repr(linhas).encode()).hexdigest()
            out[t] = (len(linhas), h[:12])
    return out


def _sem_campo_aberto(engine):
    from sqlalchemy.orm import Session
    with Session(engine) as s:
        faltando = em_claro(s)
    if faltando:
        raise SystemExit(f'Campos sensíveis em texto aberto depois da cifra: {faltando}')


def _conferir_contratos(engine):
    """O que ``c3f9a1d5e7b2`` preenche: cada cliente com o contrato único (de
    mesmo nome), toda operação com cliente dentro de um contrato DESSE
    cliente, e o chamado em aberto sem responsável com fila."""
    with engine.connect() as c:
        sem_contrato = c.execute(sa.text(
            'SELECT count(*) FROM contratantes k WHERE NOT EXISTS (SELECT 1 FROM contratos x '
            'WHERE x.contratante_id = k.id AND lower(x.nome) = lower(k.nome))')).scalar()
        fora = c.execute(sa.text(
            'SELECT count(*) FROM clients o LEFT JOIN contratos x ON x.id = o.contrato_id '
            'WHERE (o.contratante_id IS NOT NULL AND (x.id IS NULL '
            'OR x.contratante_id <> o.contratante_id)) '
            'OR (o.contratante_id IS NULL AND o.contrato_id IS NOT NULL)')).scalar()
        sem_fila = c.execute(sa.text(
            "SELECT count(*) FROM chamados WHERE responsavel_id IS NULL AND fila IS NULL "
            "AND status IN ('aberto','em_atendimento','aguardando')")).scalar()
        operacoes = c.execute(sa.text(
            'SELECT count(*) FROM clients WHERE contrato_id IS NOT NULL')).scalar()
    if sem_contrato or fora or sem_fila or not operacoes:
        raise SystemExit(f'Contratos: {sem_contrato} cliente(s) sem o contrato único, '
                         f'{fora} operação(ões) fora do contrato do cliente dela, '
                         f'{sem_fila} chamado(s) em aberto sem responsável e sem fila, '
                         f'{operacoes} operação(ões) com contrato.')
    print('ok: cada cliente com o contrato único, as operações dentro dele, '
          'e nenhum chamado em aberto sem responsável e sem fila')


def _conferir_roteiros(engine):
    """O que ``d4a8b2c6e9f1`` preenche: toda rota com um modelo, toda atividade
    em uso ligada a uma área dele, e as duas rotas duplicadas por turno num
    modelo só — cada uma com o seu número, horários e histórico."""
    with engine.connect() as c:
        sem = c.execute(sa.text('SELECT count(*) FROM rotas WHERE roteiro_id IS NULL')).scalar()
        soltos = c.execute(sa.text(
            'SELECT count(*) FROM rota_itens WHERE is_active AND roteiro_item_id IS NULL')).scalar()
        dos_turnos = c.execute(sa.text(
            "SELECT count(DISTINCT roteiro_id), min(m.nome), count(*) FROM rotas r "
            "JOIN roteiros m ON m.id = r.roteiro_id "
            "WHERE r.nome IN ('Limpeza T1','Limpeza T2')")).fetchone()
        areas = c.execute(sa.text(
            'SELECT count(*) FROM roteiro_itens WHERE roteiro_id = '
            "(SELECT roteiro_id FROM rotas WHERE nome='Limpeza T1')")).scalar()
    if sem or soltos or tuple(dos_turnos) != (1, 'Limpeza T1', 2) or areas != 1:
        raise SystemExit(f'Rota modelo: {sem} rota(s) sem modelo, {soltos} atividade(s) sem área '
                         f'do modelo; os dois turnos: {tuple(dos_turnos)}; áreas: {areas}.')
    print('ok: as rotas duplicadas por turno dividem um modelo só, sem perder nenhuma')


def ensaiar(url, sementes=SEMENTES, sementes_depois=SEMENTES_DEPOIS_DA_CIFRA):
    nome = sa.engine.make_url(url).database or ''
    if 'test' not in nome.lower():
        raise SystemExit(f'O banco {nome!r} não tem "test" no nome: o ensaio o zera.')
    engine = sa.create_engine(url)
    with engine.begin() as c:
        c.execute(sa.text('DROP SCHEMA public CASCADE'))
        c.execute(sa.text('CREATE SCHEMA public'))
    cifra.configurar(CHAVE_ENSAIO)
    _flask('upgrade', ANTES_DA_CIFRA, url=url)
    with engine.begin() as c:
        for sql in sementes:
            c.execute(sa.text(sql))
    _flask('upgrade', url=url)
    _sem_campo_aberto(engine)
    _conferir_contratos(engine)
    _conferir_roteiros(engine)
    with engine.begin() as c:
        for sql in sementes_depois:
            c.execute(sa.text(sql))
    antes = _digitais(engine)
    revs = _revisoes(url)
    for i, rev in enumerate(revs[:-1]):            # a inicial não tem volta com dados
        anterior = revs[i + 1]
        _flask('downgrade', anterior, url=url)
        _flask('upgrade', url=url)
        depois = _digitais(engine)
        for t, v in antes.items():
            if depois.get(t) != v:
                raise SystemExit(f'Volta e ida de {rev}: a tabela {t} mudou '
                                 f'({v} → {depois.get(t)}).')
        _sem_campo_aberto(engine)
        print(f'ok: {rev} — volta e ida sem perder nada')
    saida = _flask('check', url=url)
    if 'No new upgrade operations detected' not in saida:
        raise SystemExit(f'flask db check acusou diferença:\n{saida}')
    print('ok: flask db check sem diferença')
    engine.dispose()
    return antes


# A migração da passagem única (c85ddc846b35) e a de antes dela.
PASSAGEM_UNICA, ANTES_DA_PASSAGEM_UNICA = 'c85ddc846b35', 'f3b8d1a6c2e4'
FILHOS_DA_PASSAGEM = (('diario_operacional_pendencias', 'turno_id'),
                      ('diario_operacional_ocorrencias', 'turno_id'),
                      ('diario_operacional_anexos', 'turno_id'),
                      ('diario_operacional_turno_correcoes', 'turno_id'),
                      ('diario_operacional_pendencia_eventos', 'turno_id'))


def _passagens(engine):
    with engine.connect() as c:
        turnos = {r[1]: r[0] for r in c.execute(sa.text(
            'SELECT id, observacao FROM diario_operacional_turnos'))}
        dup = c.execute(sa.text(
            'SELECT count(*) FROM (SELECT 1 FROM diario_operacional_turnos GROUP BY client_id, '
            'configuracao_id, data_turno, turno HAVING count(*) > 1) d')).scalar()
        filhos = {t: sorted(r[0] for r in c.execute(sa.text(f'SELECT {col} FROM {t}')))
                  for t, col in FILHOS_DA_PASSAGEM}
    return turnos, dup, filhos


def ensaiar_passagem_unica(url):
    """A deduplicação de c85ddc846b35 com duplicatas de verdade: semeia na
    revisão de antes, sobe, confere quem ficou e para onde foram os filhos,
    volta e confere que TODAS as tabelas ficaram iguais às de antes, e sobe de
    novo (o mesmo resultado da primeira ida)."""
    nome = sa.engine.make_url(url).database or ''
    if 'test' not in nome.lower():
        raise SystemExit(f'O banco {nome!r} não tem "test" no nome: o ensaio o zera.')
    engine = sa.create_engine(url)
    with engine.begin() as c:
        c.execute(sa.text('DROP SCHEMA public CASCADE'))
        c.execute(sa.text('CREATE SCHEMA public'))
    cifra.configurar(CHAVE_ENSAIO)
    _flask('upgrade', ANTES_DA_CIFRA, url=url)
    with engine.begin() as c:
        for sql in SEMENTES:
            c.execute(sa.text(sql))
    _flask('upgrade', ANTES_DA_PASSAGEM_UNICA, url=url)
    antes = _digitais(engine)
    turnos, dup, filhos = _passagens(engine)
    print(f'antes: {len(turnos)} passagens, {dup} grupos repetidos, '
          f'filhos {[len(v) for v in filhos.values()]}')
    if dup != 2:
        raise SystemExit(f'semente sem as duplicatas esperadas ({dup})')

    def conferir_ida():
        vivos, dup2, filhos2 = _passagens(engine)
        if dup2 or set(vivos) != {'ensaio-A-primeira', 'ensaio-B-novo', 'ensaio-C-unico'}:
            raise SystemExit(f'ida: ficaram {sorted(vivos)} ({dup2} grupos repetidos)')
        for t, ids in filhos2.items():
            if len(ids) != len(filhos[t]) or not set(ids) <= set(vivos.values()):
                raise SystemExit(f'ida: {t} perdeu linha ou aponta para passagem que saiu')
        a, b = vivos['ensaio-A-primeira'], vivos['ensaio-B-novo']
        esperado = {'diario_operacional_pendencias': sorted([a, a, a, b, b,
                                                             vivos['ensaio-C-unico']]),
                    'diario_operacional_ocorrencias': [a], 'diario_operacional_anexos': [a],
                    'diario_operacional_turno_correcoes': [a],
                    'diario_operacional_pendencia_eventos': [a]}
        if filhos2 != esperado:
            raise SystemExit(f'ida: filhos {filhos2} != {esperado}')
        with engine.connect() as c:
            q = c.execute(sa.text(
                'SELECT observacao FROM _quarentena_c85ddc846b35_diario_operacional_turnos '
                'ORDER BY id')).scalars().all()
            idx = c.execute(sa.text(
                "SELECT indexdef FROM pg_indexes WHERE indexname='uq_diario_turnos_chave'"
                )).scalar()
        if q != ['ensaio-A-rascunho', 'ensaio-A-segunda', 'ensaio-B-velho'] or not idx:
            raise SystemExit(f'ida: quarentena {q}, índice {idx}')
        print(f'ok: ida — ficaram {sorted(vivos)}; quarentena {q}; filhos reapontados; {idx}')

    _flask('upgrade', url=url)
    conferir_ida()
    depois = _digitais(engine)
    _flask('downgrade', ANTES_DA_PASSAGEM_UNICA, url=url)
    volta = _digitais(engine)
    if volta != antes:
        diff = [t for t in antes if volta.get(t) != antes[t]]
        raise SystemExit(f'volta: as tabelas {diff} não ficaram como antes')
    print(f'ok: volta — {len(antes)} tabelas idênticas às de antes da ida '
          f'({len(_passagens(engine)[0])} passagens, duplicatas de volta)')
    _flask('upgrade', url=url)
    conferir_ida()
    if _digitais(engine) != depois:
        raise SystemExit('a segunda ida não deu o mesmo resultado da primeira')
    print('ok: segunda ida — igual à primeira')
    engine.dispose()


# A limpeza dos clientes do teste de estresse 4 (b7e4d2a9c1f3) e a de antes dela.
ESTRESSE_4, ANTES_DO_ESTRESSE_4 = 'b7e4d2a9c1f3', 'a9c4e7f1b2d6'
CLIENTES_DO_ESTRESSE_4 = ('[ESTRESSE-4] Mu Transportes', '[ESTRESSE-4] Nu Varejo',
                          '[ESTRESSE-4] Xi Condomínios')
# Só se acrescenta nestas duas (a trilha e o sino): não voltam ao que eram.
SO_ACRESCENTAM = ('cadastro_eventos', 'notifications')


def ensaiar_clientes_do_estresse_4(url):
    """A limpeza de b7e4d2a9c1f3 com os clientes de verdade na tabela: semeia
    na revisão de antes os três do teste (dois vazios, um com um local) e um
    quarto com nome parecido; sobe e confere que só os dois vazios saíram,
    com quarentena, trilha e aviso; volta e confere que as tabelas ficaram
    como antes; sobe de novo (o mesmo resultado, sem duplicar a quarentena)."""
    nome = sa.engine.make_url(url).database or ''
    if 'test' not in nome.lower():
        raise SystemExit(f'O banco {nome!r} não tem "test" no nome: o ensaio o zera.')
    engine = sa.create_engine(url)
    with engine.begin() as c:
        c.execute(sa.text('DROP SCHEMA public CASCADE'))
        c.execute(sa.text('CREATE SCHEMA public'))
    cifra.configurar(CHAVE_ENSAIO)
    _flask('upgrade', ANTES_DA_CIFRA, url=url)
    with engine.begin() as c:
        for sql in SEMENTES:
            c.execute(sa.text(sql))
    _flask('upgrade', ANTES_DO_ESTRESSE_4, url=url)
    mu, nu, xi = CLIENTES_DO_ESTRESSE_4
    with engine.begin() as c:
        # Um administrador, para o aviso no sino ter para quem ir.
        c.execute(sa.text("UPDATE users SET role='master' WHERE name='Gerente'"))
        for cliente in (mu, nu, xi, '[ESTRESSE-4] Omicron Indústria'):
            c.execute(sa.text(
                'INSERT INTO contratantes (empresa_id,nome,centro_custo,is_active) '
                "SELECT e.id,:n,'E4',true FROM empresas e"), {'n': cliente})
        c.execute(sa.text(
            'INSERT INTO clients (name,cost_center,is_active,is_deleted,contratante_id) '
            "SELECT 'Local do Nu','NU-01',true,false,c.id FROM contratantes c "
            'WHERE c.nome=:n'), {'n': nu})

    def clientes():
        with engine.connect() as c:
            return sorted(r[0] for r in c.execute(sa.text('SELECT nome FROM contratantes')))

    antes, nomes_antes = _digitais(engine), clientes()
    ficam = sorted(n for n in nomes_antes if n not in (mu, xi))

    def conferir_ida(vez):
        if clientes() != ficam:
            raise SystemExit(f'ida {vez}: ficaram {clientes()}, esperado {ficam}')
        with engine.connect() as c:
            guardados = sorted(r[0] for r in c.execute(sa.text(
                f'SELECT nome FROM _quarentena_{ESTRESSE_4}_contratantes')))
            eventos = c.execute(sa.text(
                "SELECT count(*) FROM cadastro_eventos WHERE acao='apagado' "
                "AND entidade='contratante'")).scalar()
            avisos = [r[0] for r in c.execute(sa.text(
                "SELECT message FROM notifications WHERE title LIKE 'Clientes de teste do "
                "estresse 4%' ORDER BY id"))]
            local = c.execute(sa.text(
                "SELECT count(*) FROM clients l JOIN contratantes c ON c.id=l.contratante_id "
                'WHERE c.nome=:n'), {'n': nu}).scalar()
        if guardados != sorted((mu, xi)) or eventos != 2 * vez or len(avisos) != vez or local != 1:
            raise SystemExit(f'ida {vez}: quarentena {guardados}, {eventos} eventos, '
                             f'{len(avisos)} avisos, {local} local do Nu')
        if 'NÃO apagado — tem 1 local' not in avisos[-1] or avisos[-1].count('apagado — estava '
                                                                            'vazio') != 2:
            raise SystemExit(f'ida {vez}: o aviso não diz o resultado:\n{avisos[-1]}')
        print(f'ok: ida {vez} — saíram {sorted((mu, xi))}; ficou {nu!r} (tem 1 local); '
              f'quarentena com {len(guardados)} linhas; {eventos} eventos na trilha')

    _flask('upgrade', url=url)
    conferir_ida(1)
    _flask('downgrade', ANTES_DO_ESTRESSE_4, url=url)
    volta = _digitais(engine)
    diff = [t for t in antes if t not in SO_ACRESCENTAM and volta.get(t) != antes[t]]
    if diff or clientes() != nomes_antes:
        raise SystemExit(f'volta: as tabelas {diff} não ficaram como antes ({clientes()})')
    print(f'ok: volta — os {len(nomes_antes)} clientes de volta, com o mesmo id; '
          f'{len(antes) - len(SO_ACRESCENTAM)} tabelas idênticas às de antes da ida')
    _flask('upgrade', url=url)
    conferir_ida(2)
    saida = _flask('check', url=url)
    if 'No new upgrade operations detected' not in saida:
        raise SystemExit(f'flask db check acusou diferença:\n{saida}')
    print('ok: flask db check sem diferença')
    engine.dispose()


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    ensaiar(sys.argv[1])
    ensaiar_passagem_unica(sys.argv[1])
    ensaiar_clientes_do_estresse_4(sys.argv[1])
