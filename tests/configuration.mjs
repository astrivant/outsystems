/** Resolve the test process environment and repository root once for shared configuration. */
import { fileURLToPath } from "node:url";

export const env = Object.freeze({ ...process.env });
export const repositoryRoot = fileURLToPath(new URL("../", import.meta.url));
