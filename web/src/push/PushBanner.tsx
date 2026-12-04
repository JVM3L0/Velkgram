import { useMe } from "../auth/useMe";
import { Icon } from "../components/Icon";
import { usePushActions, usePushDevice, usePushHeal } from "./usePush";

/**
 * "Receba os alertas como notificação neste aparelho": asks to enable push on a device that has
 * not decided yet. Renders nothing unless the server has push and the device can use it. The
 * permission dialog only opens from a tap, so "Ativar" is what asks. Also keeps the device's
 * subscription healed, so mount it once in something every page shares (the app shell).
 */
export function PushBanner() {
  const { data: me } = useMe();
  usePushHeal();
  const ui = usePushDevice();
  const actions = usePushActions();
  if (!me?.push_available || !ui?.banner) return null;
  return (
    <div className="push-banner" role="region" aria-label="Notificações">
      <Icon name="notifications_active" />
      <p>Receba os alertas como notificação neste aparelho</p>
      <div className="push-banner-actions">
        <button type="button" disabled={actions.busy} onClick={actions.enable}>
          Ativar
        </button>
        <button type="button" className="transparent" onClick={actions.dismiss}>
          Agora não
        </button>
      </div>
      <p className="push-banner-note" role="status">
        {actions.message}
      </p>
    </div>
  );
}
