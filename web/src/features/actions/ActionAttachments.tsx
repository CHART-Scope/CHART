"use client";

import { Button, buttonClassName } from "@/components/Button";
import { Modal } from "@/components/Modal";
import type { Action } from "@/lib/actionsClient";

import styles from "./ActionPanel.module.css";
import { fileUrl } from "./fileUrl";

/** A supporting picture or a PDF, shown together as reference attachments. */
export type Attachment = {
  kind: "image" | "pdf";
  /** Where the browser loads it from: the API, which reads the feed's copy. */
  url: string;
  /** The file's name in the feed, used to ask the API for it. */
  name: string;
  filename: string;
  /** What the tile shows: the picture, or the PDF's first page. */
  preview: string | null;
};

export function attachmentsOf(action: Action): Attachment[] {
  return [
    ...action.images.map((image) => ({
      kind: "image" as const,
      url: fileUrl(image.url),
      name: image.url.split("/").pop() ?? "",
      filename: image.filename,
      preview: fileUrl(image.url),
    })),
    ...action.documents.map((document) => ({
      kind: "pdf" as const,
      url: fileUrl(document.url),
      name: document.url.split("/").pop() ?? "",
      filename: document.filename,
      preview: document.preview_url ? fileUrl(document.preview_url) : null,
    })),
  ];
}

type Props = {
  attachments: Attachment[];
  /** The attachment open in the viewer, by index, or null. */
  open: number | null;
  onOpen: (index: number | null) => void;
};

/**
 * An action's reference attachments: tiles that open an enlarged viewer, a
 * picture or the whole PDF, with the previous and next attachment one step
 * away. A PDF is downloaded from the viewer, never from its tile.
 */
export function ActionAttachments({ attachments, open, onOpen }: Props) {
  if (attachments.length === 0) return null;
  const current = open === null ? null : attachments[open];
  const step = (by: number) =>
    open !== null && onOpen((open + by + attachments.length) % attachments.length);
  return (
    <>
      <h3 className={styles.label}>Reference attachments</h3>
      <ul className={styles.attachments}>
        {attachments.map((attachment, index) => (
          <li key={attachment.url}>
            <button
              type="button"
              className={styles.attachmentTile}
              onClick={() => onOpen(index)}
              aria-label={`Open ${attachment.filename}`}
            >
              {attachment.preview ? (
                <img src={attachment.preview} alt="" loading="lazy" decoding="async" />
              ) : null}
              {attachment.kind === "pdf" ? (
                <span className={styles.attachmentBadge} aria-hidden>
                  PDF
                </span>
              ) : null}
            </button>
          </li>
        ))}
      </ul>
      <Modal
        open={current !== null}
        onClose={() => onOpen(null)}
        title={current?.filename}
        size="lg"
        footer={
          current ? (
            <div className={styles.viewerFooter}>
              {attachments.length > 1 ? (
                <span className={styles.viewerSteps}>
                  <Button variant="secondary" size="sm" onClick={() => step(-1)}>
                    Previous
                  </Button>
                  <span>
                    {open! + 1} of {attachments.length}
                  </span>
                  <Button variant="secondary" size="sm" onClick={() => step(1)}>
                    Next
                  </Button>
                </span>
              ) : null}
              {current.kind === "pdf" ? (
                <a
                  className={buttonClassName({ variant: "primary", size: "md" })}
                  href={downloadUrl(current)}
                  download
                >
                  Download PDF
                </a>
              ) : null}
            </div>
          ) : null
        }
      >
        {current?.kind === "pdf" ? (
          <iframe
            className={styles.viewerFrame}
            src={current.url}
            title={`${current.filename} preview`}
          />
        ) : current ? (
          <img
            className={styles.viewerImage}
            src={current.url}
            alt={current.filename}
          />
        ) : null}
      </Modal>
    </>
  );
}

/** The API serves a published PDF as a download under its own file name. */
function downloadUrl(attachment: Attachment): string {
  return `/api/chart/actions/documents/${encodeURIComponent(attachment.name)}`;
}
