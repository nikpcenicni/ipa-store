/** Where the stack under test listens. The backend port is fixed by the proxy in frontend/vite.config.ts. */
export const FRONTEND = 'http://127.0.0.1:4173';
export const BACKEND = 'http://127.0.0.1:8000';
/** Interpreter for repo scripts (make-test-source.py); CI uses its own, local runs can point at a venv. */
export const PYTHON = process.env.E2E_PYTHON || 'python3';
