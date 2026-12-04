import { type ComponentProps, type Ref, useId } from "react";

type Props = ComponentProps<"input"> & { label: string; error?: string; ref?: Ref<HTMLInputElement> };

/** A labelled text input; `error` is the server's message for this field. */
export function Field({ label, error, className = "", ...rest }: Props) {
  const id = useId();
  const errorId = `${id}-error`;
  return (
    <div className={`grid gap-1 ${className}`}>
      <label htmlFor={id} className="text-[length:var(--type-label-lg)] text-on-surface-variant">
        {label}
      </label>
      <input
        id={id}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? errorId : undefined}
        className="min-h-12 w-full min-w-0 rounded-[var(--shape-sm)] border border-outline bg-transparent px-4 text-[length:var(--type-body-lg)] text-on-surface"
        {...rest}
      />
      {error ? (
        <p id={errorId} className="text-[length:var(--type-body-sm)] text-error">
          {error}
        </p>
      ) : null}
    </div>
  );
}
