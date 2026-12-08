import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";

import type { QueryClient } from "@tanstack/react-query";

const radarKey = ["emerging-themes", "radar"] as const;

/** After a screen crashed on a radar body, "Try again" must fetch a new one, not render the cached one again. */
export const dropRadar = (qc: QueryClient) => qc.removeQueries({ queryKey: radarKey });

/** One `GET /api/emerging-themes/radar` for every screen that draws the radar. */
export const useRadar = () => useQuery({ queryKey: radarKey, queryFn: () => api.getEmergingThemesRadar() });
