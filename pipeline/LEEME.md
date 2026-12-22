# Actualizacion diaria del dashboard

Cada dia GitHub Actions lee el Google Sheet "ERS Dashboard", recalcula las tablas (kpi, pace, segments, season, winter, monthly, meta) y las sube a Supabase (tabla `datasets`).
La pagina `index.html` solo lee esas tablas.

Secretos necesarios (Settings > Secrets and variables > Actions):
- GOOGLE_SA_JSON: contenido completo del archivo JSON de la cuenta de servicio de Google.
- SHEET_ID: el texto entre /d/ y /edit en el enlace del Google Sheet.
- SUPABASE_URL: https://xxxx.supabase.co
- SUPABASE_SERVICE_KEY: la "Secret key" de Supabase. Nunca va en el codigo ni en index.html.

Para correrlo a mano: pestana Actions > Daily data refresh > Run workflow.
Si falla, GitHub envia un correo. Causas comunes: cambiaron nombres de pestanas o columnas del Sheet, o la hoja ya no esta compartida con la cuenta de servicio.
Prueba local con un Excel: python build_datasets.py --xlsx ERS.xlsx --out salida

Nota: GitHub pausa los flujos programados tras 60 dias sin actividad en el repositorio. Si pasa, entra a Actions y pulsa "Enable workflow".
Cada enero hay que revisar el script y la pagina: estan escritos para comparar 2026 contra 2025 y 2024.
