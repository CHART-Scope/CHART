import Link from "next/link";

import styles from "./PublicSite.module.css";

/** "CHART toolkit > …": where a public page sits, each step but the last a link. */
export function PublicBreadcrumb({
  items,
}: {
  items: { label: string; href?: string }[];
}) {
  const trail = [{ label: "CHART toolkit", href: "/#toolkit" }, ...items];
  return (
    <nav className={styles.breadcrumb} aria-label="Breadcrumb">
      <ol>
        {trail.map((item, index) =>
          index < trail.length - 1 && item.href ? (
            <li key={item.label}>
              <Link href={item.href}>{item.label}</Link>
            </li>
          ) : (
            <li key={item.label} aria-current="page" title={item.label}>
              {item.label}
            </li>
          ),
        )}
      </ol>
    </nav>
  );
}
