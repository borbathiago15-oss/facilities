// A tela das etiquetas de QR do local (teste 360-2): a PRÉVIA do que sai em
// cada etiqueta (o QR desenhado aqui, com as mesmas casas do PDF) e os dois
// caminhos do arquivo — "Baixar o PDF" (o navegador salva: funciona em todo
// aparelho, também no aplicativo instalado) e "Abrir o PDF" (em outra aba).
//
// Antes o botão "Etiqueta" abria o PDF direto numa aba nova: no celular sem
// leitor de PDF no navegador e no aplicativo instalado, nada aparecia — e a
// pessoa não tinha como conferir a etiqueta antes de imprimir.
import { useLocation, useParams } from 'react-router';
import { juntar } from '../nomes';
import { CodigoDoQr, Ir, Migalhas, Pagina, RecadosDoEnvio, tresDigitos } from './comum';
import type { DadosDasEtiquetas, EtiquetaDoQr, TextosDaEtiqueta } from './tipos';

/** O QR desenhado na tela a partir das casas que o servidor mandou (linhas
 *  de '0' e '1'): um retângulo por sequência de casas escuras, com a margem
 *  branca de 4 casas que o leitor precisa. */
export function DesenhoDoQr({ casas, nome }: { casas: string[]; nome: string }) {
  const n = casas.length;
  const margem = 4;
  const lado = n + margem * 2;
  const faixas: { x: number; y: number; w: number }[] = [];
  casas.forEach((linha, y) => {
    let x = 0;
    while (x < linha.length) {
      if (linha[x] !== '1') { x += 1; continue; }
      let fim = x;
      while (fim < linha.length && linha[fim] === '1') fim += 1;
      faixas.push({ x, y, w: fim - x });
      x = fim;
    }
  });
  return (
    <svg viewBox={`0 0 ${lado} ${lado}`} width="148" height="148" role="img" shapeRendering="crispEdges"
      aria-label={`QR de ${nome}`} data-testid="qr-desenhado" style={{ background: '#fff' }}>
      <rect x="0" y="0" width={lado} height={lado} fill="#fff" />
      {faixas.map((f, i) => (
        <rect key={i} x={f.x + margem} y={f.y + margem} width={f.w} height="1" fill="#000" />
      ))}
    </svg>
  );
}

function Etiqueta({ e, textos, cliente }: { e: EtiquetaDoQr; textos: TextosDaEtiqueta; cliente: string | null }) {
  return (
    <article className="border rounded-3 bg-white p-3" style={{ maxWidth: 420 }} data-testid="etiqueta-previa"
      aria-label={`Etiqueta de ${e.nome}`}>
      <div className="d-flex justify-content-between small fw-bold border-bottom pb-1 mb-2">
        <span>Trino Facilities</span><span className="text-muted">{cliente || ''}</span>
      </div>
      {e.entrada && <div className="badge text-bg-dark w-100 mb-2 text-wrap">{textos.faixa_da_entrada}</div>}
      <div className="d-flex gap-3 align-items-center">
        <DesenhoDoQr casas={e.qr} nome={e.nome} />
        <div>
          {e.numero != null && <div className="fw-bold" style={{ color: '#9d202c' }}>QR {tresDigitos(e.numero)}</div>}
          <div className="fw-bold fs-5 lh-sm">{e.nome}</div>
          {e.onde && <div className="small text-muted">{e.onde}</div>}
          {/* De quem é e onde fica, por extenso — como sai no PDF (teste de estresse). */}
          {textos.linhas.map((l) => <div className="small" key={l.rotulo}><strong>{l.rotulo}</strong> {l.valor}</div>)}
        </div>
      </div>
      <div className="small text-muted mt-2">{textos.rodape}</div>
      <div className="mt-1"><CodigoDoQr codigo={e.codigo} link={e.link_publico} nome={e.nome} /></div>
    </article>
  );
}

export function Etiquetas({ dados: d }: { dados: DadosDasEtiquetas }) {
  const n = d.etiquetas.length;
  return (
    <div data-tela-pronta="etiquetas">
      <Migalhas itens={[['Cadastros', '/novo/cadastros/'], [d.local.nome, d.links.local], ['Etiquetas de QR', null]]} />
      <RecadosDoEnvio />
      <h1 className="fc-titulo">{juntar('Etiquetas de QR', d.local.nome)}</h1>
      <p className="fc-sub">Confira aqui o que vai impresso e baixe o arquivo para imprimir. A folha sai em A4, 8 etiquetas por página. O QR de cada etiqueta leva à página pública do ponto: quem está no local avisa um problema, pede limpeza ou faz um elogio, sem senha.</p>

      {n ? (
        <>
          <section className="fc-cartao mb-3" aria-labelledby="tit-arquivo">
            <h2 className="h6 fw-bold" id="tit-arquivo"><i className="bi bi-file-earmark-pdf" aria-hidden="true"></i> O arquivo para imprimir ({n === 1 ? '1 etiqueta' : `${n} etiquetas`})</h2>
            <div className="d-flex flex-wrap gap-2">
              <a className="btn btn-primary fw-bold" href={d.links.baixar} data-testid="baixar-pdf">
                <i className="bi bi-download" aria-hidden="true"></i> Baixar o PDF</a>
              <a className="btn btn-outline-primary fw-bold" href={d.links.abrir} target="_blank" rel="noopener" data-testid="abrir-pdf">
                <i className="bi bi-box-arrow-up-right" aria-hidden="true"></i> Abrir o PDF em outra aba</a>
              {d.so_alguns && <Ir className="btn btn-outline-secondary" href={d.links.todas}>Ver todas as etiquetas da operação</Ir>}
            </div>
            <p className="small text-muted mt-2 mb-0"><strong>Baixar</strong> salva o arquivo no aparelho (procure em "Downloads" ou "Arquivos") — é o caminho que funciona em todo celular e no aplicativo instalado. <strong>Abrir</strong> mostra o PDF em outra aba, quando o navegador tem leitor de PDF. Se nada acontecer ao tocar em "Abrir", use "Baixar".</p>
          </section>

          <section aria-labelledby="tit-previa">
            <h2 className="h6 fw-bold" id="tit-previa"><i className="bi bi-eye" aria-hidden="true"></i> Prévia</h2>
            <div className="d-flex flex-wrap gap-3">
              {d.etiquetas.map((e) => <Etiqueta e={e} textos={d.textos} cliente={d.cliente} key={e.id} />)}
            </div>
          </section>
        </>
      ) : (
        <div className="alert alert-warning" role="alert">
          {d.so_alguns
            ? 'Este ponto não está ativo (ou não é desta operação): não há etiqueta para imprimir.'
            : 'Não há ponto ativo para imprimir. Cadastre os pontos nos ambientes da operação.'}
          {' '}<Ir href={d.links.local}>Abrir a estrutura da operação</Ir>
        </div>
      )}
    </div>
  );
}

export function PaginaEtiquetas() {
  const { id } = useParams();
  const { search } = useLocation();
  const pontos = new URLSearchParams(search).getAll('ponto').filter((x) => /^\d+$/.test(x));
  const busca = pontos.length ? `?${pontos.map((p) => `ponto=${p}`).join('&')}` : '';
  return <Pagina<DadosDasEtiquetas> api={`/cadastros/locais/${id}/etiquetas${busca}`}>{(d) => <Etiquetas dados={d} />}</Pagina>;
}
