import { createContext, useContext } from "react";
import type { DeploymentProfile } from "./api/client";

export interface NavState {
  noiseCount: number;
  profile: DeploymentProfile;
  refresh: () => void;
}

export const NavContext = createContext<NavState>({ noiseCount: 0, profile: "demo", refresh: () => {} });
export const useNav = () => useContext(NavContext);
