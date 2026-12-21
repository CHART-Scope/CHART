import { actionTypeEmoji } from "@/features/actions/actionCatalog";
import { fileUrl } from "@/features/actions/fileUrl";
import type { Action } from "@/lib/actionsClient";

import styles from "./ActionLibrary.module.css";

/** The action's picture, or a tile with its type's icon when it has none. */
export function ActionTile({
  action,
  large = false,
}: {
  action: Action;
  large?: boolean;
}) {
  const picture = action.thumbnail ?? action.images[0] ?? null;
  const type = action.action_types[0];
  return (
    <div className={large ? `${styles.tile} ${styles.tileLarge}` : styles.tile}>
      {picture ? (
        // The API serves the feed's private copy; next/image cannot optimise it.
        // eslint-disable-next-line @next/next/no-img-element
        <img src={fileUrl(picture.url)} alt="" loading="lazy" />
      ) : (
        <span className={styles.tileIcon} aria-hidden="true">
          {actionTypeEmoji(type)}
        </span>
      )}
      {type && <span className={styles.typeChip}>{type}</span>}
    </div>
  );
}
