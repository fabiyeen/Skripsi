"use client";

import { useRouter } from "next/navigation";
import { useEffect, useSyncExternalStore } from "react";
import { getToken } from "./api";

const noopSubscribe = () => () => {};

/** Returns true once an admin token is present; redirects to login otherwise. */
export function useAdmin() {
  const router = useRouter();
  const hasToken = useSyncExternalStore<boolean | null>(noopSubscribe, () => !!getToken(), () => null);
  useEffect(() => {
    if (hasToken === false) router.replace("/admin/login");
  }, [hasToken, router]);
  return hasToken === true;
}
