// O botão "Instalar o aplicativo" da página /app/instalar (teste 360-3).
//
// UM botão, com o mesmo nome e no mesmo lugar no Android e no iPhone — antes a
// página só tinha dois roteiros de texto, e cada aparelho pedia um caminho
// diferente pelos menus do navegador.
//
// * Android (Chrome) e computador: o navegador avisa que a página pode ser
//   instalada (``beforeinstallprompt``). O aviso é guardado e o botão abre a
//   instalação do próprio navegador.
// * iPhone e iPad: o Safari não deixa nenhuma página abrir a instalação — só
//   a pessoa, pelo botão de compartilhar. O botão então mostra o roteiro do
//   iPhone, destacado, logo abaixo.
// * Navegador que não avisou (o Chrome que já recusou, outro navegador): o
//   botão mostra o roteiro do aparelho, em vez de não fazer nada.
// * Já instalado (aberto pelo ícone): o botão diz isso.
//
// Arquivo estático, sem script embutido: a política da página (CSP) só aceita
// script do próprio servidor. Sem JavaScript o botão é um link para os
// roteiros (``href="#como-instalar"``).
(function () {
  var botao = document.querySelector('[data-instalar-app]');
  if (!botao) return;
  var recado = document.querySelector('[data-instalar-recado]');
  var pedido = null;      // o aviso do navegador, guardado até o toque

  function aparelho() {
    var ua = navigator.userAgent || '';
    // O iPad novo se apresenta como "Macintosh": a tela de toque o entrega.
    if (/iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1)) return 'iphone';
    if (/Android/.test(ua)) return 'android';
    return 'outro';
  }

  function instalado() {
    return (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches) ||
      navigator.standalone === true;
  }

  function dizer(texto) {
    if (recado) recado.textContent = texto;
  }

  function mostrarPassos(qual) {
    var alvo = document.querySelector('[data-passos="' + qual + '"]') ||
      document.getElementById('como-instalar');
    Array.prototype.forEach.call(document.querySelectorAll('[data-passos]'), function (el) {
      el.classList.toggle('fc-passos-meu', el === alvo);
    });
    if (alvo && alvo.scrollIntoView) alvo.scrollIntoView({ block: 'center' });
  }

  function jaInstalado(texto) {
    botao.classList.add('disabled');
    botao.setAttribute('aria-disabled', 'true');
    botao.setAttribute('data-instalado', '1');
    botao.textContent = 'Aplicativo já instalado';
    dizer(texto || 'O aplicativo já está instalado neste aparelho: procure o ícone na tela do celular.');
  }

  document.documentElement.setAttribute('data-aparelho', aparelho());
  if (instalado()) jaInstalado();

  window.addEventListener('beforeinstallprompt', function (ev) {
    ev.preventDefault();          // sem a faixa do navegador: quem abre é o botão
    pedido = ev;
    botao.setAttribute('data-pronto', '1');
  });

  window.addEventListener('appinstalled', function () {
    pedido = null;
    jaInstalado('Aplicativo instalado. O ícone já está na tela do celular.');
  });

  botao.addEventListener('click', function (ev) {
    ev.preventDefault();
    if (botao.getAttribute('data-instalado')) return;
    if (pedido) {
      var p = pedido;
      pedido = null;              // o aviso do navegador só vale uma vez
      botao.removeAttribute('data-pronto');
      p.prompt();
      Promise.resolve(p.userChoice).then(function (r) {
        dizer(r && r.outcome === 'accepted'
          ? 'Instalando… o ícone vai aparecer na tela do celular.'
          : 'Instalação cancelada. Toque no botão de novo quando quiser — ou siga os passos abaixo.');
      }).catch(function () {});
      return;
    }
    var qual = aparelho();
    if (qual === 'iphone') {
      dizer('No iPhone a instalação é pelo Safari, em três toques. Siga os passos do iPhone, destacados abaixo.');
    } else if (qual === 'android') {
      dizer('Este navegador não abriu a instalação sozinho. Siga os passos do Android, destacados abaixo (pelo Chrome).');
    } else {
      dizer('Abra esta página no celular para instalar. Os passos de cada aparelho estão abaixo.');
    }
    mostrarPassos(qual);
  });
})();
