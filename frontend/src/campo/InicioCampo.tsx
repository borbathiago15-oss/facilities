// O início do aplicativo de campo ("Meu posto"): o "Meu dia" de quem está no
// posto (horário de hoje, endereço da operação, supervisor), o turno de hoje
// por operação, os avisos do público, o que a gestão pediu, o que ficou
// pendente e os chamados. Os dados e as regras são os de
// `campo.rotas.contexto_inicio`.
//
// "Hoje" só aparece enquanto os dados forem do dia de hoje EM BRASÍLIA
// (`datas.ts`): a cópia guardada no aparelho, aberta sem sinal no dia
// seguinte, diz de que dia é (teste 360, 27/12/2026).
import { saudar, type Eu } from '../api';
import { dataBr, diaRelativo, eHoje, hojeEmBrasilia } from '../datas';
import { juntar } from '../nomes';
import { PrevisaoDoItem, Responsavel } from '../Responsavel';
import { palavra, plural } from '../textos';
import { AvisosCelular } from './AvisosCelular';
import { Destino } from './CascaCampo';
import { inicioDoOperador } from './inicioOperador';
import { avisoDoMeuDia, rotuloDoHorario, textoDoHorario } from './meuDia';
import { useOperador } from './operador';
import type { InicioDoCampo, LocalDoTurno, MeuDia } from './tipos';
import { diaDosDados, linha, quandoChegou, resumoDasTarefas } from './turno/regras';

/** O dia (Brasília) em que os dados saíram do servidor, "aaaa-mm-dd". A
 *  cópia de antes desta versão só tem `hoje` ("dd/mm/aaaa"). */
export function diaDoInicio(d: Pick<InicioDoCampo, 'data' | 'hoje'>): string {
  if (d.data) return d.data;
  const [dia, mes, ano] = (d.hoje || '').split('/');
  return dia && mes && ano ? `${ano}-${mes}-${dia}` : '';
}

function CartaoDoLocal({ l, dia }: { l: LocalDoTurno; dia: string }) {
  if (l.situacao === 'sem_chegada') {
    return (
      <Destino className="fc-cartao fc-local-turno mb-2" href={l.url} data-local={l.local_id} data-situacao={l.situacao}>
        <span className="fc-local-turno-nome text-break">{l.local}</span>
        <span className="fc-local-turno-sub text-break">
          {linha(l.tarefas > 0 && `${plural(l.tarefas, 'tarefa', 'tarefas')} ${dia}`,
            `Ao chegar, leia o QR da entrada${l.entrada ? ` (${l.entrada})` : ''}`)}
        </span>
        <span className="fc-local-turno-acao"><i className="bi bi-qr-code-scan" aria-hidden="true"></i> Ler o QR da entrada</span>
      </Destino>
    );
  }
  const chegou = l.situacao === 'chegou';
  return (
    <Destino className={`fc-cartao fc-local-turno mb-2${chegou ? ' fc-local-turno-aqui' : ''}`} href={l.url}
      data-local={l.local_id} data-situacao={l.situacao}>
      {/* "Você está em: X" — sem artigo fixo antes do nome ("no Operação Sul"). */}
      <span className="fc-local-turno-nome text-break">{chegou ? `Você está em: ${l.local}` : l.local}</span>
      <span className="fc-local-turno-sub text-break">
        {linha(chegou && l.chegou_as && `Chegada ${quandoChegou({ hora: l.chegou_as, data: l.chegou_dia || undefined })}`,
          resumoDasTarefas(l.abertas, l.tarefas, dia))}
      </span>
      <span className="fc-local-turno-acao"><i className="bi bi-list-check" aria-hidden="true"></i> Ver o turno</span>
    </Destino>
  );
}

/** O "Meu dia" de quem está no posto: o horário de hoje (ou o aviso de que
 *  não há escala hoje, com o próximo dia), o endereço da operação e quem é o
 *  supervisor. Nada fica em branco: o que falta aparece com o que fazer. */
export function CartaoMeuDia({ m }: { m: MeuDia }) {
  const aviso = avisoDoMeuDia(m);
  const rotulo = rotuloDoHorario(m);
  return (
    <section className="fc-cartao mb-3" aria-labelledby="tit-meu-dia" data-testid="meu-dia">
      <h2 className="h6 fw-bold" id="tit-meu-dia"><i className="bi bi-person-badge" aria-hidden="true"></i> Meu dia</h2>
      {aviso && <div className="alert alert-warning py-2 small mb-2" role="status" data-testid="sem-escala-hoje">{aviso}</div>}
      {m.operacoes.map((o) => (
        <div className="fc-app-item" key={o.local_id} data-meu-dia={o.local_id}>
          <span className="fw-semibold text-break">{o.local}</span>
          {o.horarios.map((h) => (
            <span className="text-break" key={`${h.dia}-${h.inicio}-${h.rotulo}`} data-testid="horario-de-hoje">
              <i className="bi bi-clock" aria-hidden="true"></i> <b>{rotulo}:</b> {linha(juntar(h.turno, h.rotulo), textoDoHorario(h))}
            </span>
          ))}
          <span className="text-break" data-testid="endereco">
            <i className="bi bi-geo-alt" aria-hidden="true"></i>{' '}
            {o.endereco.tem ? <><b>Endereço:</b> {o.endereco.texto}</> : (
              <span className="badge text-bg-warning text-wrap text-start" data-testid="sem-endereco">
                {o.endereco.texto}{o.endereco.acao ? ` — ${o.endereco.acao}` : ''}
              </span>
            )}
          </span>
          <span className="text-break" data-testid="supervisor">
            <i className="bi bi-person-check" aria-hidden="true"></i>{' '}
            {o.supervisor.tem ? (
              <><b>{palavra(o.supervisor.nomes.length, 'Supervisor', 'Supervisores')}:</b> {o.supervisor.texto}</>
            ) : (
              <span data-testid="sem-supervisor">
                <span className="badge text-bg-warning text-wrap text-start">
                  <i className="bi bi-exclamation-triangle" aria-hidden="true"></i> {o.supervisor.texto}
                </span>
                <span className="d-block small text-muted">
                  {o.supervisor.motivo ? `Motivo: ${o.supervisor.motivo}. ` : ''}{o.supervisor.acao}
                </span>
              </span>
            )}
          </span>
        </div>
      ))}
      {!!m.outras_operacoes && (
        <p className="small text-muted mb-0 mt-2">
          {`E mais ${plural(m.outras_operacoes, 'operação sua', 'operações suas')}: veja em “Meu turno”.`}
        </p>
      )}
    </section>
  );
}

function Lista<T extends { url: string }>({ titulo, icone, id, itens, vazio, linha: linhaDe }: {
  titulo: string; icone: string; id: string; itens: T[]; vazio: string;
  linha: (i: T) => [string, string];
}) {
  return (
    <section className="fc-cartao mb-3" aria-labelledby={id}>
      <h2 className="h6 fw-bold" id={id}><i className={`bi ${icone}`} aria-hidden="true"></i> {titulo}</h2>
      {itens.length === 0 ? <p className="small text-muted mb-0">{vazio}</p> : itens.map((i) => {
        const [principal, detalhe] = linhaDe(i);
        return (
          <a className="fc-app-item" href={i.url} key={i.url + principal}>
            <span className="fw-semibold text-break">{principal}</span>
            <span className="small text-muted text-break">{detalhe}</span>
          </a>
        );
      })}
    </section>
  );
}

export function InicioCampo({ eu, dados }: { eu: Eu; dados: InicioDoCampo }) {
  // De que dia são os dados: "hoje", "ontem" ou "em dd/mm/aaaa".
  const diaDosDadosIso = diaDoInicio(dados);
  // Celular compartilhado: com alguém escolhido, a tela é a dessa pessoa.
  const operador = useOperador(eu.id);
  const { dados: d, ocultas } = inicioDoOperador(dados, operador, diaDosDadosIso);
  const quem = d === dados ? null : operador;
  const dia = diaDosDados({ agora: diaDosDadosIso });
  const deHoje = dia === 'hoje';
  // As tarefas da gestão vêm de hoje e de ontem: cada uma diz o dia dela.
  const quandoDaTarefa = (t: InicioDoCampo['tarefas'][number]) => (t.dia ? diaRelativo(t.dia) : `dia ${t.data}`);
  const tarefasSoDeHoje = d.tarefas.every((t) => (t.dia ? eHoje(t.dia) : true));
  return (
    <>
      <h1 className="fc-titulo text-break">{saudar(eu.saudacao, quem ? quem.nome.split(' ')[0] : eu.primeiro_nome)}</h1>
      <p className="fc-sub">{linha(dataBr(hojeEmBrasilia()), quem ? quem.turno : eu.perfil)}</p>
      {!deHoje && (
        <div className="alert alert-warning py-2 small" role="status" data-testid="dados-de-outro-dia">
          {`Estes dados são de ${dia === 'ontem' ? `ontem (${dataBr(diaDosDadosIso)})` : dia.replace(/^em /, '')}, não de hoje. `}
          Com sinal, a tela se atualiza sozinha.
        </div>
      )}

      <Destino className="btn btn-primary btn-lg w-100 fc-app-acao mb-3" href={d.links.ler_qr}>
        <i className="bi bi-qr-code-scan" aria-hidden="true"></i> Ler o QR do local
      </Destino>

      {d.meu_dia && <CartaoMeuDia m={d.meu_dia} />}

      {d.turno.length > 0 && (
        <section className="mb-3" aria-labelledby="tit-turno">
          <h2 className="h6 fw-bold" id="tit-turno">
            <i className="bi bi-list-check" aria-hidden="true"></i>{' '}
            {deHoje ? 'Meu turno de hoje' : dia === 'ontem' ? 'Meu turno de ontem' : `Meu turno ${dia}`}
          </h2>
          {d.turno.map((l) => <CartaoDoLocal l={l} dia={dia} key={l.local_id} />)}
          {ocultas > 0 && (
            <p className="small text-muted mb-0" data-testid="operacoes-ocultas">
              {`Aqui aparece só o turno de ${quem?.nome}. Para ver ${palavra(ocultas, 'a outra operação', 'as outras operações')} `
                + 'deste celular, toque em “Trocar” e depois em “Deixar de operar”.'}
            </p>
          )}
        </section>
      )}

      {d.material && (
        <Destino className="btn btn-outline-primary w-100 fc-app-acao mb-2" href={d.material}>
          <i className="bi bi-box-seam" aria-hidden="true"></i> Material: usei / está faltando
        </Destino>
      )}
      {d.equipe && (
        <Destino className="btn btn-outline-primary w-100 fc-app-acao mb-2" href={d.equipe}>
          <i className="bi bi-people" aria-hidden="true"></i> {d.equipe_so_ver ? 'Equipe de hoje nas minhas operações (quem está escalado, rotas e avisos)' : 'Equipe de hoje, por cliente (presença, rotas e avisos)'}
        </Destino>
      )}
      {d.visitas && (
        <Destino className="btn btn-outline-primary w-100 fc-app-acao mb-3" href={d.visitas.url}>
          <i className="bi bi-clipboard-check" aria-hidden="true"></i> Visitas de supervisão{d.visitas.abertas > 0 && ` (${d.visitas.abertas})`}
        </Destino>
      )}

      {d.ocorrencias.length > 0 && (
        <section className="fc-cartao mb-3 border-warning" aria-labelledby="tit-ocor">
          <h2 className="h6 fw-bold" id="tit-ocor"><i className="bi bi-megaphone" aria-hidden="true"></i> Avisos do público ({d.ocorrencias.length})</h2>
          {d.ocorrencias.map((o) => (
            <Destino className="fc-app-item" href={o.url} key={o.id}>
              <span><span className="badge text-bg-warning">Checar aviso</span>{o.sua && <> <span className="badge text-bg-light">Sua</span></>}</span>
              {/* A operação primeiro (duas podem ter áreas de mesmo nome); a
                  área e o ponto de mesmo nome não se repetem (`juntar`). */}
              <span className="fw-semibold text-break">{linha(o.onde ? juntar(o.onde) : juntar(o.local, o.ambiente, o.ponto), o.titulo)}</span>
              <span className="small text-muted text-break">{linha(o.aberto ?? (o.hora ? `aberto às ${o.hora}` : ''), o.texto && `"${o.texto}"`)}</span>
            </Destino>
          ))}
        </section>
      )}

      {!d.tem_locais ? (
        <div className="fc-cartao fc-vazio">Você ainda não tem operação liberada. Peça ao seu supervisor ou à gestão.</div>
      ) : (
        <>
          <Lista titulo={tarefasSoDeHoje && deHoje ? 'Para hoje' : 'Para fazer (de hoje e de ontem)'} icone="bi-calendar-check"
            id="tit-hoje" itens={d.tarefas} vazio="Nenhuma tarefa da gestão esperando você."
            linha={(t) => [t.titulo, linha(t.turno && `turno ${t.turno}`, quandoDaTarefa(t))]} />
          <Lista titulo="Ficou pendente" icone="bi-hourglass-split" id="tit-pend" itens={d.pendencias}
            vazio="Nada pendente nas suas operações." linha={(p) => [p.titulo, p.desde ? `desde ${p.desde}` : '']} />
          {d.chamados && (
            <section className="fc-cartao mb-3" aria-labelledby="tit-ch">
              <h2 className="h6 fw-bold" id="tit-ch"><i className="bi bi-tools" aria-hidden="true"></i> Chamados abertos</h2>
              {d.chamados.length === 0 ? <p className="small text-muted mb-0">Nenhum chamado aberto.</p> : d.chamados.map((c) => {
                const a = c.acompanhamento;
                return (
                  <a className="fc-app-item" href={c.url} key={c.id} data-chamado={c.id}>
                    <span className="fw-semibold text-break">{linha(c.numero, c.titulo)}</span>
                    {/* Quem resolve, para quando e o que acontece agora: nenhum
                        dos três fica em branco (`Responsavel.tsx`). */}
                    {a ? (
                      <span className="small d-flex flex-column gap-1" data-testid="acompanhamento-do-chamado">
                        <span className="text-break">
                          <span className="text-muted">Responsável: </span><Responsavel quem={a.responsavel} curto />
                          {!a.responsavel.atribuido && a.responsavel.motivo && (
                            <span className="d-block text-muted">{`Motivo: ${a.responsavel.motivo}.`}</span>
                          )}
                        </span>
                        <span className="text-break"><span className="text-muted">Previsão: </span><PrevisaoDoItem previsao={a.previsao} /></span>
                        <span className="text-break"><span className="text-muted">Próximo passo: </span>{a.proximo_passo}</span>
                      </span>
                    ) : (
                      <span className="small text-muted">{c.prazo ? `prazo ${c.prazo}` : 'Sem previsão'}</span>
                    )}
                  </a>
                );
              })}
            </section>
          )}
          <AvisosCelular />
          {d.passagem && (
            <section className="fc-cartao" aria-labelledby="tit-locais">
              <h2 className="h6 fw-bold" id="tit-locais"><i className="bi bi-journal-check" aria-hidden="true"></i> Passagem de turno</h2>
              {d.passagem.map((l) => (
                <a className="fc-app-item" href={l.url} key={l.url}>
                  <span className="fw-semibold text-break">{l.nome}</span>
                  <span className="small text-muted">Fazer a passagem de turno</span>
                </a>
              ))}
            </section>
          )}
        </>
      )}
    </>
  );
}
