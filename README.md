# Empleo Cantabria

Portal personal de ofertas de empleo en Cantabria para perfiles de administrativo, auxiliar administrativo, recepción, secretaría, back office, gestión documental, grabación de datos y salud ambiental.

- **Web:** carpeta `docs/` publicada con GitHub Pages. Se usa sin registro, solo con el enlace.
- **Checklist (CV enviado / he optado / notas):** se guarda en Supabase (tablas `estado` y `perfil`).
- **Actualización diaria:** `.github/workflows/actualizar.yml` ejecuta `scripts/actualizar.py` cada mañana y actualiza `docs/ofertas.json`. Se puede lanzar a mano desde la pestaña *Actions* → *Actualizar ofertas* → *Run workflow*.
- **Fuentes:** InfoJobs (listados públicos), EMCAN – Servicio Cántabro de Empleo y BOE (convocatorias de ayuntamientos de Cantabria).

Autor: David Vallejo Pérez (david.vallejoperez@emeal.nttdata.com)
