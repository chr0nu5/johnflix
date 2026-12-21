import { Iris } from "./Lume";
export function Splash() {
  return (
    <div
      className="loading-frame fixed inset-0 z-50 grid place-items-center bg-bg"
      role="progressbar"
    >
      <Iris />
    </div>
  );
}
