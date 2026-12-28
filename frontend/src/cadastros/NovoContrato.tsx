// O assistente "Nova operação" e os convites (Fase 3a da migração para
// React; as telas antigas eram templates/cadastros/novo_contrato/*.html +
// static/js/novo-contrato.js, com os mesmos textos, campos e classes).
// Passos: 1. Cliente → 2. Operação → 3. Estrutura e QR → 4. Equipe. Cada passo
// grava na hora: dá para parar e voltar depois pelo mesmo endereço.
import { useState } from 'react';
import { useParams } from 'react-router';
import { CampoBusca, SemResultado, useBusca } from '../Busca';
import { Recados } from '../passagem/Recados';
import { plural } from '../textos';
import { CaixaDeTeste, CampoContrato, SeloDeTeste } from './operacao';
import { CodigoDoQr, enviar, Ir, Pagina, RecadosDoEnvio, tresDigitos, useFormulario, useIr } from './comum';
import { camposDaFuncao, continuar, etapas, podeSerSuperior, situacao } from './regras';
import type {
  ConviteCriado as DadosDoConviteCriado, DadosDaEquipe, DadosDaEstrutura, DadosDoNovoContrato, DadosDoNovoLocal,
  DadosDosConvites, Passos as DadosDosPassos,
} from './tipos';

const API = '/api/v1/cadastros';

/** Os quatro passos do assistente (``_passos.html``). */
export function Passos({ p }: { p: DadosDosPassos }) {
  const loc = p.local;
  const cli = p.cliente;
  return (
    <>
      <nav aria-label="Passos da nova operação">
        <ol className="fc-passos">
          {etapas(p).map((e) => {
            const dentro = (
              <>
                <span className="n">{e.n < p.atual
                  ? <><i className="bi bi-check-lg" aria-hidden="true"></i><span className="visually-hidden">feito:</span></>
                  : e.n}</span>
                {' '}{e.rotulo}
              </>
            );
            return (
              <li className={e.classe || undefined} key={e.n}>
                {e.url ? <Ir href={e.url}>{dentro}</Ir> : <span aria-current={e.atual ? 'step' : undefined}>{dentro}</span>}
              </li>
            );
          })}
        </ol>
      </nav>
      {loc ? (
        <p className="small text-muted mb-3"><i className="bi bi-geo-alt" aria-hidden="true"></i> {cli ? cli.nome : ''}{cli && ' › '}<strong>{loc.nome}</strong></p>
      ) : cli ? (
        <p className="small text-muted mb-3"><i className="bi bi-briefcase" aria-hidden="true"></i> {cli.nome}</p>
      ) : null}
    </>
  );
}

// ── Passo 1: cliente ──────────────────────────────────────────────────────

export function NovoContrato({ dados }: { dados: DadosDoNovoContrato }) {
  const { submeter, ocupado, aviso } = useFormulario();
  const { busca, setBusca, achados, buscando } = useBusca(dados.clientes,
    (c) => [c.nome, c.centro_custo, ...c.locais.map((l) => l.nome)]);
  return (
    <div data-tela-pronta="novo-contrato">
      <RecadosDoEnvio />{aviso}
      <h1 className="fc-titulo">Nova operação</h1>
      <p className="fc-sub">Quatro passos: o cliente, a operação, onde ficam os QR e quem trabalha lá. Cada passo fica salvo na hora: dá para parar e continuar depois por aqui.</p>
      <Passos p={dados.passos} />

      <div className="fc-cartao mb-3">
        <h2 className="h6 fw-bold">De qual cliente é a operação?</h2>
        {dados.clientes.length ? (
          <div className="list-group list-group-flush">
            <CampoBusca id="busca-cliente" rotulo="Buscar" dica="Cliente ou operação" busca={busca} aoMudar={setBusca}
              achados={achados.length} total={dados.clientes.length} um="cliente" varios="clientes" />
            {buscando && !achados.length && <SemResultado busca={busca} dica="cliente ou operação" />}
            {achados.map((c) => (
              <div className="list-group-item px-0" key={c.id}>
                <div className="d-flex flex-wrap align-items-center gap-2">
                  {c.logo && <img className="fc-logo-cliente" src={c.logo} alt={`Logo de ${c.nome}`} />}
                  <strong>{c.nome}</strong>
                  {c.centro_custo && <span className="small text-muted">CC {c.centro_custo}</span>}
                  <Ir className="btn btn-primary btn-sm fw-bold ms-auto" href={`/novo/novo-contrato/cliente/${c.id}/local`}><i className="bi bi-plus-lg" aria-hidden="true"></i> Nova operação deste cliente</Ir>
                </div>
                {c.locais.length > 0 && (
                  <ul className="list-unstyled small mt-2 mb-0">
                    {c.locais.map((l) => {
                      const a = l.andamento;
                      const seguir = continuar(l.id, a);
                      return (
                        <li className="d-flex flex-wrap gap-2 align-items-center py-1 border-top" key={l.id}>
                          <span>{l.nome}</span>
                          {l.contrato && l.contrato !== c.nome && <span className="text-muted">{l.contrato}</span>}
                          <SeloDeTeste selo={l.selo_de_teste} />
                          {!!a.pendencias?.length && <span className="badge text-bg-warning">implantação incompleta: {plural(a.pendencias.length, 'item', 'itens')}</span>}
                          {/* Cada pessoa uma vez (teste de estresse 3): o total e,
                              dele, quantas ainda não aceitaram o convite — antes
                              a convidada era somada como pessoa E como convite. */}
                          <span className="text-muted" data-testid={`conta-do-local-${l.id}`}>{a.pontos} QR · {a.pessoas ?? a.equipe} pessoa(s){!!a.contatos && ` (${a.contatos} contato(s) do cliente)`}{a.convites > 0 && `, ${a.convites} com convite pendente`}</span>
                          <Ir className="ms-auto" href={seguir.url}>{seguir.rotulo}</Ir>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            ))}
          </div>
        ) : (
          <div className="fc-vazio">{dados.pode_criar
            ? 'Você ainda não tem cliente. Cadastre o primeiro logo abaixo.'
            : 'O seu gerente ainda não tem cliente cadastrado. Peça a ele para cadastrar o cliente; depois você monta as operações aqui.'}</div>
        )}
      </div>

      {dados.pode_criar && (
        <details className="fc-cartao" open={!dados.clientes.length}>
          <summary className="fw-bold">Cadastrar cliente novo</summary>
          {!dados.empresas.length ? (
            <div className="alert alert-warning small mt-3 mb-0">Ainda não há empresa do grupo cadastrada. Peça ao administrador para cadastrar em Cadastros › Empresas do grupo.</div>
          ) : (
            <form method="post" encType="multipart/form-data" className="mt-3" onSubmit={submeter(`${API}/novo-contrato/cliente`)}>
              <div className="row g-2">
                <div className="col-md-6"><label className="form-label small fw-semibold" htmlFor="nome">Nome do cliente</label>
                  <input className="form-control" id="nome" name="nome" required maxLength={120} placeholder="Ex.: Trino Frio" /></div>
                <div className="col-md-3"><label className="form-label small fw-semibold" htmlFor="centro_custo">Centro de custo</label>
                  <input className="form-control" id="centro_custo" name="centro_custo" maxLength={50} /></div>
                <div className="col-md-3"><label className="form-label small fw-semibold" htmlFor="empresa_id">Empresa do grupo que atende</label>
                  <select className="form-select" id="empresa_id" name="empresa_id" required>
                    {dados.empresas.map((e) => <option value={e.id} key={e.id}>{e.nome}</option>)}
                  </select></div>
                <div className="col-12"><label className="form-label small fw-semibold" htmlFor="logo">Logo do cliente (opcional)</label>
                  <input className="form-control" id="logo" name="logo" type="file" accept="image/png,image/jpeg,image/webp" />
                  <div className="form-text">PNG ou JPG até 2 MB. Ela sai nas etiquetas de QR; sem logo, sai o nome do cliente.</div></div>
              </div>
              <button className="btn btn-primary fw-bold mt-3" type="submit" disabled={ocupado}>Cadastrar e seguir para a operação</button>
            </form>
          )}
        </details>
      )}
    </div>
  );
}

export function PaginaNovoContrato() {
  return <Pagina<DadosDoNovoContrato> api="/cadastros/novo-contrato">{(d) => <NovoContrato dados={d} />}</Pagina>;
}

// ── Passo 2: operação ────────────────────────────────────────────────────────

export function NovoLocal({ dados }: { dados: DadosDoNovoLocal }) {
  const { submeter, ocupado, aviso } = useFormulario();
  const cli = dados.cliente;
  return (
    <div data-tela-pronta="novo-local">
      <RecadosDoEnvio />{aviso}
      <h1 className="fc-titulo">Nova operação</h1>
      <p className="fc-sub">A frente de serviço: o armazém, a loja ou a sede onde a equipe trabalha.</p>
      <Passos p={dados.passos} />

      <div className="fc-cartao mb-3">
        <form method="post" onSubmit={submeter(`${API}/novo-contrato/cliente/${cli.id}/local`)}>
          <div className="row g-2">
            <div className="col-md-6"><label className="form-label small fw-semibold" htmlFor="name">Nome da operação</label>
              <input className="form-control" id="name" name="name" required maxLength={120} placeholder={`Ex.: ${cli.nome} — Armazém 1 (Simões Filho)`} /></div>
            <div className="col-md-3"><label className="form-label small fw-semibold" htmlFor="cost_center">Centro de custo da operação</label>
              <input className="form-control" id="cost_center" name="cost_center" maxLength={50} /></div>
            <div className="col-md-3"><label className="form-label small fw-semibold" htmlFor="estado_id">Estado</label>
              <select className="form-select" id="estado_id" name="estado_id" required defaultValue="">
                <option value="">Escolha</option>
                {dados.estados.map((e) => <option value={e.id} key={e.id}>{e.nome}</option>)}
              </select>
            </div>
            <div className="col-12"><label className="form-label small fw-semibold" htmlFor="endereco">Endereço</label>
              <input className="form-control" id="endereco" name="endereco" maxLength={255} /></div>
            <div className="col-md-6"><CampoContrato id="contrato_id" contratos={dados.contratos || []} atual={dados.contrato_padrao_id ?? null} /></div>
            <div className="col-md-6"><CaixaDeTeste id="de_teste" rotulo="Operação de teste" /></div>
          </div>
          <button className="btn btn-primary fw-bold mt-3" type="submit" disabled={ocupado}>Cadastrar e seguir para a estrutura</button>
        </form>
      </div>

      {dados.pode_logo && (
        <details className="fc-cartao">
          <summary className="fw-bold">{cli.logo ? `Trocar a logo de ${cli.nome}` : `Enviar a logo de ${cli.nome}`}</summary>
          <form method="post" encType="multipart/form-data" className="mt-3" onSubmit={submeter(`${API}/novo-contrato/cliente/${cli.id}/logo`)}>
            {cli.logo && <img className="fc-logo-cliente mb-2" src={cli.logo} alt={`Logo atual de ${cli.nome}`} />}
            <label className="visually-hidden" htmlFor="logo">Arquivo da logo</label>
            <input className="form-control" id="logo" name="logo" type="file" accept="image/png,image/jpeg,image/webp" required />
            <div className="form-text">PNG ou JPG até 2 MB. Sai nas etiquetas de QR de todas as operações deste cliente.</div>
            <button className="btn btn-outline-secondary fw-bold mt-2" type="submit" disabled={ocupado}>Salvar logo</button>
          </form>
        </details>
      )}
    </div>
  );
}

export function PaginaNovoLocal() {
  const { id } = useParams();
  return <Pagina<DadosDoNovoLocal> api={`/cadastros/novo-contrato/cliente/${id}/local`}>{(d) => <NovoLocal dados={d} />}</Pagina>;
}

// ── Passo 3: estrutura e QR ───────────────────────────────────────────────

export function Estrutura({ dados }: { dados: DadosDaEstrutura }) {
  const { submeter, ocupado, aviso } = useFormulario();
  const { local: loc, andamento: a } = dados;
  return (
    <div data-tela-pronta="estrutura">
      <RecadosDoEnvio />{aviso}
      <h1 className="fc-titulo">Estrutura e QR</h1>
      <p className="fc-sub">Onde a equipe trabalha: cada ponto ganha um QR para colar na parede. O primeiro a colar é o da <strong>entrada</strong>: a pessoa lê ao chegar e o turno começa.</p>
      <Passos p={dados.passos} />

      <div className="fc-modulos mb-3">
        <div className="fc-cartao">
          <h2 className="h6 fw-bold"><i className="bi bi-file-earmark-spreadsheet" aria-hidden="true"></i> Tem a planilha do plano de limpeza?</h2>
          <p className="small text-muted">O sistema lê a planilha e monta setores, QR, checklists e rotas de uma vez. Você confere antes de gravar.</p>
          <Ir className="btn btn-primary fw-bold" href={dados.links.importar}>Importar a planilha</Ir>
        </div>
        <div className="fc-cartao">
          <h2 className="h6 fw-bold"><i className="bi bi-printer" aria-hidden="true"></i> Etiquetas</h2>
          <p className="small text-muted">{a.pontos} QR nesta operação{!a.entrada && ', ainda sem o QR da entrada'}. A folha sai em A4, 8 etiquetas por página, com a logo do cliente.</p>
          {a.pontos
            ? <a className="btn btn-outline-secondary fw-bold" href={dados.links.etiquetas} target="_blank" rel="noopener">Imprimir etiquetas</a>
            : <p className="small mb-0">Cadastre os pontos primeiro.</p>}
        </div>
      </div>

      <div className="fc-cartao mb-3">
        <h2 className="h6 fw-bold">Cadastrar um ambiente com os seus QR</h2>
        <p className="small text-muted">Ex.: setor "Administrativo", ambiente "Banheiro masculino", pontos "Pias" e "Vasos". Sem pontos, o próprio ambiente vira o QR.</p>
        <form method="post" onSubmit={submeter(`${API}/novo-contrato/${loc.id}/estrutura`)}>
          <div className="row g-2">
            <div className="col-md-4"><label className="form-label small fw-semibold" htmlFor="setor_id">Setor</label>
              <select className="form-select" id="setor_id" name="setor_id" defaultValue="">
                <option value="">Setor novo (escreva ao lado)</option>
                {dados.setores.map((s) => <option value={s.id} key={s.id}>{s.nome}</option>)}
              </select></div>
            <div className="col-md-4"><label className="form-label small fw-semibold" htmlFor="setor_nome">Nome do setor novo</label>
              <input className="form-control" id="setor_nome" name="setor_nome" maxLength={120} placeholder="Ex.: Administrativo" /></div>
            <div className="col-md-4"><label className="form-label small fw-semibold" htmlFor="ambiente_nome">Ambiente</label>
              <input className="form-control" id="ambiente_nome" name="ambiente_nome" required maxLength={120} placeholder="Ex.: Banheiro masculino" /></div>
            <div className="col-12"><label className="form-label small fw-semibold" htmlFor="pontos">Pontos com QR (um por linha ou separados por vírgula, opcional)</label>
              <textarea className="form-control" id="pontos" name="pontos" rows={3} placeholder={'Pias\nVasos'}></textarea></div>
            {!a.entrada && (
              <div className="col-12"><div className="form-check">
                <input className="form-check-input" type="checkbox" id="entrada" name="entrada" value="1" />
                <label className="form-check-label" htmlFor="entrada">O primeiro ponto é a <strong>entrada da operação</strong> (o QR que a equipe lê ao chegar)</label>
              </div></div>
            )}
          </div>
          <button className="btn btn-primary fw-bold mt-3" type="submit" disabled={ocupado}>Cadastrar</button>
        </form>
      </div>

      <div className="fc-cartao p-0 mb-3">
        <div className="px-3 pt-3 d-flex flex-wrap align-items-center gap-2">
          <h2 className="h6 fw-bold mb-0">O que já está cadastrado</h2>
          <Ir className="small ms-auto" href={`/novo/cadastros/locais/${loc.id}`}>Editar a estrutura completa</Ir>
        </div>
        {dados.setores.length ? dados.setores.map((s) => (
          <div className="border-top px-3 py-2" key={s.id}>
            <strong>{s.nome}</strong>
            <ul className="list-unstyled small mb-0">
              {s.ambientes.map((amb, n) => (
                <li className="mt-1" key={n}>{amb.nome}:{' '}
                  {amb.pontos.length ? amb.pontos.map((p, i) => (
                    <span className="d-flex flex-wrap align-items-center gap-2 mt-1" key={i}>
                      <span className="badge text-bg-light">QR {tresDigitos(p.numero)} · {p.nome}{p.entrada && ' · entrada'}</span>
                      <CodigoDoQr codigo={p.codigo} link={p.link_publico} nome={p.nome} />
                      <Ir className="btn btn-outline-primary btn-sm" href={p.etiqueta_previa} aria-label={`Etiqueta de ${p.nome}`}>Etiqueta</Ir>
                    </span>
                  )) : <span className="text-muted">sem QR</span>}
                </li>
              ))}
            </ul>
          </div>
        )) : <div className="fc-vazio">Nada cadastrado ainda. Importe a planilha ou cadastre o primeiro ambiente acima.</div>}
      </div>

      <div className="d-flex flex-wrap gap-2">
        <Ir className="btn btn-primary btn-lg fw-bold" href={`/novo/novo-contrato/${loc.id}/equipe`}>Seguir para a equipe <i className="bi bi-arrow-right" aria-hidden="true"></i></Ir>
        {a.rotas > 0 && <Ir className="btn btn-outline-secondary btn-lg" href={dados.links.rotas}>Ver as {a.rotas} rota(s) da operação</Ir>}
      </div>
    </div>
  );
}

export function PaginaEstrutura() {
  const { id } = useParams();
  return <Pagina<DadosDaEstrutura> api={`/cadastros/novo-contrato/${id}/estrutura`}>{(d) => <Estrutura dados={d} />}</Pagina>;
}

// ── Passo 4: equipe e convites ────────────────────────────────────────────

function Situacao({ sit }: { sit: string }) {
  const s = situacao(sit);
  return <span className={`badge ${s.classe} ms-auto`}>{s.rotulo}</span>;
}

/** A página com o link do convite: a resposta do envio (sem endereço próprio:
 * o link não passa pelo histórico do navegador, como na tela antiga). */
export function ConviteCriado({ dados }: { dados: DadosDoConviteCriado }) {
  const { convite } = dados;
  return (
    <div data-tela-pronta="convite-criado">
      <h1 className="fc-titulo">Convite pronto</h1>
      {dados.passos && <Passos p={dados.passos} />}
      <div className="fc-cartao mb-3">
        <p className="mb-2"><strong>{convite.nome}</strong> · {dados.perfil}{dados.locais.length > 0 && ` · ${dados.locais.join(', ')}`}</p>
        {dados.enviado === true && (
          <div className="alert alert-success small"><i className="bi bi-envelope-check" aria-hidden="true"></i> O convite já foi enviado para {convite.email}. Se preferir, mande também pelo WhatsApp.</div>
        )}
        {dados.enviado === false && (
          <div className="alert alert-warning small">O e-mail não saiu agora. Mande pelo WhatsApp ou pelo botão de e-mail abaixo.</div>
        )}
        <p className="small text-muted mb-2">Mande o link para a pessoa. Ele vale 7 dias e funciona uma vez só. <strong>Este link não aparece de novo</strong>: se perder, gere um link novo em "Meus convites".</p>
        <div className="d-flex flex-wrap gap-2 mb-3">
          <a className="btn btn-success btn-lg fw-bold" href={dados.whatsapp} target="_blank" rel="noopener"><i className="bi bi-whatsapp" aria-hidden="true"></i> Enviar pelo WhatsApp</a>
          <a className="btn btn-outline-secondary btn-lg fw-bold" href={dados.email}><i className="bi bi-envelope" aria-hidden="true"></i> Enviar por e-mail</a>
        </div>
        <label className="form-label small fw-semibold" htmlFor="link">Ou copie o link</label>
        <input className="form-control fc-link-convite" id="link" value={dados.link} readOnly />
      </div>
      <div className="d-flex flex-wrap gap-2">
        {dados.local && <Ir className="btn btn-primary fw-bold" href={`/novo/novo-contrato/${dados.local.id}/equipe`}><i className="bi bi-person-plus" aria-hidden="true"></i> Convidar outra pessoa</Ir>}
        <Ir className="btn btn-outline-secondary" href="/novo/convites">Meus convites</Ir>
      </div>
    </div>
  );
}

/** As caixas "operações que a pessoa vê": primeiro os do CLIENTE deste local;
 * os dos outros clientes ficam recolhidos, separados por cliente (teste de
 * estresse: vinham todos misturados numa lista só). A parte recolhida já
 * abre quando a pessoa tem local marcado nela — e vai no envio de qualquer
 * jeito, então salvar não tira o local de outro cliente sem ninguém ver. */
function CaixasDeLocais({ dados, prefixo, marcados }: { dados: DadosDaEquipe; prefixo: string; marcados: number[] }) {
  const outros = dados.outros_locais || [];
  const caixa = (l: { id: number; nome: string }) => (
    <div className="form-check" key={l.id}>
      <input className="form-check-input" type="checkbox" name="locais" value={l.id} id={`${prefixo}${l.id}`} defaultChecked={marcados.includes(l.id)} />
      <label className="form-check-label" htmlFor={`${prefixo}${l.id}`}>{l.nome}</label>
    </div>
  );
  const temDeFora = outros.some((g) => g.locais.some((l) => marcados.includes(l.id)));
  return (
    <>
      <div className="d-flex flex-wrap gap-3">{dados.locais.map(caixa)}</div>
      {outros.length > 0 && (
        <details className="mt-2" open={temDeFora} data-testid={`${prefixo}outros`}>
          <summary className="small">A pessoa também atende outro cliente? Ver as operações dos outros clientes</summary>
          {outros.map((g) => (
            <div className="mt-2" key={g.cliente}>
              <div className="small fw-semibold text-muted">{g.cliente}</div>
              <div className="d-flex flex-wrap gap-3">{g.locais.map(caixa)}</div>
            </div>
          ))}
        </details>
      )}
    </>
  );
}

/** Concluir a implantação: só completa. Com pendência, o botão fica travado e
 *  a tela diz o que falta, o que fazer e onde (a mesma lista da recusa). */
function Implantacao({ dados }: { dados: DadosDaEquipe }) {
  const { submeter, ocupado, aviso } = useFormulario();
  const faltas = dados.pendencias || [];
  const concluida = dados.andamento?.implantacao?.concluida_em;
  return (
    <section className="fc-cartao mt-3" aria-labelledby="tit-implantacao" data-testid="implantacao">
      <h2 className="h6 fw-bold" id="tit-implantacao">Concluir a implantação</h2>
      {aviso}
      {faltas.length > 0 ? (
        <>
          <p className="small mb-2">Ainda não dá para concluir: {faltas.length === 1 ? 'falta 1 item' : `faltam ${faltas.length} itens`}.</p>
          <ul className="small">
            {faltas.map((f) => (
              <li key={f.chave} className="mb-1"><strong>{f.falta}</strong> {f.acao}
                {f.link && <> <Ir href={f.link}>{f.rotulo_do_link}</Ir></>}</li>
            ))}
          </ul>
        </>
      ) : <p className="small mb-2">{concluida ? `Implantação concluída em ${concluida}.` : 'Gerente, gestor e escala estão definidos.'}</p>}
      <form method="post" className="m-0" onSubmit={submeter(`${API}/novo-contrato/${dados.local.id}/concluir`)}>
        <button className="btn btn-primary fw-bold" type="submit" disabled={ocupado || faltas.length > 0}>Concluir a implantação</button>
      </form>
    </section>
  );
}

export function Equipe({ dados }: { dados: DadosDaEquipe }) {
  const loc = dados.local;
  const valores = dados.perfis.map(([v]) => v);
  const [papel, setPapel] = useState(valores.includes('encarregado') ? 'encarregado' : (valores[0] || ''));
  // "Responde a" (teste de estresse 3): o ASG já vem com o encarregado do
  // local escolhido — aceito ou com o convite ainda pendente —, e dá para
  // trocar. Nas outras funções, volta para a primeira opção (quem convida).
  const encarregado = dados.encarregado_do_local ?? null;
  const superiorDaFuncao = (funcao: string) => (funcao === 'asg' && encarregado !== null ? String(encarregado) : '');
  const [superior, setSuperior] = useState(superiorDaFuncao(papel));
  const trocarFuncao = (funcao: string) => { setPapel(funcao); setSuperior(superiorDaFuncao(funcao)); };
  const [ocupado, setOcupado] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [criado, setCriado] = useState<DadosDoConviteCriado | null>(null);
  // Os locais de quem já trabalha aqui e "incluir quem já tem acesso": o
  // envio comum (recado e volta à tela), não o do convite.
  const locais = useFormulario();
  const equipe = useBusca(dados.equipe, (u) => [u.nome, u.perfil, u.portal, ...u.locais_nomes]);
  const campos = camposDaFuncao(papel);
  // ASG não precisa de acesso próprio (regra do dono, 28/12/2026): entra na
  // equipe só com o nome. O convite com e-mail fica para quem marcar.
  const [comAcesso, setComAcesso] = useState(false);
  const soNome = papel === 'asg' && !comAcesso;
  const ir = useIr();
  const convidar = (ev: React.FormEvent<HTMLFormElement>) => {
    ev.preventDefault();
    if (ocupado) return;
    setOcupado(true);
    setErro(null);
    if (soNome) {
      const nome = String(new FormData(ev.currentTarget).get('nome') || '').trim();
      const corpo = new FormData();
      corpo.set('nome', nome);
      corpo.set('funcao', 'ASG');
      enviar(`/api/v1/equipes/locais/${loc.id}/funcionarios`, corpo).then(({ ok, dados: r }) => {
        setOcupado(false);
        if (!ok) { setErro(r.error || 'Algo deu errado. Tente de novo.'); window.scrollTo(0, 0); return; }
        // A mesma tela de novo, do zero (formulário limpo e contas do servidor).
        ir(`/novo/novo-contrato/${loc.id}/equipe`, [{ tipo: 'success',
          texto: `${nome} entrou na equipe desta operação, sem login. No celular do armazém é só tocar em “Trocar” e escolher o nome.`,
          link: { url: `/novo/equipes/locais/${loc.id}`, rotulo: 'Ver a equipe' } }]);
      });
      return;
    }
    enviar(`${API}/novo-contrato/${loc.id}/equipe`, new FormData(ev.currentTarget)).then(({ ok, dados: r }) => {
      setOcupado(false);
      window.scrollTo(0, 0);
      if (ok) { setCriado(r as unknown as DadosDoConviteCriado); return; }
      setErro(r.error || 'Algo deu errado. Tente de novo.');
    });
  };
  if (criado) return <ConviteCriado dados={criado} />;
  return (
    <div data-tela-pronta="equipe">
      <RecadosDoEnvio />{locais.aviso}
      {erro && <Recados servidor={[{ tipo: 'danger', texto: erro }]} key={erro} />}
      <h1 className="fc-titulo">Equipe</h1>
      <p className="fc-sub">Convide quem vai trabalhar nesta operação{loc.cliente ? ` (cliente ${loc.cliente})` : ''}. As listas daqui mostram só as pessoas e as operações deste cliente. A pessoa recebe um link pelo WhatsApp ou por e-mail, cria a própria senha e já entra no lugar certo (o ASG não precisa: cadastre só o nome). O link vale 7 dias e funciona uma vez só. Quem foi convidado já entra na equipe com a marca “convite pendente”: você já pode escolher a pessoa em “Responde a”, escalar numa rota e pôr como responsável, antes de ela aceitar.</p>
      <Passos p={dados.passos} />

      <div className="fc-cartao mb-3">
        <h2 className="h6 fw-bold">{soNome ? 'Cadastrar um ASG' : 'Convidar uma pessoa'}</h2>
        <form method="post" onSubmit={convidar}>
          <div className="row g-2">
            <div className="col-md-4"><label className="form-label small fw-semibold" htmlFor="nome">Nome</label>
              <input className="form-control" id="nome" name="nome" required maxLength={100} /></div>
            {!soNome && (<>
              <div className="col-md-4"><label className="form-label small fw-semibold" htmlFor="email">E-mail (é com ele que a pessoa entra)</label>
                <input className="form-control" id="email" name="email" type="email" required maxLength={150} inputMode="email" /></div>
              <div className="col-md-4"><label className="form-label small fw-semibold" htmlFor="telefone">Celular com DDD (para o WhatsApp)</label>
                <input className="form-control" id="telefone" name="telefone" inputMode="tel" maxLength={20} placeholder="71 99999-0000" /></div>
            </>)}
            <div className="col-md-4"><label className="form-label small fw-semibold" htmlFor="role">Função</label>
              <select className="form-select" id="role" name="role" required value={papel} onChange={(ev) => trocarFuncao(ev.target.value)}>
                {dados.perfis.map(([valor, rotulo]) => <option value={valor} key={valor}>{rotulo}</option>)}
              </select></div>
            {papel === 'asg' && (
              <div className="col-12">
                <div className="form-text mb-1">ASG não precisa de e-mail nem senha: basta o nome.</div>
                <div className="form-check">
                  <input className="form-check-input" type="checkbox" id="asg-com-acesso" checked={comAcesso}
                    onChange={(ev) => setComAcesso(ev.target.checked)} />
                  <label className="form-check-label small" htmlFor="asg-com-acesso">
                    Criar acesso próprio (só se a pessoa for usar o aplicativo no celular dela)
                  </label>
                </div>
              </div>
            )}
            <div className="col-md-4" data-so-equipe hidden={!campos.equipe || soNome}><label className="form-label small fw-semibold" htmlFor="superior_id">Responde a</label>
              <select className="form-select" id="superior_id" name="superior_id" value={superior} onChange={(ev) => setSuperior(ev.target.value)}>
                <option value="">{dados.eu.e_admin ? 'Ninguém (fora da cadeia)' : `Você (${dados.eu.nome})`}</option>
                {/* Só quem pode ser o superior DESTA função, pela tabela que o
                    servidor confere (teste de estresse 4): o encarregado, só de
                    um ASG; outro supervisor, nunca de um supervisor. */}
                {dados.superiores.filter((s) => podeSerSuperior(dados.superiores_por_perfil, papel, s.papel)).map((s) => <option value={s.id} key={s.id}>{s.nome} — {s.perfil}{s.pendente ? ' (convite pendente)' : ''}</option>)}
              </select>
              {papel === 'asg' && encarregado !== null && superior === String(encarregado) && (
                <div className="form-text" data-testid="responde-ao-encarregado">O auxiliar responde ao encarregado desta operação, que já veio escolhido{dados.superiores.find((s) => s.id === encarregado)?.pendente ? ' (mesmo com o convite dele ainda pendente)' : ''}. Troque se for outra pessoa.</div>)}
            </div>
            {valores.includes('cliente') && dados.clientes.length > 0 && (
              <div className="col-md-4" data-so-cliente hidden={!campos.cliente}><label className="form-label small fw-semibold" htmlFor="cliente_id">De qual cliente</label>
                <select className="form-select" id="cliente_id" name="cliente_id" defaultValue={loc.cliente_id ? String(loc.cliente_id) : undefined}>
                  {dados.clientes.map((c) => <option value={c.id} key={c.id}>{c.nome}</option>)}
                </select></div>
            )}
            {/* Teste de estresse 2: o gestor do portal também fica ligado aos
                locais marcados — é o contato do cliente neles. */}
            <div className="col-12" data-so-equipe hidden={(!campos.equipe && !campos.cliente) || soNome}>
              <fieldset>
                <legend className="form-label small fw-semibold">{campos.cliente
                  ? 'Operações de que a pessoa é o contato do cliente (marque uma ou várias; no portal ela vê todas as operações do cliente)'
                  : `Operações ${loc.cliente ? `do cliente ${loc.cliente} ` : ''}que a pessoa vai ver (marque uma ou várias)`}</legend>
                <CaixasDeLocais dados={dados} prefixo="loc" marcados={[loc.id]} />
              </fieldset>
            </div>
          </div>
          <button className="btn btn-primary fw-bold mt-3" type="submit" disabled={ocupado}>
            {soNome ? <><i className="bi bi-person-plus" aria-hidden="true"></i> Cadastrar na equipe</>
              : <><i className="bi bi-send" aria-hidden="true"></i> Criar convite</>}
          </button>
        </form>
      </div>

      <div className="row g-3">
        <div className="col-lg-6">
          <div className="fc-cartao p-0 h-100">
            {/* A conta é de pessoas, cada uma uma vez (teste de estresse 3):
                quem tem convite pendente está nesta lista, com a marca — e
                não conta de novo como "convite". */}
            <h2 className="h6 fw-bold px-3 pt-3" data-testid="conta-da-equipe">Quem já trabalha aqui{dados.andamento ? ` (${dados.andamento.pessoas ?? dados.andamento.equipe}${dados.andamento.convites > 0 ? `, ${dados.andamento.convites} com convite pendente` : ''})` : ''}</h2>
            <p className="small text-muted px-3 mb-2">Cada pessoa vê e recebe os avisos das operações marcadas para ela. Uma pessoa pode ter várias operações, e dá para mudar depois.</p>
            {dados.andamento?.pessoas_na_equipe !== undefined && (
              <p className="small px-3 mb-2" data-testid="equipe-com-e-sem-login">
                Aqui aparece quem tem acesso ao sistema. A equipe da operação, contando os ASG sem login: {dados.andamento.pessoas_na_equipe}.{' '}
                <Ir href={`/novo/equipes/locais/${loc.id}`}>Ver a equipe</Ir>
              </p>
            )}
            <div className="px-3">
              <CampoBusca id="busca-equipe" rotulo="Buscar pessoa" dica="Nome, função ou operação" busca={equipe.busca} aoMudar={equipe.setBusca}
                achados={equipe.achados.length} total={dados.equipe.length} um="pessoa" varios="pessoas" />
            </div>
            {equipe.buscando && !equipe.achados.length && !!dados.equipe.length && <SemResultado busca={equipe.busca} dica="nome, função ou operação" />}
            {dados.equipe.length ? equipe.achados.map((u) => (
              <div className="border-top px-3 py-2" key={u.id}>
                <div className="d-flex flex-wrap gap-2"><strong>{u.nome}</strong><span className="small text-muted">{u.perfil}</span>{u.pendente && <span className="badge text-bg-warning">convite pendente</span>}</div>
                {u.portal
                  ? <div className="small text-muted" data-testid="conta-do-portal">Contato do cliente {u.portal}: entra só no portal do cliente. É o contato {u.locais_nomes.length ? `de ${u.locais_nomes.join(', ')}` : 'de todas as operações do cliente'}.</div>
                  : <div className="small text-muted">Operações: {u.todos_os_locais ? 'todas as operações' : (u.locais_nomes.join(', ') || 'nenhuma')}</div>}
                {u.pode_alterar && (
                  <details className="mt-1"><summary className="small">Alterar as operações de {u.nome}</summary>
                    <form method="post" className="mt-2" onSubmit={locais.submeter(`${API}/novo-contrato/${loc.id}/equipe/${u.id}/locais`)}>
                      <fieldset>
                        <legend className="form-label small fw-semibold">Operações que {u.nome} vê (marque uma ou várias)</legend>
                        <CaixasDeLocais dados={dados} prefixo={`eq${u.id}loc`} marcados={u.locais} />
                      </fieldset>
                      <button className="btn btn-primary btn-sm fw-bold mt-2" type="submit" disabled={locais.ocupado}>Salvar as operações</button>
                    </form>
                  </details>
                )}
              </div>
            )) : <div className="fc-vazio">Ninguém ainda.</div>}
            <div className="border-top px-3 py-2">
              <details><summary className="small fw-semibold">Incluir quem já tem acesso ao sistema</summary>
                <form method="post" className="mt-2" onSubmit={locais.submeter(`${API}/novo-contrato/${loc.id}/equipe/incluir`)}>
                  <label className="form-label small fw-semibold" htmlFor="incluir-email">E-mail com que a pessoa entra</label>
                  <input className="form-control form-control-sm" id="incluir-email" name="email" type="email" required maxLength={150} inputMode="email" />
                  <div className="form-text">Para quem já trabalha em outra operação: ela passa a ver também {loc.nome}, sem convite novo.</div>
                  <button className="btn btn-outline-primary btn-sm fw-bold mt-2" type="submit" disabled={locais.ocupado}>Incluir nesta operação</button>
                </form>
              </details>
            </div>
          </div>
        </div>
        <div className="col-lg-6">
          <div className="fc-cartao p-0 h-100">
            <div className="px-3 pt-3 d-flex align-items-center gap-2"><h2 className="h6 fw-bold mb-0">Convites desta operação</h2>
              <Ir className="small ms-auto" href="/novo/convites">Todos os meus convites</Ir></div>
            {dados.convites.length ? dados.convites.map((c) => (
              <div className="border-top px-3 py-2 d-flex flex-wrap gap-2 align-items-center" key={c.id}>
                <strong>{c.nome}</strong><span className="small text-muted">{c.perfil}</span>
                <Situacao sit={c.situacao} />
              </div>
            )) : <div className="fc-vazio">Nenhum convite ainda.</div>}
          </div>
        </div>
      </div>

      <Implantacao dados={dados} />

      <div className="d-flex flex-wrap gap-2 mt-3">
        <Ir className="btn btn-outline-secondary btn-lg" href={`/novo/novo-contrato/${loc.id}/estrutura`}><i className="bi bi-arrow-left" aria-hidden="true"></i> Estrutura e QR</Ir>
        <Ir className="btn btn-outline-primary btn-lg" href={dados.links.concluir}>Ver a rotina da operação</Ir>
      </div>
    </div>
  );
}

export function PaginaEquipe() {
  const { id } = useParams();
  return <Pagina<DadosDaEquipe> api={`/cadastros/novo-contrato/${id}/equipe`}>{(d) => <Equipe dados={d} />}</Pagina>;
}

// ── Convites ──────────────────────────────────────────────────────────────

export function Convites({ dados }: { dados: DadosDosConvites }) {
  const { submeter, ocupado, aviso } = useFormulario();
  const ir = useIr();
  const { busca, setBusca, achados, buscando } = useBusca(dados.convites, (c) => [c.nome, c.email, c.perfil, c.onde]);
  const [criado, setCriado] = useState<DadosDoConviteCriado | null>(null);
  const [gerando, setGerando] = useState(false);
  const novoLink = (id: number) => (ev: React.FormEvent<HTMLFormElement>) => {
    ev.preventDefault();
    if (gerando) return;
    setGerando(true);
    enviar(`${API}/convites/${id}/novo-link`, new FormData(ev.currentTarget)).then(({ ok, dados: r }) => {
      setGerando(false);
      window.scrollTo(0, 0);
      if (ok) { setCriado(r as unknown as DadosDoConviteCriado); return; }
      ir(r.destino || '/novo/convites', [{ tipo: 'danger', texto: r.error || 'Algo deu errado. Tente de novo.' }]);
    });
  };
  if (criado) return <ConviteCriado dados={criado} />;
  return (
    <div data-tela-pronta="convites">
      <RecadosDoEnvio />{aviso}
      <h1 className="fc-titulo">Convites</h1>
      <p className="fc-sub">Quem você convidou e se já criou a conta. Link perdido ou vencido? Gere um link novo: o anterior deixa de valer.</p>
      <CampoBusca id="busca-convites" rotulo="Buscar convite" dica="Nome, e-mail, perfil ou operação" busca={busca} aoMudar={setBusca}
        achados={achados.length} total={dados.convites.length} um="convite" varios="convites" />
      <div className="fc-cartao p-0">
        {buscando && !achados.length && <SemResultado busca={busca} dica="nome, e-mail, perfil ou operação" />}
        {dados.convites.length ? achados.map((c) => (
          <div className="border-top px-3 py-2" key={c.id}>
            <div className="d-flex flex-wrap gap-2 align-items-center">
              <strong>{c.nome}</strong>
              <span className="small text-muted">{c.email} · {c.perfil}</span>
              <Situacao sit={c.situacao} />
            </div>
            <div className="small text-muted">{c.onde} · convidado por {c.criado_por} em {c.criado_em}</div>
            {c.situacao !== 'aceito' && (
              <div className="d-flex flex-wrap gap-2 mt-2">
                <form method="post" className="m-0" onSubmit={novoLink(c.id)}>
                  <button className="btn btn-outline-secondary btn-sm fw-bold" type="submit" disabled={gerando || ocupado}><i className="bi bi-link-45deg" aria-hidden="true"></i> Gerar link novo</button>
                </form>
                {c.situacao === 'pendente' && (
                  <form method="post" className="m-0" onSubmit={submeter(`${API}/convites/${c.id}/cancelar`)}>
                    <button className="btn btn-outline-danger btn-sm" type="submit" disabled={gerando || ocupado}>Cancelar convite</button>
                  </form>
                )}
              </div>
            )}
          </div>
        )) : <div className="fc-vazio">Nenhum convite ainda. Os convites saem do passo "Equipe" de uma nova operação.</div>}
      </div>

      <h2 className="h6 fw-bold mt-4" id="configurar-passagem">Quem pode configurar a passagem de turno</h2>
      <p className="fc-sub">Configurar a passagem é mudar as perguntas, os turnos, as áreas e os tipos de ocorrência do modelo. A gestão já pode. Um encarregado só pode se você autorizar, pessoa a pessoa. Aparecem aqui os encarregados das suas operações.</p>
      <div className="fc-cartao p-0">
        {dados.encarregados.length ? dados.encarregados.map((u) => (
          <div className="border-top px-3 py-2 d-flex flex-wrap gap-2 align-items-center" key={u.id}>
            <div>
              <strong>{u.nome}</strong>
              <div className="small text-muted">{u.locais}</div>
            </div>
            <span className={`badge ${u.autorizado ? 'text-bg-success' : 'text-bg-secondary'} ms-auto`}>{u.autorizado ? 'pode configurar' : 'não configura'}</span>
            {u.autorizado ? (
              <form method="post" className="m-0" onSubmit={submeter(`${API}/convites/pessoas/${u.id}/retirar-passagem`)}>
                <button className="btn btn-outline-danger btn-sm" type="submit" disabled={gerando || ocupado}>Retirar a autorização</button>
              </form>
            ) : (
              <form method="post" className="m-0" onSubmit={submeter(`${API}/convites/pessoas/${u.id}/autorizar-passagem`)}>
                <button className="btn btn-outline-primary btn-sm fw-bold" type="submit" disabled={gerando || ocupado}>Autorizar a configurar</button>
              </form>
            )}
          </div>
        )) : <div className="fc-vazio">Nenhum encarregado nas suas operações ainda.</div>}
      </div>
    </div>
  );
}

export function PaginaConvites() {
  return <Pagina<DadosDosConvites> api="/cadastros/convites">{(d) => <Convites dados={d} />}</Pagina>;
}
