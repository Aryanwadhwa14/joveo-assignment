import Link from "next/link";
import { ArrowRightIcon, BrandMark } from "./Icons";
import styles from "./TopNav.module.css";

interface TopNavProps {
  activePath?: "/" | "/scout";
}

export function TopNav({ activePath = "/" }: TopNavProps) {
  return (
    <header className={styles.header}>
      <div className={styles.inner}>
        <Link href="/" className={styles.brand}>
          <BrandMark />
          <span>TalentScout</span>
        </Link>

        <nav className={styles.nav} aria-label="Primary">
          <Link href="/#how-it-works" className={`${styles.link} ${styles.hideMobile}`}>
            How it works
          </Link>
          <Link href="/#methodology" className={`${styles.link} ${styles.hideMobile}`}>
            Methodology
          </Link>
          {activePath === "/scout" ? (
            <Link href="/" className={styles.link}>
              Overview
            </Link>
          ) : (
            <Link href="/scout" className={styles.cta}>
              <span>Open workspace</span>
              <ArrowRightIcon />
            </Link>
          )}
        </nav>
      </div>
    </header>
  );
}

