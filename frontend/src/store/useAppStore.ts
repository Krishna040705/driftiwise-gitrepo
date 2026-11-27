import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { User } from "@/types";

export interface ToastItem {
  id: string;
  title: string;
  description?: string;
  variant: "info" | "success" | "warning" | "error";
}

interface AppState {
  accessToken: string | null;
  refreshToken: string | null;
  user: User | null;
  theme: "light" | "dark";
  sidebarCollapsed: boolean;
  selectedDeviceId: string | null;
  commandOpen: boolean;
  toasts: ToastItem[];
  setAuth: (accessToken: string, refreshToken: string, user: User) => void;
  setUser: (user: User | null) => void;
  clearAuth: () => void;
  toggleTheme: () => void;
  setSidebarCollapsed: (v: boolean) => void;
  setSelectedDeviceId: (id: string | null) => void;
  setCommandOpen: (v: boolean) => void;
  addToast: (toast: Omit<ToastItem, "id">) => void;
  removeToast: (id: string) => void;
}

export const useAppStore = create<AppState>()(
  persist(
    (set) => ({
      accessToken: null,
      refreshToken: null,
      user: null,
      theme: "light",
      sidebarCollapsed: false,
      selectedDeviceId: null,
      commandOpen: false,
      toasts: [],
      setAuth: (accessToken, refreshToken, user) => set({ accessToken, refreshToken, user }),
      setUser: (user) => set({ user }),
      clearAuth: () => set({ accessToken: null, refreshToken: null, user: null }),
      toggleTheme: () =>
        set((state) => {
          const next = state.theme === "light" ? "dark" : "light";
          if (typeof document !== "undefined") {
            document.documentElement.classList.toggle("dark", next === "dark");
          }
          return { theme: next };
        }),
      setSidebarCollapsed: (v) => set({ sidebarCollapsed: v }),
      setSelectedDeviceId: (id) => set({ selectedDeviceId: id }),
      setCommandOpen: (v) => set({ commandOpen: v }),
      addToast: (toast) => {
        const id = Math.random().toString(36).slice(2, 10);
        set((state) => ({ toasts: [...state.toasts, { ...toast, id }] }));
        setTimeout(() => {
          set((state) => ({ toasts: state.toasts.filter((t) => t.id !== id) }));
        }, 4500);
      },
      removeToast: (id) => set((state) => ({ toasts: state.toasts.filter((t) => t.id !== id) })),
    }),
    {
      name: "driftwise-app-store",
      partialize: (state) => ({
        accessToken: state.accessToken,
        refreshToken: state.refreshToken,
        user: state.user,
        theme: state.theme,
        sidebarCollapsed: state.sidebarCollapsed,
        selectedDeviceId: state.selectedDeviceId,
      }),
    }
  )
);
