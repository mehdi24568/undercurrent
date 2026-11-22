import { useMutation } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api, ApiError } from "../api";

/** Opens a new case, or navigates to the case already open for this obligor. */
export function useOpenCase() {
  const nav = useNavigate();
  return useMutation({
    mutationFn: (gid: number) => api.post<{ id: number }>("/api/cases", { group_id: gid }),
    onSuccess: (c) => nav(`/cases/${c.id}`),
    onError: (e) => {
      const m = e instanceof ApiError ? /Case #(\d+)/.exec(e.message) : null;
      if (m) nav(`/cases/${m[1]}`);
    },
  });
}
