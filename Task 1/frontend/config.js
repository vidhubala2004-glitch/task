// After deploying `backend/` to Vercel, paste your Vercel backend URL here (no trailing slash).
// Example: const PRODUCTION_API_URL = "https://bdm-beat-backend.vercel.app";
// Or leave empty if you enable the `/api/*` proxy redirect in netlify.toml.
const PRODUCTION_API_URL = "";

window.API_BASE = (
  location.hostname === "localhost" || location.hostname === "127.0.0.1"
    ? "http://localhost:8000"
    : PRODUCTION_API_URL
).replace(/\/+$/, "");
