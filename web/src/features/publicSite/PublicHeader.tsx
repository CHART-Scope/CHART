"use client";

import Link from "next/link";
import { useState } from "react";

import { buttonClassName } from "@/components/Button";
import { startKeycloakSignIn } from "@/lib/authClient";

import { ContactDialog, type ContactReason } from "./ContactDialog";
import styles from "./PublicSite.module.css";

export type PublicSection = "explore" | "actions";

/** The public site's three tools, in the design's order (frame 01's nav). */
const LINKS: { section: PublicSection | null; label: string; href: string }[] = [
  { section: "explore", label: "Climate x health modeling", href: "/explore" },
  { section: "actions", label: "Action repository", href: "/actions" },
  { section: null, label: "VRAs", href: "/#toolkit" },
];

/**
 * The dark header every public page opens with. The landing page passes its
 * own Log in (a new installation is set up first) and contact handler; other
 * pages sign in with Keycloak and open the contact dialog themselves.
 */
export function PublicHeader({
  active = null,
  onContact,
  logIn,
}: {
  active?: PublicSection | null;
  onContact?: (reason: ContactReason) => void;
  logIn?: { label: string; onClick: () => void; disabled?: boolean };
}) {
  const [contact, setContact] = useState<ContactReason | null>(null);
  const openContact = onContact ?? setContact;
  const login = logIn ?? { label: "Log in", onClick: startKeycloakSignIn };
  return (
    <header className={styles.header}>
      <nav className={styles.nav} aria-label="Main navigation">
        <Link className={styles.brand} href="/" aria-label="CHART home">
          CHART
        </Link>
        <div className={styles.navLinks}>
          {LINKS.map((link) => (
            <Link
              key={link.label}
              href={link.href}
              aria-current={
                link.section && link.section === active ? "page" : undefined
              }
            >
              {link.label}
            </Link>
          ))}
        </div>
        <div className={styles.navActions}>
          <button
            type="button"
            className={buttonClassName({ variant: "secondary" })}
            onClick={() => openContact("other")}
          >
            Contact us
          </button>
          <button
            type="button"
            className={buttonClassName()}
            onClick={login.onClick}
            disabled={login.disabled}
          >
            {login.label}
          </button>
        </div>
      </nav>
      {!onContact && (
        <ContactDialog reason={contact} onClose={() => setContact(null)} />
      )}
    </header>
  );
}
