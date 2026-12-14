import { useEffect, useState } from "react";
import { Navigate, useParams } from "react-router-dom";
import { api } from "../api/client";
import { ErrorBox, Loading } from "../components/ui";

/** Enlaces antiguos /eventos/:sid/:eid abren la Vista_de_Fuente en esa versión (Req. 36). */
export default function EventRedirect() {
  const { sourceId = "", eventId = "" } = useParams();
  const [target, setTarget] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api
      .event(sourceId, eventId)
      .then((e) => setTarget(`/fuentes/${sourceId}/${e.v2_label ?? ""}`))
      .catch((e) => setError((e as Error).message));
  }, [sourceId, eventId]);
  if (target) return <Navigate to={target} replace />;
  if (error) return <ErrorBox message={error} />;
  return <Loading text="Abriendo el evento…" />;
}
