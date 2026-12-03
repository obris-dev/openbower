"use client";

import { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { Bot, Radio, Table2 } from "lucide-react";
import { identifyUser } from "@bower/analytics";
import { Sidebar, ThemeToggle } from "@bower/ui";
import { webRoutes } from "@bower/api";
import { useUser } from "@bower/auth";

import { signOut } from "./sign-out";

/** The signed-in chrome: sidebar nav + header. Nav items land with the
 * phases that build their screens. */
export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user } = useUser();
  const userId = user?.id;
  const userEmail = user?.email;
  // Names the person behind this browser's pageviews: the same id the
  // server's events for them use. Nothing without a key in the build.
  useEffect(() => {
    if (userId) identifyUser({ id: userId, email: userEmail });
  }, [userId, userEmail]);

  const navigation = [
    {
      name: "Sheets",
      href: webRoutes.sheets,
      icon: Table2,
      current: pathname === webRoutes.sheets || pathname.startsWith(webRoutes.sheetPrefix),
    },
    { name: "Signals", href: webRoutes.signals, icon: Radio, current: pathname.startsWith(webRoutes.signals) },
    { name: "Agents", href: webRoutes.agents, icon: Bot, current: pathname.startsWith(webRoutes.agents) },
  ];

  return (
    <Sidebar
      navigation={navigation}
      userNavigation={[
        // An in-app transition rides the router (the primitive's href
        // form is a full document load, for boundary crossings).
        { name: "Settings", onClick: () => router.push(webRoutes.settings) },
        { name: "Sign out", onClick: () => void signOut() },
      ]}
      account={{ email: user?.email }}
      homeHref={webRoutes.home}
      headerActions={<ThemeToggle />}
    >
      {children}
    </Sidebar>
  );
}
