import { createContext, useContext } from "react";
import type { DeploymentProfile } from "./api/client";

export interface NavState {
  watched: number | null;
  profile: DeploymentProfile;
  readOnly: boolean;
  refresh: () => void;
}

export const NavContext = createContext<NavState>({ watched: null, profile: "demo", readOnly: true, refresh: () => {} });
export const useNav = () => useContext(NavContext);
