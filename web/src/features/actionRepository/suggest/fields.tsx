"use client";

import { useId, useState, type ReactNode } from "react";

import styles from "./Suggest.module.css";

/** A labelled text input or text area, with a hint and an optional counter. */
export function Field({
  label,
  hint,
  value,
  onChange,
  required = false,
  max,
  rows,
  placeholder,
  type = "text",
  error,
}: {
  label: string;
  hint?: string;
  value: string;
  onChange: (value: string) => void;
  required?: boolean;
  max?: number;
  rows?: number;
  placeholder?: string;
  type?: "text" | "email";
  error?: string | null;
}) {
  const id = useId();
  const described = [hint && `${id}-hint`, error && `${id}-error`]
    .filter(Boolean)
    .join(" ");
  const common = {
    id,
    value,
    placeholder,
    maxLength: max,
    "aria-describedby": described || undefined,
    "aria-invalid": error ? true : undefined,
    onChange: (event: { target: { value: string } }) => onChange(event.target.value),
  };
  return (
    <div className={styles.field}>
      <label htmlFor={id}>
        {label}
        {required && <span className={styles.required}> *</span>}
      </label>
      {hint && (
        <p id={`${id}-hint`} className={styles.hint}>
          {hint}
        </p>
      )}
      {rows ? <textarea rows={rows} {...common} /> : <input type={type} {...common} />}
      <div className={styles.fieldFoot}>
        {error ? (
          <p id={`${id}-error`} className={styles.error} role="alert">
            {error}
          </p>
        ) : (
          <span />
        )}
        {max && (
          <span className={styles.counter}>
            {value.length}/{max}
          </span>
        )}
      </div>
    </div>
  );
}

/** Toggle chips for a list of options; `single` keeps one choice at most. */
export function Chips<T extends string>({
  label,
  options,
  value,
  onChange,
  single = false,
}: {
  label: string;
  options: readonly T[];
  value: readonly T[];
  onChange: (value: T[]) => void;
  single?: boolean;
}) {
  return (
    <fieldset className={styles.field}>
      <legend>{label}</legend>
      <div className={styles.chips}>
        {options.map((option) => {
          const on = value.includes(option);
          return (
            <button
              key={option}
              type="button"
              aria-pressed={on}
              onClick={() =>
                onChange(
                  on
                    ? value.filter((item) => item !== option)
                    : single
                      ? [option]
                      : [...value, option],
                )
              }
            >
              {option}
            </button>
          );
        })}
      </div>
    </fieldset>
  );
}

/** An optional country layer, closed until opened or already filled in. */
export function Layer({
  label,
  filled,
  children,
}: {
  label: string;
  filled: boolean;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(filled);
  return open ? (
    <div className={styles.layer}>{children}</div>
  ) : (
    <button type="button" className={styles.addLayer} onClick={() => setOpen(true)}>
      + {label}
    </button>
  );
}
