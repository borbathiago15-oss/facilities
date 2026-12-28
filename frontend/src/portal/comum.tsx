// O que as telas do portal e as cobranças da equipe têm em comum (Fase 5):
// as abas da tela de cobranças, os filtros, os avisos pelo QR e a trilha
// (``templates/portal/_abas_cobrancas.html`` e ``_trilha.html``).
import { CampoBusca, SemResultado, useBusca } from '../Busca';
import { Ir } from '../cadastros/comum';
import { SEPARADOR } from '../nomes';
import { LinhasDoAcompanhamento } from '../Responsavel';
import type { AvisoPeloQr, Abas, Evento, Filtro, Vazio } from './tipos';

export function AbasDasCobrancas({ abas, ativa }: { abas: Abas; ativa: 'cobrancas' | 'qr' }) {
  const aba = (nome: 'cobrancas' | 'qr', conteudo: React.ReactNode) => (
    <li className="nav-item"><Ir className={`nav-link ${ativa === nome ? 'active' : ''}`}
      aria-current={ativa === nome ? 'page' : undefined} href={abas[nome]}>{conteudo}</Ir></li>
  );
  return (
    <ul className="nav nav-tabs mb-3">
      {aba('cobrancas', 'Cobranças')}
      {aba('qr', <><i className="bi bi-qr-code" aria-hidden="true"></i> Avisos pelo QR</>)}
    </ul>
  );
}

export function Filtros({ filtros }: { filtros: Filtro[] }) {
  return (
    <div className="d-flex flex-wrap gap-2 mb-3">
      {filtros.map(([rotulo, url, ativo]) => (
        <Ir className={`btn btn-sm ${ativo ? 'btn-primary' : 'btn-outline-primary'}`} href={url} key={rotulo}>{rotulo}</Ir>
      ))}
    </div>
  );
}

/** A lista vazia diz por quê e o que fazer (o motivo e a ação vêm do servidor). */
export function ListaVazia({ vazio }: { vazio: Vazio }) {
  return (
    <div className="fc-vazio" data-testid="lista-vazia">
      <strong className="d-block">{vazio.motivo}</strong> <span>{vazio.acao}</span>
    </div>
  );
}

const SEM_AVISOS: Vazio = {
  motivo: 'Nenhum aviso pelo QR nas suas operações.',
  acao: 'Os avisos aparecem aqui quando alguém lê o QR de um ponto e avisa um problema.' };

/** A lista dos avisos pelo QR: o cliente vê o resolvido e a resolução; a
 * equipe, o "Fora do prazo", quem ficou com a tarefa e o link para o dia.
 * O aviso EM ABERTO mostra quem resolve, a previsão e o próximo passo (para
 * o cliente, a função no lugar do nome); o cliente vê também o que foi
 * decidido. A foto de quem avisou aparece em miniatura, cada um pelo seu
 * endereço. Lista longa tem busca. */
export function AvisosPeloQr({ avisos, vazio }: { avisos: AvisoPeloQr[]; vazio?: Vazio | null }) {
  const { busca, setBusca, achados, buscando } = useBusca(avisos,
    (o) => [o.titulo, o.onde, o.texto, o.situacao, o.quando]);
  return (
    <>
    <CampoBusca id="busca-aviso" rotulo="Buscar aviso" dica="Lugar, problema, situação ou dia" busca={busca} aoMudar={setBusca}
      achados={achados.length} total={avisos.length} um="aviso" varios="avisos" />
    <div className="fc-cartao p-0">
      {buscando && !achados.length && <SemResultado busca={busca} dica="o lugar, o problema, a situação ou o dia" limpar={() => setBusca('')} />}
      {avisos.length ? achados.map((o) => {
        const dentro = (
          <>
            <span className={`badge fc-sit fc-ocor-${o.status}`}>{o.situacao}</span>
            {o.atrasada && <span className="badge fc-dem fc-dem-atrasada">Fora do prazo</span>}
            <span className="fw-semibold">{o.titulo}</span>
            <span className="small text-muted">{o.onde}{o.texto && `${SEPARADOR}"${o.texto}"`}</span>
            <span className="small ms-auto">{o.quando}
              {o.resolvido && <>{SEPARADOR}resolvido {o.resolvido}{o.resolucao && `: ${o.resolucao}`}</>}
              {/* Com o acompanhamento, quem resolve está na linha "Responsável". */}
              {o.responsavel && !o.acompanhamento && `${SEPARADOR}tarefa de ${o.responsavel}`}</span>
          </>
        );
        const classe = 'd-flex flex-wrap gap-2 align-items-center px-3 py-2';
        return (
          <div className="border-bottom" key={o.id} data-testid={`aviso-${o.id}`}>
            {o.url
              ? <Ir className={`${classe} text-reset text-decoration-none`} href={o.url}>{dentro}</Ir>
              : <div className={classe}>{dentro}</div>}
            {(o.acompanhamento || o.decisao || o.foto) && (
              <div className="px-3 pb-2">
                {o.decisao && (
                  <p className="small mb-2" data-testid="aviso-decisao"><i className="bi bi-chat-left-text" aria-hidden="true"></i>{' '}
                    <strong>{o.decisao.rotulo}</strong> <span className="text-muted">({o.decisao.quando})</span>{o.decisao.recado && `${SEPARADOR}${o.decisao.recado}`}</p>
                )}
                {o.foto && <a className="d-inline-block mb-2" href={o.foto} target="_blank" rel="noopener"><img className="fc-miniatura" src={o.foto} alt="Foto enviada por quem avisou" loading="lazy" /></a>}
                {o.acompanhamento && <LinhasDoAcompanhamento dados={o.acompanhamento} />}
              </div>
            )}
          </div>
        );
      }) : <ListaVazia vazio={vazio ?? SEM_AVISOS} />}
    </div>
    </>
  );
}

export function Trilha({ eventos }: { eventos: Evento[] }) {
  return (
    <>
      <h2 className="h5 fw-bold mt-4">Histórico</h2>
      <ol className="list-unstyled fc-cartao">
        {eventos.map((e, n) => (
          <li className={`${n ? 'border-top pt-2 ' : ''}pb-2`} key={e.id}>
            <div className="small text-muted">{e.quando}{SEPARADOR}{e.autor}{SEPARADOR}<span className="fw-semibold">{e.tipo}</span>{e.prazo && `${SEPARADOR}prazo ${e.prazo}`}</div>
            {e.texto && <div className="fc-texto-livre">{e.texto}</div>}
          </li>
        ))}
      </ol>
    </>
  );
}
