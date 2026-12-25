# fiscaext-fuentes

Listas públicas que usa FiscaEXT. Un robot de GitHub revisa la página de la DIAN de lunes a viernes a las 6:17 a. m. y publica solo lo que cambió.

**Aquí solo van datos públicos.** Nunca casos, expedientes ni datos de contribuyentes investigados.

| Archivo en `datos/` | Contenido | Origen |
|---|---|---|
| `proveedores_ficticios.csv` | Proveedores ficticios | PDF de la DIAN |
| `proveedores_complemento.csv` | Proveedores que no figuran en el PDF de la DIAN (`ESTADO` = `COMPLEMENTO`) | Lista de FiscaHUB, a mano |
| `contadores_sancionados.csv` | Contadores sancionados por la DIAN y la JCC | PDF de la DIAN |
| `autorretenedores_renta.csv` | Autorretenedores de renta | PDF de la DIAN |
| `tasa_mora.csv` | Tasa de interés moratorio por periodo | PDF de la DIAN |
| `festivos.csv` | Festivos 2024-2035 y Día Cívico (`TIPO`) | Calculado desde la norma |
| `uvt.csv` | UVT por año y su resolución | Se agrega a mano en `robot/uvt.csv` cuando sale la resolución definitiva |
| `manifiesto.csv` | Huella SHA-256, registros y origen de cada lista | |
| `version.txt` | Fecha y hora UTC del último cambio | |

En `proveedores_ficticios.csv`, `ESTADO` separa los `VIGENTE` de los `LEVANTADO`, a quienes la DIAN les levantó la declaratoria.

En `tasa_mora.csv`, `TIPO` separa la tasa `ORDINARIA` de la `TRANSITORIA` del 50 % (Ley 2277 de 2022, art. 91), que solo aplicó a pagos hechos hasta el 30 de junio de 2023. De enero a junio de 2023 la DIAN publica solo la transitoria; la ordinaria se calcula como el doble. Hay tres fechas corregidas, anotadas en `OBSERVACIONES`.

Formato: CSV en UTF-8 con BOM, separado por `;`, fechas `aaaa-mm-dd` y decimales con punto.

Si una lista no pasa la validación, se conserva la anterior y la ejecución queda en rojo en la pestaña **Actions**.
