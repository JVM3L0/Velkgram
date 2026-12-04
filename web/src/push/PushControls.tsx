import { Icon } from "../components/Icon";
import { TEXT } from "./logic";
import { usePushActions, usePushDevice } from "./usePush";

/** The profile section: this device's push status, enable/disable and the test notification. */
export function PushControls() {
  const ui = usePushDevice();
  const actions = usePushActions();
  const state = ui?.profile;
  const canToggle = state === "on" || state === "off";
  return (
    <article className="border profile-section">
      <h2>Notificações neste aparelho</h2>
      <p className="muted" role="status">
        {state ? TEXT[state] : TEXT.checking}
      </p>
      <div className="row push-actions">
        {canToggle ? (
          <button
            type="button"
            disabled={actions.busy}
            onClick={state === "on" ? actions.disable : actions.enable}
          >
            <Icon name="notifications" />
            <span>{state === "on" ? TEXT.disable : TEXT.enable}</span>
          </button>
        ) : null}
        {state === "on" ? (
          <button className="border" type="button" disabled={actions.busy} onClick={actions.test}>
            <Icon name="send" />
            <span>Enviar notificação de teste</span>
          </button>
        ) : null}
      </div>
      <p className="muted" role="status">
        {actions.message}
      </p>
    </article>
  );
}
