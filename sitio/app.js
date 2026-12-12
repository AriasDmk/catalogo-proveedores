/* Buscador del catálogo. La página ya trae todos los proveedores en el HTML;
   esto solo filtra. Sin JavaScript se ve la lista completa. */
(function () {
  'use strict';

  var VACIAS = new Set(('a al con como de del donde el en es hay la las lo los me mi o para por ' +
    'que se sin su un una unos unas y algo tipo necesito necesitamos busco buscar quiero ' +
    'comprar compro consigo conseguir venden vende vendan quien quienes').split(' '));

  // Igual que normalizar() en construir.py: minúsculas y sin tildes.
  function normalizar(texto) {
    return (texto || '').normalize('NFD').replace(/[̀-ͯ]/g, '')
      .toLowerCase().replace(/\s+/g, ' ').trim();
  }

  // Singular aproximado: "acoples" -> "acopl", "mangueras" -> "manguera".
  function raiz(p) {
    if (p.length > 4 && /[^aeiou]es$/.test(p)) return p.slice(0, -2);
    if (p.length > 3 && p.charAt(p.length - 1) === 's') return p.slice(0, -1);
    return p;
  }

  function palabras(consulta) {
    return normalizar(consulta).split(/[^a-z0-9]+/)
      .filter(function (p) { return (p.length > 1 || /\d/.test(p)) && !VACIAS.has(p); })
      .map(raiz);
  }

  var campo = document.getElementById('q');
  var limpiar = document.querySelector('.limpiar');
  var chips = Array.prototype.slice.call(document.querySelectorAll('.chip'));
  var tarjetas = Array.prototype.slice.call(document.querySelectorAll('.proveedor'));
  var conteo = document.querySelector('.conteo');
  var parcial = document.querySelector('.aviso-parcial');
  var vacio = document.querySelector('.vacio');
  var categoria = '';

  if (!campo || !tarjetas.length || !vacio) return;

  // Mensajes que solo tienen sentido al buscar: se crean aquí y no van en el HTML,
  // para que quien lea la página sin JavaScript (por ejemplo un LLM) no los tome como datos.
  parcial.textContent = 'Ningún proveedor tiene todo eso junto. Estos tienen parte de lo que buscas.';
  vacio.innerHTML = '<p class="vacio-titulo">No encontré <q data-texto></q>.</p>' +
    '<p>Prueba con una palabra más simple, como «manguera» o «abrazadera».</p>' +
    '<button type="button" class="boton" data-reiniciar><span class="boton-texto">' +
    '<span>Ver todos los proveedores</span></span></button>';
  var textoVacio = vacio.querySelector('[data-texto]');

  function contar(n) {
    return n === 0 ? 'Ningún proveedor' : n === 1 ? '1 proveedor' : n + ' proveedores';
  }

  function aplicar() {
    var consulta = campo.value;
    var ps = palabras(consulta);

    tarjetas.forEach(function (t) {
      var enCategoria = !categoria || t.dataset.cats.indexOf('|' + categoria + '|') !== -1;
      var texto = t.dataset.buscar;
      t._aciertos = enCategoria
        ? ps.filter(function (p) { return texto.indexOf(p) !== -1; }).length
        : -1;
    });

    var hayCompletos = ps.length > 0 && tarjetas.some(function (t) {
      return t._aciertos === ps.length;
    });

    var visibles = 0;
    tarjetas.forEach(function (t) {
      var mostrar = t._aciertos >= 0 &&
        (!ps.length || (hayCompletos ? t._aciertos === ps.length : t._aciertos > 0));
      t.hidden = !mostrar;
      if (mostrar) visibles++;
      // Resalta los productos que más palabras de la búsqueda tienen.
      var items = Array.prototype.slice.call(t.querySelectorAll('.productos li'));
      var aciertos = items.map(function (li) {
        return ps.filter(function (p) { return li.dataset.buscar.indexOf(p) !== -1; }).length;
      });
      var mejor = Math.max.apply(null, aciertos.concat(0));
      items.forEach(function (li, i) {
        li.classList.toggle('coincide', mejor > 0 && aciertos[i] === mejor);
      });
    });

    conteo.textContent = contar(visibles);
    parcial.hidden = !(ps.length && !hayCompletos && visibles > 0);
    vacio.hidden = visibles > 0;
    if (textoVacio) {
      var chip = chips.filter(function (c) { return c.dataset.cat === categoria; })[0];
      textoVacio.textContent = consulta.trim() ||
        (chip ? chip.textContent.trim().toLowerCase() : '');
    }
    limpiar.hidden = !consulta;

    var url = new URL(window.location.href);
    if (consulta.trim()) url.searchParams.set('q', consulta.trim());
    else url.searchParams.delete('q');
    window.history.replaceState(null, '', url);
  }

  function elegir(cat) {
    categoria = cat;
    chips.forEach(function (c) {
      c.setAttribute('aria-pressed', String(c.dataset.cat === cat));
    });
    aplicar();
  }

  campo.addEventListener('input', aplicar);
  campo.addEventListener('keydown', function (ev) {
    if (ev.key === 'Escape' && campo.value) { campo.value = ''; aplicar(); }
  });
  campo.form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    campo.blur(); // cierra el teclado del celular y deja ver los resultados
  });
  limpiar.addEventListener('click', function () {
    campo.value = '';
    aplicar();
    campo.focus();
  });
  chips.forEach(function (c) {
    c.addEventListener('click', function () { elegir(c.dataset.cat); });
  });
  var reiniciar = document.querySelector('[data-reiniciar]');
  if (reiniciar) {
    reiniciar.addEventListener('click', function () {
      campo.value = '';
      elegir('');
      campo.focus();
    });
  }

  var inicial = new URL(window.location.href).searchParams.get('q');
  if (inicial) { campo.value = inicial; aplicar(); }
})();
