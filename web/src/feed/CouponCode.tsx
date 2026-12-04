import { useEffect, useRef, useState } from "react";

import { Icon } from "../components/Icon";

export const COPIED_MS = 1800;

async function copy(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // No clipboard API (an insecure page, an old browser): select-and-copy as a fallback.
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    try {
      return document.execCommand("copy");
    } finally {
      area.remove();
    }
  }
}

/** A copyable coupon code; a small tag says "Copiado" (or that it failed) for a moment. */
export function CouponCode({ code }: { code: string }) {
  const [status, setStatus] = useState("");
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);

  async function onClick() {
    setStatus((await copy(code)) ? "Copiado" : "Não foi possível copiar");
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setStatus(""), COPIED_MS);
  }

  return (
    <span className="coupon-wrap">
      <button type="button" className="coupon-code" aria-label={`Copiar cupom ${code}`} onClick={() => void onClick()}>
        <span className="coupon-text">{code}</span>
        <Icon name="content_copy" />
      </button>
      <span className="copy-status" role="status" aria-live="polite">
        {status}
      </span>
    </span>
  );
}
