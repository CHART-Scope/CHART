import type { ReactNode } from "react";

import { IconSprite } from "@/components/Icon";

import { PublicFooter } from "./PublicFooter";
import { PublicHeader, type PublicSection } from "./PublicHeader";
import styles from "./PublicSite.module.css";

/** A public page in the site's frame: header, the page, footer. */
export function PublicPage({
  active,
  children,
}: {
  active: PublicSection;
  children: ReactNode;
}) {
  return (
    <div className={styles.page}>
      <IconSprite />
      <PublicHeader active={active} />
      <main className={styles.body}>{children}</main>
      <PublicFooter />
    </div>
  );
}
