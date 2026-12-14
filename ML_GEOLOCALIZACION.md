# Modelo local de sugerencias geograficas

Este proceso conserva los datos originales y crea archivos separados para revision.
No incorpora coordenadas automaticamente. Primero aprende a distinguir entre
`GEOLOCALIZABLE` y `LLAMAR_AL_VECINO`. Solamente intenta sugerir coordenadas para
los casos clasificados como geolocalizables.

## Ejecutar

Desde la carpeta del proyecto:

```powershell
python src\ml_geolocation.py `
  --source-csv ..\outputs\reclamos_hidricos_geolocalizados_copia.csv `
  --unresolved-csv ..\outputs\reclamos_faltantes_sin_ubicacion.csv `
  --call-csv ..\outputs\reclamos_para_llamar_vecino.csv `
  --output-dir ..\outputs\ml_geolocalizacion_2026-06-06
```

## Archivos principales

- `tickets_corregidos_manualmente.csv`: copia de ejemplos confirmados.
- `tickets_para_llamar_vecino.csv`: copia de casos que requieren precision.
- `clasificacion_ml_pendientes.csv`: decision y probabilidad para cada pendiente.
- `nuevos_para_llamar_vecino_ml.csv`: nuevos casos similares a los llamados conocidos.
- `revisar_posible_llamada_ml.csv`: casos ambiguos que no deben geolocalizarse todavia.
- `geolocalizables_para_intentar_ml.csv`: casos habilitados para intentar coordenadas.
- `predicciones_ml_revision.csv`: todas las sugerencias con confianza y vecinos de referencia.
- `predicciones_ml_alta_confianza.csv`: subconjunto prioritario para revisar en el mapa.
- `predicciones_ml_revision.kmz`: puntos sugeridos, separados de la base oficial.
- `modelo_geolocalizacion.joblib`: modelo entrenado.
- `reporte_modelo.json`: cantidades y validacion.

## Criterio

El primer modelo usa los casos conocidos para llamar como ejemplos positivos y los
tickets geolocalizados como ejemplos negativos. Analiza solamente la direccion y la
descripcion originales. No usa notas ni el campo de llamada como entrada. Produce
tres estados: `LLAMAR_AL_VECINO`, `REVISAR_POSIBLE_LLAMADA` y `GEOLOCALIZABLE`.

El segundo modelo usa similitud de texto entre direccion, descripcion, problema y
direccion corregida. Calcula la coordenada con vecinos geograficos parecidos y asigna
confianza segun similitud, dispersion y presencia de ejemplos manuales.

Solo las sugerencias `ALTA` deben pasar a una revision visual prioritaria. Las
sugerencias `MEDIA` y `BAJA` no deben incorporarse sin verificar calle, altura,
interseccion o barrio.
