import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "../api/client";
import type { AdminUser, Channel, GeneratedPassword, SystemStatus, TestResults } from "./types";

export const STATUS_POLL_MS = 30_000;

const CHANNELS = ["admin-channels"] as const;
const USERS = ["admin-users"] as const;

export function useChannels() {
  return useQuery({ queryKey: CHANNELS, queryFn: ({ signal }) => api.get<Channel[]>("/channels", { signal }) });
}

export function useAddChannel() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (ref: string) => api.post<Channel>("/channels", { ref }),
    onSuccess: () => client.invalidateQueries({ queryKey: CHANNELS }),
  });
}

export function useSetChannelEnabled() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (v: { id: number; enabled: boolean }) =>
      api.put<Channel>(`/channels/${v.id}/enabled`, { enabled: v.enabled }),
    onSettled: () => client.invalidateQueries({ queryKey: CHANNELS }),
  });
}

export function useDeleteChannel() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => api.delete<void>(`/channels/${id}`),
    onSettled: () => client.invalidateQueries({ queryKey: CHANNELS }),
  });
}

/** The ingestion status, refreshed every 30 s like the page did (paused while the tab is hidden). */
export function useIngestionStatus() {
  return useQuery({
    queryKey: ["admin-status"],
    queryFn: ({ signal }) => api.get<SystemStatus>("/system/ingestion", { signal }),
    refetchInterval: STATUS_POLL_MS,
    refetchIntervalInBackground: false,
  });
}

export function useUsers() {
  return useQuery({ queryKey: USERS, queryFn: ({ signal }) => api.get<AdminUser[]>("/users", { signal }) });
}

/*
 * Mutations that return a generated password or a test report use `gcTime: 0`: the caller copies
 * the result into the screen's own state and calls `reset()`, so a password is never kept in the
 * query cache.
 */
export function useCreateUser() {
  const client = useQueryClient();
  return useMutation({
    gcTime: 0,
    mutationFn: (v: { username: string; role: "user" | "admin" }) => api.post<GeneratedPassword>("/users", v),
    onSuccess: () => client.invalidateQueries({ queryKey: USERS }),
  });
}

export function useResetPassword() {
  return useMutation({
    gcTime: 0,
    mutationFn: (id: number) => api.post<GeneratedPassword>(`/users/${id}/password-reset`),
  });
}

export function useSetUserEnabled() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (v: { id: number; enabled: boolean }) =>
      api.put<AdminUser>(`/users/${v.id}/enabled`, { enabled: v.enabled }),
    onSettled: () => client.invalidateQueries({ queryKey: USERS }),
  });
}

export function useSetUserChat() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (v: { id: number; chat_id: string | null }) =>
      api.put<AdminUser>(`/users/${v.id}/telegram`, { chat_id: v.chat_id }),
    onSuccess: () => client.invalidateQueries({ queryKey: USERS }),
  });
}

export function useBroadcastTest() {
  return useMutation({ gcTime: 0, mutationFn: () => api.post<TestResults>("/users/test") });
}
