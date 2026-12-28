// A equipe da operação e a grade do mês (Fase 4b; as telas antigas eram
// templates/equipes/local.html e mes.html). Os envios vão ao mesmo caminho da
// antiga abaixo de /api/v1 e chamam a mesma ação (equipes.telas.acao_*).
import { CampoBusca, SemResultado, useBusca } from '../Busca';
import { Ir, Migalhas, RecadosDoEnvio, useFormulario } from '../cadastros/comum';
import { juntar, SEPARADOR } from '../nomes';
import { SEM_DADOS, plural } from '../textos';
import type { Celula, DadosDaEquipe, DadosDoMes, PessoaDaEquipe } from './tipos';

const API = '/api/v1/equipes';

/** A equipe da operação, uma pessoa por registro (teste de estresse 4). A
 * resposta de antes, só com o cadastro, vira a mesma lista. */
export function pessoasDaEquipe(dados: DadosDaEquipe): PessoaDaEquipe[] {
  return dados.equipe ?? dados.funcionarios.map((f) => ({
    chave: `f${f.id}`, nome: f.nome, funcao: f.funcao, matricula: f.matricula, ativo: f.ativo,
    origem: 'cadastro' as const, outro_local: null, rotas: [], funcionario: f,
    login: null, ligar: null, repetidos: [] }));
}

export function Equipe({ dados }: { dados: DadosDaEquipe }) {
  const { submeter, ocupado, aviso } = useFormulario();
  const loc = dados.local;
  const opcoesDeLogin = dados.logins.map((u) => <option value={u.id} key={u.id}>{u.nome} ({u.email})</option>);
  const opcoesDeRota = dados.rotas.map((r) => <option value={r.id} key={r.id}>{r.nome}</option>);
  const equipe = pessoasDaEquipe(dados);
  // Quantas pessoas: o número vem do servidor, da fonte única da contagem
  // (equipes.servico.contar_pessoas — a mesma de Cadastros). A resposta de
  // antes não o trazia: conta-se pela mesma regra (só quem está ativo).
  const ativos = dados.total_de_pessoas ?? equipe.filter((p) => p.ativo).length;
  // Quantos de cada papel, entre os que entram na contagem: a soma é o total.
  const porPapel = new Map<string, number>();
  equipe.filter((p) => p.ativo && p.papel_rotulo).forEach((p) => {
    porPapel.set(p.papel_rotulo!, (porPapel.get(p.papel_rotulo!) ?? 0) + 1);
  });
  const pessoas = useBusca(equipe, (p) => [p.nome, p.papel_rotulo, p.funcao, p.matricula, p.login?.email, p.outro_local, ...p.rotas]);
  const postos = useBusca(dados.postos, (x) => [x.nome, x.rota, x.hora_inicio, x.hora_fim]);
  const escalas = useBusca(dados.escalas, (e) => [e.funcionario, e.posto, e.dias]);
  return (
    <div data-tela-pronta="equipe-local">
      <Migalhas itens={[[loc.nome, dados.links.local], ['Equipe', null]]} />
      <RecadosDoEnvio />{aviso}
      <h1 className="fc-titulo">{juntar('Equipe', loc.nome)}</h1>
      <p className="fc-sub">Quem trabalha aqui, em qual posto e em que dias. O supervisor lança no aplicativo quem veio, quem faltou e quem cobriu.</p>
      <div className="d-flex flex-wrap gap-2 mb-3">
        <Ir className="btn btn-primary btn-sm" href={dados.links.mes}><i className="bi bi-calendar3"></i> Conferir o mês</Ir>
        <Ir className="btn btn-outline-secondary btn-sm" href={dados.links.visitas}><i className="bi bi-clipboard-check"></i> Visitas de supervisão</Ir>
      </div>

      <section className="fc-cartao mb-3" aria-labelledby="tit-func">
        <h2 className="h6 fw-bold" id="tit-func"><i className="bi bi-people"></i> Funcionários{equipe.length > 0 && <> <span className="small text-muted fw-normal" data-testid="total-da-equipe">({plural(ativos, 'pessoa', 'pessoas', 'nenhuma pessoa ativa')})</span></>}</h2>
        {/* Teste de estresse 4: a equipe é o cadastro MAIS quem está nas rotas
            da operação — antes a tela dizia "Nenhum funcionário ainda" com a
            equipe inteira escalada nas rotas, e cadastrar à mão duplicava a
            pessoa (o funcionário sem login + o login da rota). */}
        <p className="small text-muted mb-2">A equipe desta operação: quem tem cadastro aqui e quem está escalado nas rotas daqui. Cada pessoa aparece uma vez só, com o login dela (se usa o aplicativo) e as rotas em que está. Quem foi desligado continua na lista, com o selo “desligado”, e não entra na contagem.</p>
        {porPapel.size > 0 && (
          <p className="small fw-semibold mb-2" data-testid="equipe-por-papel">
            {[...porPapel].map(([papel, n]) => `${papel}: ${n}`).join(SEPARADOR)}
          </p>
        )}
        {!!dados.acompanham?.length && (
          <p className="small mb-2 fc-quebra" data-testid="quem-acompanha">
            Também acompanham esta operação (fora da contagem): {dados.acompanham.map((s) => `${s.nome} (${s.papel_rotulo})`).join(', ')}.
          </p>
        )}
        <p className="small text-muted mb-2">ASG não precisa de e-mail nem senha: cadastre só o nome; no celular do armazém, a pessoa toca em “Trocar” e escolhe o nome dela.</p>
        <CampoBusca id="busca-pessoas" rotulo="Buscar pessoa" dica="Nome, função, matrícula, e-mail ou rota" busca={pessoas.busca} aoMudar={pessoas.setBusca}
          achados={pessoas.achados.length} total={equipe.length} um="registro" varios="registros" />
        {equipe.length > 0 && pessoas.achados.length === 0 && <SemResultado busca={pessoas.busca} dica="nome, função, matrícula, e-mail ou rota" limpar={() => pessoas.setBusca('')} />}
        {equipe.length ? pessoas.achados.map((p) => {
          const f = p.funcionario;
          return (
            <div className="border-top py-2" key={p.chave} data-testid={`pessoa-${p.chave}`}>
              <div className="fc-linha">
                <span className="fw-semibold fc-quebra">{p.nome}</span>{' '}
                {p.papel_rotulo && <span className="badge text-bg-primary">{p.papel_rotulo}</span>}{' '}
                {p.funcao && <span className="small text-muted">{p.funcao}</span>}{' '}
                {p.matricula && <span className="small text-muted">matrícula {p.matricula}</span>}{' '}
                {(f ? f.usa_app : !!p.login) ? <span className="badge text-bg-light">usa o aplicativo</span> : <span className="badge text-bg-light">sem login</span>}{' '}
                {p.origem === 'rota' && <span className="badge text-bg-info">pela rota, ainda sem cadastro</span>}
                {p.origem === 'outro_local' && <span className="badge text-bg-info fc-quebra">cadastro em outra operação: {p.outro_local}</span>}
                {!p.ativo && <span className="badge text-bg-secondary">desligado</span>}
              </div>
              {dados.equipe && (
                <div className="small text-muted fc-quebra" data-testid={`rotas-de-${p.chave}`}>
                  {p.login && <>{p.login.email} · </>}
                  {p.rotas.length ? <>{p.rotas.length === 1 ? 'Na rota' : 'Nas rotas'}: {p.rotas.join(', ')}</> : 'Fora das rotas desta operação'}
                </div>
              )}
              {/* O login de mesmo nome escalado na rota: é a mesma pessoa. */}
              {p.ligar && f && (
                <div className="alert alert-warning py-2 small mt-1 mb-0" data-testid={`ligar-${p.chave}`}>
                  O login <b>{p.ligar.nome}</b> ({p.ligar.email}) está escalado em rota desta operação e tem o mesmo nome deste cadastro: é a mesma pessoa, por isso aparece uma vez só. Ligue o login ao cadastro para a presença e a rota contarem juntas.
                  {dados.pode_montar && (
                    <form method="post" className="mt-1" onSubmit={submeter(`${API}/funcionarios/${f.id}`)}>
                      <input type="hidden" name="nome" value={f.nome} />
                      <input type="hidden" name="funcao" value={f.funcao} />
                      <input type="hidden" name="matricula" value={f.matricula} />
                      <input type="hidden" name="user_id" value={p.ligar.id} />
                      <button className="btn btn-primary btn-sm fw-bold" type="submit" disabled={ocupado}>Ligar o login de {p.ligar.nome}</button>
                    </form>
                  )}
                </div>
              )}
              {/* Quem só está na rota: o cadastro nasce no primeiro lançamento
                  de presença — ou agora, num toque. */}
              {p.origem === 'rota' && p.login && dados.pode_montar && (
                <form method="post" className="mt-1" onSubmit={submeter(`${API}/locais/${loc.id}/funcionarios`)}>
                  <input type="hidden" name="nome" value={p.nome} />
                  <input type="hidden" name="funcao" value={p.funcao} />
                  <input type="hidden" name="user_id" value={p.login.id} />
                  <button className="btn btn-outline-primary btn-sm" type="submit" disabled={ocupado}>Cadastrar {p.nome} na equipe</button>
                  <span className="form-text ms-2">Sem isso, o cadastro nasce sozinho no primeiro lançamento de presença.</span>
                </form>
              )}
              {/* Os cadastros repetidos da mesma pessoa (legado): dentro do
                  registro dela, não ao lado. Nada é apagado. */}
              {p.repetidos.length > 0 && (
                <div className="alert alert-warning py-2 small mt-1 mb-0" data-testid={`repetidos-${p.chave}`}>
                  {p.repetidos.length === 1 ? 'Há outro cadastro' : `Há outros ${p.repetidos.length} cadastros`} desta mesma pessoa nesta operação, de antes de o sistema impedir a repetição. Nada foi apagado: desligue o que sobra (o histórico de presença dele fica).
                  <ul className="mb-0 mt-1">
                    {p.repetidos.map((x) => (
                      <li key={x.id}>
                        {x.nome}{x.matricula && ` · matrícula ${x.matricula}`} · {x.usa_app ? 'com login' : 'sem login'}{!x.ativo && ' · desligado'}
                        {dados.pode_montar && x.ativo && (
                          <form method="post" className="d-inline ms-2" onSubmit={submeter(`${API}/funcionarios/${x.id}`)}>
                            <input type="hidden" name="ativo" value="0" />
                            <button className="btn btn-outline-secondary btn-sm" type="submit" disabled={ocupado}>Desligar o repetido</button>
                          </form>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {dados.pode_montar && f && (
                <details className="mt-1">
                  <summary className="small fw-semibold">Editar</summary>
                  <form method="post" className="row g-2 mt-1" onSubmit={submeter(`${API}/funcionarios/${f.id}`)}>
                    <div className="col-md-4"><label className="form-label small" htmlFor={`fn${f.id}`}>Nome</label><input className="form-control" id={`fn${f.id}`} name="nome" required maxLength={120} defaultValue={f.nome} /></div>
                    <div className="col-md-3"><label className="form-label small" htmlFor={`ff${f.id}`}>Função</label><input className="form-control" id={`ff${f.id}`} name="funcao" maxLength={80} defaultValue={f.funcao} /></div>
                    <div className="col-md-2"><label className="form-label small" htmlFor={`fm${f.id}`}>Matrícula</label><input className="form-control" id={`fm${f.id}`} name="matricula" maxLength={30} defaultValue={f.matricula} /></div>
                    <div className="col-md-3"><label className="form-label small" htmlFor={`fu${f.id}`}>Login no aplicativo</label>
                      <select className="form-select" id={`fu${f.id}`} name="user_id" defaultValue={f.user_id ?? ''}><option value="">Sem login</option>{opcoesDeLogin}</select></div>
                    <div className="col-12"><button className="btn btn-primary btn-sm fw-bold" type="submit" disabled={ocupado}>Salvar</button></div>
                  </form>
                  <form method="post" className="mt-2" onSubmit={submeter(`${API}/funcionarios/${f.id}`)}>
                    <input type="hidden" name="ativo" value={f.ativo ? '0' : '1'} />
                    <button className="btn btn-outline-secondary btn-sm" type="submit" disabled={ocupado}>{f.ativo ? 'Desligar' : 'Reativar'}</button>
                  </form>
                </details>
              )}
            </div>
          );
        }) : <p className="small text-muted">Nenhum funcionário ainda — e ninguém escalado nas rotas desta operação.{dados.pode_montar ? ' Cadastre o primeiro logo abaixo.' : ' Quem cadastra a equipe é a gestão da operação.'}</p>}
        {dados.pode_montar && (
          <details className="mt-2" open={!equipe.length}>
            <summary className="fw-semibold">Cadastrar funcionário</summary>
            <p className="form-text mb-1">Quem já aparece acima não precisa de novo cadastro: a mesma pessoa não entra duas vezes (homônimos se distinguem pela matrícula) e um login fica em um cadastro só.</p>
            <form method="post" className="row g-2 mt-1" onSubmit={submeter(`${API}/locais/${loc.id}/funcionarios`)}>
              <div className="col-md-4"><label className="form-label small" htmlFor="nfn">Nome</label><input className="form-control" id="nfn" name="nome" required maxLength={120} /></div>
              <div className="col-md-3"><label className="form-label small" htmlFor="nff">Função</label><input className="form-control" id="nff" name="funcao" maxLength={80} placeholder="Ex.: ASG" /></div>
              <div className="col-md-2"><label className="form-label small" htmlFor="nfm">Matrícula</label><input className="form-control" id="nfm" name="matricula" maxLength={30} /></div>
              <div className="col-md-3"><label className="form-label small" htmlFor="nfu">Login no aplicativo</label>
                <select className="form-select" id="nfu" name="user_id"><option value="">Sem login</option>{opcoesDeLogin}</select></div>
              <div className="col-12"><button className="btn btn-primary fw-bold" type="submit" disabled={ocupado}>Cadastrar</button></div>
            </form>
          </details>
        )}
      </section>

      <section className="fc-cartao mb-3" aria-labelledby="tit-postos">
        <h2 className="h6 fw-bold" id="tit-postos"><i className="bi bi-pin-map"></i> Postos</h2>
        <CampoBusca id="busca-postos" rotulo="Buscar posto" dica="Nome, horário ou rota" busca={postos.busca} aoMudar={postos.setBusca}
          achados={postos.achados.length} total={dados.postos.length} um="posto" varios="postos" />
        {dados.postos.length > 0 && postos.achados.length === 0 && <SemResultado busca={postos.busca} dica="nome, horário ou rota" limpar={() => postos.setBusca('')} />}
        {dados.postos.length ? postos.achados.map((p) => (
          <div className="border-top py-2" key={p.id}>
            <div className="fc-linha">
              <span className="fw-semibold fc-quebra">{p.nome}</span>
              <span className="small text-muted">{p.hora_inicio} às {p.hora_fim}{p.rota && ` · rota "${p.rota}"`}</span>
              {!p.ativo && <span className="badge text-bg-secondary">desativado</span>}
            </div>
            {dados.pode_montar && (
              <details className="mt-1">
                <summary className="small fw-semibold">Editar</summary>
                <form method="post" className="row g-2 mt-1" onSubmit={submeter(`${API}/postos/${p.id}`)}>
                  <div className="col-md-4"><label className="form-label small" htmlFor={`pn${p.id}`}>Nome</label><input className="form-control" id={`pn${p.id}`} name="nome" required maxLength={120} defaultValue={p.nome} /></div>
                  <div className="col-6 col-md-2"><label className="form-label small" htmlFor={`pi${p.id}`}>Início</label><input className="form-control" id={`pi${p.id}`} name="hora_inicio" type="time" required defaultValue={p.hora_inicio} /></div>
                  <div className="col-6 col-md-2"><label className="form-label small" htmlFor={`pf${p.id}`}>Fim</label><input className="form-control" id={`pf${p.id}`} name="hora_fim" type="time" required defaultValue={p.hora_fim} /></div>
                  <div className="col-md-4"><label className="form-label small" htmlFor={`pr${p.id}`}>Rota do posto (opcional)</label>
                    <select className="form-select" id={`pr${p.id}`} name="rota_id" defaultValue={p.rota_id ?? ''}><option value="">Nenhuma</option>{opcoesDeRota}</select></div>
                  <div className="col-12"><button className="btn btn-primary btn-sm fw-bold" type="submit" disabled={ocupado}>Salvar</button></div>
                </form>
                <form method="post" className="mt-2" onSubmit={submeter(`${API}/postos/${p.id}`)}>
                  <input type="hidden" name="ativo" value={p.ativo ? '0' : '1'} />
                  <button className="btn btn-outline-secondary btn-sm" type="submit" disabled={ocupado}>{p.ativo ? 'Desativar' : 'Reativar'}</button>
                </form>
              </details>
            )}
          </div>
        )) : <p className="small text-muted">Nenhum posto ainda.{dados.pode_montar ? ' Cadastre o primeiro logo abaixo: é no posto que a pessoa é escalada.' : ' Quem cadastra os postos é a gestão da operação.'}</p>}
        {dados.pode_montar && (
          <details className="mt-2" open={!dados.postos.length}>
            <summary className="fw-semibold">Cadastrar posto</summary>
            <form method="post" className="row g-2 mt-1" onSubmit={submeter(`${API}/locais/${loc.id}/postos`)}>
              <div className="col-md-4"><label className="form-label small" htmlFor="npn">Nome</label><input className="form-control" id="npn" name="nome" required maxLength={120} placeholder="Ex.: Limpeza 2º andar — manhã" /></div>
              <div className="col-6 col-md-2"><label className="form-label small" htmlFor="npi">Início</label><input className="form-control" id="npi" name="hora_inicio" type="time" required defaultValue="07:00" /></div>
              <div className="col-6 col-md-2"><label className="form-label small" htmlFor="npf">Fim</label><input className="form-control" id="npf" name="hora_fim" type="time" required defaultValue="15:00" /></div>
              <div className="col-md-4"><label className="form-label small" htmlFor="npr">Rota do posto (opcional)</label>
                <select className="form-select" id="npr" name="rota_id"><option value="">Nenhuma</option>{opcoesDeRota}</select></div>
              <div className="col-12"><p className="form-text mt-0">Com a rota escolhida, quem cobrir uma falta recebe as tarefas da rota daquele dia.</p>
                <button className="btn btn-primary fw-bold" type="submit" disabled={ocupado}>Cadastrar</button></div>
            </form>
          </details>
        )}
      </section>

      <section className="fc-cartao" aria-labelledby="tit-esc">
        <h2 className="h6 fw-bold" id="tit-esc"><i className="bi bi-calendar-week"></i> Escala em vigor e a que vai começar</h2>
        <CampoBusca id="busca-escalas" rotulo="Buscar escala" dica="Pessoa, posto ou dia da semana" busca={escalas.busca} aoMudar={escalas.setBusca}
          achados={escalas.achados.length} total={dados.escalas.length} um="escala" varios="escalas" />
        {dados.escalas.length > 0 && escalas.achados.length === 0 && <SemResultado busca={escalas.busca} dica="pessoa, posto ou dia da semana" limpar={() => escalas.setBusca('')} />}
        {dados.escalas.length ? escalas.achados.map((e) => (
          <div className="border-top py-2 fc-linha" key={e.id} data-testid={`escala-${e.id}`}>
            <span className="fw-semibold fc-quebra">{e.funcionario}</span>
            {/* A escala lançada para começar depois ainda não está "em vigor". */}
            {e.futura && <span className="badge text-bg-info">ainda não começou</span>}
            <span className="small text-muted fc-quebra">{juntar(e.posto, e.dias, `${e.futura ? 'a partir de' : 'desde'} ${e.data_inicio}${e.data_fim ? ` até ${e.data_fim}` : ''}`)}</span>
            {dados.pode_montar && (
              <form method="post" className="fc-linha ms-auto" onSubmit={submeter(`${API}/escalas/${e.id}/encerrar`)}>
                <label className="visually-hidden" htmlFor={`ef${e.id}`}>Último dia</label>
                <input className="form-control form-control-sm" id={`ef${e.id}`} name="data_fim" type="date" required defaultValue={dados.hoje} />
                <button className="btn btn-outline-secondary btn-sm text-nowrap" type="submit" disabled={ocupado}>Encerrar</button>
              </form>
            )}
          </div>
        )) : <p className="small text-muted">Ninguém escalado ainda.{dados.pode_montar ? ' Com um funcionário e um posto cadastrados, lance a escala logo abaixo.' : ''}</p>}
        {dados.pode_montar && dados.funcionarios.length > 0 && dados.postos.length > 0 && (
          <details className="mt-2" open={!dados.escalas.length}>
            <summary className="fw-semibold">Lançar escala</summary>
            <form method="post" className="row g-2 mt-1" onSubmit={submeter(`${API}/locais/${loc.id}/escalas`)}>
              <div className="col-md-4"><label className="form-label small" htmlFor="esf">Funcionário</label>
                <select className="form-select" id="esf" name="funcionario_id" required>
                  {dados.funcionarios.filter((f) => f.ativo).map((f) => <option value={f.id} key={f.id}>{f.nome}</option>)}</select></div>
              <div className="col-md-4"><label className="form-label small" htmlFor="esp">Posto</label>
                <select className="form-select" id="esp" name="posto_id" required>
                  {dados.postos.filter((p) => p.ativo).map((p) => <option value={p.id} key={p.id}>{p.nome} ({p.hora_inicio}–{p.hora_fim})</option>)}</select></div>
              <div className="col-6 col-md-2"><label className="form-label small" htmlFor="esi">Começa em</label><input className="form-control" id="esi" name="data_inicio" type="date" required defaultValue={dados.hoje} /></div>
              <div className="col-6 col-md-2"><label className="form-label small" htmlFor="esfim">Termina em (opcional)</label><input className="form-control" id="esfim" name="data_fim" type="date" /></div>
              <fieldset className="col-12">
                <legend className="form-label small mb-1">Dias da semana</legend>
                <div className="d-flex flex-wrap gap-3">
                  {dados.dias.map(([k, v]) => (
                    <label className="d-flex gap-1 align-items-center" key={k}><input type="checkbox" name={`dia_${k}`} value="1" defaultChecked={'12345'.includes(k)} /> {v}</label>
                  ))}
                </div>
              </fieldset>
              <div className="col-12"><button className="btn btn-primary fw-bold" type="submit" disabled={ocupado}>Lançar escala</button></div>
            </form>
          </details>
        )}
      </section>
    </div>
  );
}

function CelulaDoMes({ c }: { c: Celula }) {
  if (!c) return null;
  if (c.tipo === 'previsto') return <span className="text-muted small" title={c.titulo}>{c.letra}</span>;
  return <span className={`fc-pres fc-pres-${c.tipo}`} title={c.titulo}>{c.letra}</span>;
}

/** O rótulo do cartão de dias escalados, pelo estado REAL do mês: "até
 * hoje" só vale no mês corrente (no mês passado a conta é do mês inteiro; no
 * que ainda não começou, não há o que contar). */
export function rotuloDosPrevistos(estado: DadosDoMes['estado']): string {
  if (estado?.estado === 'fechado') return 'Dias escalados no mês';
  if (estado?.estado === 'futuro') return 'Dias escalados (o mês ainda não começou)';
  return 'Dias escalados até hoje';
}

export function Mes({ dados }: { dados: DadosDoMes }) {
  const loc = dados.local;
  const base = `/novo/equipes/locais/${loc.id}/mes?m=`;
  const t = dados.totais;
  // Nada previsto e nada lançado: não há o que medir ("0 faltas" seria um
  // número que ninguém mediu).
  const semBase = t.previstos === 0 && t.lancados === 0 && t.faltas === 0;
  const linhas = useBusca(dados.linhas, (x) => [x.funcionario, x.posto]);
  return (
    <div data-tela-pronta="equipe-mes">
      <Migalhas itens={[[juntar('Equipe', loc.nome), dados.links.equipe], ['Mês', null]]} />
      <RecadosDoEnvio />
      <h1 className="fc-titulo">{juntar('Escala e presença', dados.mes)}</h1>
      <p className="fc-sub">{loc.nome}. Cada linha é uma escala; cada coluna, um dia. O ponto cinza é dia escalado ainda sem presença lançada.</p>
      {dados.estado && (
        <p className={`alert py-2 small ${dados.estado.estado === 'fechado' ? 'alert-secondary' : 'alert-info'}`} role="status" data-testid="estado-do-mes">
          <i className={`bi ${dados.estado.estado === 'fechado' ? 'bi-lock' : 'bi-hourglass-split'}`} aria-hidden="true"></i> {dados.estado.texto}
        </p>
      )}
      <div className="d-flex flex-wrap gap-2 mb-3">
        <Ir className="btn btn-outline-secondary btn-sm" href={base + dados.anterior}><i className="bi bi-chevron-left"></i> Mês anterior</Ir>
        <Ir className="btn btn-outline-secondary btn-sm" href={base + dados.seguinte}>Mês seguinte <i className="bi bi-chevron-right"></i></Ir>
      </div>
      <div className="d-flex flex-wrap gap-2 mb-3" data-testid="totais-do-mes">
        <div className="fc-cartao py-2 px-3"><div className="small text-muted">{rotuloDosPrevistos(dados.estado)}</div><div className="fs-4 fw-bold">{t.previstos === 0 ? 'Nada previsto' : t.previstos}</div></div>
        <div className="fc-cartao py-2 px-3"><div className="small text-muted">Presença lançada</div><div className="fs-4 fw-bold">{semBase ? SEM_DADOS : t.lancados}</div>
          {t.previstos > 0 && <div className="small text-muted">de {plural(t.previstos, 'dia escalado', 'dias escalados')}</div>}</div>
        <div className="fc-cartao py-2 px-3"><div className="small text-muted">Faltas</div><div className="fs-4 fw-bold">{semBase ? SEM_DADOS : t.faltas}</div></div>
        <div className="fc-cartao py-2 px-3"><div className="small text-muted">Faltas cobertas</div><div className="fs-4 fw-bold">{semBase ? SEM_DADOS : t.cobertas}</div>
          {t.faltas > t.cobertas && <div className="small text-danger">{plural(t.faltas - t.cobertas, 'falta sem cobertura', 'faltas sem cobertura')}</div>}</div>
      </div>
      <p className="small"><span className="fc-pres fc-pres-veio">V</span> veio · <span className="fc-pres fc-pres-atrasou">A</span> atrasou · <span className="fc-pres fc-pres-faltou">F</span> faltou · <span className="fc-pres fc-pres-coberta">C</span> faltou e foi coberta · <span className="fc-pres fc-pres-pendente">·</span> escalado, sem lançamento · <span className="text-muted">○</span> escalado, o dia ainda não chegou</p>
      <CampoBusca id="busca-linhas-do-mes" rotulo="Buscar na grade" dica="Pessoa ou posto" busca={linhas.busca} aoMudar={linhas.setBusca}
        achados={linhas.achados.length} total={dados.linhas.length} um="linha" varios="linhas" />
      {/* A grade tem de 29 a 32 colunas: rola de lado DENTRO do bloco e o nome fica preso à esquerda (app.css). */}
      <div className="fc-cartao p-0 fc-mes-rolar" data-testid="grade-do-mes">
        <table className="table table-sm mb-0 fc-mes">
          <caption className="visually-hidden">Escala e presença do mês</caption>
          <thead><tr><th scope="col">Funcionário · posto</th>{dados.dias.map((d) => <th scope="col" className="text-center" key={d}>{d}</th>)}</tr></thead>
          <tbody>
            {linhas.achados.length ? linhas.achados.map((linha, n) => (
              <tr key={n}>
                <th scope="row" className="small">{linha.funcionario}<br /><span className="text-muted">{linha.posto}</span></th>
                {linha.celulas.map((c, i) => <td className="text-center" key={i}><CelulaDoMes c={c} /></td>)}
              </tr>
            )) : <tr><td colSpan={dados.dias.length + 1} className="fc-vazio">{dados.linhas.length
              ? `Nada encontrado com “${linhas.busca.trim()}”. Confira a grafia ou busque por outra pessoa ou posto.`
              : 'Nenhuma escala neste mês: ninguém estava escalado nesta operação. A escala é lançada na tela da equipe.'}</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}
