import { createContext, useContext } from "react";
import type { DeploymentProfile } from "./api/client";

export interface NavState {
  watched: number | null;
  profile: DeploymentProfile;
  refresh: () => void;
}

export const NavContext = createContext<NavState>({ watched: null, profile: "demo", refresh: () => {} });
export const useNav = () => useContext(NavContext);
