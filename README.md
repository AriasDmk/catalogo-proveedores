# Catálogo de proveedores

Página: **https://ariasdmk.github.io/catalogo-proveedores/**

Catálogo de proveedores fácil de usar desde el celular: se escribe lo que se necesita
("manguera para agua") y aparece quién lo vende, con botones de Llamar, Cómo llegar y Correo.

## Cómo funciona

```
Hoja de Google (base de datos)  →  GitHub Actions (cada hora)  →  GitHub Pages (página estática)
```

- **Base de datos:** la hoja de Google
  [Catálogo de proveedores (base de datos)](https://docs.google.com/spreadsheets/d/1lq-iFvICCYBWhK86JcvNRqCCRCLUo-xUpgsSVt_aPEM/edit),
  pestaña **Proveedores**. Está compartida como "cualquier persona con el enlace: lector"
  para que la acción la pueda leer sin claves. La pestaña **Instrucciones** explica cada columna.
- **Construcción:** `scripts/construir.py` (solo biblioteca estándar de Python) descarga la
  pestaña como CSV y genera `_site/`. Si la hoja no responde, no tiene la columna `nombre` o
  queda sin proveedores, **no publica** y sigue en línea la última versión buena.
- **Publicación:** `.github/workflows/publicar.yml` corre cada hora, con cada push y a mano.
- **Respaldo:** cada vez que los datos cambian, la acción guarda una copia en
  `datos/proveedores.json`, con historial en git.

## Pensada para personas y para LLM

El HTML ya trae todos los proveedores escritos: no hace falta JavaScript para leerlo. Por
eso cualquier LLM que abra el enlace entiende el catálogo. Además hay:

| Archivo | Para qué |
|---|---|
| `llms.txt` | Todo el catálogo en texto plano, con instrucciones para asistentes de IA |
| `proveedores.json` | Los mismos datos en JSON |
| `proveedores.csv` | Los mismos datos en CSV |
| JSON-LD en `index.html` | `schema.org/LocalBusiness` por proveedor |

El buscador (`sitio/app.js`) solo filtra lo que ya está en la página: ignora tildes,
mayúsculas, plurales y palabras como "para" o "necesito", y resalta el producto que coincide.

## Agregar o cambiar un proveedor

1. Editar la hoja (una fila por proveedor; para ocultar uno, `activo` = `no`).
2. Fotos: subirlas a `fotos/` y poner el nombre del archivo en la columna `fotos`
   (o un enlace `https://`).
3. La página se actualiza sola en menos de una hora. Para verla ya:
   `gh workflow run publicar.yml -R AriasDmk/catalogo-proveedores`.

**Todo lo que está en la hoja se publica en internet:** sin datos personales, precios
internos ni compras.

## Probar en local

```
python scripts/construir.py                 # lee la hoja
python scripts/construir.py --csv datos.csv # o un CSV local
python -m http.server 8765 -d _site
```

## Mantenimiento

GitHub desactiva las acciones programadas de un repositorio público después de 60 días sin
actividad en git. Cada cambio de datos deja un commit, pero si la hoja no cambia en ese
tiempo, GitHub avisa por correo antes de apagarla. Se reactiva en Actions > Publicar catálogo >
Enable workflow, o con `gh workflow enable publicar.yml -R AriasDmk/catalogo-proveedores`.
