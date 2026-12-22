import styles from "./PublicSite.module.css";

const RESOURCES = [
  ["Documentation", "https://chart-scope.github.io/CHART/docs/"],
  ["Brand Kit", "https://chart-scope.github.io/CHART/"],
  ["GitHub", "https://github.com/CHART-Scope/CHART"],
  ["License", "https://github.com/CHART-Scope/CHART/blob/main/LICENSE"],
] as const;

/** The public site's footer: the wordmark and the project's resources. */
export function PublicFooter() {
  return (
    <footer className={styles.footer}>
      <div className={styles.footerTop}>
        <div>
          <a className={styles.brand} href="/" aria-label="CHART home">
            CHART
          </a>
          <p>Climate &amp; Health Adaptation and Resilience Tool</p>
        </div>
        <nav className={styles.resources} aria-label="Resources">
          <h2>Resources</h2>
          {RESOURCES.map(([name, href]) => (
            <a key={name} href={href} target="_blank" rel="noreferrer">
              {name} <span aria-hidden="true">↗</span>
            </a>
          ))}
        </nav>
      </div>
      <div className={styles.footerBottom}>© 2026 CHART coalition</div>
    </footer>
  );
}
