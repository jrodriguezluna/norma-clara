const REPO_URL = "https://github.com/jrodriguezluna/norma-clara";

function GithubIcon() {
  return (
    <svg viewBox="0 0 16 16" width="18" height="18" fill="currentColor" aria-hidden="true">
      <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82a7.6 7.6 0 0 1 4 0c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z" />
    </svg>
  );
}

const linkCls = "underline decoration-linea underline-offset-4 hover:decoration-tinta";

export function Footer() {
  return (
    <footer className="mt-16 border-t-[3px] border-tinta pt-5 text-sm text-grafito">
      <div className="grid gap-3 md:grid-cols-2 md:gap-8">
        <p>
          Norma Clara resume cambios en normas oficiales en lenguaje simple. No es asesoría legal: revisa siempre el
          documento original antes de decidir.
        </p>
        <p>
          Los documentos vienen de sitios oficiales del Estado. Lo importado del historial se marca como tal y ninguna
          acción sale sin la aprobación de una persona.
        </p>
      </div>
      <div className="mt-5 flex flex-col gap-2 border-t border-linea pt-4 sm:flex-row sm:items-center sm:justify-between">
        <span>
          © {new Date().getFullYear()} Norma Clara ·{" "}
          <a href={`${REPO_URL}/blob/main/LICENSE`} className={linkCls} target="_blank" rel="noopener noreferrer">
            Licencia AGPL-3.0
          </a>
        </span>
        <span className="flex items-center gap-5">
          <a href={`${REPO_URL}/issues`} className={linkCls} target="_blank" rel="noopener noreferrer">
            Reportar un error
          </a>
          <a
            href={REPO_URL}
            className="inline-flex items-center gap-1.5 text-tinta hover:underline"
            target="_blank"
            rel="noopener noreferrer"
          >
            <GithubIcon />
            Código en GitHub
          </a>
        </span>
      </div>
    </footer>
  );
}
