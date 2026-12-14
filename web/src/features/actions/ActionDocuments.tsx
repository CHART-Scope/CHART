"use client";

import { buttonClassName } from "@/components/Button";
import { Modal } from "@/components/Modal";
import type { ActionDocument } from "@/lib/actionsClient";

import styles from "./ActionPanel.module.css";

type Props = {
  documents: ActionDocument[];
  previewing: ActionDocument | null;
  onPreview: (document: ActionDocument | null) => void;
};

/**
 * An action's PDFs: each shows its first page; opening one previews the whole
 * PDF in the browser's viewer, and Download saves it under its own name.
 */
export function ActionDocuments({ documents, previewing, onPreview }: Props) {
  if (documents.length === 0) return null;
  return (
    <>
      <h3 className={styles.label}>Documents</h3>
      <ul className={styles.documents}>
        {documents.map((document) => (
          <li key={document.url}>
            <button
              type="button"
              className={styles.documentPreview}
              onClick={() => onPreview(document)}
              aria-label={`Preview ${document.filename}`}
            >
              {document.preview_url ? (
                <img
                  src={document.preview_url}
                  alt=""
                  loading="lazy"
                  decoding="async"
                />
              ) : (
                <span aria-hidden>PDF</span>
              )}
            </button>
            <span className={styles.documentName}>{document.filename}</span>
            <a
              className={buttonClassName({ variant: "secondary", size: "sm" })}
              href={downloadUrl(document)}
              download
            >
              Download
            </a>
          </li>
        ))}
      </ul>
      <Modal
        open={previewing !== null}
        onClose={() => onPreview(null)}
        title={previewing?.filename}
        size="lg"
        footer={
          previewing ? (
            <a
              className={buttonClassName({ variant: "primary", size: "md" })}
              href={downloadUrl(previewing)}
              download
            >
              Download PDF
            </a>
          ) : null
        }
      >
        {previewing ? (
          <iframe
            className={styles.documentFrame}
            src={previewing.url}
            title={`${previewing.filename} preview`}
          />
        ) : null}
      </Modal>
    </>
  );
}

/** The API serves a published PDF as a download under its own file name. */
function downloadUrl(document: ActionDocument): string {
  const name = document.url.split("/").pop() ?? "";
  return `/api/chart/actions/documents/${encodeURIComponent(name)}`;
}
