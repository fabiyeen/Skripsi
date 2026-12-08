"use client";

import { useEffect, useState } from "react";
import { api, type PublicConfig } from "./api";

// One request per page load, shared by every component that needs the settings.
let cached: Promise<PublicConfig> | null = null;

export function loadConfig() {
  cached ??= api<PublicConfig>("/api/config").catch((e) => {
    cached = null;
    throw e;
  });
  return cached;
}

/** Public settings from the backend (theatre name, contacts, hold time...). */
export function useConfig() {
  const [config, setConfig] = useState<PublicConfig | null>(null);
  useEffect(() => {
    loadConfig().then(setConfig).catch(() => {});
  }, []);
  return config;
}
