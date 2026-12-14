import type { ReactNode } from "react";

export function Sheet({
  children,
  className = "",
  stacked = false,
  as: Tag = "section",
  ...rest
}: {
  children: ReactNode;
  className?: string;
  stacked?: boolean;
  as?: "section" | "article" | "aside" | "div";
} & React.HTMLAttributes<HTMLElement>) {
  return (
    <Tag className={`hoja ${stacked ? "pila" : ""} ${className}`} {...rest}>
      {children}
    </Tag>
  );
}

export function ErrorBox({ message }: { message: string }) {
  return (
    <div role="alert" className="border-l-4 border-falla bg-papel px-4 py-2.5 text-sm text-falla">
      {message}
    </div>
  );
}

export function Notice({ children }: { children: ReactNode }) {
  return (
    <div className="border-l-4 border-alerta bg-alerta-fondo px-4 py-2.5 text-sm text-alerta" role="note">
      {children}
    </div>
  );
}

export function ImportedTag() {
  return <span className="etiqueta-importado">Historial importado</span>;
}

export function Loading({ text }: { text: string }) {
  return (
    <p className="text-sm text-grafito" role="status">
      {text}
    </p>
  );
}
