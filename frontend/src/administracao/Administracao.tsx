// As pessoas e os locais do administrador (Fase 6a; as telas antigas eram
// templates/core/usuarios.html e contratos.html, com os mesmos textos,
// campos e classes). Só o administrador. Os envios vão ao mesmo caminho da
// antiga abaixo de /api/v1 e chamam a mesma ação (core.admin.acao_*).
//
// A senha temporária (cadastrar e "Gerar senha temporária") aparece uma vez,
// como a chave da integração: o texto vem só na resposta do envio que a cria
// e fica só na memória desta tela (o estado da página) — nunca no endereço,
// no histórico do navegador, na cópia dos dados (react-query), no
// armazenamento do aparelho nem no console. Sair da tela (ou qualquer
// navegação, como o "Salvar") a esquece.
import { useState } from 'react';
import { CampoBusca, SemResultado, useBusca } from '../Busca';
import { Confirmacao } from '../Confirmacao';
import { plural } from '../textos';
import { CaixaDeTeste, CampoContrato, SeloDeTeste } from '../cadastros/operacao';
import { Ir, RecadosDoEnvio, enviar, useFormulario, useIr } from '../cadastros/comum';
import { aQuemResponde, podeSerSuperior } from '../cadastros/regras';
import { Recados } from '../passagem/Recados';
import { trocarDePessoa } from '../VerComo';
import type { DadosDasPessoas, DadosDosLocais, Local, Pessoa, RegistroDoVerComo, SenhaNova } from './tipos';

const API = '/api/v1/admin';

// ── Pessoas ──────────────────────────────────────────────────────────────

/** Sem acento e em minúsculas: "joão" acha "Joao" e "JOÃO". */
export function semAcento(texto: string): string {
  return texto.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
}

/** A busca da tela Pessoas (teste de estresse 3): cada palavra digitada tem
 * de aparecer no nome, no e-mail, no perfil, no alcance ou num dos locais da
 * pessoa — "ana sup" acha a Ana supervisora. Busca vazia: todo mundo. */
export function achaPessoa(u: Pessoa, busca: string): boolean {
  const palavras = semAcento(busca).split(/\s+/).filter(Boolean);
  if (!palavras.length) return true;
  const onde = semAcento([u.nome, u.email, u.perfil_rotulo, u.alcance, ...u.locais_nomes,
    u.ativo ? '' : 'inativo', u.convite_pendente ? 'convite pendente' : ''].join(' '));
  return palavras.every((p) => onde.includes(p));
}

function CamposDaPessoa({ dados, u }: { dados: DadosDasPessoas; u: Pessoa | null }) {
  const sfx = u ? String(u.id) : 'novo';
  // A lista segue o perfil escolhido, pela tabela que o servidor confere
  // (teste de estresse 4: o supervisor não vê outro supervisor na lista, o ASG
  // vê o encarregado e não o técnico) — e mantém o superior que a pessoa já
  // tem, para o formulário não o trocar calado.
  const [papel, setPapel] = useState(u ? u.perfil : 'encarregado');
  const tabela = dados.superiores_por_perfil;
  const superiores = dados.superiores.filter((s) => (!u || s.id !== u.id)
    && (podeSerSuperior(tabela, papel, s.papel) || (!!u && u.superior_id === s.id)));
  const responde = aQuemResponde(tabela, papel);
  return (
    <div className="row g-2">
      <div className="col-md-6"><label className="form-label small fw-semibold" htmlFor={`nome${sfx}`}>Nome</label>
        <input className="form-control" id={`nome${sfx}`} name="name" defaultValue={u ? u.nome : ''} required maxLength={100} /></div>
      <div className="col-md-6"><label className="form-label small fw-semibold" htmlFor={`email${sfx}`}>E-mail (login)</label>
        <input className="form-control" id={`email${sfx}`} name="email" type="email" defaultValue={u ? u.email : ''} required maxLength={150} /></div>
      <div className="col-md-6"><label className="form-label small fw-semibold" htmlFor={`perfil${sfx}`}>Perfil</label>
        <select className="form-select" id={`perfil${sfx}`} name="role" defaultValue={u ? u.perfil : 'encarregado'} onChange={(ev) => setPapel(ev.target.value)}>
          {dados.perfis.map(([chave, rotulo]) => <option value={chave} key={chave}>{rotulo}</option>)}
        </select></div>
      <div className="col-md-6 d-flex align-items-end">
        <div className="form-check">
          <input className="form-check-input" type="checkbox" name="all_clients" value="1" id={`todos${sfx}`} defaultChecked={!!u && u.todos_os_locais} />
          <label className="form-check-label small" htmlFor={`todos${sfx}`}>Todas as operações (inclusive as futuras)</label>
          <div className="form-text">Supervisor, encarregado, ASG e técnico: só as operações da gestão acima na cadeia. A diretoria vê sempre todos.</div>
        </div>
      </div>
      <div className="col-md-6"><label className="form-label small fw-semibold" htmlFor={`sup${sfx}`}>Superior direto</label>
        <select className="form-select" id={`sup${sfx}`} name="superior_id" defaultValue={u && u.superior_id !== null ? String(u.superior_id) : ''}>
          <option value="">Ninguém (topo da cadeia, ou fora dela)</option>
          {superiores.map((s) => (
            <option value={s.id} key={s.id}>{s.nome} — {s.perfil}{s.pendente ? ' (convite pendente)' : ''}</option>
          ))}
        </select>
        <div className="form-text">Gerente › Coordenador › Supervisor › Encarregado e Técnico › ASG. Quem está acima vê as operações de quem está abaixo.{responde && <> <span data-testid={`responde-a-${sfx}`}>{responde}</span></>}</div></div>
      <div className="col-md-6"><label className="form-label small fw-semibold" htmlFor={`cli${sfx}`}>Cliente (só para o perfil Cliente)</label>
        <select className="form-select" id={`cli${sfx}`} name="cliente_id" defaultValue={u && u.cliente_id !== null ? String(u.cliente_id) : ''}>
          <option value="">—</option>
          {dados.clientes.map((k) => <option value={k.id} key={k.id}>{k.nome}</option>)}
        </select></div>
      <div className="col-12"><span className="form-label small fw-semibold d-block">Operações vinculadas (marque uma ou várias)</span>
        <div className="form-text mt-0 mb-1">A pessoa vê e recebe os avisos (chamados, por exemplo) das operações marcadas. Dá para mudar a qualquer momento: abra a pessoa na lista, marque ou desmarque e salve.</div>
        <div className="d-flex flex-wrap gap-2">
          {dados.locais.length ? dados.locais.map((c) => (
            <label className={`border rounded px-2 py-1 small${c.ativo ? '' : ' text-muted'}`} key={c.id}>
              <input type="checkbox" name="clients" value={c.id} defaultChecked={!!u && u.locais.includes(c.id)} /> {c.nome}{!c.ativo && ' (inativo)'}
            </label>
          )) : <span className="small text-muted">Cadastre as operações primeiro.</span>}
        </div></div>
      <div className="col-12"><span className="form-label small fw-semibold d-block">Permissões extras</span>
        {dados.permissoes.map(([chave, rotulo]) => (
          <div className="form-check" key={chave}>
            <input className="form-check-input" type="checkbox" name="permissoes" value={chave} id={`p${chave}${sfx}`} defaultChecked={!!u && u.permissoes.includes(chave)} />
            <label className="form-check-label small" htmlFor={`p${chave}${sfx}`}>{rotulo} <span className="text-muted">(o gestor já tem)</span></label>
          </div>
        ))}
      </div>
    </div>
  );
}

/** A senha do próprio administrador, que "Gerar senha temporária" e
 * "Desligar a segunda etapa" pedem (a mesma conferência da tela antiga). */
function SuaSenha({ id }: { id: string }) {
  return (
    <>
      <label className="form-label small fw-semibold" htmlFor={id}>Sua senha atual</label>
      <input className="form-control form-control-sm mb-2 fc-campo-curto" id={id} name="senha_atual" type="password" autoComplete="current-password" required />
    </>
  );
}

/** A senha temporária no recado, com a senha destacada para copiar. */
function RecadoDaSenha({ senha }: { senha: SenhaNova }) {
  const n = senha.texto.indexOf(senha.senha);
  const antes = n >= 0 ? senha.texto.slice(0, n) : senha.texto;
  const depois = n >= 0 ? senha.texto.slice(n + senha.senha.length) : '';
  return (
    <div className="alert alert-success" role="status">
      {antes}{n >= 0 && <code className="user-select-all">{senha.senha}</code>}{depois}
      <p className="small mb-0 mt-1">Esta senha não aparece de novo depois que você sair desta tela.</p>
    </div>
  );
}

/** "Ver como": o administrador vê o sistema como a pessoa, sem senha
 * temporária. Dois jeitos: só ver (os envios ficam bloqueados) e ver e testar
 * envios (o que for enviado fica em nome dela — por isso pergunta antes). */
function VerComo({ u, ocupado, perguntando, aoPerguntar, aoCancelar, aoEntrar }: {
  u: Pessoa; ocupado: boolean; perguntando: boolean; aoPerguntar: () => void; aoCancelar: () => void;
  aoEntrar: (u: Pessoa, agir: boolean) => void;
}) {
  return (
    <div className="mt-2 mb-2">
      <div className="d-flex flex-wrap gap-2">
        <button className="btn btn-outline-primary btn-sm" type="button" disabled={ocupado}
          aria-label={`Ver como ${u.nome}, só para ver`} onClick={() => aoEntrar(u, false)}>
          <i className="bi bi-eye" aria-hidden="true"></i> Ver como (só ver)
        </button>
        {/* O cliente é somente leitura: não existe "testar envios" em nome dele. */}
        {!u.ver_como_so_ver && (
          <button className="btn btn-outline-secondary btn-sm" type="button" disabled={ocupado || perguntando}
            aria-label={`Ver como ${u.nome} e testar envios`} onClick={aoPerguntar}>
            <i className="bi bi-eye" aria-hidden="true"></i> Ver como e testar envios
          </button>
        )}
      </div>
      {perguntando && (
        <Confirmacao sim="Sim, ver e testar envios" ocupado={ocupado}
          pergunta={<>Ver como {u.nome} e testar envios? Nesse modo, o que você enviar (abrir chamado, concluir tarefa, passar o turno) fica gravado em nome de {u.nome}. Para só olhar as telas, use "Ver como (só ver)".</>}
          aoConfirmar={() => aoEntrar(u, true)} aoCancelar={aoCancelar} />
      )}
      <p className="small text-muted mt-1 mb-0">
        {u.ver_como_so_ver
          ? <>Abre o portal do cliente como {u.nome} vê, <strong>somente para ver</strong>: nada é enviado em nome do cliente, e a senha e a segunda etapa da conta não mudam.</>
          : <>Abre o sistema como {u.nome} vê, sem senha temporária: a senha e a segunda etapa da pessoa não mudam.</>}
        {' '}Uma faixa no alto mostra o modo e o botão para voltar, e cada entrada fica no registro no fim desta tela.
      </p>
    </div>
  );
}

function RegistroVerComo({ linhas }: { linhas: RegistroDoVerComo[] }) {
  return (
    <section className="fc-cartao mt-3" aria-labelledby="tit-registro-ver-como">
      <h2 className="h6 fw-bold" id="tit-registro-ver-como">Registro do "Ver como"</h2>
      <p className="small text-muted">Cada vez que um administrador vê o sistema como outra pessoa fica anotado aqui: quem, como quem, de quando a quando e se podia enviar. As 30 entradas mais recentes.</p>
      {linhas.length ? (
        <div className="table-responsive">
          <table className="table table-sm align-middle mb-0">
            <thead>
              <tr><th scope="col">Entrou</th><th scope="col">Administrador</th><th scope="col">Viu como</th><th scope="col">Modo</th><th scope="col">Saiu</th></tr>
            </thead>
            <tbody>
              {linhas.map((r) => (
                <tr key={r.id}>
                  <td>{r.inicio}</td>
                  <td>{r.admin}</td>
                  <td>{r.pessoa} <span className="text-muted">({r.perfil})</span></td>
                  <td>{r.agir ? `Ver e testar envios · ${r.envios} envio${r.envios === 1 ? '' : 's'}` : 'Só ver'}</td>
                  <td>{r.fim ? `${r.fim}${r.como_terminou ? ` · ${r.como_terminou}` : ''}` : <span className="text-muted">Em andamento, ou a sessão acabou sem a saída</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <p className="small text-muted mb-0">Ninguém usou o "Ver como" ainda.</p>}
    </section>
  );
}

export function Pessoas({ dados, senha, aoGerar }: {
  dados: DadosDasPessoas; senha: SenhaNova | null; aoGerar: (s: SenhaNova) => void;
}) {
  const { submeter, ocupado, aviso } = useFormulario();
  const ir = useIr();
  const [gerando, setGerando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  // A pergunta aberta (uma por vez), na própria tela e junto do botão: gerar
  // a senha de alguém, ou "ver como e testar envios".
  const [pergunta, setPergunta] = useState<
    { de: 'senha'; id: number; form: HTMLFormElement } | { de: 'agir'; id: number } | null>(null);
  // Cadastrar e "Gerar senha temporária": a resposta traz a senha, que fica
  // nesta tela; a recusa volta à tela com o recado, como a antiga.
  const comSenha = (url: string, form: HTMLFormElement, depois?: () => void) => {
    if (gerando) return;
    setGerando(true);
    setErro(null);
    enviar(url, new FormData(form)).then(({ ok, dados: r }) => {
      setGerando(false);
      setPergunta(null);
      const s = (r as { senha?: SenhaNova }).senha;
      if (ok && s) {
        if (depois) depois();
        aoGerar({ texto: s.texto, senha: s.senha });
        window.scrollTo(0, 0);
        return;
      }
      if (r.destino) { ir(r.destino, r.recados); return; }
      setErro(r.error || 'Algo deu errado. Tente de novo.');
      window.scrollTo(0, 0);
    });
  };
  const cadastrar = (ev: React.FormEvent<HTMLFormElement>) => {
    ev.preventDefault();
    const form = ev.currentTarget;
    comSenha(`${API}/usuarios`, form, () => {
      form.reset();
      const detalhes = form.closest('details');
      if (detalhes) detalhes.open = false;
    });
  };
  // "Ver como": entra e a página recarrega já como a pessoa (o menu dela).
  const [entrando, setEntrando] = useState(false);
  // A busca só esconde as linhas (``hidden``): a pessoa aberta, com o que já
  // foi digitado no formulário dela, continua como estava.
  const [busca, setBusca] = useState('');
  const achadas = dados.pessoas.filter((u) => achaPessoa(u, busca)).length;
  const verComo = (u: Pessoa, agir: boolean) => {
    if (entrando) return;
    setEntrando(true);
    setErro(null);
    trocarDePessoa(`${API}/usuarios/${u.id}/ver-como`, agir ? { agir: '1' } : {}).then((falha) => {
      if (!falha) return;
      setEntrando(false);
      setPergunta(null);
      setErro(falha);
      window.scrollTo(0, 0);
    });
  };
  // O envio do formulário só abre a pergunta; quem gera é o "Sim".
  const gerar = (u: Pessoa) => (ev: React.FormEvent<HTMLFormElement>) => {
    ev.preventDefault();
    setPergunta({ de: 'senha', id: u.id, form: ev.currentTarget });
  };
  return (
    <div data-tela-pronta="pessoas">
      <RecadosDoEnvio />{aviso}
      {erro && <Recados servidor={[{ tipo: 'danger', texto: erro }]} key={erro} />}
      {senha && <RecadoDaSenha senha={senha} />}
      <h1 className="fc-titulo">Pessoas</h1>
      <p className="fc-sub">Quem entra no sistema, com que perfil, abaixo de quem e em quais operações. Ninguém é apagado: desative quem saiu, e o histórico continua com o nome certo. Para conferir o que uma pessoa da equipe vê, abra a pessoa e use "Ver como" — não precisa de senha temporária.</p>

      <details className="fc-cartao mb-3">
        <summary className="fw-bold">Cadastrar pessoa</summary>
        <form method="post" className="mt-3" onSubmit={cadastrar} autoComplete="off">
          <CamposDaPessoa dados={dados} u={null} />
          <button className="btn btn-primary fw-bold mt-3" type="submit" disabled={gerando}>Cadastrar</button>
          <span className="small text-muted ms-2">O sistema gera uma senha temporária; no primeiro acesso a pessoa escolhe a dela.</span>
        </form>
      </details>

      {dados.pessoas.length > 0 && (
        <div className="d-flex flex-wrap gap-2 align-items-center mb-2" role="search">
          <label className="form-label small fw-semibold mb-0" htmlFor="busca-pessoas">Buscar pessoa</label>
          <input className="form-control w-auto flex-grow-1" type="search" id="busca-pessoas" value={busca}
            onChange={(ev) => setBusca(ev.target.value)} placeholder="Nome, e-mail, perfil ou operação" maxLength={100} autoComplete="off" />
          <span className="small text-muted" role="status" data-testid="pessoas-achadas">
            {busca.trim() ? `${achadas} de ${dados.pessoas.length} pessoa(s)` : `${dados.pessoas.length} pessoa(s)`}</span>
        </div>
      )}
      <div className="fc-cartao p-0">
        {dados.pessoas.length > 0 && achadas === 0 && <div className="fc-vazio" data-testid="pessoas-sem-resultado">Nenhuma pessoa com “{busca.trim()}”. Confira a grafia ou busque por outro dado: nome, e-mail, perfil ou operação.</div>}
        {dados.pessoas.length ? dados.pessoas.map((u) => (
          <details className="border-bottom px-3 py-2" key={u.id} hidden={!achaPessoa(u, busca)} data-testid={`pessoa-${u.id}`}>
            <summary className="d-flex flex-wrap gap-2 align-items-center">
              <strong>{u.nome}</strong>
              <span className="badge text-bg-light">{u.perfil_rotulo}</span>
              {!u.ativo && <span className="badge text-bg-secondary">inativo</span>}
              {u.convite_pendente && <span className="badge text-bg-warning" title="A pessoa ainda não aceitou o convite (não criou a senha). Já pode ser responsável, superior de alguém e vista pelo Ver como.">convite pendente</span>}
              <span className="small text-muted">{u.email}</span>
              {u.segunda_etapa && <span className="badge text-bg-success" title="Segunda etapa ativada"><i className="bi bi-shield-check"></i> 2 etapas</span>}
              <span className="small text-muted ms-auto">{u.alcance}</span>
            </summary>
            {u.cadeia.length > 0 && (
              <p className="small text-muted mt-2 mb-0">Cadeia: {u.cadeia.map((p) => `${p.nome} (${p.perfil}) › `).join('')}{u.nome}</p>
            )}
            <p className="small text-muted mt-2 mb-0">Operações vinculadas: {u.locais_nomes.length ? u.locais_nomes.join(', ') : 'nenhuma marcada'}{u.todos_os_locais && ' (e a caixa "Todas as operações" está marcada)'}</p>
            <form method="post" className="mt-3" onSubmit={submeter(`${API}/usuarios/${u.id}`)} autoComplete="off">
              <CamposDaPessoa dados={dados} u={u} />
              <div className="form-check mt-2"><input className="form-check-input" type="checkbox" name="is_active" value="1" id={`ativo${u.id}`} defaultChecked={u.ativo} />
                <label className="form-check-label small" htmlFor={`ativo${u.id}`}>Ativo (desmarque para bloquear o acesso)</label></div>
              <button className="btn btn-primary btn-sm fw-bold mt-2" type="submit" disabled={ocupado}>Salvar</button>
            </form>
            {u.propria ? (
              <p className="small text-muted mt-2 mb-2">Para mudar a sua própria senha, use <Ir href="/novo/trocar-senha">Trocar senha</Ir>.</p>
            ) : (
              <form method="post" className="mt-2 mb-2" onSubmit={gerar(u)} autoComplete="off">
                <SuaSenha id={`senhaNova${u.id}`} />
                <button className="btn btn-outline-secondary btn-sm" type="submit" disabled={gerando}><i className="bi bi-key"></i> Gerar senha temporária</button>
                {pergunta?.de === 'senha' && pergunta.id === u.id && (
                  <Confirmacao pergunta={`Gerar uma senha temporária nova para ${u.nome}? A atual deixa de valer.`}
                    sim="Sim, gerar a senha" ocupado={gerando} aoCancelar={() => setPergunta(null)}
                    aoConfirmar={() => comSenha(`${API}/usuarios/${u.id}/nova-senha`, pergunta.form)} />
                )}
              </form>
            )}
            {u.segunda_etapa && (
              <form method="post" className="mb-2" onSubmit={submeter(`${API}/usuarios/${u.id}/desligar-codigo`)} autoComplete="off">
                <SuaSenha id={`senhaCodigo${u.id}`} />
                <button className="btn btn-outline-secondary btn-sm" type="submit" disabled={ocupado}><i className="bi bi-shield-x"></i> Desligar a segunda etapa (perdeu o celular)</button>
              </form>
            )}
            {u.pode_ver_como && (
              <VerComo u={u} ocupado={entrando} aoEntrar={verComo}
                perguntando={pergunta?.de === 'agir' && pergunta.id === u.id}
                aoPerguntar={() => setPergunta({ de: 'agir', id: u.id })} aoCancelar={() => setPergunta(null)} />
            )}
          </details>
        )) : <div className="fc-vazio">Nenhuma pessoa cadastrada.</div>}
      </div>

      <RegistroVerComo linhas={dados.ver_como} />
    </div>
  );
}

// ── Operações ───────────────────────────────────────────────────────────────

function CamposDoLocal({ dados, c }: { dados: DadosDosLocais; c: Local | null }) {
  const sfx = c ? String(c.id) : 'novo';
  const [cliente, setCliente] = useState(c && c.cliente_id !== null ? String(c.cliente_id) : '');
  const doCliente = dados.clientes.find((k) => String(k.id) === cliente);
  return (
    <div className="row g-2">
      <div className="col-md-6"><label className="form-label small fw-semibold" htmlFor={`lnome${sfx}`}>Nome da operação</label>
        <input className="form-control" id={`lnome${sfx}`} name="name" defaultValue={c ? c.nome : ''} required maxLength={120} placeholder="Ex.: GL — Armazém 1 (Simões Filho)" /></div>
      <div className="col-md-3"><label className="form-label small fw-semibold" htmlFor={`lcc${sfx}`}>Subcentro de custo</label>
        <input className="form-control" id={`lcc${sfx}`} name="cost_center" defaultValue={c ? c.centro_de_custo : ''} maxLength={50} /></div>
      <div className="col-md-3"><label className="form-label small fw-semibold" htmlFor={`lresp${sfx}`}>Gestor responsável</label>
        <select className="form-select" id={`lresp${sfx}`} name="responsible_user_id" defaultValue={c && c.responsavel_id !== null ? String(c.responsavel_id) : ''}>
          <option value="">—</option>
          {dados.gestores.map((g) => <option value={g.id} key={g.id}>{g.nome}{g.pendente ? ' (convite pendente)' : ''}</option>)}
        </select></div>
      <div className="col-md-6"><label className="form-label small fw-semibold" htmlFor={`lcli${sfx}`}>Cliente</label>
        <select className="form-select" id={`lcli${sfx}`} name="contratante_id" value={cliente} onChange={(ev) => setCliente(ev.target.value)}>
          <option value="">Sem cliente ligado</option>
          {dados.clientes.filter((k) => k.ativo || (c && c.cliente_id === k.id)).map((k) => (
            <option value={k.id} key={k.id}>{k.nome}</option>
          ))}
        </select></div>
      {doCliente && (
        <div className="col-md-6"><CampoContrato key={doCliente.id} id={`lctt${sfx}`} contratos={doCliente.contratos || []}
          atual={c && c.cliente_id === doCliente.id ? { id: c.contrato_id ?? null, nome: c.contrato ?? null } : null} /></div>
      )}
      <div className="col-md-6"><label className="form-label small fw-semibold" htmlFor={`lest${sfx}`}>Estado</label>
        <select className="form-select" id={`lest${sfx}`} name="estado_id" defaultValue={c && c.estado_id !== null ? String(c.estado_id) : ''}>
          <option value="">—</option>
          {dados.estados.map((e) => (
            <option value={e.id} key={e.id}>{e.nome}</option>
          ))}
        </select></div>
      <div className="col-12"><label className="form-label small fw-semibold" htmlFor={`lend${sfx}`}>Endereço</label>
        <input className="form-control" id={`lend${sfx}`} name="endereco" defaultValue={c ? c.endereco : ''} maxLength={255} /></div>
      <div className="col-md-4"><label className="form-label small fw-semibold" htmlFor={`lvc${sfx}`}>Custo de referência de uma cobertura (R$)</label>
        <input className="form-control" id={`lvc${sfx}`} name="valor_cobertura" inputMode="decimal" maxLength={20} defaultValue={c ? c.valor_cobertura || '' : ''} placeholder="Opcional. Ex.: 180,00" autoComplete="off" /></div>
      <div className="col-12"><CaixaDeTeste id={`lteste${sfx}`} marcada={c?.de_teste_marcada} rotulo="Operação de teste" /></div>
    </div>
  );
}

export function Locais({ dados }: { dados: DadosDosLocais }) {
  const { submeter, ocupado, aviso } = useFormulario();
  const { busca, setBusca, achados, buscando } = useBusca(dados.locais,
    (c) => [c.nome, c.cliente, c.contrato, c.estado, c.centro_de_custo, c.responsavel]);
  return (
    <div data-tela-pronta="locais">
      <RecadosDoEnvio />{aviso}
      <h1 className="fc-titulo">Operações</h1>
      <p className="fc-sub">Cliente › Contrato › Operação: cada operação é uma frente de serviço de um contrato, num estado, com o seu subcentro de custo. A estrutura (setores, ambientes e pontos com QR) fica em "Estrutura"; áreas e turnos, na Passagem de Turno.</p>
      {!dados.clientes.length && (
        <div className="alert alert-info small">Para ligar as operações a um cliente, cadastre antes a <Ir href={dados.links.empresas}>empresa</Ir> e o <Ir href={dados.links.clientes}>cliente</Ir>. Os 27 <Ir href={dados.links.estados}>estados</Ir> já estão na lista.</div>
      )}

      <details className="fc-cartao mb-3" open={!dados.locais.length || undefined}>
        <summary className="fw-bold">Cadastrar operação</summary>
        <form method="post" className="mt-3" onSubmit={submeter(`${API}/contratos`)}>
          <CamposDoLocal dados={dados} c={null} />
          <button className="btn btn-primary fw-bold mt-3" type="submit" disabled={ocupado}>Cadastrar</button>
        </form>
      </details>

      <CampoBusca id="busca-operacoes" rotulo="Buscar operação" dica="Nome, cliente, contrato ou responsável"
        busca={busca} aoMudar={setBusca} achados={achados.length} total={dados.locais.length} um="operação" varios="operações" />
      <div className="fc-cartao p-0">
        {buscando && !achados.length && <SemResultado busca={busca} dica="nome, cliente, contrato ou responsável" />}
        {dados.locais.length ? achados.map((c) => (
          <details className="border-bottom px-3 py-2" key={c.id}>
            <summary className="d-flex flex-wrap gap-2 align-items-center">
              <strong>{c.nome}</strong>
              {c.cliente && <span className="small">{c.cliente}</span>}
              {c.contrato && c.contrato !== c.cliente && <span className="small">{c.contrato}</span>}
              <SeloDeTeste selo={c.selo_de_teste} />
              {c.pessoas !== undefined && <span className="small text-muted">{plural(c.pessoas, 'pessoa na equipe', 'pessoas na equipe', 'ninguém na equipe')}</span>}
              {c.estado && <span className="badge text-bg-light">{c.estado}</span>}
              {c.centro_de_custo && <span className="small text-muted">CC {c.centro_de_custo}</span>}
              {!c.ativo && <span className="badge text-bg-secondary">inativo</span>}
              <span className="small text-muted ms-auto">{c.responsavel ? `${c.responsavel}${c.responsavel_ativo === false ? ' (inativo: escolha outro)' : ''}` : 'sem gestor responsável'}</span>
            </summary>
            <form method="post" className="mt-3 mb-2" onSubmit={submeter(`${API}/contratos/${c.id}`)}>
              <CamposDoLocal dados={dados} c={c} />
              <div className="form-check mt-2"><input className="form-check-input" type="checkbox" name="is_active" value="1" id={`cativo${c.id}`} defaultChecked={c.ativo} />
                <label className="form-check-label small" htmlFor={`cativo${c.id}`}>Ativo</label></div>
              <div className="d-flex flex-wrap gap-2 mt-2">
                <button className="btn btn-primary btn-sm fw-bold" type="submit" disabled={ocupado}>Salvar</button>
                <Ir className="btn btn-outline-secondary btn-sm" href={c.links.estrutura}><i className="bi bi-diagram-3"></i> Estrutura (setores, ambientes, QR)</Ir>
                <Ir className="btn btn-outline-secondary btn-sm" href={c.links.passagem}><i className="bi bi-gear"></i> Configurar a passagem de turno</Ir>
              </div>
            </form>
          </details>
        )) : <div className="fc-vazio">Nenhuma operação ainda.</div>}
      </div>
    </div>
  );
}
