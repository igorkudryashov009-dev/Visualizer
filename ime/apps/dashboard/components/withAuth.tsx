"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { getApiKey } from "@/lib/auth";

export function withAuth<P extends object>(Component: React.ComponentType<P>) {
  return function Protected(props: P) {
    const router = useRouter();
    useEffect(() => {
      if (!getApiKey()) router.replace("/login");
    }, [router]);
    return <Component {...props} />;
  };
}
