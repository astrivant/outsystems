/** Validate an explicit disposable IIS fixture without reading ambient inputs in pure code. */
import { env } from "../../configuration.mjs";

/** Return a checked HTTP origin for a loopback or RFC 1918 test endpoint. */
function origin(value, loopbackOnly) {
  const url = new URL(value);
  const octets = url.hostname.split(".").map(Number);
  const ipv4 = octets.length === 4 && octets.every((part) => Number.isInteger(part) && part >= 0 && part <= 255);
  const loopback = ipv4 && octets[0] === 127;
  const privateAddress = ipv4 && (octets[0] === 10
    || (octets[0] === 172 && octets[1] >= 16 && octets[1] <= 31)
    || (octets[0] === 192 && octets[1] === 168));
  if (url.protocol !== "http:" || url.username || url.password || url.pathname !== "/" || url.search || url.hash
    || !(loopbackOnly ? loopback : loopback || privateAddress)) {
    throw new Error("IIS e2e endpoints require plain HTTP origins on the disposable local network.");
  }
  return url.origin;
}

/** Resolve all fixture settings once; missing state or remote endpoints fail before execution. */
export function fixtureSettings(source) {
  if (!source.IIS_E2E_STATE || !source.IIS_E2E_READ_URL || !source.IIS_E2E_WRITE_URL || !source.IIS_E2E_GATEWAY_URL) {
    throw new Error("Start the IIS e2e suite through Test-EndToEnd.ps1 to provision its fixture.");
  }
  const readURL = origin(source.IIS_E2E_READ_URL, false);
  const writeURL = origin(source.IIS_E2E_WRITE_URL, false);
  const gatewayURL = origin(source.IIS_E2E_GATEWAY_URL, true);
  if (readURL === writeURL || readURL === gatewayURL || writeURL === gatewayURL) {
    throw new Error("The fixture requires distinct read, write and gateway origins.");
  }
  return Object.freeze({ readURL, writeURL, gatewayURL, statePath: source.IIS_E2E_STATE });
}

/** Load the shared process snapshot only at the configuration boundary. */
export function loadFixture() {
  return fixtureSettings(env);
}
